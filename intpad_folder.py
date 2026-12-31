"""Folder compare and sync. Either side may also be a .zip or .tar archive
(read-only). Files can be opened side by side, copied across, deleted or
synchronised, and the result saved as a report.
"""
import csv
import fnmatch
import html
import os
import shutil
import tarfile
import tempfile
import threading
import time
import tkinter as tk
import zipfile
from pathlib import Path
from tkinter import filedialog, ttk

from intpad_ui import PillButton, messagebox
from intpad_widgets import Check, entry

SKIP = {".git", ".svn", "__pycache__", "node_modules"}
BLOCK = 1 << 20
LABELS = {"same": "Same", "different": "Different", "left": "Left only",
          "right": "Right only"}


class Side:
    """The files of a folder or an archive: {relative path: (size, time)}."""

    def __init__(self, path):
        self.path = str(path)
        self.archive = None
        if os.path.isdir(self.path):
            return
        if zipfile.is_zipfile(self.path):
            self.archive = zipfile.ZipFile(self.path)
        elif tarfile.is_tarfile(self.path):
            self.archive = tarfile.open(self.path)
        else:
            raise OSError(f"Not a folder or archive: {path}")

    def scan(self, keep):
        found, self.members = {}, {}
        if self.archive is None:
            for base, dirs, files in os.walk(self.path):
                dirs[:] = [d for d in dirs if d not in SKIP]
                for name in files:
                    full = os.path.join(base, name)
                    rel = os.path.relpath(full, self.path).replace(os.sep, "/")
                    if keep(rel):
                        try:
                            st = os.stat(full)
                        except OSError:
                            continue
                        found[rel] = (st.st_size, st.st_mtime)
        elif isinstance(self.archive, zipfile.ZipFile):
            for info in self.archive.infolist():
                if not info.is_dir() and keep(info.filename):
                    found[info.filename] = (info.file_size, time.mktime(
                        info.date_time + (0, 0, -1)))
                    self.members[info.filename] = info
        else:
            for info in self.archive.getmembers():
                if info.isfile() and keep(info.name):
                    found[info.name] = (info.size, info.mtime)
                    self.members[info.name] = info
        return found

    def open(self, rel):
        if self.archive is None:
            return open(os.path.join(self.path, rel), "rb")
        if isinstance(self.archive, zipfile.ZipFile):
            return self.archive.open(self.members[rel])
        return self.archive.extractfile(self.members[rel])

    def file(self, rel, scratch):
        """A real file for this entry (archives are unpacked to scratch)."""
        if self.archive is None:
            return os.path.join(self.path, rel)
        # only the name is used, so an archive cannot write outside scratch
        target = os.path.join(tempfile.mkdtemp(dir=scratch),
                              os.path.basename(rel) or "file")
        with self.open(rel) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
        return target


def name_filter(include, exclude):
    wanted = [p for p in include.replace(";", " ").split() if p]
    unwanted = [p for p in exclude.replace(";", " ").split() if p]

    def matches(rel, patterns):
        name = rel.rsplit("/", 1)[-1]
        return any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch(rel, p)
                   for p in patterns)
    return lambda rel: ((not wanted or matches(rel, wanted))
                        and not matches(rel, unwanted))


def same_content(left, right, rel):
    with left.open(rel) as a, right.open(rel) as b:
        while True:
            x, y = a.read(BLOCK), b.read(BLOCK)
            if x != y:
                return False
            if not x:
                return True


def compare_folders(left, right, include="", exclude="", by_content=True):
    """[(relative path, status, left info, right info)] sorted by path."""
    keep = name_filter(include, exclude)
    a, b = left.scan(keep), right.scan(keep)
    rows = []
    for rel in sorted(set(a) | set(b), key=str.lower):
        x, y = a.get(rel), b.get(rel)
        if x is None:
            status = "right"
        elif y is None:
            status = "left"
        elif x[0] != y[0]:
            status = "different"
        elif by_content:
            try:
                status = ("same" if same_content(left, right, rel)
                          else "different")
            except OSError:
                status = "different"
        else:                       # size matches; times within two seconds
            status = "same" if abs(x[1] - y[1]) <= 2 else "different"
        rows.append((rel, status, x, y))
    return rows


def sync_plan(rows, mode):
    """What a sync would do: list of (action, relative path).

    "update" copies to the right what is new or newer on the left, "mirror"
    makes the right the same as the left, "both" copies the newer each way."""
    plan = []
    for rel, status, x, y in rows:
        if status == "left":
            plan.append(("copy_right", rel))
        elif status == "right":
            if mode == "mirror":
                plan.append(("delete_right", rel))
            elif mode == "both":
                plan.append(("copy_left", rel))
        elif status == "different":
            if mode == "mirror" or x[1] > y[1]:
                plan.append(("copy_right", rel))
            elif mode == "both" and y[1] > x[1]:
                plan.append(("copy_left", rel))
    return plan


def apply_action(action, rel, left, right):
    source, target = ((left, right) if action.endswith("right")
                      else (right, left))
    if target.archive is not None:
        raise OSError("An archive cannot be changed")
    path = Path(target.path) / rel
    if action.startswith("delete"):
        path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if source.archive is None:
        shutil.copy2(Path(source.path) / rel, path)
    else:
        with source.open(rel) as src, open(path, "wb") as dst:
            shutil.copyfileobj(src, dst)


def stamp(info):
    if info is None:
        return "", ""
    return f"{info[0]:,}", time.strftime("%Y-%m-%d %H:%M",
                                         time.localtime(info[1]))


def folder_report(rows, left, right, path):
    table = [("File", "Result", "Left size", "Left time", "Right size",
              "Right time")]
    table += [(rel, LABELS[s], *stamp(x), *stamp(y)) for rel, s, x, y in rows]
    if str(path).lower().endswith(".csv"):
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows(table)
        return
    body = "".join("<tr>" + "".join(f"<td>{html.escape(str(v))}</td>"
                                    for v in row) + "</tr>" for row in table)
    Path(path).write_text(
        "<!doctype html><meta charset=utf-8><style>td{border:1px solid #ccc;"
        "padding:2px 8px;font:10pt sans-serif}table{border-collapse:collapse}"
        f"</style><p>{html.escape(left)} &harr; {html.escape(right)}</p>"
        f"<table>{body}</table>", encoding="utf-8")


class FolderCompareWindow:
    def __init__(self, app, left="", right=""):
        self.app = app
        c = app.colors()
        top = self.top = tk.Toplevel(app.root, bg=c["panel"])
        top.title("Compare Folders - IntPad++")
        top.geometry("1080x680")
        font = (app.ui_font, 10)
        self.rows, self.sides, self.busy = [], None, False
        self.scratch = tempfile.mkdtemp(prefix="intpad-compare-")
        top.bind("<Destroy>", lambda e: e.widget is top and shutil.rmtree(
            self.scratch, ignore_errors=True))
        form = tk.Frame(top, bg=c["panel"], padx=10, pady=8)
        form.pack(fill=tk.X)
        form.columnconfigure(1, weight=1)
        self.vars = []
        for row, (label, value) in enumerate((("Left", left), ("Right", right))):
            var = tk.StringVar(value=value)
            self.vars.append(var)
            tk.Label(form, text=label, bg=c["panel"], fg=c["muted"], font=font
                     ).grid(row=row, column=0, sticky="w", padx=(0, 8))
            field = entry(form, var, c, font)
            field.grid(row=row, column=1, sticky="we", pady=2)
            field.bind("<Return>", lambda e: self.compare())
            for col, (text, ask) in enumerate((
                    ("Folder...", filedialog.askdirectory),
                    ("Archive...", filedialog.askopenfilename)), 2):
                PillButton(form, text, lambda v=var, a=ask: v.set(
                    a(parent=top) or v.get()), font, c, "soft", "panel",
                    padx=8, pady=3).grid(row=row, column=col, padx=(6, 0))
        options = tk.Frame(top, bg=c["panel"], padx=10)
        options.pack(fill=tk.X)
        self.include, self.exclude = tk.StringVar(), tk.StringVar()
        self.by_content = tk.BooleanVar(value=True)
        self.only_differences = tk.BooleanVar(value=False)
        for label, var in (("Only files like", self.include),
                           ("Skip files like", self.exclude)):
            tk.Label(options, text=label, bg=c["panel"], fg=c["muted"],
                     font=font).pack(side=tk.LEFT)
            entry(options, var, c, font, width=14).pack(side=tk.LEFT,
                                                        padx=(4, 12))
        Check(options, "Compare contents", self.by_content, c, font).pack(
            side=tk.LEFT, padx=6)
        Check(options, "Differences only", self.only_differences, c, font,
              command=self.fill).pack(side=tk.LEFT, padx=6)
        bar = tk.Frame(top, bg=c["panel_alt"])
        bar.pack(fill=tk.X, pady=(8, 0))
        for text, command, kind in (
                ("Compare", self.compare, "accent"),
                ("Open", self.open_selected, "tool"),
                ("Copy \u2192", lambda: self.act("copy_right"), "tool"),
                ("\u2190 Copy", lambda: self.act("copy_left"), "tool"),
                ("Delete Left", lambda: self.act("delete_left"), "tool"),
                ("Delete Right", lambda: self.act("delete_right"), "tool"),
                ("Update Right", lambda: self.sync("update"), "soft"),
                ("Mirror Right", lambda: self.sync("mirror"), "soft"),
                ("Sync Both", lambda: self.sync("both"), "soft"),
                ("Report...", self.report, "soft"),
                ("Sessions \u25be", self.sessions, "soft")):
            PillButton(bar, text, command, font, c, kind, "panel_alt",
                       padx=9, pady=4).pack(side=tk.LEFT, padx=2, pady=6)
        self.summary = tk.StringVar(value="Choose two folders, then Compare.")
        tk.Label(top, textvariable=self.summary, bg=c["panel"], fg=c["muted"],
                 font=font, anchor="w", padx=10, pady=4).pack(fill=tk.X)
        columns = ("result", "lsize", "ltime", "rsize", "rtime")
        tree = self.tree = ttk.Treeview(top, columns=columns)
        tree.heading("#0", text="Name", anchor="w")
        tree.column("#0", width=380)
        for key, text, width in zip(columns, (
                "Result", "Left size", "Left time", "Right size", "Right time"),
                (90, 90, 130, 90, 130)):
            tree.heading(key, text=text, anchor="w")
            tree.column(key, width=width, stretch=False)
        dark = app.theme == "dark"
        for tag, colour in (("different", "#d9822b"), ("left", "#2f8f46"),
                            ("right", "#2f6fb0" if not dark else "#7db4e8")):
            tree.tag_configure(tag, foreground=colour)
        bar_y = tk.Scrollbar(top, command=tree.yview)
        tree.configure(yscrollcommand=bar_y.set)
        bar_y.pack(side=tk.RIGHT, fill=tk.Y)
        tree.pack(fill=tk.BOTH, expand=True)
        tree.bind("<Double-Button-1>", lambda e: self.open_selected())
        self.nodes = {}
        if left and right:
            self.compare()

    def compare(self):
        if self.busy:
            return
        try:
            sides = [Side(v.get().strip()) for v in self.vars]
        except (OSError, zipfile.BadZipFile, tarfile.TarError) as exc:
            self.summary.set(str(exc))
            return
        self.busy, result = True, {}
        options = (self.include.get(), self.exclude.get(),
                   self.by_content.get())

        def work():
            try:
                result["rows"] = compare_folders(*sides, *options)
            except Exception as exc:        # shown in the window
                result["error"] = str(exc)
        threading.Thread(target=work, daemon=True).start()
        self.summary.set("Comparing...")

        def wait():
            if not self.top.winfo_exists():
                return
            if not result:
                self.top.after(100, wait)
                return
            self.busy = False
            if "error" in result:
                self.summary.set(result["error"])
                return
            self.sides, self.rows = sides, result["rows"]
            self.fill()
        self.top.after(50, wait)

    def fill(self):
        tree = self.tree
        tree.delete(*tree.get_children())
        self.nodes, folders = {}, {"": ""}
        shown = 0
        for rel, status, x, y in self.rows:
            if status == "same" and self.only_differences.get():
                continue
            if shown >= 20_000:
                break
            shown += 1
            parts = rel.split("/")
            for depth in range(1, len(parts)):
                key = "/".join(parts[:depth])
                if key not in folders:
                    folders[key] = tree.insert(
                        folders["/".join(parts[:depth - 1])], "end",
                        text=parts[depth - 1], open=True)
            node = tree.insert(folders["/".join(parts[:-1])], "end",
                               text=parts[-1], tags=(status,),
                               values=(LABELS[status], *stamp(x), *stamp(y)))
            self.nodes[node] = (rel, status)
        counts = {k: sum(r[1] == k for r in self.rows) for k in LABELS}
        self.summary.set("   ".join(f"{LABELS[k]}: {v}"
                                    for k, v in counts.items()))

    def chosen(self):
        """The selected files; a selected folder means everything in it."""
        out = []

        def walk(node):
            if node in self.nodes:
                out.append(self.nodes[node])
            for child in self.tree.get_children(node):
                walk(child)
        for node in self.tree.selection():
            walk(node)
        return list(dict.fromkeys(out))

    def open_selected(self):
        files = self.chosen()
        if len(files) != 1 or not self.sides:
            self.summary.set("Select one file to open.")
            return
        rel, status = files[0]
        paths = []
        for i, side in enumerate(self.sides):
            missing = status == ("right" if i == 0 else "left")
            paths.append(None if missing else side.file(rel, self.scratch))
        self.app.compare_paths(*paths)

    def run(self, plan, question):
        if not plan:
            self.summary.set("Nothing to do.")
            return
        deletes = sum(a.startswith("delete") for a, _r in plan)
        copies = len(plan) - deletes
        if not messagebox.askyesno(
                "Folder compare",
                f"{question}\n\n{copies} file(s) will be copied, replacing "
                f"any with the same name. {deletes} file(s) will be "
                "permanently deleted.", parent=self.top):
            return
        failed = 0
        for action, rel in plan:
            try:
                apply_action(action, rel, *self.sides)
            except OSError:
                failed += 1
        self.compare()
        if failed:
            messagebox.showwarning("Folder compare",
                                   f"{failed} file(s) could not be changed.",
                                   parent=self.top)

    def act(self, action):
        side = "right" if action.endswith("right") else "left"
        plan = []
        for rel, status in self.chosen():
            if action.startswith("delete"):
                if status != ("left" if side == "right" else "right"):
                    plan.append((action, rel))
            elif status != "same" and status != side + "":
                plan.append((action, rel))
        self.run(plan, "Change the selected files?")

    def sync(self, mode):
        if self.sides:
            self.run(sync_plan(self.rows, mode), {
                "update": "Update the right side from the left?",
                "mirror": "Make the right side identical to the left?",
                "both": "Copy the newer files in both directions?"}[mode])

    def sessions(self):
        def describe():
            paths = [v.get().strip() for v in self.vars]
            return {"kind": "folder", "paths": paths} if all(paths) else None
        self.app.session_menu(self.top, describe)

    def report(self, path=None):
        if not self.sides:
            return
        path = path or filedialog.asksaveasfilename(
            parent=self.top, defaultextension=".html",
            filetypes=[("Web page", "*.html"), ("Spreadsheet", "*.csv")])
        if path:
            folder_report(self.rows, self.sides[0].path, self.sides[1].path,
                          path)
            self.summary.set(f"Saved {path}")

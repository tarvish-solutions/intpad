"""3-way folder merge: two changed copies of one folder and their original
become a new folder. The three inputs are never changed.
"""
import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from intpad_folder import Side
from intpad_merge import merge3
from intpad_ui import PillButton, messagebox
from intpad_widgets import entry

TEXT_LIMIT = 5_000_000
ACTIONS = {"same": "Unchanged", "left": "From left", "right": "From right",
           "merged": "Merged", "conflict": "Conflict (marked in file)",
           "binary": "Conflict (left copy kept)", "deleted": "Deleted",
           "modify-delete": "Conflict (changed one side, deleted other)"}


def _read(folder, rel):
    try:
        return (Path(folder) / rel).read_bytes()
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None


def merge_file(base, left, right):
    """(what happened, the merged bytes or None for no file)."""
    if left == right:
        if left is None:
            return "deleted", None
        return ("same" if left == base else "left"), left
    if left == base:
        return ("deleted" if right is None else "right"), right
    if right == base:
        return ("deleted" if left is None else "left"), left
    if left is None or right is None:       # keep the changed one
        return "modify-delete", left if left is not None else right
    parts = [base or b"", left, right]
    if any(b"\0" in p or len(p) > TEXT_LIMIT for p in parts):
        return "binary", left
    # latin-1 maps every byte to itself, so no encoding is damaged
    lines, conflicts = merge3(*(p.decode("latin-1").split("\n")
                                for p in parts))
    return ("conflict" if conflicts else "merged",
            "\n".join(lines).encode("latin-1"))


def check_output(folders, output):
    out = Path(output).resolve()
    for folder in folders:
        other = Path(folder).resolve()
        if out == other or out in other.parents or other in out.parents:
            raise OSError("The output folder must be separate from the "
                          "three input folders")


def merge_folders(base, left, right, output=None):
    """[(path, action)]. With an output folder the result is written there."""
    folders = (base, left, right)
    for folder in folders:
        if not os.path.isdir(folder):
            raise OSError(f"Not a folder: {folder}")
    if output:
        check_output(folders, output)
    names = set()
    for folder in folders:
        names |= set(Side(folder).scan(lambda rel: True))
    rows = []
    for rel in sorted(names, key=str.lower):
        action, data = merge_file(*(_read(f, rel) for f in folders))
        rows.append((rel, action))
        if output and data is not None:
            target = Path(output) / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    return rows


class FolderMergeWindow:
    def __init__(self, app):
        self.app = app
        c = app.colors()
        top = self.top = tk.Toplevel(app.root, bg=c["panel"])
        top.title("3-Way Folder Merge - IntPad++")
        top.geometry("900x580")
        font = (app.ui_font, 10)
        form = tk.Frame(top, bg=c["panel"], padx=10, pady=8)
        form.pack(fill=tk.X)
        form.columnconfigure(1, weight=1)
        self.vars = []
        for row, label in enumerate(("Original", "Left changes",
                                     "Right changes", "Save result in")):
            var = tk.StringVar()
            self.vars.append(var)
            tk.Label(form, text=label, bg=c["panel"], fg=c["muted"], font=font
                     ).grid(row=row, column=0, sticky="w", padx=(0, 8))
            entry(form, var, c, font).grid(row=row, column=1, sticky="we",
                                           pady=2)
            PillButton(form, "Folder...", lambda v=var: v.set(
                filedialog.askdirectory(parent=top) or v.get()), font, c,
                "soft", "panel", padx=8, pady=3).grid(row=row, column=2,
                                                      padx=(6, 0))
        bar = tk.Frame(top, bg=c["panel_alt"])
        bar.pack(fill=tk.X)
        for text, command, kind in (("Preview", self.preview, "accent"),
                                    ("Merge and Save", self.merge, "soft")):
            PillButton(bar, text, command, font, c, kind, "panel_alt",
                       padx=12, pady=4).pack(side=tk.LEFT, padx=4, pady=6)
        self.summary = tk.StringVar(
            value="Choose the folders, then Preview. Inputs are not changed.")
        tk.Label(top, textvariable=self.summary, bg=c["panel"], fg=c["muted"],
                 font=font, anchor="w", padx=10, pady=4).pack(fill=tk.X)
        tree = self.tree = ttk.Treeview(top, columns=("action",))
        tree.heading("#0", text="File", anchor="w")
        tree.heading("action", text="Result", anchor="w")
        tree.column("#0", width=520)
        tree.column("action", width=300)
        for tag in ("conflict", "binary", "modify-delete"):
            tree.tag_configure(tag, foreground="#d9822b")
        tree.pack(fill=tk.BOTH, expand=True)
        self.rows = []

    def _run(self, output):
        paths = [v.get().strip() for v in self.vars[:3]]
        if not all(paths):
            self.summary.set("Choose all three folders first.")
            return False
        try:
            self.rows = merge_folders(*paths, output)
        except OSError as exc:
            messagebox.showerror("Folder merge", str(exc), parent=self.top)
            return False
        self.tree.delete(*self.tree.get_children())
        for rel, action in self.rows[:20_000]:
            self.tree.insert("", "end", text=rel, tags=(action,),
                             values=(ACTIONS[action],))
        clashes = sum(a in ("conflict", "binary", "modify-delete")
                      for _r, a in self.rows)
        self.summary.set(f"{len(self.rows)} file(s), {clashes} conflict(s).")
        return True

    def preview(self):
        self._run(None)

    def merge(self):
        output = self.vars[3].get().strip()
        if not output:
            self.summary.set("Choose where to save the result.")
            return
        if os.path.isdir(output) and os.listdir(output) and not \
                messagebox.askyesno(
                    "Folder merge", "That folder is not empty. Files with the "
                    "same names will be replaced. Continue?", parent=self.top):
            return
        if self._run(output):
            self.summary.set(self.summary.get() + f"  Saved in {output}")

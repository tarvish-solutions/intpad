"""More Notepad++ style tools: find in files, encodings, function list, file
and tab actions, checksums, monitoring and view modes.

NppFeatures is mixed into the main application class.
"""
import hashlib
import os
import random
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from intpad_ui import PillButton, messagebox
from intpad_widgets import Check, entry

ENCODINGS = (("UTF-8", "utf-8"), ("UTF-8 with BOM", "utf-8-sig"),
             ("UTF-16 LE with BOM", "utf-16"),
             ("UTF-16 BE with BOM", "utf-16-be"),
             ("ANSI (Windows-1252)", "cp1252"))
CHARSETS = (
    ("Western", (("ISO 8859-1", "latin-1"), ("ISO 8859-15", "iso8859-15"),
                 ("OEM 437", "cp437"), ("OEM 850", "cp850"),
                 ("Mac Roman", "mac_roman"))),
    ("Central European", (("Windows-1250", "cp1250"),
                          ("ISO 8859-2", "iso8859-2"))),
    ("Cyrillic", (("Windows-1251", "cp1251"), ("KOI8-R", "koi8-r"),
                  ("KOI8-U", "koi8-u"), ("OEM 866", "cp866"))),
    ("Greek, Turkish, Baltic", (("Windows-1253", "cp1253"),
                                ("Windows-1254", "cp1254"),
                                ("Windows-1257", "cp1257"))),
    ("Hebrew, Arabic", (("Windows-1255", "cp1255"),
                        ("Windows-1256", "cp1256"))),
    ("East Asian", (("Shift-JIS", "shift_jis"), ("GB 18030", "gb18030"),
                    ("Big5", "big5"), ("EUC-KR", "euc_kr"),
                    ("Thai 874", "cp874"), ("Vietnamese 1258", "cp1258"))),
)
SKIP_DIRS = {".git", ".svn", "node_modules", "__pycache__", ".venv", "venv"}
MAX_HITS, MAX_BYTES = 2000, 5_000_000

SYMBOLS = {
    "Python": r"^[ \t]*(?:async[ \t]+)?(?:def|class)[ \t]+\w+",
    "JavaScript": r"^[ \t]*(?:export[ \t]+)?(?:default[ \t]+)?(?:async[ \t]+)?"
                  r"(?:function\*?[ \t]+\w+|class[ \t]+\w+|(?:const|let)[ \t]+"
                  r"\w+[ \t]*=[ \t]*(?:async[ \t]*)?(?:\([^)\n]*\)|\w+)[ \t]*=>)",
    "Markdown": r"^#{1,6}[ \t]+.+",
    "SQL": r"(?i)^[ \t]*create[ \t]+(?:or[ \t]+replace[ \t]+)?"
           r"(?:table|view|function|procedure|index|trigger)[ \t]+[\w.\"]+",
}
SYMBOLS["TypeScript"] = SYMBOLS["JavaScript"]
ANY_SYMBOL = (r"^[ \t]*(?:(?:public|private|protected|static|export|async)[ \t]+)*"
              r"(?:(?:def|class|function|func|fn|sub|interface|struct|enum)\b"
              r"[ \t]+\w+|[\w<>\[\]]+[ \t]+\w+[ \t]*\([^;{}\n]*\)[ \t]*\{)")


def detect_encoding(raw):
    """The encoding a file is in, so that saving keeps it."""
    if raw.startswith(b"\xfe\xff"):
        return "utf-16-be"
    if raw.startswith(b"\xff\xfe"):
        return "utf-16"
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        try:
            raw.decode("cp1252")
            return "cp1252"
        except UnicodeDecodeError:
            return "latin-1"


def encoding_name(code):
    every = list(ENCODINGS) + [e for _g, group in CHARSETS for e in group]
    return next((n for n, c in every if c == code), code.upper())


def symbols(text, language):
    """(line number, line) for each function, class or heading."""
    pattern = re.compile(SYMBOLS.get(language, ANY_SYMBOL))
    fenced, out = False, []
    for number, line in enumerate(text.split("\n"), 1):
        if language == "Markdown" and line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced and pattern.search(line):
            if not re.match(r"[ \t]*(?:if|for|while|switch|else|return)\b", line):
                out.append((number, line.rstrip().rstrip("{").rstrip()))
    return out


def number_key(line):
    found = re.search(r"-?\d+(?:\.\d+)?", line)
    return (0, float(found.group())) if found else (1, 0.0)


def leading_to_tabs(line, width):
    indent = len(line) - len(line.lstrip(" \t"))
    columns = len(line[:indent].expandtabs(width))
    return "\t" * (columns // width) + " " * (columns % width) + line[indent:]


def find_in_folder(folder, pattern, names="*"):
    """Yield (path, line number, line) for matches; None after each file."""
    globs = [g.strip() for g in re.split(r"[;,\s]+", names) if g.strip()] or ["*"]
    for base, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            path = Path(base) / name
            if not any(path.match(g) for g in globs):
                continue
            try:
                if path.stat().st_size > MAX_BYTES:
                    continue
                raw = path.read_bytes()
            except OSError:
                continue
            if b"\0" in raw[:4096] and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                continue
            text = raw.decode(detect_encoding(raw), errors="replace")
            for number, line in enumerate(text.splitlines(), 1):
                if pattern.search(line):
                    yield path, number, line.strip()[:200]
            yield None


class NppFeatures:
    # -- small windows ---------------------------------------------------
    def _tool_window(self, title, size):
        c = self.colors()
        win = tk.Toplevel(self.root, bg=c["panel"], padx=16, pady=14)
        win.title(f"{title} - IntPad++")
        win.geometry(size)
        win.transient(self.root)
        win.bind("<Escape>", lambda e: win.destroy())
        return win, c

    def _result_list(self, win, c):
        frame = tk.Frame(win, bg=c["panel"])
        box = tk.Listbox(frame, bg=c["editor_bg"], fg=c["editor_fg"], bd=0,
                         highlightthickness=1, highlightbackground=c["border"],
                         selectbackground=c["selection"], activestyle="none",
                         selectforeground=c["text"], font=(self.mono_font, 10))
        bar = tk.Scrollbar(frame, command=box.yview)
        box.configure(yscrollcommand=bar.set)
        bar.pack(side=tk.RIGHT, fill=tk.Y)
        box.pack(fill=tk.BOTH, expand=True)
        return frame, box

    # -- find in files ---------------------------------------------------
    def find_in_files(self):
        win, c = self._tool_window("Find in Files", "860x560")
        font = (self.ui_font, 10)
        pane = self.active
        folder = tk.StringVar(value=str(
            Path(pane.path).parent if pane and pane.path else Path.home()))
        query, names = tk.StringVar(), tk.StringVar(value="*")
        regex, case = tk.BooleanVar(), tk.BooleanVar()
        form = tk.Frame(win, bg=c["panel"])
        form.pack(fill=tk.X)
        form.columnconfigure(1, weight=1)
        fields = []
        for row, (label, var) in enumerate((("Find", query), ("In folder", folder),
                                            ("File types", names))):
            tk.Label(form, text=label, bg=c["panel"], fg=c["muted"], font=font
                     ).grid(row=row, column=0, sticky="w", padx=(0, 10))
            field = entry(form, var, c, font)
            field.grid(row=row, column=1, sticky="we", pady=3)
            fields.append(field)

        def browse():
            chosen = filedialog.askdirectory(parent=win, initialdir=folder.get())
            if chosen:
                folder.set(chosen)
        PillButton(form, "Browse...", browse, font, c, "soft", "panel"
                   ).grid(row=1, column=2, padx=(8, 0))
        row = tk.Frame(win, bg=c["panel"])
        row.pack(fill=tk.X, pady=8)
        status = tk.StringVar(value="Type a word and press Find All.")
        frame, box = self._result_list(win, c)
        hits, job = [], [None]

        def stop():
            if job[0]:
                win.after_cancel(job[0])
                job[0] = None

        def step(found, files):
            for _ in range(40):
                item = next(found, False)
                if item is False or len(hits) >= MAX_HITS:
                    more = " (stopped at the limit)" if item is not False else ""
                    status.set(f"{len(hits)} match(es) in {files} file(s){more}")
                    job[0] = None
                    return
                if item is None:
                    files += 1
                    continue
                path, number, line = item
                hits.append((path, number))
                box.insert(tk.END, f"{path.relative_to(folder.get())}:{number}  {line}")
            status.set(f"Searching...  {len(hits)} match(es), {files} file(s)")
            job[0] = win.after(1, step, found, files)

        def run(_event=None):
            stop()
            if not query.get() or not Path(folder.get()).is_dir():
                status.set("Type something to find and choose a folder.")
                return
            text = query.get() if regex.get() else re.escape(query.get())
            try:
                pattern = re.compile(text, 0 if case.get() else re.IGNORECASE)
            except re.error as exc:
                status.set(f"That regular expression is not valid: {exc}")
                return
            hits.clear()
            box.delete(0, tk.END)
            step(find_in_folder(folder.get(), pattern, names.get()), 0)

        def open_hit(_event=None):
            selected = box.curselection()
            if selected:
                path, number = hits[selected[0]]
                self.open_path(str(path), line=number)

        PillButton(row, "Find All", run, font, c, "accent", "panel",
                   padx=18).pack(side=tk.LEFT)
        PillButton(row, "Stop", stop, font, c, "soft", "panel"
                   ).pack(side=tk.LEFT, padx=8)
        for label, var in (("Regular expression", regex), ("Match capitals", case)):
            Check(row, label, var, c, font).pack(side=tk.LEFT, padx=6)
        tk.Label(win, textvariable=status, bg=c["panel"], fg=c["muted"],
                 font=font, anchor="w").pack(fill=tk.X, pady=(0, 6))
        frame.pack(fill=tk.BOTH, expand=True)
        box.bind("<Double-Button-1>", open_hit)
        box.bind("<Return>", open_hit)
        for field in fields:
            field.bind("<Return>", run)
        win.bind("<Destroy>", lambda e: e.widget is win and stop())
        fields[0].focus_set()
        win.run, win.query, win.folder, win.results = run, query, folder, box
        return win

    # -- function list ---------------------------------------------------
    def function_list(self):
        pane = self.active
        if pane is None:
            return None
        found = symbols(pane.get_text(), pane.language)
        if not found:
            self.status("No functions, classes or headings found")
            return None
        win, c = self._tool_window("Function List", "460x520")
        frame, box = self._result_list(win, c)
        frame.pack(fill=tk.BOTH, expand=True)
        for number, line in found:
            box.insert(tk.END, f"{number:>5}  {line}")

        def jump(_event=None):
            selected = box.curselection()
            if selected:
                self.set_active(pane)
                self._jump_to_line(pane, found[selected[0]][0])
        box.bind("<<ListboxSelect>>", jump)
        box.focus_set()
        win.results = box
        return win

    # -- encodings -------------------------------------------------------
    def set_encoding(self, code):
        """Save the current file in this encoding from now on."""
        pane = self.active and self.active.doc
        if pane is None or getattr(pane, "large", False):
            return
        pane.encoding = code
        pane.dirty = True
        self.refresh_tabs()
        self.update_status()
        self.status(f"{encoding_name(code)}: save the file to apply")

    def reopen_with_encoding(self, code):
        """Read the file again, for one that opened with the wrong characters."""
        pane = self.active and self.active.doc
        if pane is None or not pane.path or getattr(pane, "large", False):
            self.status("Save the file first: there is nothing to reopen")
            return
        if pane.dirty and not messagebox.askyesno(
                "Reopen", "Discard your unsaved changes and reopen the file?"):
            return
        try:
            text = Path(pane.path).read_bytes().decode(code)
        except (OSError, UnicodeError) as exc:
            messagebox.showerror("Reopen failed", str(exc))
            return
        pane.encoding = code
        pane.text.delete("1.0", "end")
        pane.text.insert("1.0", text.lstrip("\ufeff").replace("\r\n", "\n"))
        pane.text.edit_modified(False)
        pane.dirty = False
        self.refresh_tabs()
        self.update_status()

    def fill_encoding_menu(self, menu):
        for name, code in ENCODINGS:
            menu.add_command(label=f"Convert to {name}",
                             command=lambda c=code: self.set_encoding(c))
        menu.add_separator()
        again = tk.Menu(menu, tearoff=0)
        for name, code in ENCODINGS:
            again.add_command(
                label=name,
                command=lambda c=code: self.reopen_with_encoding(c))
        for group, entries in CHARSETS:
            again.add_separator()
            sets = tk.Menu(again, tearoff=0)
            for name, code in entries:
                sets.add_command(
                    label=name,
                    command=lambda c=code: self.reopen_with_encoding(c))
            again.add_cascade(label=group, menu=sets)
        menu.add_cascade(label="Read File As", menu=again)

    # -- more line tools -------------------------------------------------
    def reverse_lines(self):
        self._line_operation(lambda lines: lines[::-1])

    def shuffle_lines(self):
        self._line_operation(lambda lines: random.sample(lines, len(lines)))

    def sort_numeric(self):
        self._line_operation(lambda lines: sorted(lines, key=number_key))

    def trim_leading_space(self):
        self._line_operation(lambda lines: [s.lstrip() for s in lines])

    def tabs_to_spaces(self):
        width = self.tab_size
        self._line_operation(lambda lines: [s.expandtabs(width) for s in lines])

    def spaces_to_tabs(self):
        width = self.tab_size
        self._line_operation(
            lambda lines: [leading_to_tabs(s, width) for s in lines])

    # -- file and tab actions --------------------------------------------
    def rename_file(self):
        pane = self.active and self.active.doc
        if pane is None or not pane.path:
            self.status("Save the file first: it has no name yet")
            return
        old = Path(pane.path)
        new = filedialog.asksaveasfilename(
            title="Rename or move file", initialdir=str(old.parent),
            initialfile=old.name)
        if not new or Path(new) == old:
            return
        try:
            os.replace(old, new)        # the dialog has asked about overwriting
        except OSError as exc:
            messagebox.showerror("Rename failed", str(exc))
            return
        pane.path = str(Path(new))
        pane.disk_time = self.disk_stamp(pane.path)
        self.refresh_tabs()
        self.add_recent(pane.path)
        self.status(f"Renamed to {pane.path}")

    def close_tabs(self, which):
        """Close the tabs that are 'others', 'left' or 'right' of this one."""
        here = self.active and self.active.doc
        if here not in self.docs:
            return
        at = self.docs.index(here)
        chosen = {"others": self.docs[:at] + self.docs[at + 1:],
                  "left": self.docs[:at], "right": self.docs[at + 1:]}[which]
        for pane in list(chosen):
            self.close_pane(pane)
            if pane in self.docs:       # cancelled
                break
        self.set_active(here)

    def toggle_read_only(self):
        pane = self.active and self.active.doc
        if pane is None or getattr(pane, "large", False):
            return
        pane.read_only = not getattr(pane, "read_only", False)
        self._apply_read_only(pane)
        self.status("Read-only: on" if pane.read_only else "Read-only: off")

    def _apply_read_only(self, pane):
        pane.text.configure(state="disabled" if pane.read_only else "normal")

    def toggle_monitoring(self):
        """Follow a growing file, such as a log."""
        pane = self.active and self.active.doc
        if pane is None or not pane.path or getattr(pane, "large", False):
            self.status("Open a saved file to monitor it")
            return
        if pane.dirty and not getattr(pane, "monitoring", False):
            self.status("Save your changes before monitoring this file")
            return
        pane.monitoring = not getattr(pane, "monitoring", False)
        pane.read_only = pane.monitoring
        self._apply_read_only(pane)
        if pane.monitoring:
            pane.text.see("end")
            self._monitor(pane)
        self.status("Monitoring: new lines appear as they are written"
                    if pane.monitoring else "Monitoring stopped")

    def _monitor(self, pane):
        if pane not in self.docs or not pane.monitoring:
            return
        now = self.disk_stamp(pane.path)
        if now and now != pane.disk_time:
            try:
                text = self.read_text_file(pane.path)
            except OSError:
                text = None
            if text is not None:
                pane.text.configure(state="normal")
                pane.text.delete("1.0", "end")
                pane.text.insert("1.0", text)
                pane.text.edit_modified(False)
                self._apply_read_only(pane)
                pane.text.see("end")
                pane.dirty = False
                pane.disk_time = now
        self.root.after(1000, self._monitor, pane)

    # -- information -----------------------------------------------------
    def show_checksum(self, kind):
        pane = self.active
        if pane is None:
            return
        picked = pane.text.tag_ranges("sel")
        text = pane.text.get(*picked[:2]) if picked else pane.get_text()
        digest = hashlib.new(kind, text.encode("utf-8")).hexdigest()
        if messagebox.askyesno(
                kind.upper(),
                f"{kind.upper()} of the {'selection' if picked else 'text'} "
                f"(as UTF-8):\n\n{digest}\n\nCopy it?"):
            self.root.clipboard_clear()
            self.root.clipboard_append(digest)

    def show_summary(self):
        pane = self.active
        if pane is None:
            return
        text = pane.get_text()
        messagebox.showinfo(
            "Summary",
            f"{pane.path or pane.title()}\n\n"
            f"Lines: {text.count(chr(10)) + 1}\nWords: {len(text.split())}\n"
            f"Characters: {len(text)}\n"
            f"Encoding: {encoding_name(getattr(pane.doc, 'encoding', 'utf-8'))}")

    # -- view ------------------------------------------------------------
    def toggle_full_screen(self):
        on = not self.root.attributes("-fullscreen")
        self.root.attributes("-fullscreen", on)
        self.status("Full screen: press F11 to leave" if on else "Full screen off")

    def toggle_on_top(self):
        on = not int(self.root.attributes("-topmost"))
        self.root.attributes("-topmost", on)
        self.status("Always on top: on" if on else "Always on top: off")

    # -- menus and keys --------------------------------------------------
    def npp_shortcuts(self):
        return {"<F11>": self.toggle_full_screen, "<F4>": self.function_list,
                "<Control-Alt-f>": self.find_in_files}

    def npp_menus(self, file_menu, edit_menu, search_menu, view_menu):
        def cascade(parent, label, items):
            menu = tk.Menu(parent, tearoff=0)
            for name, command in items:
                menu.add_command(label=name, command=command)
            parent.add_cascade(label=label, menu=menu)

        end = file_menu.index("end")          # keep Exit last
        more = tk.Menu(file_menu, tearoff=0)
        more.add_command(label="Rename or Move...", command=self.rename_file)
        more.add_command(label="Close Other Tabs",
                         command=lambda: self.close_tabs("others"))
        more.add_command(label="Close Tabs to the Left",
                         command=lambda: self.close_tabs("left"))
        more.add_command(label="Close Tabs to the Right",
                         command=lambda: self.close_tabs("right"))
        more.add_command(label="Read-Only On / Off", command=self.toggle_read_only)
        more.add_command(label="Monitor File On / Off",
                         command=self.toggle_monitoring)
        more.add_command(label="Summary...", command=self.show_summary)
        file_menu.insert_cascade(end - 1, label="More File Tools", menu=more)

        edit_menu.add_separator()
        cascade(edit_menu, "More Line Tools", (
            ("Sort Lines by Number", self.sort_numeric),
            ("Reverse Line Order", self.reverse_lines),
            ("Shuffle Lines", self.shuffle_lines),
            ("Trim Leading Spaces", self.trim_leading_space),
            ("Tabs to Spaces", self.tabs_to_spaces),
            ("Leading Spaces to Tabs", self.spaces_to_tabs)))
        cascade(edit_menu, "Convert Encoding", [
            (name, lambda c=code: self.set_encoding(c))
            for name, code in ENCODINGS])
        cascade(edit_menu, "Reopen with Encoding", [
            (name, lambda c=code: self.reopen_with_encoding(c))
            for name, code in ENCODINGS])
        cascade(edit_menu, "Checksum", [
            (kind.upper(), lambda k=kind: self.show_checksum(k))
            for kind in ("md5", "sha1", "sha256")])

        search_menu.add_separator()
        search_menu.add_command(label="Find in Files...",
                                accelerator="Ctrl+Alt+F",
                                command=self.find_in_files)
        search_menu.add_command(label="Function List...", accelerator="F4",
                                command=self.function_list)

        view_menu.add_separator()
        view_menu.add_command(label="Full Screen", accelerator="F11",
                              command=self.toggle_full_screen)
        view_menu.add_command(label="Always on Top", command=self.toggle_on_top)

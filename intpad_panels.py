"""Side windows: clipboard history, character panel, document list, project
panel and a hex view. PanelFeatures is mixed into the main application class.
"""
import mmap
import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, simpledialog, ttk

from intpad_ui import PillButton

HISTORY = 30
HEX_WIDTH = 16


def hex_rows(data, start, count):
    """Rows of 'offset  hex bytes  text' from a bytes-like object."""
    rows = []
    for at in range(start, min(len(data), start + count * HEX_WIDTH),
                    HEX_WIDTH):
        chunk = data[at:at + HEX_WIDTH]
        shown = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        rows.append(f"{at:010X}  {chunk.hex(' '):<47}  {shown}")
    return rows


class PanelFeatures:
    def setup_panels(self):
        self.clip_history = []
        self._panels = {}
        for event in ("<<Copy>>", "<<Cut>>"):
            self.root.bind_all(event, lambda e: self.root.after(
                40, self.remember_clipboard), add="+")

    def _panel(self, key, title, size):
        """One window of each kind; a second request brings it forward."""
        old = self._panels.get(key)
        if old is not None and old.winfo_exists():
            old.destroy()
        win, c = self._tool_window(title, size)
        self._panels[key] = win
        return win, c

    def _buttons(self, win, c, pairs):
        row = tk.Frame(win, bg=c["panel"])
        row.pack(fill=tk.X, side=tk.BOTTOM, pady=(8, 0))
        for label, command in pairs:
            PillButton(row, label, command, (self.ui_font, 10), c, "soft",
                       "panel", padx=10).pack(side=tk.LEFT, padx=(0, 6))

    def _insert_text(self, value):
        if self.active:
            text = self.active.text
            if text.tag_ranges("sel"):
                text.delete("sel.first", "sel.last")
            text.insert("insert", value)
            text.see("insert")

    # -- clipboard history (this run only, never written to disk) --------------
    def remember_clipboard(self):
        try:
            value = self.root.clipboard_get()
        except tk.TclError:
            return
        if not value or len(value) > 200_000:
            return
        if value in self.clip_history:
            self.clip_history.remove(value)
        self.clip_history.insert(0, value)
        del self.clip_history[HISTORY:]
        win = self._panels.get("clip")
        if win is not None and win.winfo_exists():
            win.fill()

    def clipboard_panel(self):
        self.remember_clipboard()
        win, c = self._panel("clip", "Clipboard History", "380x460")
        frame, box = self._result_list(win, c)

        def fill():
            box.delete(0, tk.END)
            for value in self.clip_history:
                box.insert(tk.END, " ".join(value.split())[:120])

        def paste(_e=None):
            picked = box.curselection()
            if picked:
                self._insert_text(self.clip_history[picked[0]])

        def clear():
            self.clip_history.clear()
            fill()
        self._buttons(win, c, (("Insert", paste), ("Clear", clear)))
        frame.pack(fill=tk.BOTH, expand=True)
        box.bind("<Double-Button-1>", paste)
        box.bind("<Return>", paste)
        win.fill, win.results = fill, box
        fill()
        return win

    # -- characters ----------------------------------------------------------
    def character_panel(self):
        win, c = self._panel("chars", "Character Panel", "380x500")
        frame, box = self._result_list(win, c)
        codes = (list(range(32, 127)) + list(range(161, 256)) + [
            0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2026,
            0x20AC, 0x20B9, 0x2122, 0x2190, 0x2191, 0x2192, 0x2193, 0x2212,
            0x221E, 0x2248, 0x2260, 0x2264, 0x2265, 0x2713, 0x2717])
        for code in codes:
            box.insert(tk.END, f"{chr(code)}    {code:>5}   U+{code:04X}")

        def insert(_e=None):
            picked = box.curselection()
            if picked:
                self._insert_text(chr(codes[picked[0]]))
        self._buttons(win, c, (("Insert", insert),))
        frame.pack(fill=tk.BOTH, expand=True)
        box.bind("<Double-Button-1>", insert)
        box.bind("<Return>", insert)
        win.results, win.codes = box, codes
        return win

    # -- document list ---------------------------------------------------------
    def document_list(self):
        win, c = self._panel("docs", "Document List", "320x460")
        frame, box = self._result_list(win, c)
        frame.pack(fill=tk.BOTH, expand=True)
        shown = []

        def fill():
            titles = [p.title() for p in self.docs]
            current = self.active.doc if self.active else None
            key = (titles, current)
            if shown != [key]:
                shown[:] = [key]
                box.delete(0, tk.END)
                for pane, title in zip(self.docs, titles):
                    box.insert(tk.END, title)
                    if pane is current:
                        box.selection_set(tk.END)

        def tick():
            if win.winfo_exists():
                fill()
                win.after(500, tick)

        def pick(_e=None):
            picked = box.curselection()
            if picked and picked[0] < len(self.docs):
                self.select_tab(self.docs[picked[0]])
        box.bind("<<ListboxSelect>>", pick)
        win.results = box
        tick()
        return win

    # -- projects --------------------------------------------------------------
    def projects(self):
        return self.config.setdefault("projects", {})

    def add_to_project(self, name, paths):
        files = self.projects().setdefault(name, [])
        files += [str(Path(p)) for p in paths if str(Path(p)) not in files]
        self.save_config_now()

    def project_panel(self):
        win, c = self._panel("project", "Project Panel", "420x520")
        tree = ttk.Treeview(win, show="tree", selectmode="browse")
        nodes = {}

        def fill():
            tree.delete(*tree.get_children())
            nodes.clear()
            for name, files in sorted(self.projects().items()):
                top = tree.insert("", "end", text=name, open=True)
                nodes[top] = (name, None)
                for path in files:
                    node = tree.insert(top, "end", text=Path(path).name)
                    nodes[node] = (name, path)

        def chosen():
            return nodes.get(tree.focus(), (None, None))

        def new():
            name = simpledialog.askstring("New Project", "Project name:",
                                          parent=win)
            if name and name.strip():
                self.projects().setdefault(name.strip(), [])
                self.save_config_now()
                fill()

        def target():
            name = chosen()[0] or next(iter(sorted(self.projects())), None)
            if name is None:
                name = "My Project"
            return name

        def add_current():
            pane = self.active and self.active.doc
            if pane is None or not pane.path:
                self.status("Save the file first to add it to a project")
                return
            self.add_to_project(target(), [pane.path])
            fill()

        def add_files():
            paths = filedialog.askopenfilenames(parent=win, title="Add files")
            if paths:
                self.add_to_project(target(), paths)
                fill()

        def remove():
            name, path = chosen()
            if name is None:
                return
            if path is None:
                self.projects().pop(name, None)
            else:
                self.projects()[name].remove(path)
            self.save_config_now()
            fill()

        def open_chosen(_e=None):
            name, path = chosen()
            for item in ([path] if path else self.projects().get(name, [])):
                if os.path.isfile(item):
                    self.open_path(item)
        self._buttons(win, c, (("New", new), ("Add Current", add_current),
                               ("Add Files", add_files), ("Open", open_chosen),
                               ("Remove", remove)))
        tree.pack(fill=tk.BOTH, expand=True)
        tree.bind("<Double-Button-1>",
                  lambda e: chosen()[1] and open_chosen())
        win.tree, win.fill = tree, fill
        fill()
        return win

    # -- hex view ----------------------------------------------------------------
    def hex_view(self):
        """The bytes of the current file as they are on disk (view only)."""
        pane = self.active and self.active.doc
        if pane is None:
            return None
        handle = view = None
        if pane.path and os.path.isfile(pane.path) and os.path.getsize(pane.path):
            handle = open(pane.path, "rb")
            view = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)
            data = view
        else:
            data = pane.get_text().encode("utf-8", "replace")
        win, c = self._panel("hex", "Hex View", "780x520")
        note = "as saved on disk" if view is not None else "of the unsaved text"
        tk.Label(win, text=f"{pane.title()} - bytes {note} ({len(data):,})",
                 bg=c["panel"], fg=c["muted"], font=(self.ui_font, 10),
                 anchor="w").pack(fill=tk.X, pady=(0, 6))
        body = tk.Frame(win, bg=c["panel"])
        body.pack(fill=tk.BOTH, expand=True)
        text = tk.Text(body, wrap="none", bg=c["editor_bg"],
                       fg=c["editor_fg"], font=(self.mono_font, 10), bd=0)
        bar = tk.Scrollbar(body)
        bar.pack(side=tk.RIGHT, fill=tk.Y)
        text.pack(fill=tk.BOTH, expand=True)
        total = max(1, -(-len(data) // HEX_WIDTH))
        at = [0]

        def show(row):
            at[0] = max(0, min(row, total - 1))
            text.configure(state="normal")
            text.delete("1.0", "end")
            text.insert("1.0", "\n".join(hex_rows(data, at[0] * HEX_WIDTH, 40)))
            text.configure(state="disabled")
            bar.set(at[0] / total, min(1.0, (at[0] + 25) / total))

        def scroll(*args):
            if args[0] == "moveto":
                show(int(float(args[1]) * total))
            else:
                show(at[0] + int(args[1]) * (20 if args[2] == "pages" else 1))

        def wheel(e):
            up = getattr(e, "num", None) == 4 or getattr(e, "delta", 0) > 0
            show(at[0] + (-3 if up else 3))
            return "break"
        bar.configure(command=scroll)
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            text.bind(sequence, wheel)

        def close(e):
            if e.widget is win and view is not None:
                view.close()
                handle.close()
        win.bind("<Destroy>", close)
        win.text, win.show = text, show
        show(0)
        return win

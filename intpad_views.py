"""More of Nextpad++: code folding, document map, folder as workspace, visible
spaces, printing, auto-closing brackets and text conversions.

ViewFeatures is mixed into the main application class.
"""
import base64
import html
import os
import re
import tempfile
import tkinter as tk
import urllib.parse
import webbrowser
from pathlib import Path
from tkinter import filedialog, ttk

from intpad_split import PeerText
from intpad_ui import messagebox

SKIP = {".git", ".svn", "node_modules", "__pycache__", ".venv", "venv"}


def fold_end(lines, first):
    """Last line of the block that starts on line index `first`, or None.

    A block is the run of following lines indented further than its first."""
    def depth(line):
        line = line.expandtabs(4)
        return len(line) - len(line.lstrip())
    if not lines[first].strip():
        return None
    base, last = depth(lines[first]), None
    for i in range(first + 1, len(lines)):
        if not lines[i].strip():
            continue
        if depth(lines[i]) <= base:
            break
        last = i
    return last


def sentence_case(text):
    return re.sub(r"(^\s*|[.!?]\s+)(\w)",
                  lambda m: m.group(1) + m.group(2).upper(), text.lower())


def b64_decode(text):
    return base64.b64decode(text.strip(), validate=False).decode("utf-8")


class ViewFeatures:
    def setup_views(self):
        self.doc_map = None
        self._map_source = None
        self.map_var = tk.BooleanVar(value=bool(self.config.get("doc_map")))
        self.spaces_var = tk.BooleanVar(value=bool(self.config.get("spaces")))
        self.pairs_var = tk.BooleanVar(value=bool(self.config.get("auto_pairs")))
        self.root.after(1200, self._view_tick)

    def _view_tick(self):
        try:
            self._update_map()
            if self.spaces_var.get():
                self._shade_spaces()
        finally:
            self.root.after(300, self._view_tick)

    # -- code folding ------------------------------------------------------
    def fold_tags(self, pane):
        return [t for t in pane.text.tag_names() if t.startswith("fold:")]

    def toggle_fold(self, pane=None, line=None):
        pane = pane or self.active
        if pane is None or getattr(pane, "large", False):
            return
        text = pane.text
        line = line or int(text.index("insert").split(".")[0])
        tag = f"fold:{line}"
        if tag in text.tag_names() and text.tag_ranges(tag):
            text.tag_delete(tag)
        else:
            end = fold_end(pane.get_text().split("\n"), line - 1)
            if end is None:
                self.status("Nothing to fold on this line")
                return
            text.tag_configure(tag, elide=True)
            text.tag_add(tag, f"{line + 1}.0", f"{end + 2}.0")
            if int(text.index("insert").split(".")[0]) in range(line + 1,
                                                                end + 2):
                text.mark_set("insert", f"{line}.end")
        pane.schedule_gutter()

    def fold_all(self):
        pane = self.active
        if pane is None or getattr(pane, "large", False):
            return
        lines = pane.get_text().split("\n")
        self.unfold_all()
        covered = -1
        for i in range(len(lines)):
            if i <= covered:
                continue
            end = fold_end(lines, i)
            if end is not None:
                tag = f"fold:{i + 1}"
                pane.text.tag_configure(tag, elide=True)
                pane.text.tag_add(tag, f"{i + 2}.0", f"{end + 2}.0")
                covered = end
        pane.schedule_gutter()

    def unfold_all(self):
        pane = self.active
        if pane is None:
            return
        for tag in self.fold_tags(pane):
            pane.text.tag_delete(tag)
        pane.schedule_gutter()

    # -- document map ------------------------------------------------------
    def toggle_doc_map(self):
        self.config["doc_map"] = bool(self.map_var.get())
        self.save_config_now()
        self._update_map()

    def _update_map(self):
        pane = self.active.doc if self.active else None
        wanted = (self.map_var.get() and pane is not None
                  and not getattr(pane, "large", False))
        if self.doc_map is not None and (not wanted or
                                         self._map_source is not pane):
            self.doc_map.destroy()
            self.doc_map = self._map_source = None
        if not wanted:
            return
        c = self.colors()
        if self.doc_map is None:
            view = PeerText(self.editor_host, pane.text, font=(self.mono_font, 2),
                            width=1, bg=c["panel_alt"], fg=c["muted"], bd=0,
                            relief="flat", highlightthickness=0, wrap="none",
                            cursor="hand2", takefocus=0, state="normal")
            view.bindtags((str(view), str(self.root), "all"))   # look only

            def jump(e, view=view, pane=pane):
                line = view.index(f"@0,{e.y}").split(".")[0]
                pane.text.see(f"{line}.0")
                pane.text.yview_scroll(0, "units")
            view.bind("<ButtonPress-1>", jump)
            view.bind("<B1-Motion>", jump)
            self.doc_map, self._map_source = view, pane
        view = self.doc_map
        view.place(relx=1.0, x=-14, y=0, anchor="ne", width=110, relheight=1.0)
        tk.Misc.lift(view)
        # shade the part of the file that is on screen
        first = pane.text.index("@0,0")
        last = pane.text.index(f"@0,{pane.text.winfo_height()}")
        view.tag_configure("window", background=c["border"])
        view.tag_remove("window", "1.0", "end")
        view.tag_add("window", first, f"{last} lineend+1c")
        view.see(last)
        view.see(first)

    # -- visible spaces ------------------------------------------------------
    def toggle_spaces(self):
        self.config["spaces"] = bool(self.spaces_var.get())
        self.save_config_now()
        for pane in self.all_views():
            pane.text.tag_remove("space", "1.0", "end")
            pane.text.tag_remove("tabchar", "1.0", "end")
        self._shade_spaces()

    def _shade_spaces(self):
        pane = self.active
        if pane is None or not self.spaces_var.get():
            return
        text, c = pane.text, self.colors()
        text.tag_configure("space", underline=True, underlinefg=c["muted"])
        text.tag_configure("tabchar", background=c["border"])
        first = int(text.index("@0,0").split(".")[0])
        last = int(text.index(f"@0,{text.winfo_height()}").split(".")[0])
        for n in range(first, last + 1):
            line = text.get(f"{n}.0", f"{n}.end")[:2000]
            for m in re.finditer(r" +|\t+", line):
                tag = "space" if m.group()[0] == " " else "tabchar"
                text.tag_add(tag, f"{n}.{m.start()}", f"{n}.{m.end()}")

    # -- printing --------------------------------------------------------------
    def print_document(self):
        """Lay the text out as a page and let the browser print it."""
        pane = self.active
        if pane is None:
            return
        if getattr(pane, "large", False):
            self.status("This file is too large to print from here")
            return
        rows = "".join(f"<li>{html.escape(line) or ' '}</li>"
                       for line in pane.get_text().split("\n"))
        title = html.escape(pane.title().rstrip(" *"))
        page = (f"<!doctype html><meta charset=utf-8><title>{title}</title>"
                "<style>body{font:10pt Consolas,Menlo,monospace}"
                "li{white-space:pre-wrap;word-break:break-word}"
                "ol{padding-left:4em}</style>"
                f"<h3>{title}</h3><ol>{rows}</ol>"
                "<script>window.onload=()=>window.print()</script>")
        if not getattr(self, "_print_dir", None):
            self._print_dir = tempfile.mkdtemp(prefix="intpad-print-")
        target = Path(self._print_dir) / "print.html"
        target.write_text(page, encoding="utf-8", errors="replace")
        webbrowser.open(target.as_uri())
        self.status("Opened the print page in your browser")

    def remove_print_page(self):
        folder = getattr(self, "_print_dir", None)
        if folder:
            try:
                (Path(folder) / "print.html").unlink(missing_ok=True)
                os.rmdir(folder)
            except OSError:
                pass

    # -- auto-closing brackets ---------------------------------------------
    def toggle_pairs(self):
        self.config["auto_pairs"] = bool(self.pairs_var.get())
        self.save_config_now()

    def auto_pair(self, event):
        if not self.pairs_var.get() or not event.char:
            return None
        text = event.widget
        if str(text.cget("state")) != "normal":
            return None
        pairs = {"(": ")", "[": "]", "{": "}", '"': '"'}
        following = text.get("insert")
        if event.char in ')]}"' and following == event.char:
            text.mark_set("insert", "insert+1c")
            return "break"
        if event.char in pairs and not text.tag_ranges("sel") and (
                not following.strip() or following in ")]}"):
            text.insert("insert", event.char + pairs[event.char])
            text.mark_set("insert", "insert-1c")
            return "break"
        return None

    # -- conversions -----------------------------------------------------------
    def convert_selection(self, change):
        pane = self.active
        if pane is None:
            return
        ranges = pane.text.tag_ranges("sel")
        if not ranges:
            self.status("Select some text first")
            return
        start, end = str(ranges[0]), str(ranges[1])
        try:
            new = change(pane.text.get(start, end))
        except (ValueError, UnicodeError) as exc:
            messagebox.showerror("Convert", f"Could not convert: {exc}")
            return
        pane.text.edit_separator()
        pane.text.delete(start, end)
        pane.text.insert(start, new)
        pane.text.tag_add("sel", start, f"{start}+{len(new)}c")
        pane.text.edit_separator()

    def conversions(self):
        return (("Base64 Encode",
                 lambda s: base64.b64encode(s.encode()).decode()),
                ("Base64 Decode", b64_decode),
                ("URL Encode", lambda s: urllib.parse.quote(s, safe="")),
                ("URL Decode", urllib.parse.unquote),
                ("Text to Hex", lambda s: s.encode().hex(" ")),
                ("Hex to Text",
                 lambda s: bytes.fromhex(s).decode("utf-8")),
                ("Sentence case", sentence_case),
                ("iNVERT cASE", str.swapcase))

    # -- folder as workspace ---------------------------------------------------
    def open_workspace(self):
        folder = filedialog.askdirectory(title="Open folder as workspace")
        if folder:
            self.show_workspace(folder)

    def show_workspace(self, folder):
        c = self.colors()
        window = getattr(self, "workspace_window", None)
        if window is not None and window.winfo_exists():
            window.destroy()
        win = self.workspace_window = tk.Toplevel(self.root, bg=c["panel"])
        win.title(f"{Path(folder).name or folder} - IntPad++")
        win.geometry(f"340x560+{self.root.winfo_rootx() + 60}"
                     f"+{self.root.winfo_rooty() + 90}")
        win.transient(self.root)
        tree = ttk.Treeview(win, show="tree", selectmode="browse")
        bar = tk.Scrollbar(win, command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        bar.pack(side=tk.RIGHT, fill=tk.Y)
        tree.pack(fill=tk.BOTH, expand=True)
        paths = {}

        def add(parent, directory):
            try:
                entries = sorted(os.scandir(directory),
                                 key=lambda e: (not e.is_dir(), e.name.lower()))
            except OSError:
                return
            for item in entries[:2000]:
                if item.name in SKIP:
                    continue
                node = tree.insert(parent, "end", text=item.name)
                paths[node] = item.path
                if item.is_dir():
                    tree.insert(node, "end", text="...")

        def expand(_e):
            node = tree.focus()
            kids = tree.get_children(node)
            if len(kids) == 1 and kids[0] not in paths:
                tree.delete(kids[0])
                add(node, paths[node])

        def open_file(_e):
            path = paths.get(tree.focus())
            if path and os.path.isfile(path):
                self.open_path(path)
        tree.bind("<<TreeviewOpen>>", expand)
        tree.bind("<Double-Button-1>", open_file)
        tree.bind("<Return>", open_file)
        add("", folder)
        win.tree, win.paths = tree, paths

    # -- menus -------------------------------------------------------------
    def view_menus(self, menubar, file_menu, edit_menu, view_menu):
        file_menu.insert_command(2, label="Open Folder as Workspace...",
                                 command=self.open_workspace)
        end = file_menu.index("end")
        file_menu.insert_command(end - 1, label="Print...",
                                 command=self.print_document)
        file_menu.insert_command(end - 1, label="Close All Unchanged",
                                 command=self.close_all_unchanged)
        convert = tk.Menu(edit_menu, tearoff=0)
        for label, change in self.conversions():
            convert.add_command(
                label=label,
                command=lambda f=change: self.convert_selection(f))
        edit_menu.add_cascade(label="Convert Selection", menu=convert)
        edit_menu.add_checkbutton(label="Auto-Close Brackets and Quotes",
                                  variable=self.pairs_var,
                                  command=self.toggle_pairs)
        view_menu.add_separator()
        view_menu.add_command(label="Fold / Unfold at Cursor",
                              accelerator="Alt+F",
                              command=self.toggle_fold)
        view_menu.add_command(label="Fold All", accelerator="Alt+0",
                              command=self.fold_all)
        view_menu.add_command(label="Unfold All", accelerator="Alt+Shift+0",
                              command=self.unfold_all)
        view_menu.add_checkbutton(label="Document Map", variable=self.map_var,
                                  command=self.toggle_doc_map)
        view_menu.add_checkbutton(label="Show Spaces and Tabs",
                                  variable=self.spaces_var,
                                  command=self.toggle_spaces)

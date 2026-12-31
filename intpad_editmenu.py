"""The rest of the Edit menu: begin/end select, inserting, copying names,
indenting, commenting, blank clean-up, special paste, actions on the selection
and more ways to multi-select.

EditMenuFeatures is mixed into the main application class.
"""
import os
import random
import re
import sys
import time
import tkinter as tk
import urllib.parse
import webbrowser
from pathlib import Path

from intpad_edit import trimmed_lines
from intpad_ui import messagebox

SEARCH_ENGINES = (
    ("Google", "https://www.google.com/search?q="),
    ("Bing", "https://www.bing.com/search?q="),
    ("DuckDuckGo", "https://duckduckgo.com/?q="),
    ("Yahoo", "https://search.yahoo.com/search?p="))
BLOCK_COMMENTS = {"//": ("/*", "*/"), "<!--": ("<!--", "-->"),
                  "/*": ("/*", "*/"), "--": ("/*", "*/")}


def invert_case(text):
    return text.swapcase()


def random_case(text):
    return "".join(random.choice((c.lower(), c.upper())) for c in text)


def sentence_case(text):
    return re.sub(r"(^\s*|[.!?]\s+)(\w)",
                  lambda m: m.group(1) + m.group(2).upper(), text.lower())


def proper_case(text):
    """Like Title Case, but don't is not turned into Don'T."""
    return re.sub(r"[A-Za-z]+(?:'[A-Za-z]+)*",
                  lambda m: m.group().capitalize(), text)


def spaces_to_tabs(line, width):
    return line.expandtabs(width).replace(" " * width, "\t")


class EditMenuFeatures:
    # -- menu ----------------------------------------------------------------
    def extra_edit_menu(self, edit):
        self._begin = None

        def sub(label, parent=edit):
            menu = tk.Menu(parent, tearoff=0)
            parent.add_cascade(label=label, menu=menu)
            return menu

        def items(menu, pairs):
            for label, command in pairs:
                if label is None:
                    menu.add_separator()
                else:
                    menu.add_command(label=label, command=command)

        def existing(label):
            return edit.nametowidget(edit.entrycget(label, "menu"))

        at = edit.index("Select All") + 1
        edit.insert_command(at, label="Begin/End Select",
                            command=self.begin_end_select)
        edit.insert_command(at + 1, label="Begin/End Select in Column Mode",
                            accelerator="Alt+Shift+B",
                            command=lambda: self.begin_end_select(True))

        items(existing("Convert Case"), [
            (label, lambda f=func: self._transform_case(f))
            for label, func in (("Proper Case", proper_case),
                                ("Sentence case", sentence_case),
                                ("iNVERT cASE", invert_case),
                                ("ranDOm CasE", random_case))])
        items(existing("Line Operations"), [
            (None, None),
            ("Insert Blank Line Above", lambda: self.blank_line(False)),
            ("Insert Blank Line Below", lambda: self.blank_line(True))])

        edit.add_separator()
        items(sub("Insert"), [
            ("Date and Time (short)", lambda: self.insert_stamp("%x %H:%M")),
            ("Date and Time (long)",
             lambda: self.insert_stamp("%X %A, %d %B %Y")),
            ("Date and Time (sortable)",
             lambda: self.insert_stamp("%Y-%m-%d %H:%M:%S")),
            (None, None),
            ("File Name", lambda: self.insert_name("name")),
            ("Full File Path", lambda: self.insert_name("path")),
            ("Folder Path", lambda: self.insert_name("folder"))])
        items(sub("Copy to Clipboard"), [
            ("Current Full File Path", lambda: self.copy_current("path")),
            ("Current File Name", lambda: self.copy_current("name")),
            ("Current Folder Path", lambda: self.copy_current("folder")),
            (None, None),
            ("All File Names", lambda: self.copy_all(False)),
            ("All File Paths", lambda: self.copy_all(True))])
        items(sub("Indent"), [
            ("Increase Line Indent", lambda: self.indent_lines(1)),
            ("Decrease Line Indent", lambda: self.indent_lines(-1))])
        items(sub("Comment/Uncomment"), [
            ("Toggle Line Comment", self.toggle_comment),
            ("Comment Lines", self.comment_lines),
            ("Uncomment Lines", self.uncomment_lines),
            (None, None),
            ("Block Comment Selection", self.block_comment),
            ("Remove Block Comment", self.block_uncomment)])
        items(sub("Auto-Completion"), [
            ("Word Completion", self.complete_word),
            ("Path Completion", self.complete_path)])
        width = lambda: self.tab_size
        items(sub("Blank Operations"), [
            ("Trim Trailing Space", self.trim_trailing_space),
            ("Trim Leading Space", self.trim_leading_space),
            ("Trim Leading and Trailing Space", lambda: self._line_operation(
                lambda s: [line.strip() for line in s])),
            ("End of Line to Space", lambda: self._line_operation(
                lambda s: [" ".join(s)])),
            ("Remove Extra Blanks and Line Ends",
             lambda: self._line_operation(lambda s: [" ".join(
                 line.strip() for line in s if line.strip())])),
            (None, None),
            ("TAB to Space", self.tabs_to_spaces),
            ("Space to TAB (All)", lambda: self._line_operation(
                lambda s: [spaces_to_tabs(line, width()) for line in s])),
            ("Space to TAB (Leading)", self.spaces_to_tabs)])
        items(sub("Paste Special"), [
            ("Paste HTML Content", lambda: self.paste_format("html")),
            ("Paste RTF Content", lambda: self.paste_format("rtf")),
            (None, None),
            ("Copy Binary Content", self.copy_binary),
            ("Cut Binary Content", lambda: self.copy_binary(True)),
            ("Paste Binary Content", self.paste_binary)])
        chosen = sub("On Selection")
        items(chosen, [
            ("Open File", self.open_selected_file),
            ("Open Containing Folder", self.open_selected_folder),
            ("Search on Internet", self.search_internet),
            ("Redact Selection", self.redact_selection)])
        engines = sub("Search Engine", chosen)
        self.engine_var = tk.StringVar(
            value=self.config.get("search_url", SEARCH_ENGINES[0][1]))
        for name, url in SEARCH_ENGINES:
            engines.add_radiobutton(label=name, value=url,
                                    variable=self.engine_var,
                                    command=self._keep_engine)

        edit.add_separator()
        for label, everything in (("Multi-select All", True),
                                  ("Multi-select Next", False)):
            menu = sub(label)
            for name, case, whole in (
                    ("Ignore Case and Whole Word", False, False),
                    ("Match Case Only", True, False),
                    ("Match Whole Word Only", False, True),
                    ("Match Case and Whole Word", True, True)):
                menu.add_command(
                    label=name,
                    command=lambda e=everything, c=case, w=whole:
                    self.add_next_match(e, c, w))
        items(edit, [
            ("Undo the Latest Added Multi-Select", self.undo_multi),
            ("Skip Current and Go to Next Multi-Select", self.skip_multi)])

        edit.add_separator()
        items(edit, [("Column Mode...", self.column_mode_help),
                     ("Character Panel", self.character_panel),
                     ("Clipboard History", self.clipboard_panel)])
        edit.add_separator()
        locked = sub("Read-Only in IntPad++")
        items(locked, [
            ("Toggle for Current Document", self.toggle_read_only),
            ("Set for All Documents", lambda: self.read_only_all(True)),
            ("Clear for All Documents", lambda: self.read_only_all(False))])
        edit.add_command(label="Read-Only Attribute on File",
                         command=self.toggle_current_attribute)

    def edit_menu_shortcuts(self):
        return {"<Alt-B>": lambda: self.begin_end_select(True),
                "<Control-Alt-space>": self.complete_path}

    def _editable(self):
        pane = self.active
        if pane is None or getattr(pane, "large", False) \
                or getattr(pane.doc, "read_only", False):
            return None
        return pane

    # -- selecting -----------------------------------------------------------
    def begin_end_select(self, column=False):
        """First call marks the start; the second selects up to the cursor."""
        pane = self.active
        if pane is None:
            return
        text = pane.text
        if not self._begin or self._begin[0] is not pane:
            text.mark_set("beginsel", "insert")
            text.mark_gravity("beginsel", "left")
            self._begin = (pane, column)
            self.status("Start marked. Move the cursor and choose it again.")
            return
        self._begin = None
        self.clear_column(pane)
        text.tag_remove("sel", "1.0", "end")
        if column:
            line, col = (int(v) for v in text.index("beginsel").split("."))
            to_line, to_col = (int(v) for v in
                               text.index("insert").split("."))
            pane.column = [line, col, to_line, to_col]
            self.draw_column(pane)
        else:
            a, b = "beginsel", "insert"
            if text.compare(a, ">", b):
                a, b = b, a
            text.tag_add("sel", a, b)
        text.focus_set()

    def column_mode_help(self):
        messagebox.showinfo(
            "Column mode",
            "Hold Alt and drag to select a block, or hold Alt and Shift and "
            "use the arrow keys.\n\nYou can also use Edit > Begin/End Select "
            "in Column Mode.")

    # -- inserting and copying ------------------------------------------------
    def _name_of(self, pane, what):
        path = pane.doc.path
        if what == "name":
            return Path(path).name if path else pane.doc.untitled_name
        if not path:
            return ""
        return str(Path(path).parent) if what == "folder" else path

    def _put(self, value):
        pane = self._editable()
        if pane is None or not value:
            return
        text = pane.text
        text.edit_separator()
        if text.tag_ranges("sel"):
            text.delete("sel.first", "sel.last")
        text.insert("insert", value)
        text.edit_separator()
        text.see("insert")

    def insert_stamp(self, form):
        self._put(time.strftime(form))

    def insert_name(self, what):
        if self.active:
            value = self._name_of(self.active, what)
            if value:
                self._put(value)
            else:
                self.status("Save the file first: it has no path yet")

    def _clip(self, value):
        self.root.clipboard_clear()
        self.root.clipboard_append(value)

    def copy_current(self, what):
        if self.active:
            value = self._name_of(self.active, what)
            if value:
                self._clip(value)
                self.status(f"Copied {value}")
            else:
                self.status("Save the file first: it has no path yet")

    def copy_all(self, paths):
        values = [self._name_of(p, "path" if paths else "name")
                  for p in self.docs]
        values = [v for v in values if v]
        if values:
            self._clip("\n".join(values))
        self.status(f"Copied {len(values)} name(s)")

    # -- lines ----------------------------------------------------------------
    def blank_line(self, below):
        pane = self._editable()
        if pane:
            text = pane.text
            line = int(text.index("insert").split(".")[0])
            text.edit_separator()
            text.insert(f"{line}.end" if below else f"{line}.0", "\n")
            text.mark_set("insert", f"{line + below}.0")
            text.see("insert")

    def indent_lines(self, step):
        pane = self._editable()
        if pane is None:
            return
        unit = self._indent_unit(pane.text)

        def shift(lines):
            if step > 0:
                return [unit + s if s else s for s in lines]
            out = []
            for s in lines:
                if s.startswith("\t"):
                    s = s[1:]
                else:
                    lead = len(s) - len(s.lstrip(" "))
                    s = s[min(lead, self.tab_size):]
                out.append(s)
            return out
        self._line_operation(shift, whole_if_no_selection=False)

    # -- comments ---------------------------------------------------------------
    def _comment_token(self):
        pane = self._editable()
        token = pane.comment_token() if pane else None
        if pane and not token:
            self.status(f"No comment syntax for {pane.language}")
        return token

    def comment_lines(self):
        token = self._comment_token()
        if not token:
            return
        if token == "<!--":
            self.block_comment()
            return
        self._line_operation(
            lambda lines: [s[:len(s) - len(s.lstrip())] + token + " "
                           + s.lstrip() if s.strip() else s for s in lines],
            whole_if_no_selection=False)

    def uncomment_lines(self):
        token = self._comment_token()
        if not token:
            return
        if token == "<!--":
            self.block_uncomment()
            return
        pattern = re.compile(rf"^(\s*){re.escape(token)} ?")
        self._line_operation(
            lambda lines: [pattern.sub(r"\1", s) for s in lines],
            whole_if_no_selection=False)

    def _block_range(self):
        """(pane, opening, closing, start, end) of the text to work on."""
        token = self._comment_token()
        pane = self.active
        if not token:
            return None
        if token not in BLOCK_COMMENTS:
            self.status(f"{pane.language} has no block comment")
            return None
        text = pane.text
        if text.tag_ranges("sel"):
            start, end = text.index("sel.first"), text.index("sel.last")
        else:
            start = text.index("insert linestart")
            end = text.index("insert lineend")
        return (pane, *BLOCK_COMMENTS[token], start, end)

    def _swap(self, text, start, end, value):
        text.edit_separator()
        text.delete(start, end)
        text.insert(start, value)
        text.edit_separator()

    def block_comment(self):
        found = self._block_range()
        if found:
            pane, a, b, start, end = found
            self._swap(pane.text, start, end,
                       f"{a} {pane.text.get(start, end)} {b}")

    def block_uncomment(self):
        found = self._block_range()
        if not found:
            return
        pane, a, b, start, end = found
        body = pane.text.get(start, end)
        inner = re.fullmatch(
            rf"(\s*){re.escape(a)} ?(.*?) ?{re.escape(b)}(\s*)", body, re.S)
        if inner:
            self._swap(pane.text, start, end, "".join(inner.groups()))
        else:
            self.status(f"Select the whole comment, from {a} to {b}")

    # -- path completion --------------------------------------------------------
    def complete_path(self):
        pane = self._editable()
        if pane is None:
            return
        text = pane.text
        before = text.get("insert linestart", "insert")
        found = re.search(r"(?:[A-Za-z]:|~|\.{1,2})?[\\/][^\"'<>|*?]*$",
                          before)
        if not found:
            self.status("Type the start of a path, such as C:\\ or ./")
            return
        typed = found.group()
        cut = max(typed.rfind("/"), typed.rfind("\\")) + 1
        folder, stem = typed[:cut], typed[cut:]
        base = Path(os.path.expanduser(folder))
        if not base.is_absolute() and pane.doc.path:
            base = Path(pane.doc.path).parent / base
        try:
            names = sorted(
                p.name + (os.sep if p.is_dir() else "") for p in base.iterdir()
                if p.name.lower().startswith(stem.lower()))
        except OSError:
            names = []
        if not names:
            self.status("Nothing there starts like that")
            return

        def use(name):
            text.delete(f"insert-{len(stem)}c", "insert")
            text.insert("insert", name)
        if len(names) == 1:
            use(names[0])
            return
        menu = tk.Menu(self.root, tearoff=0)
        for name in names[:30]:
            menu.add_command(label=name, command=lambda n=name: use(n))
        box = text.bbox("insert") or (0, 0, 0, 0)
        menu.tk_popup(text.winfo_rootx() + box[0],
                      text.winfo_rooty() + box[1] + box[3])

    # -- special paste --------------------------------------------------------
    def _rich_clipboard(self, kind):
        """The HTML or RTF source on the clipboard, or None."""
        if sys.platform != "win32":
            try:
                return self.root.clipboard_get(
                    type="text/html" if kind == "html" else "text/rtf")
            except tk.TclError:
                return None
        import ctypes
        from ctypes import wintypes
        user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        user.GetClipboardData.restype = wintypes.HANDLE
        kernel.GlobalLock.restype = ctypes.c_void_p
        for function in (kernel.GlobalLock, kernel.GlobalUnlock,
                         kernel.GlobalSize):
            function.argtypes = [wintypes.HANDLE]
        kernel.GlobalSize.restype = ctypes.c_size_t
        wanted = user.RegisterClipboardFormatW(
            "HTML Format" if kind == "html" else "Rich Text Format")
        if not user.OpenClipboard(None):
            return None
        try:
            handle = user.GetClipboardData(wanted)
            if not handle:
                return None
            where = kernel.GlobalLock(handle)
            raw = ctypes.string_at(where, kernel.GlobalSize(handle))
            kernel.GlobalUnlock(handle)
        finally:
            user.CloseClipboard()
        return raw.split(b"\0", 1)[0].decode("utf-8", "replace")

    def paste_format(self, kind):
        value = self._rich_clipboard(kind)
        if not value:
            self.status(f"There is no {kind.upper()} on the clipboard")
            return
        part = re.search(r"<!--StartFragment-->(.*?)<!--EndFragment-->",
                         value, re.S)
        self._put(part.group(1) if part else value)

    def copy_binary(self, cut=False):
        pane = self.active
        if pane is None or not pane.text.tag_ranges("sel"):
            self.status("Select some text first")
            return
        data = pane.text.get("sel.first", "sel.last").encode(
            "utf-8", "surrogatepass")
        self._clip(data.hex(" ").upper())
        if cut and self._editable():
            pane.text.delete("sel.first", "sel.last")
        self.status(f"Copied {len(data)} byte(s) as hex")

    def paste_binary(self):
        try:
            data = bytes.fromhex(self.root.clipboard_get())
            value = data.decode("utf-8")
        except (tk.TclError, ValueError):
            self.status("The clipboard does not hold hex bytes of text")
            return
        self._put(value)

    # -- on the selection ----------------------------------------------------
    def _chosen_path(self):
        value = self.current_word()
        if self.active and not self.active.text.tag_ranges("sel"):
            value = self.active.text.get("insert linestart", "insert lineend")
        value = os.path.expandvars(value.strip().strip("\"'"))
        if not value:
            return None
        path = Path(os.path.expanduser(value))
        if not path.is_absolute() and self.active.doc.path:
            path = Path(self.active.doc.path).parent / path
        try:
            return path if path.exists() else None
        except OSError:
            return None

    def open_selected_file(self):
        path = self._chosen_path()
        if path and path.is_file():
            self.open_path(str(path))
        else:
            self.status("Select the path of an existing file first")

    def open_selected_folder(self):
        path = self._chosen_path()
        if path:
            self.reveal(str(path))
        else:
            self.status("Select an existing path first")

    def _keep_engine(self):
        self.config["search_url"] = self.engine_var.get()
        self.save_config_now()

    def search_internet(self):
        words = self.current_word()
        if not words:
            self.status("Select some text first")
            return
        webbrowser.open(self.engine_var.get()
                        + urllib.parse.quote_plus(words[:500]))

    def redact_selection(self):
        pane = self._editable()
        if pane is None or not pane.text.tag_ranges("sel"):
            self.status("Select the text to redact first")
            return
        text = pane.text
        start, end = text.index("sel.first"), text.index("sel.last")
        self._swap(text, start, end,
                   re.sub(r"\S", "\u25cf", text.get(start, end)))

    # -- multi-select ----------------------------------------------------------
    def undo_multi(self):
        pane = self.active
        if pane is None or not self.cursors(pane):
            self.status("There is no multi-selection to undo")
            return
        self._drop_cursor(pane, -1)

    def _drop_cursor(self, pane, index):
        a, b = pane.multi.pop(index)
        pane.text.mark_unset(a, b)
        self.draw_cursors(pane)
        self.status(f"{len(pane.multi)} cursors")

    def skip_multi(self):
        pane = self.active
        if pane is None:
            return
        if not self.cursors(pane):
            self.add_next_match()
        count = len(self.cursors(pane))
        self.add_next_match()
        if count and len(self.cursors(pane)) > count:
            self._drop_cursor(pane, -2)

    # -- read-only -------------------------------------------------------------
    def read_only_all(self, on):
        for pane in self.docs:
            if not getattr(pane, "large", False):
                pane.read_only = on
                self._apply_read_only(pane)
        self.status(f"Read-only {'set' if on else 'cleared'} for all tabs")

    def toggle_current_attribute(self):
        pane = self.active.doc if self.active else None
        if pane is None or not pane.path or not Path(pane.path).is_file():
            self.status("Save the file first")
            return
        self.toggle_file_read_only(pane)

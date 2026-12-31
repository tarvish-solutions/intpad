"""Multiple cursors (Ctrl+click, or add the next match) and incremental search.

MultiFeatures is mixed into the main application class.
"""
import re
import sys
import tkinter as tk

from intpad_ui import PillButton
from intpad_widgets import entry

TAG = "IntPadMulti"
MOD = "Command" if sys.platform == "darwin" else "Control"
MOVES = {"Left": "-1c", "Right": "+1c", "Up": "-1l", "Down": "+1l",
         "Home": " linestart", "End": " lineend"}


class MultiFeatures:
    def setup_multi(self):
        self.isearch_bar = None
        bind = self.root.bind_class
        bind(TAG, f"<{MOD}-ButtonPress-1>", self._multi_click)
        bind(TAG, "<ButtonPress-1>",
             lambda e: self.clear_cursors(e.widget.pane))
        bind(TAG, "<KeyPress>", self._multi_key)
        bind(TAG, "<<Copy>>", lambda e: self._multi_copy(e.widget.pane))
        bind(TAG, "<<Cut>>", lambda e: self._multi_copy(e.widget.pane, True))
        bind(TAG, "<<Paste>>", lambda e: self._multi_paste(e.widget.pane))

    # -- the set of cursors ------------------------------------------------
    def cursors(self, pane):
        return getattr(pane, "multi", [])

    def add_cursor(self, pane, start, end=None):
        """Another cursor, or a selection, kept in place while text changes."""
        if not hasattr(pane, "multi"):
            pane.multi = []
        pane.multi_seq = getattr(pane, "multi_seq", 0) + 1
        names = (f"mc{pane.multi_seq}a", f"mc{pane.multi_seq}b")
        text = pane.text
        start, end = text.index(start), text.index(end or start)
        for a, b in pane.multi:
            if text.compare(a, "==", start) and text.compare(b, "==", end):
                return
        text.mark_set(names[0], start)
        text.mark_set(names[1], end)
        text.mark_gravity(names[0], "left")
        text.mark_gravity(names[1], "right")
        pane.multi.append(names)
        self.draw_cursors(pane)

    def clear_cursors(self, pane):
        if pane is None or not self.cursors(pane):
            return
        for a, b in pane.multi:
            pane.text.mark_unset(a, b)
        pane.multi = []
        pane.text.tag_remove("multi", "1.0", "end")
        for caret in getattr(pane, "multi_carets", []):
            caret.destroy()
        pane.multi_carets = []

    def draw_cursors(self, pane):
        text = pane.text
        text.tag_configure("multi", background=self.colors()["selection"])
        text.tag_raise("multi")
        text.tag_remove("multi", "1.0", "end")
        for caret in getattr(pane, "multi_carets", []):
            caret.destroy()
        pane.multi_carets = []
        for a, b in self.cursors(pane):
            if text.compare(a, "<", b):
                text.tag_add("multi", a, b)
            box = text.bbox(b)
            if box:
                caret = tk.Frame(text, width=2, bg=self.colors()["accent"])
                caret.place(x=box[0], y=box[1], height=box[3])
                pane.multi_carets.append(caret)

    def _start_set(self, pane):
        """The normal cursor or selection becomes the first of the set."""
        if not self.cursors(pane):
            self.clear_column(pane)
            picked = pane.text.tag_ranges("sel")
            if picked:
                self.add_cursor(pane, picked[0], picked[1])
            else:
                self.add_cursor(pane, "insert")

    def _multi_click(self, e):
        pane = e.widget.pane
        if getattr(pane, "read_only", False):
            return None
        self._start_set(pane)
        e.widget.tag_remove("sel", "1.0", "end")
        where = e.widget.index(f"@{e.x},{e.y}")
        e.widget.mark_set("insert", where)
        e.widget.focus_set()
        self.add_cursor(pane, where)
        self.status(f"{len(pane.multi)} cursors (Esc to finish)")
        return "break"

    def add_next_match(self, everything=False, case=True, whole=False):
        """Put a cursor on the next (or every) match of the selection."""
        pane = self.active
        if pane is None or getattr(pane, "read_only", False):
            return
        text = pane.text
        word = self.selected_word(pane)
        if not word:
            return
        pattern = re.escape(word)
        if whole:
            pattern = rf"(?<!\w){pattern}(?!\w)"
        found = list(re.finditer(pattern, pane.get_text(),
                                 0 if case else re.IGNORECASE))
        if not self.cursors(pane):
            picked = text.tag_ranges("sel")
            if picked:
                here = pane.offset(picked[0])
            else:
                here = pane.offset("insert")
            first = next((m for m in found if m.start() <= here <= m.end()),
                         None)
            if first is None:
                return
            self.add_cursor(pane, pane.idx(first.start()),
                            pane.idx(first.end()))
            text.tag_remove("sel", "1.0", "end")
            if not everything:
                self.status(f"'{word[:30]}': press again for the next one")
                return
        taken = {text.index(a) for a, _b in pane.multi}
        last = pane.offset(pane.multi[-1][1])
        ordered = ([m for m in found if m.start() >= last]
                   + [m for m in found if m.start() < last])
        for m in ordered[:2000]:
            where = pane.idx(m.start())
            if where not in taken:
                self.add_cursor(pane, where, pane.idx(m.end()))
                text.see(where)
                if not everything:
                    break
        self.status(f"{len(pane.multi)} cursors (Esc to finish)")

    def all_matches_cursors(self):
        self.add_next_match(True)

    # -- editing at every cursor ------------------------------------------
    def _each(self, pane, action):
        """Run an edit at every cursor as one undo step."""
        text = pane.text
        was = text.cget("autoseparators")
        text.configure(autoseparators=False)
        text.edit_separator()
        for a, b in pane.multi:
            action(text, a, b)
        text.edit_separator()
        text.configure(autoseparators=was)
        text.mark_set("insert", pane.multi[-1][1])
        text.see("insert")
        self.draw_cursors(pane)

    def type_at_cursors(self, pane, value):
        def put(text, a, b):
            if text.compare(a, "<", b):
                text.delete(a, b)
            text.insert(b, value)
            text.mark_set(a, b)
        self._each(pane, put)

    def erase_at_cursors(self, pane, forward):
        def erase(text, a, b):
            if text.compare(a, "<", b):
                text.delete(a, b)
            elif forward:
                if text.compare(a, "<", "end-1c"):
                    text.delete(a)
            elif text.compare(a, ">", "1.0"):
                text.delete(f"{a}-1c")
        self._each(pane, erase)

    def move_cursors(self, pane, key):
        text = pane.text
        for a, b in pane.multi:
            where = text.index(f"{b}{MOVES[key]}")
            text.mark_set(a, where)
            text.mark_set(b, where)
        text.mark_set("insert", pane.multi[-1][1])
        self.draw_cursors(pane)

    def _multi_key(self, e):
        pane = e.widget.pane
        if not self.cursors(pane):
            return None
        key = e.keysym
        ctrl = bool(e.state & 0x4)
        if key == "Escape":
            self.clear_cursors(pane)
        elif key == "BackSpace":
            self.erase_at_cursors(pane, False)
        elif key == "Delete":
            self.erase_at_cursors(pane, True)
        elif key == "Return":
            self.type_at_cursors(pane, "\n")
        elif key == "Tab":
            self.type_at_cursors(pane, "\t")
        elif key in MOVES and not ctrl:
            self.move_cursors(pane, key)
        elif e.char and e.char.isprintable() and not ctrl:
            self.type_at_cursors(pane, e.char)
        elif (not e.char or key.startswith(("Shift", "Control", "Alt", "Meta",
                                            "Super", "Command"))
              or (ctrl and key.lower() in "cxvdl")):
            return None                 # modifier or a command for the set
        else:
            self.clear_cursors(pane)
            return None
        return "break"

    def _multi_copy(self, pane, cut=False):
        if not self.cursors(pane):
            return None
        text = pane.text
        value = "\n".join(text.get(a, b) for a, b in pane.multi)
        if value.strip("\n"):
            self.root.clipboard_clear()
            self.root.clipboard_append(value)
        if cut:
            self._each(pane, lambda t, a, b:
                       t.compare(a, "<", b) and t.delete(a, b))
        return "break"

    def _multi_paste(self, pane):
        if not self.cursors(pane):
            return None
        try:
            value = self.root.clipboard_get()
        except tk.TclError:
            return "break"
        rows = value.split("\n")
        if len(rows) == len(pane.multi):        # one line for each cursor
            queue = iter(rows)

            def put(text, a, b):
                if text.compare(a, "<", b):
                    text.delete(a, b)
                text.insert(b, next(queue))
                text.mark_set(a, b)
            self._each(pane, put)
        else:
            self.type_at_cursors(pane, value)
        return "break"

    # -- incremental search -------------------------------------------------
    def incremental_search(self):
        """A small bar at the bottom: the text jumps as you type."""
        pane = self.active
        if pane is None or getattr(pane, "large", False):
            return
        self.close_isearch()
        c = self.colors()
        bar = self.isearch_bar = tk.Frame(self.editor_host, bg=c["panel_alt"])
        value = tk.StringVar()
        note = tk.StringVar()
        start = pane.offset("insert")
        tk.Label(bar, text="Find as you type", bg=c["panel_alt"],
                 fg=c["muted"], font=(self.ui_font, 9)).pack(side=tk.LEFT,
                                                             padx=8)
        field = entry(bar, value, c, (self.ui_font, 10), width=30)
        field.pack(side=tk.LEFT, pady=4)

        def go(step=0):
            word = value.get()
            self.clear_occurrences(pane)
            if not word:
                note.set("")
                return
            found = list(re.finditer(re.escape(word), pane.get_text(),
                                     re.IGNORECASE))
            if not found:
                note.set("No matches")
                return
            picked = pane.text.tag_ranges("sel")
            here = pane.offset(picked[0]) if picked and step else start
            if step > 0:
                m = next((m for m in found if m.start() > here), found[0])
            elif step < 0:
                m = next((m for m in reversed(found) if m.start() < here),
                         found[-1])
            else:
                m = next((m for m in found if m.start() >= here), found[0])
            self.show_found(pane, m, found)
            field.focus_set()
            note.set(f"{found.index(m) + 1} of {len(found)}")
        value.trace_add("write", lambda *a: go())
        field.bind("<Return>", lambda e: (go(1), "break")[1])
        field.bind("<Shift-Return>", lambda e: (go(-1), "break")[1])
        field.bind("<Escape>", lambda e: (self.close_isearch(),
                                          pane.text.focus_set(), "break")[2])
        PillButton(bar, "\u2715", self.close_isearch, (self.ui_font, 9), c,
                   "ghost", "panel_alt", padx=7, pady=2).pack(side=tk.RIGHT,
                                                              padx=6)
        tk.Label(bar, textvariable=note, bg=c["panel_alt"], fg=c["muted"],
                 font=(self.ui_font, 9)).pack(side=tk.LEFT, padx=10)
        bar.place(x=0, rely=1.0, anchor="sw", relwidth=1.0)
        bar.lift()
        field.focus_set()
        bar.value, bar.go = value, go

    def close_isearch(self):
        if self.isearch_bar is not None:
            self.isearch_bar.destroy()
            self.isearch_bar = None

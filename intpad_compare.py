"""Compare two texts side by side.

Paste or open a text on each side, then press Compare: matching lines sit on
the same row, differences are coloured and the changed characters inside a
line stand out. Both sides stay editable; the colours follow your typing. CompareFeatures is mixed into the main application class.
"""
import difflib
import re
import sys
import tkinter as tk
import unicodedata
from pathlib import Path
from tkinter import filedialog, ttk
from intpad_ui import messagebox

from intpad_ui import PillButton
from intpad_widgets import Check

LONG_LINE = 2000        # characters; longer lines are not compared one by one
COLORS = {
    "light": {"changed": "#fff4c2", "removed": "#ffe1de", "added": "#dcf4de",
              "gap": "#eeeef1", "mark": "#ffcf5c"},
    "dark": {"changed": "#4a4014", "removed": "#4a2426", "added": "#1f4028",
             "gap": "#2c2c2f", "mark": "#8a6a10"},
}


def split_lines(text):
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":       # a final newline is not an extra line
        lines.pop()
    return lines


def changed_spans(a, b):
    """Character ranges that differ inside a pair of lines: (in_a, in_b)."""
    if len(a) > LONG_LINE or len(b) > LONG_LINE:
        return [(0, len(a))], [(0, len(b))]
    left, right = [], []
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != "equal":
            if i2 > i1:
                left.append((i1, i2))
            if j2 > j1:
                right.append((j1, j2))
    return left, right


def columns(line):
    """How many character cells a line takes on screen (tabs, wide letters)."""
    line = line.expandtabs(8)
    if line.isascii():
        return len(line)
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1
               for ch in line)


def align(left, right, ignore_space=False, ignore_case=False):
    """Rows of (kind, left number, left line, right number, right line).

    kind is "same", "changed", "removed" (left only) or "added" (right only).
    A missing side has number None and an empty line.
    """
    def key(line):
        if ignore_space:
            line = re.sub(r"\s+", "", line)
        return line.casefold() if ignore_case else line

    a, b = split_lines(left), split_lines(right)
    matcher = difflib.SequenceMatcher(None, [key(s) for s in a],
                                      [key(s) for s in b], autojunk=False)
    rows = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        for k in range(max(i2 - i1, j2 - j1)):
            i = i1 + k if i1 + k < i2 else None
            j = j1 + k if j1 + k < j2 else None
            kind = ("same" if tag == "equal" else "added" if i is None
                    else "removed" if j is None else "changed")
            rows.append((kind,
                         None if i is None else i + 1,
                         "" if i is None else a[i],
                         None if j is None else j + 1,
                         "" if j is None else b[j]))
    return rows


def difference_blocks(rows):
    """Row index where each run of differing rows starts."""
    return [i for i, row in enumerate(rows)
            if row[0] != "same" and (i == 0 or rows[i - 1][0] == "same")]


class CompareWindow:
    def __init__(self, app):
        self.app = app
        c = self.c = app.colors()
        self.rows, self.blocks, self.block = [], [], -1
        self.showing_result = False
        self.history, self._job, self.leader = [], None, None
        top = self.top = tk.Toplevel(app.root, bg=c["panel"])
        top.title("Compare Texts - IntPad++")
        width = min(1200, top.winfo_screenwidth() - 80)
        height = min(760, top.winfo_screenheight() - 120)
        top.geometry(f"{width}x{height}")
        top.minsize(760, 420)
        top.bind("<Escape>", lambda e: top.destroy())
        top.bind("<F7>", lambda e: self.step(-1))
        top.bind("<F8>", lambda e: self.step(1))
        mod = "Command" if sys.platform == "darwin" else "Control"
        top.bind(f"<{mod}-Return>", lambda e: self.compare())

        bar = tk.Frame(top, bg=c["panel_alt"])
        bar.pack(fill=tk.X)

        def button(text, command, kind="tool", side=tk.LEFT):
            b = PillButton(bar, text, command, (app.ui_font, 10), c, kind,
                           "panel_alt", padx=14, pady=5)
            b.pack(side=side, padx=4, pady=8)
            return b

        button("Compare", self.compare, "accent")
        button("Edit Texts", self.edit, "soft")
        button("\u2191 Previous", lambda: self.step(-1))
        button("\u2193 Next", lambda: self.step(1))
        button("Swap", self.swap)
        button("Clear", self.clear)
        self.ignore_space = tk.BooleanVar(value=False)
        self.ignore_case = tk.BooleanVar(value=False)
        for label, var in (("Ignore spaces", self.ignore_space),
                           ("Ignore capitals", self.ignore_case)):
            Check(bar, label, var, c, (app.ui_font, 10),
                  command=self._option_changed, bg_key="panel_alt").pack(
                      side=tk.LEFT, padx=6)

        self.summary = tk.StringVar(
            value="Paste or open a text on each side, then press Compare.")
        tk.Label(top, textvariable=self.summary, bg=c["panel"], fg=c["muted"],
                 font=(app.ui_font, 10), anchor="w", padx=12, pady=4
                 ).pack(fill=tk.X)

        body = tk.Frame(top, bg=c["border"])
        body.pack(fill=tk.BOTH, expand=True)
        body.rowconfigure(1, weight=1)
        self.texts, self.numbers, self.names, self.hbars = [], [], [], []
        for side, title in enumerate(("Left", "Right")):
            column = side * 2
            body.columnconfigure(column + 1, weight=1, uniform="side")
            head = tk.Frame(body, bg=c["panel_alt"])
            head.grid(row=0, column=column, columnspan=2, sticky="we",
                      padx=(side, 0))
            name = tk.StringVar(value=title)
            self.names.append(name)
            tk.Label(head, textvariable=name, bg=c["panel_alt"], fg=c["text"],
                     font=(app.ui_font, 10, "bold"), padx=10
                     ).pack(side=tk.LEFT)
            for text, command in (("Current Tab", self.use_tab),
                                  ("Open File...", self.open_file),
                                  ("Paste", self.paste)):
                PillButton(head, text, lambda f=command, s=side: f(s),
                           (app.ui_font, 9), c, "tool", "panel_alt",
                           padx=10, pady=3).pack(side=tk.RIGHT, padx=2, pady=4)
            look = dict(wrap=tk.NONE, bd=0, relief=tk.FLAT, highlightthickness=0,
                        font=(app.mono_font, app.font_size), pady=6)
            number = tk.Text(body, width=5, bg=c["gutter_bg"],
                             fg=c["gutter_fg"], takefocus=0, padx=4,
                             state=tk.DISABLED, **look)
            number.tag_configure("right", justify="right")
            number.grid(row=1, column=column, sticky="ns", padx=(side, 0))
            text = tk.Text(body, width=20, bg=c["editor_bg"],
                           fg=c["editor_fg"], insertbackground=c["editor_fg"],
                           selectbackground=c["selection"],
                           selectforeground=c["text"], padx=8, undo=True,
                           **look)
            text.grid(row=1, column=column + 1, sticky="nsew")
            text.configure(yscrollcommand=lambda a, b, t=text:
                           self._scrolled(t, a, b))
            bar_x = ttk.Scrollbar(body, orient=tk.HORIZONTAL,
                                 command=lambda *a, t=text: self._xview(t, *a))
            bar_x.grid(row=2, column=column, columnspan=2, sticky="we")
            text.configure(xscrollcommand=lambda a, b, t=text, s=bar_x:
                           self._xscrolled(t, s, a, b))
            self._bind_editing(text, mod)
            for widget in (text, number):
                widget.bind("<MouseWheel>", self._wheel)
                widget.bind("<Button-4>", self._wheel)
                widget.bind("<Button-5>", self._wheel)
            self.texts.append(text)
            self.numbers.append(number)
        self.vbar = ttk.Scrollbar(body, orient=tk.VERTICAL,
                                  command=self._yview)
        self.vbar.grid(row=1, column=4, sticky="ns")

        shades = COLORS.get(app.theme, COLORS["light"])
        for widget in self.texts:
            for kind in ("changed", "removed", "added", "gap"):
                widget.tag_configure(kind, background=shades[kind])
            widget.tag_configure("mark", background=shades["mark"],
                                 foreground=c["text"])
            widget.tag_configure("here", underline=True)
            widget.tag_raise("sel")
        self.sources = ["", ""]
        for side in (0, 1):
            self._number(side)
        self.texts[0].focus_set()

    # -- scrolling: the two sides move together --------------------------------
    def _all(self):
        return self.texts + self.numbers

    def _yview(self, *args):
        self.leader = self.texts[0]
        self.texts[0].yview(*args)

    def _scrolled(self, text, first, last):
        """Up and down: line numbers follow their text, and the side you are
        using takes the other along."""
        side = self.texts.index(text)
        number = self.numbers[side]
        number.yview_moveto(first)
        if side == 0:
            self.vbar.set(first, last)
        if text is self.leader:
            other = self.texts[1 - side]
            if abs(other.yview()[0] - float(first)) > 1e-6:
                if self.showing_result:     # same rows on both sides
                    other.yview_moveto(first)
                else:                       # keep the same line at the top
                    other.yview(text.index("@0,0"))

    def _number(self, side):
        """Plain line numbers, while the sides are not lined up yet."""
        text, number = self.texts[side], self.numbers[side]
        count = int(text.index("end-1c").split(".")[0])
        number.configure(state=tk.NORMAL)
        number.delete("1.0", tk.END)
        number.insert("1.0", "\n".join(map(str, range(1, count + 1))), "right")
        number.configure(state=tk.DISABLED)
        number.yview_moveto(text.yview()[0])

    def _xview(self, text, *args):
        self.leader = text
        text.xview(*args)

    def _xscrolled(self, text, bar, first, last):
        """Sideways scrolling: the side you are using takes the other along."""
        bar.set(first, last)
        if text is not self.leader:
            return
        for other in self.texts:
            if other is not text and abs(other.xview()[0] - float(first)) > 1e-6:
                other.xview_moveto(first)

    def _lead(self, event):
        self.leader = event.widget

    def _wheel(self, e):
        side = (self.texts if e.widget in self.texts else self.numbers
                ).index(e.widget)
        self.leader = self.texts[side]
        if getattr(e, "num", None) in (4, 5):
            step = -3 if e.num == 4 else 3
        else:
            step = -3 if e.delta > 0 else 3
        self.leader.yview("scroll", step, "units")
        return "break"

    # -- typing in either side ----------------------------------------------------
    def _bind_editing(self, text, mod):
        for event in ("<FocusIn>", "<ButtonPress>", "<KeyPress>",
                      "<Shift-MouseWheel>"):
            text.bind(event, self._lead, add="+")
        # Linux sends the wheel as buttons 4 and 5: with Shift it goes sideways
        for button, step in ((4, -3), (5, 3)):
            text.bind(f"<Shift-Button-{button}>",
                      lambda e, s=step: (self._xview(e.widget, "scroll", s,
                                                     "units"), "break")[1])
        text.bind("<KeyPress>", self._leave_padding, add="+")
        text.bind("<ButtonRelease-1>", self._leave_padding, add="+")
        text.bind("<<Modified>>", self._typed)
        text.bind("<<Undo>>", self._undo)
        text.bind("<<Redo>>", lambda e: "break" if self.showing_result else None)
        text.bind(f"<{mod}-Return>", lambda e: (self.compare(), "break")[1])

    def _leave_padding(self, event):
        """Keep the cursor out of the filler spaces after a line's end."""
        text = event.widget
        pad = text.tag_nextrange("pad", "insert linestart", "insert lineend")
        if pad and text.compare("insert", ">", pad[0]):
            text.mark_set("insert", pad[0])

    def _typed(self, event):
        text = event.widget
        if not text.edit_modified():
            return
        text.edit_modified(False)
        if not self.showing_result:
            self._number(self.texts.index(text))
        else:
            if self._job:
                self.top.after_cancel(self._job)
            self._job = self.top.after(700, self.refresh)

    def _lines(self, side):
        """The real lines of an aligned side, without filler rows and spaces."""
        text = self.texts[side]
        real = []
        for n in range(1, int(text.index("end-1c").split(".")[0]) + 1):
            start, end = f"{n}.0", f"{n}.end"
            pad = text.tag_nextrange("pad", start, end)
            line = (text.get(start, pad[0]) + text.get(pad[1], end) if pad
                    else text.get(start, end))
            if line or "gap" not in text.tag_names(start):
                real.append((n, line))
        return real

    def current_texts(self):
        if not self.showing_result:
            return [t.get("1.0", "end-1c") for t in self.texts]
        texts = []
        for side in (0, 1):
            lines = [line for _n, line in self._lines(side)]
            text = "\n".join(lines)
            if lines and (lines[-1] == "" or self.sources[side].endswith("\n")):
                text += "\n"
            texts.append(text)
        return texts

    def refresh(self):
        """Compare again after typing, keeping the cursor and the view."""
        if self._job:
            self.top.after_cancel(self._job)
            self._job = None
        if not self.showing_result:
            return
        texts = self.current_texts()
        if texts != self.sources:
            self.history.append(self.sources)
            del self.history[:-100]
        self._redraw(texts)

    def _redraw(self, texts):
        focus = self.top.focus_get()
        side = self.texts.index(focus) if focus in self.texts else None
        if side is not None:
            row, column = map(int, focus.index("insert").split("."))
            number = max(1, sum(n <= row for n, _l in self._lines(side)))
            pad = focus.tag_nextrange("pad", f"{row}.0", f"{row}.end")
            if pad:
                column = min(column, int(pad[0].split(".")[1]))
        y, x = self.texts[0].yview()[0], self.texts[0].xview()[0]
        self.sources = texts
        self._render()
        for widget in self._all():
            widget.yview_moveto(y)
        for widget in self.texts:
            widget.xview_moveto(x)
        if side is not None:
            for row, entry in enumerate(self.rows, 1):
                if entry[1 + side * 2] == number:
                    focus.mark_set("insert", f"{row}.{column}")
                    focus.see("insert")
                    break

    def _undo(self, _event=None):
        if not self.showing_result:
            return None
        self.refresh()
        if self.history:
            self._redraw(self.history.pop())
        return "break"

    # -- filling the two sides --------------------------------------------------
    def set_side(self, side, text, name=None):
        self.edit()
        widget = self.texts[side]
        widget.delete("1.0", tk.END)
        widget.insert("1.0", text)
        self.names[side].set(name or ("Left" if side == 0 else "Right"))
        if all(t.get("1.0", "end-1c") for t in self.texts):
            self.compare()

    def paste(self, side):
        try:
            text = self.top.clipboard_get()
        except tk.TclError:
            self.summary.set("The clipboard has no text.")
            return
        self.set_side(side, text)

    def open_file(self, side):
        path = filedialog.askopenfilename(parent=self.top, title="Open file")
        if not path:
            return
        try:
            text = self.app.read_text_file(path)
        except OSError as exc:
            messagebox.showerror("Compare", str(exc), parent=self.top)
            return
        self.set_side(side, text, Path(path).name)

    def use_tab(self, side):
        pane = self.app.active
        if pane is not None:
            self.set_side(side, pane.get_text(), pane.doc.title())

    def swap(self):
        self.edit()
        first, second = self.texts[0].get("1.0", "end-1c"), \
            self.texts[1].get("1.0", "end-1c")
        names = [n.get() for n in self.names]
        names = [{"Left": "Right", "Right": "Left"}.get(n, n)
                 for n in names[::-1]]
        for side, text in enumerate((second, first)):
            self.texts[side].delete("1.0", tk.END)
            self.texts[side].insert("1.0", text)
            self.names[side].set(names[side])
        if first or second:
            self.compare()

    def clear(self):
        self.edit()
        for side, widget in enumerate(self.texts):
            widget.delete("1.0", tk.END)
            self.names[side].set("Left" if side == 0 else "Right")
        self.summary.set("Paste or open a text on each side, then press Compare.")

    # -- comparing ----------------------------------------------------------------
    def edit(self):
        """Back from the aligned result to the two plain, editable texts."""
        if not self.showing_result:
            return
        if self._job:
            self.top.after_cancel(self._job)
            self._job = None
        self.sources = self.current_texts()
        self.showing_result = False
        self.history = []
        for side, widget in enumerate(self.texts):
            widget.delete("1.0", tk.END)
            widget.insert("1.0", self.sources[side])
            widget.edit_reset()
            self._number(side)
        self.rows, self.blocks, self.block = [], [], -1
        self.summary.set("Edit the texts, then press Compare.")

    def _option_changed(self):
        if self.showing_result:
            self.compare()

    def compare(self):
        self.edit()
        self.sources = [t.get("1.0", "end-1c") for t in self.texts]
        self.showing_result = True
        self._render()
        if self.blocks:
            self.step(1)

    def _render(self):
        """Lay the two sources out row by row and colour the differences."""
        self.rows = align(*self.sources, ignore_space=self.ignore_space.get(),
                          ignore_case=self.ignore_case.get())
        self.blocks, self.block = difference_blocks(self.rows), -1
        for side, widget in enumerate(self.texts):
            widget.delete("1.0", tk.END)
            widget.insert("1.0", "\n".join(r[2 + side * 2] for r in self.rows))
            number = self.numbers[side]
            number.configure(state=tk.NORMAL)
            number.delete("1.0", tk.END)
            number.insert("1.0", "\n".join(
                str(r[1 + side * 2] or "") for r in self.rows), "right")
            number.configure(state=tk.DISABLED)
        # filler spaces make every row as wide as the longest line of either
        # side, so both can always scroll sideways by the same amount
        widest = min(LONG_LINE, max((columns(s) for r in self.rows
                                     for s in (r[2], r[4])), default=0))
        for line, (kind, ln, a, rn, b) in enumerate(self.rows, 1):
            for side, widget in enumerate(self.texts):
                short = widest - columns((a, b)[side])
                if short > 0:
                    widget.insert(f"{line}.end", " " * short, "pad")
            if kind == "same":
                continue
            spans = changed_spans(a, b) if kind == "changed" else ([], [])
            for side, widget in enumerate(self.texts):
                present = (ln, rn)[side] is not None
                widget.tag_add(kind if present else "gap",
                               f"{line}.0", f"{line}.0+1line")
                for start, end in spans[side]:
                    widget.tag_add("mark", f"{line}.{start}", f"{line}.{end}")
        for widget in self.texts:
            widget.edit_reset()
            widget.edit_modified(False)
        self._describe()

    def _describe(self):
        counts = {k: sum(r[0] == k for r in self.rows)
                  for k in ("changed", "removed", "added")}
        if not self.blocks:
            exact = self.sources[0] == self.sources[1]
            self.summary.set(
                "The texts are identical." if exact else
                "No differences, apart from what you chose to ignore "
                "or line endings.")
            return
        self.summary.set(
            f"{len(self.blocks)} difference(s):  {counts['changed']} changed, "
            f"{counts['removed']} only on the left, "
            f"{counts['added']} only on the right line(s)."
            "   F7 / F8 jump between them.")

    def step(self, direction):
        if not self.blocks:
            return
        self.block = (self.block + direction) % len(self.blocks)
        line = self.blocks[self.block] + 1
        for widget in self.texts:
            widget.tag_remove("here", "1.0", tk.END)
            widget.tag_add("here", f"{line}.0", f"{line}.end")
            widget.see(f"{max(1, line - 3)}.0")
            widget.see(f"{line}.0")


class CompareFeatures:
    def show_compare(self):
        window = getattr(self, "compare_window", None)
        if window is None or not window.top.winfo_exists():
            window = self.compare_window = CompareWindow(self)
        window.top.deiconify()
        window.top.lift()
        return window

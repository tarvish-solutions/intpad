"""Compare two texts side by side.

Paste or open a text on each side, then press Compare: matching lines sit on
the same row, differences are coloured and the changed characters inside a
line stand out. Both sides stay editable; the colours follow your typing. CompareFeatures is mixed into the main application class.
"""
import bisect
import difflib
from collections import Counter
import os
import re
import sys
import tkinter as tk
import unicodedata
from pathlib import Path
from tkinter import filedialog, simpledialog, ttk
from intpad_ui import messagebox

from intpad_ui import PillButton, SlimScrollbar
from intpad_widgets import Check
from intpad_datacompare import (PICTURES, TABLES, HexCompareWindow,
                                PictureCompareWindow, TableCompareWindow,
                                read_table)
from intpad_docs import DOCUMENTS, extract_text
from intpad_folder import FolderCompareWindow
from intpad_foldermerge import FolderMergeWindow
from intpad_merge import MergeWindow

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


SMALL = 1_000_000           # line pairs difflib can weigh without a pause


def line_opcodes(a, b):
    """Like SequenceMatcher.get_opcodes, but quick on long files.

    difflib takes time with the square of the length when lines repeat, as in
    logs. Long stretches are first pinned down by lines that appear exactly
    once on each side; a stretch with none is compared line by line.
    """
    pairs = []                      # (i, j) of lines that match

    def match(i1, i2, j1, j2):
        while i1 < i2 and j1 < j2 and a[i1] == b[j1]:
            pairs.append((i1, j1))
            i1, j1 = i1 + 1, j1 + 1
        while i1 < i2 and j1 < j2 and a[i2 - 1] == b[j2 - 1]:
            i2, j2 = i2 - 1, j2 - 1
            pairs.append((i2, j2))
        if i1 == i2 or j1 == j2:
            return
        if (i2 - i1) * (j2 - j1) <= SMALL:
            found = difflib.SequenceMatcher(None, a[i1:i2], b[j1:j2],
                                            autojunk=False)
            for i, j, size in found.get_matching_blocks():
                pairs.extend((i1 + i + k, j1 + j + k) for k in range(size))
            return
        anchors = unique_anchors(i1, i2, j1, j2)
        if not anchors:
            if i2 - i1 == j2 - j1:
                pairs.extend((i, j) for i, j in zip(range(i1, i2),
                                                    range(j1, j2))
                             if a[i] == b[j])
            else:
                found = difflib.SequenceMatcher(None, a[i1:i2], b[j1:j2])
                for i, j, size in found.get_matching_blocks():
                    pairs.extend((i1 + i + k, j1 + j + k) for k in range(size))
            return
        for i, j in anchors:
            match(i1, i, j1, j)
            pairs.append((i, j))
            i1, j1 = i + 1, j + 1
        match(i1, i2, j1, j2)

    def unique_anchors(i1, i2, j1, j2):
        left, right = Counter(a[i1:i2]), Counter(b[j1:j2])
        where = {b[j]: j for j in range(j1, j2) if right[b[j]] == 1}
        found = [(i, where[a[i]]) for i in range(i1, i2)
                 if left[a[i]] == 1 and a[i] in where]
        # the longest run that is in order on both sides
        ends, tails, back = [], [], []
        for n, (_, j) in enumerate(found):
            at = bisect.bisect_left(tails, j)
            back.append(ends[at - 1] if at else None)
            if at == len(tails):
                tails.append(j)
                ends.append(n)
            else:
                tails[at], ends[at] = j, n
        chain, n = [], ends[-1] if ends else None
        while n is not None:
            chain.append(found[n])
            n = back[n]
        return chain[::-1]

    match(0, len(a), 0, len(b))
    pairs.sort()
    codes, i, j, k = [], 0, 0, 0
    pairs.append((len(a), len(b)))
    while k < len(pairs):
        x, y = pairs[k]
        if i < x or j < y:
            tag = ("replace" if i < x and j < y
                   else "delete" if i < x else "insert")
            codes.append((tag, i, x, j, y))
        size = 0
        while (k < len(pairs) - 1 and pairs[k] == (x + size, y + size)):
            size, k = size + 1, k + 1
        if size:
            codes.append(("equal", x, x + size, y, y + size))
            i, j = x + size, y + size
        else:
            break
    return codes


def columns(line):
    """How many character cells a line takes on screen (tabs, wide letters)."""
    line = line.expandtabs(8)
    if line.isascii():
        return len(line)
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1
               for ch in line)


def align_at(left, right, anchors, **options):
    """align(), but with chosen line pairs (left, right numbers) kept level."""
    a, b = split_lines(left), split_lines(right)
    rows, i0, j0 = [], 0, 0

    def piece(i1, j1):
        for kind, ln, x, rn, y in align("\n".join(a[i0:i1] + [""]),
                                        "\n".join(b[j0:j1] + [""]), **options):
            rows.append((kind, None if ln is None else ln + i0, x,
                         None if rn is None else rn + j0, y))
    for i, j in sorted(anchors):
        if i0 < i <= len(a) and j0 < j <= len(b):
            piece(i - 1, j - 1)
            pair = align(a[i - 1] + "\n", b[j - 1] + "\n", **options)
            kind = "same" if pair and pair[0][0] == "same" else "changed"
            rows.append((kind, i, a[i - 1], j, b[j - 1]))
            i0, j0 = i, j
    piece(len(a), len(b))
    return rows


def align(left, right, ignore_space=False, ignore_case=False, ignore=None):
    """Rows of (kind, left number, left line, right number, right line).

    kind is "same", "changed", "removed" (left only) or "added" (right only).
    A missing side has number None and an empty line.
    """
    def key(line):
        if ignore is not None:          # text that does not matter
            line = ignore.sub("", line)
        if ignore_space:
            line = re.sub(r"\s+", "", line)
        return line.casefold() if ignore_case else line

    a, b = split_lines(left), split_lines(right)
    rows = []
    for tag, i1, i2, j1, j2 in line_opcodes([key(s) for s in a],
                                            [key(s) for s in b]):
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

        tools = tk.Frame(top, bg=c["panel_alt"])
        tools.pack(fill=tk.X)

        def tool(text, command, kind="tool"):
            PillButton(tools, text, command, (app.ui_font, 9), c, kind,
                       "panel_alt", padx=9, pady=3).pack(side=tk.LEFT, padx=2,
                                                         pady=(0, 6))
        tool("Copy \u2192", lambda: self.merge(0))
        tool("\u2190 Copy", lambda: self.merge(1))
        tool("All \u2192", lambda: self.merge(0, True))
        tool("\u2190 All", lambda: self.merge(1, True))
        tool("Save Left", lambda: self.save_side(0))
        tool("Save Right", lambda: self.save_side(1))
        tool("Report...", self.report)
        tool("Sessions \u25be", self._sessions, "soft")
        tool("Folders...", app.compare_folders, "soft")
        tool("3-Way Merge...", app.merge_window, "soft")
        tool("Files by Type...", app.compare_chosen_files, "soft")
        options = tk.Frame(top, bg=c["panel"])
        options.pack(fill=tk.X, padx=8)
        self.only_differences = tk.BooleanVar(value=False)
        Check(options, "Differences only", self.only_differences, c,
              (app.ui_font, 9), command=self._filter,
              bg_key="panel").pack(side=tk.LEFT, padx=6)
        self.ignore_pattern = tk.StringVar()
        tk.Label(options, text="Ignore text like", bg=c["panel"],
                 fg=c["muted"], font=(app.ui_font, 9)).pack(side=tk.LEFT)
        pattern = tk.Entry(options, textvariable=self.ignore_pattern, width=14,
                           bg=c["panel"], fg=c["text"], relief=tk.SOLID, bd=1,
                           insertbackground=c["text"])
        pattern.pack(side=tk.LEFT, padx=4, pady=4)
        pattern.bind("<Return>", lambda e: self._option_changed())

        self.summary = tk.StringVar(
            value="Paste or open a text on each side, then press Compare.")
        tk.Label(top, textvariable=self.summary, bg=c["panel"], fg=c["muted"],
                 font=(app.ui_font, 10), anchor="w", padx=12, pady=4
                 ).pack(fill=tk.X)

        body = tk.Frame(top, bg=c["border"])
        body.pack(fill=tk.BOTH, expand=True)
        body.rowconfigure(1, weight=1)
        self.texts, self.numbers, self.names, self.hbars = [], [], [], []
        self.arrows = []
        self.paths, self.anchors, self._mark = [None, None], [], None
        for side, title in enumerate(("Left", "Right")):
            column = side * 3
            # each side has its copy arrows next to the middle
            number_at, text_at, arrow_at = ((0, 1, 2) if side == 0
                                            else (4, 5, 3))
            body.columnconfigure(text_at, weight=1, uniform="side")
            head = tk.Frame(body, bg=c["panel_alt"])
            head.grid(row=0, column=column, columnspan=3, sticky="we",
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
            number.grid(row=1, column=number_at, sticky="ns")
            text = tk.Text(body, width=20, bg=c["editor_bg"],
                           fg=c["editor_fg"], insertbackground=c["editor_fg"],
                           selectbackground=c["selection"],
                           selectforeground=c["text"], padx=8, undo=True,
                           **look)
            text.grid(row=1, column=text_at, sticky="nsew")
            arrow = tk.Text(body, width=2, bg=c["panel_alt"], fg=c["muted"],
                            takefocus=0, padx=3, cursor="hand2",
                            state=tk.DISABLED, **look)
            arrow.tag_configure("differs", foreground=c["accent"],
                                background=c["border"])
            arrow.grid(row=1, column=arrow_at, sticky="ns",
                       padx=(0, 1) if side == 0 else (1, 0))
            arrow.bind("<Button-1>", lambda e, s=side: self._arrow(e, s))
            for event in ("<B1-Motion>", "<Double-Button-1>"):
                arrow.bind(event, lambda e: "break")
            text.configure(yscrollcommand=lambda a, b, t=text:
                           self._scrolled(t, a, b))
            bar_x = SlimScrollbar(
                body, "horizontal",
                lambda *a, t=text: self._xview(t, *a), c, thick=14)
            bar_x.grid(row=2, column=column, columnspan=3, sticky="we")
            text.configure(xscrollcommand=lambda a, b, t=text, s=bar_x:
                           self._xscrolled(t, s, a, b))
            self._bind_editing(text, mod)
            for widget in (text, number, arrow):
                widget.bind("<MouseWheel>", self._wheel)
                widget.bind("<Button-4>", self._wheel)
                widget.bind("<Button-5>", self._wheel)
            self.texts.append(text)
            self.numbers.append(number)
            self.arrows.append(arrow)
        self.vbar = SlimScrollbar(body, "vertical", self._yview, c,
                                  thick=14)
        self.vbar.grid(row=1, column=6, sticky="ns")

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
        return self.texts + self.numbers + self.arrows

    def _gutters(self, side, numbers, present, differs=()):
        """Fill the line numbers and copy arrows beside one side."""
        sign = "\u2192" if side == 0 else "\u2190"
        for widget, value in ((self.numbers[side], numbers), (
                self.arrows[side],
                "\n".join(sign if p else "" for p in present))):
            widget.configure(state=tk.NORMAL)
            widget.delete("1.0", tk.END)
            widget.insert("1.0", value, "right" if widget in self.numbers
                          else ())
            widget.configure(state=tk.DISABLED)
        for line in differs:
            self.arrows[side].tag_add("differs", f"{line}.0", f"{line}.end")

    def _yview(self, *args):
        self.leader = self.texts[0]
        self.texts[0].yview(*args)

    def _scrolled(self, text, first, last):
        """Up and down: line numbers follow their text, and the side you are
        using takes the other along."""
        side = self.texts.index(text)
        number = self.numbers[side]
        number.yview_moveto(first)
        self.arrows[side].yview_moveto(first)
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
        self._gutters(side, "\n".join(map(str, range(1, count + 1))),
                      [True] * count)
        number.yview_moveto(text.yview()[0])
        self.arrows[side].yview_moveto(text.yview()[0])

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
        side = next(group.index(e.widget) for group in
                    (self.texts, self.numbers, self.arrows)
                    if e.widget in group)
        self.leader = self.texts[side]
        return self.app.glide.wheel(self.leader, e)

    # -- typing in either side ----------------------------------------------------
    def _bind_editing(self, text, mod):
        for event in ("<FocusIn>", "<ButtonPress>", "<KeyPress>",
                      "<Shift-MouseWheel>", "<<SideScroll>>"):
            text.bind(event, self._lead, add="+")
        # Linux sends the wheel as buttons 4 and 5: with Shift it goes sideways
        for button, step in ((4, -3), (5, 3)):
            text.bind(f"<Shift-Button-{button}>", self._lead, add="+")
        text.bind("<KeyPress>", self._leave_padding, add="+")
        text.bind("<ButtonRelease-1>", self._leave_padding, add="+")
        text.bind("<<Modified>>", self._typed)
        text.bind("<<Undo>>", self._undo)
        text.bind("<<Redo>>", lambda e: "break" if self.showing_result else None)
        text.bind(f"<{mod}-Return>", lambda e: (self.compare(), "break")[1])
        text.bind("<<Copy>>", lambda e: (self.copy(e.widget), "break")[1])
        text.bind("<<Cut>>", lambda e: (self.cut(e.widget), "break")[1])
        for button in (("<Button-2>", "<Button-3>", "<Control-Button-1>")
                       if sys.platform == "darwin" else ("<Button-3>",)):
            text.bind(button, self._menu)

    def chosen_text(self, text):
        """The selection as it really is: no filler rows or spaces."""
        ranges = text.tag_ranges("sel")
        if not ranges:
            return ""
        start, end = str(ranges[0]), str(ranges[1])
        first = int(start.split(".")[0])
        last = int(end.split(".")[0])
        out = []
        for n in range(first, last + 1):
            a = start if n == first else f"{n}.0"
            b = end if n == last else f"{n}.end"
            pad = text.tag_nextrange("pad", f"{n}.0", f"{n}.end")
            if pad and text.compare(b, ">", pad[0]):
                line = (text.get(a, pad[0])
                        if text.compare(a, "<", pad[0]) else "")
                if text.compare(b, ">", pad[1]):
                    line += text.get(pad[1], b)
            else:
                line = text.get(a, b)
            if line or "gap" not in text.tag_names(f"{n}.0"):
                out.append(line)
        return "\n".join(out)

    def copy(self, text):
        chosen = self.chosen_text(text)
        if chosen:
            self.top.clipboard_clear()
            self.top.clipboard_append(chosen)
            self.summary.set(f"Copied {len(chosen)} character(s).")

    def cut(self, text):
        self.copy(text)
        if text.tag_ranges("sel"):
            text.delete("sel.first", "sel.last")

    def copy_side(self, side):
        whole = self.current_texts()[side]
        self.top.clipboard_clear()
        self.top.clipboard_append(whole)
        self.summary.set(f"Copied the whole {('left', 'right')[side]} text.")

    def _menu(self, event):
        text = event.widget
        side = self.texts.index(text)
        self.leader = text
        text.focus_set()
        menu = tk.Menu(text, tearoff=0)
        menu.add_command(label="Cut", command=lambda: self.cut(text))
        menu.add_command(label="Copy", command=lambda: self.copy(text))
        menu.add_command(label="Paste",
                         command=lambda: text.event_generate("<<Paste>>"))
        menu.add_command(label="Select All",
                         command=lambda: text.tag_add("sel", "1.0", "end-1c"))
        menu.add_separator()
        row = int(text.index(f"@{event.x},{event.y}").split(".")[0])
        number = self.rows[row - 1][1 + side * 2] if (
            self.showing_result and row <= len(self.rows)) else None
        if number is not None:
            menu.add_command(label="Mark Line for Alignment",
                             command=lambda: self.mark_line(side, number))
            if self._mark and self._mark[0] != side:
                menu.add_command(
                    label=f"Align With Marked Line {self._mark[1]}",
                    command=lambda: self.align_lines(side, number))
        if self.anchors:
            menu.add_command(label="Clear Manual Alignment",
                             command=self.clear_alignment)
        menu.add_command(label="Copy This Whole Side",
                         command=lambda: self.copy_side(side))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    def mark_line(self, side, number):
        self._mark = (side, number)
        self.summary.set(f"Now right-click a line on the other side and "
                         "choose Align With Marked Line.")

    def align_lines(self, side, number):
        if not self._mark or self._mark[0] == side:
            return
        pair = [0, 0]
        pair[side], pair[self._mark[0]] = number, self._mark[1]
        # a new pair replaces any that would cross it
        self.anchors = [(i, j) for i, j in self.anchors
                        if (i - pair[0]) * (j - pair[1]) > 0] + [tuple(pair)]
        self._mark = None
        self._redraw(self.current_texts())

    def clear_alignment(self):
        self.anchors, self._mark = [], None
        self._redraw(self.current_texts())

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
    def set_side(self, side, text, name=None, compare=True):
        self.edit()
        widget = self.texts[side]
        widget.delete("1.0", tk.END)
        widget.insert("1.0", text)
        self.names[side].set(name or ("Left" if side == 0 else "Right"))
        self.paths[side], self.anchors, self._mark = None, [], None
        if compare and all(t.get("1.0", "end-1c") for t in self.texts):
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
            text, name = self.app.read_for_compare(path)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Compare", str(exc), parent=self.top)
            return
        self.set_side(side, text, name)
        self.paths[side] = path

    def use_tab(self, side):
        pane = self.app.active
        if pane is not None:
            self.set_side(side, pane.get_text(), pane.doc.title())

    def swap(self):
        self.edit()
        first, second = self.texts[0].get("1.0", "end-1c"), \
            self.texts[1].get("1.0", "end-1c")
        self.paths, self.anchors = self.paths[::-1], []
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
        self.paths, self.anchors, self._mark = [None, None], [], None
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
        try:
            ignore = (re.compile(self.ignore_pattern.get())
                      if self.ignore_pattern.get() else None)
        except re.error:
            ignore = None
        self.rows = align_at(
            *self.sources, self.anchors, ignore_space=self.ignore_space.get(),
            ignore_case=self.ignore_case.get(), ignore=ignore)
        self.blocks, self.block = difference_blocks(self.rows), -1
        for side, widget in enumerate(self.texts):
            widget.delete("1.0", tk.END)
            widget.insert("1.0", "\n".join(r[2 + side * 2] for r in self.rows))
            self._gutters(
                side, "\n".join(str(r[1 + side * 2] or "") for r in self.rows),
                [r[1 + side * 2] is not None for r in self.rows],
                [n for n, r in enumerate(self.rows, 1)
                 if r[0] != "same" and r[1 + side * 2] is not None])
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
        self._filter()

    def _filter(self):
        """Hide the matching rows when only differences are wanted."""
        for widget in self._all():
            widget.tag_delete("hidden")
        if not (self.showing_result and self.only_differences.get()):
            return
        for widget in self._all():
            widget.tag_configure("hidden", elide=True)
            for line, row in enumerate(self.rows, 1):
                if row[0] == "same":
                    widget.tag_add("hidden", f"{line}.0", f"{line + 1}.0")

    # -- merging ---------------------------------------------------------------
    def merge(self, source, everything=False):
        """Copy the current difference, or all of them, to the other side."""
        if not self.showing_result:
            self.compare()
        else:
            here = self.block
            self.refresh()
            self.block = here if here < len(self.blocks) else -1
        if not self.blocks:
            return
        target = 1 - source
        if everything:
            chosen = {i for i, row in enumerate(self.rows) if row[0] != "same"}
        else:
            at = self.blocks[self.block if self.block >= 0 else 0]
            chosen = set()
            while at < len(self.rows) and self.rows[at][0] != "same":
                chosen.add(at)
                at += 1
        text = self._merged(source, chosen, everything)
        keep = self.block
        self.history.append(list(self.sources))
        texts = list(self.sources)
        texts[target] = text
        self.sources = texts
        self._render()
        if self.blocks:
            self.block = max(-1, min(keep, len(self.blocks)) - 1)
            self.step(1)

    def _merged(self, source, chosen, everything=False):
        """The other side's text with the chosen rows taken from source."""
        target = 1 - source
        lines = []
        for i, row in enumerate(self.rows):
            side = source if i in chosen else target
            if row[1 + side * 2] is not None:
                lines.append(row[2 + side * 2])
        text = "\n".join(lines)
        ends = self.sources[source if everything else target].endswith("\n")
        return text + "\n" if lines and ends else text

    def _arrow(self, event, side):
        arrow = self.arrows[side]
        index = arrow.index(f"@{event.x},{event.y}")
        box = arrow.dlineinfo(index)
        if box and box[1] <= event.y < box[1] + box[3]:
            self.copy_line(side, int(index.split(".")[0]))
        return "break"

    def copy_line(self, source, row):
        """Put the one line shown on this row onto the other side."""
        top = self.texts[0].index("@0,0")   # a line, not a fraction: exact
        if self.showing_result:
            real = [n for n, _line in self._lines(source)]
            if row not in real:
                return
            number = real.index(row) + 1
            if self._job:                   # typed, not yet lined up again
                self.refresh()
        else:
            number = row
            self.compare()
        at = next((i for i, r in enumerate(self.rows)
                   if r[1 + source * 2] == number), None)
        if at is None:
            return
        target = 1 - source
        entry = self.rows[at]
        if entry[1 + target * 2] is not None and entry[2] == entry[4]:
            self.summary.set("That line is already the same on both sides.")
            return
        texts = list(self.sources)
        texts[target] = self._merged(source, {at})
        self.history.append(list(self.sources))
        self._redraw(texts)
        for widget in self._all():          # stay where you clicked
            widget.yview(top)
        self.summary.set(
            f"Copied line {number} to the {('left', 'right')[target]}. "
            "Ctrl+Z in either side undoes it.")

    def save_side(self, side, path=None):
        text = self.current_texts()[side]
        path = path or filedialog.asksaveasfilename(
            parent=self.top, initialfile=self.names[side].get().rstrip(" *"))
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        except OSError as exc:
            messagebox.showerror("Compare", str(exc), parent=self.top)
            return
        self.summary.set(f"Saved {path}")

    def report(self, path=None):
        """A side-by-side web page, or a .diff / .patch file."""
        texts = self.current_texts()
        names = [n.get() for n in self.names]
        path = path or filedialog.asksaveasfilename(
            parent=self.top, defaultextension=".html",
            filetypes=[("Web page", "*.html"), ("Patch", "*.diff")])
        if not path:
            return
        a, b = split_lines(texts[0]), split_lines(texts[1])
        if str(path).lower().endswith((".diff", ".patch")):
            out = "\n".join(difflib.unified_diff(a, b, *names,
                                                 lineterm="")) + "\n"
        else:
            out = "<!doctype html><meta charset=utf-8>" + difflib.HtmlDiff(
                wrapcolumn=90).make_file(a, b, *names)
        try:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(out)
        except OSError as exc:
            messagebox.showerror("Compare", str(exc), parent=self.top)
            return
        self.summary.set(f"Saved {path}")

    def _sessions(self):
        self.app.session_menu(
            self.top, lambda: {"kind": "files", "paths": list(self.paths)}
            if all(self.paths) else None)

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
    def compare_folders(self, left="", right=""):
        return FolderCompareWindow(self, left, right)

    def merge_window(self):
        return MergeWindow(self)

    def folder_merge_window(self):
        return FolderMergeWindow(self)

    def read_for_compare(self, path):
        """(text, side name): documents and media are turned into text."""
        name = Path(path).name
        if Path(path).suffix.lower() in DOCUMENTS:
            # named .txt so that saving a side never overwrites the document
            return extract_text(path), name + ".txt"
        return self.read_text_file(path), name

    def compare_sessions(self):
        return self.config.setdefault("compare_sessions", {})

    def save_compare_session(self, name, session):
        self.compare_sessions()[name] = session
        self.save_config_now()

    def open_compare_session(self, name):
        session = self.compare_sessions().get(name)
        if not session:
            return None
        missing = [p for p in session["paths"] if not os.path.exists(p)]
        if missing:
            messagebox.showwarning("Compare", f"Not found: {missing[0]}")
            return None
        if session["kind"] == "folder":
            window = self.compare_folders(*session["paths"])
            return window
        return self.compare_paths(*session["paths"])

    def session_menu(self, parent, describe):
        """Save this compare under a name, or reopen a saved one."""
        def save():
            session = describe()
            if session is None:
                messagebox.showinfo(
                    "Compare", "Open both sides from files or folders first.",
                    parent=parent)
                return
            name = simpledialog.askstring("Save Compare", "Name:",
                                          parent=parent)
            if name and name.strip():
                self.save_compare_session(name.strip(), session)
        menu = tk.Menu(parent, tearoff=0)
        menu.add_command(label="Save This Compare...", command=save)
        names = sorted(self.compare_sessions())
        if names:
            menu.add_separator()
            for name in names:
                menu.add_command(
                    label=name,
                    command=lambda n=name: self.open_compare_session(n))
            remove = tk.Menu(menu, tearoff=0)
            for name in names:
                remove.add_command(label=name, command=lambda n=name: (
                    self.compare_sessions().pop(n, None),
                    self.save_config_now()))
            menu.add_separator()
            menu.add_cascade(label="Forget", menu=remove)
        menu.tk_popup(parent.winfo_pointerx(), parent.winfo_pointery())

    def compare_chosen_files(self):
        """Pick two files; the kind of compare follows the file type."""
        chosen = []
        for side in ("first", "second"):
            path = filedialog.askopenfilename(title=f"Choose the {side} file")
            if not path:
                return
            chosen.append(path)
        self.compare_paths(*chosen)

    def compare_paths(self, left, right):
        """Open the fitting compare window for two files (None = missing)."""
        paths = (left, right)
        names = [Path(p).name if p else "(missing)" for p in paths]
        kinds = {Path(p).suffix.lower() for p in paths if p}
        if any(p and os.path.isdir(p) for p in paths):
            return self.compare_folders(left or "", right or "")
        try:
            if kinds <= PICTURES and left and right:
                return PictureCompareWindow(self, left, right)
            if kinds & DOCUMENTS:
                return self._text_window(
                    paths, [self.read_for_compare(p) if p else ("", "(missing)")
                            for p in paths])
            heads = []
            for p in paths:
                if p:
                    with open(p, "rb") as f:
                        heads.append(f.read(8192))
            binary = any(b"\0" in h and not h.startswith(
                (b"\xff\xfe", b"\xfe\xff")) for h in heads)
            if binary or any(p and os.path.getsize(p) > 5_000_000
                             for p in paths):
                return HexCompareWindow(self, left, right)
            texts = [self.read_text_file(p) if p else "" for p in paths]
            if kinds <= TABLES and left and right:
                return TableCompareWindow(
                    self, read_table(texts[0], left),
                    read_table(texts[1], right), names)
        except (OSError, tk.TclError, ValueError) as exc:
            messagebox.showerror("Compare", str(exc))
            return None
        return self._text_window(paths, list(zip(texts, names)))

    def _text_window(self, paths, sides):
        window = self.show_compare(prefill=False)
        window.clear()
        for side, (text, name) in enumerate(sides):
            window.set_side(side, text, name, compare=False)
        window.paths = list(paths)
        window.compare()
        return window

    def show_compare(self, prefill=True):
        window = getattr(self, "compare_window", None)
        if window is None or not window.top.winfo_exists():
            window = self.compare_window = CompareWindow(self)
            pane = self.active
            if (prefill and pane is not None
                    and not getattr(pane, "large", False)
                    and pane.get_text().strip()):
                window.use_tab(0)       # start with the text being worked on
                window.texts[1].focus_set()
        window.top.deiconify()
        window.top.lift()
        return window

"""Column (rectangular) editing.

Alt+drag or Alt+Shift+arrows selects a block; typing, deleting, copying and
pasting then apply to every line of it. Alt+C opens the column editor, which
writes text or a number sequence down the block.
ColumnFeatures is mixed into the main application class.
"""
import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox

SHIFT = 0x1
# macOS: Command (0x8) acts as Ctrl, and Option is 0x10
CTRL = 0xC if sys.platform == "darwin" else 0x4
ALT = {"win32": 0x20000, "darwin": 0x10}.get(sys.platform, 0x8)
ALT_NAME = "Option" if sys.platform == "darwin" else "Alt"
MODIFIERS = {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
             "Meta_L", "Meta_R", "Super_L", "Super_R", "Caps_Lock",
             "Num_Lock", "ISO_Level3_Shift"}


def number_column(start, step, count, zeros=False):
    values = [start + step * i for i in range(count)]
    width = max(len(str(abs(v))) for v in values) if zeros else 0
    return [("-" if v < 0 else "") + str(abs(v)).zfill(width) for v in values]


class ColumnFeatures:
    def setup_column(self):
        bind = self.root.bind_class
        tag = "IntPadColumn"
        bind(tag, "<KeyPress>", self._column_key)
        bind(tag, "<ButtonPress-1>",
             lambda e: self.clear_column(e.widget.pane))
        bind(tag, f"<{ALT_NAME}-ButtonPress-1>", self._column_press)
        bind(tag, f"<{ALT_NAME}-B1-Motion>", self._column_drag)
        for key, step in (("Up", (-1, 0)), ("Down", (1, 0)),
                          ("Left", (0, -1)), ("Right", (0, 1))):
            bind(tag, f"<{ALT_NAME}-Shift-{key}>",
                 lambda e, s=step: self._column_extend(e.widget.pane, *s))
        bind(tag, "<<Copy>>", lambda e: self._column_clip(e.widget.pane))
        bind(tag, "<<Cut>>", lambda e: self._column_clip(e.widget.pane, True))
        bind(tag, "<<Paste>>", lambda e: self._column_paste(e.widget.pane))

    # -- the selected block ------------------------------------------------
    def _column_at(self, text, x, y):
        line = int(text.index(f"@{x},{y}").split(".")[0])
        end = text.bbox(f"{line}.end")
        if end and x > end[0]:          # past the end of a short line
            width = tkfont.Font(font=text.cget("font")).measure("0")
            length = len(text.get(f"{line}.0", f"{line}.end"))
            return line, length + round((x - end[0]) / max(width, 1))
        return line, int(text.index(f"@{x},{y}").split(".")[1])

    def _column_press(self, e):
        pane = e.widget.pane
        self.clear_column(pane)
        line, col = self._column_at(e.widget, e.x, e.y)
        pane.column = [line, col, line, col]
        e.widget.focus_set()
        e.widget.tag_remove("sel", "1.0", "end")
        e.widget.mark_set("insert", f"{line}.{col}")
        self.draw_column(pane)
        return "break"

    def _column_drag(self, e):
        pane = e.widget.pane
        if pane.column:
            pane.column[2:] = self._column_at(e.widget, e.x, e.y)
            e.widget.see(f"{pane.column[2]}.{pane.column[3]}")
            self.draw_column(pane)
        return "break"

    def _column_extend(self, pane, lines, cols):
        text = pane.text
        if not pane.column:
            line, col = (int(v) for v in text.index("insert").split("."))
            pane.column = [line, col, line, col]
        total = int(text.index("end-1c").split(".")[0])
        pane.column[2] = min(total, max(1, pane.column[2] + lines))
        pane.column[3] = max(0, pane.column[3] + cols)
        text.tag_remove("sel", "1.0", "end")
        text.see(f"{pane.column[2]}.{pane.column[3]}")
        self.draw_column(pane)
        return "break"

    def _block(self, pane):
        a, b, c, d = pane.column
        return min(a, c), max(a, c), min(b, d), max(b, d)

    def clear_column(self, pane):
        if pane is None:
            return
        pane.column = None
        pane.text.tag_remove("column", "1.0", "end")
        for caret in pane.carets:
            caret.destroy()
        pane.carets = []

    def draw_column(self, pane):
        text = pane.text
        text.tag_remove("column", "1.0", "end")
        for caret in pane.carets:
            caret.destroy()
        pane.carets = []
        if not pane.column:
            return
        top, bottom, left, right = self._block(pane)
        text.update_idletasks()
        width = tkfont.Font(font=text.cget("font")).measure("0")
        for line in range(top, bottom + 1):
            if right > left:
                length = len(text.get(f"{line}.0", f"{line}.end"))
                if length > left:
                    text.tag_add("column", f"{line}.{left}",
                                 f"{line}.{min(right, length)}")
                continue
            # zero width: draw a caret on every line, short ones included
            length = len(text.get(f"{line}.0", f"{line}.end"))
            box = text.bbox(f"{line}.{min(left, length)}")
            if box:
                x = box[0] + max(0, left - length) * width
                caret = tk.Frame(text, width=2, bg=self.colors()["accent"])
                caret.place(x=x, y=box[1], height=box[3])
                pane.carets.append(caret)
        text.tag_raise("column")

    # -- editing -----------------------------------------------------------
    def column_write(self, pane, values, left=None, right=None):
        """Replace the block's columns on each line with values[i]."""
        text = pane.text
        top, bottom, l0, r0 = self._block(pane)
        left = l0 if left is None else left
        right = r0 if right is None else right
        total = int(text.index("end-1c").split(".")[0])
        text.edit_separator()
        text.configure(autoseparators=False)
        for i, value in enumerate(values):
            line = top + i
            if line > total:
                text.insert("end-1c", "\n")
                total += 1
            length = len(text.get(f"{line}.0", f"{line}.end"))
            if length < left:
                if not value:
                    continue
                text.insert(f"{line}.end", " " * (left - length))
                length = left
            if right > left and length > left:
                text.delete(f"{line}.{left}", f"{line}.{min(right, length)}")
            if value:
                text.insert(f"{line}.{left}", value)
        text.configure(autoseparators=True)
        text.edit_separator()

    def _column_type(self, pane, value):
        top, bottom, left, _right = self._block(pane)
        self.column_write(pane, [value] * (bottom - top + 1))
        pane.column = [top, left + len(value), bottom, left + len(value)]
        pane.text.mark_set("insert", f"{bottom}.{left + len(value)}")
        self.draw_column(pane)

    def _column_erase(self, pane, forward):
        top, bottom, left, right = self._block(pane)
        if right == left:
            if not forward and left == 0:
                return
            left, right = (left, left + 1) if forward else (left - 1, left)
        self.column_write(pane, [""] * (bottom - top + 1), left, right)
        pane.column = [top, left, bottom, left]
        pane.text.mark_set("insert", f"{bottom}.{left}")
        self.draw_column(pane)

    def _column_clip(self, pane, cut=False):
        if not pane.column:
            return None
        top, bottom, left, right = self._block(pane)
        if right == left:
            return "break"
        rows = [pane.line_text(n)[left:right] for n in range(top, bottom + 1)]
        self.root.clipboard_clear()
        self.root.clipboard_append("\n".join(rows))
        self.status(f"Copied a block of {len(rows)} line(s)")
        if cut:
            self._column_erase(pane, True)
        return "break"

    def _column_paste(self, pane):
        if not pane.column:
            return None
        try:
            rows = self.root.clipboard_get().rstrip("\n").split("\n")
        except tk.TclError:
            return "break"
        if len(rows) == 1:
            self._column_type(pane, rows[0])
        else:
            top, _bottom, left, right = self._block(pane)
            wanted = pane.column[2] - pane.column[0]
            if len(rows) > abs(wanted) + 1:
                pane.column = [top, left, top + len(rows) - 1, right]
            self.column_write(pane, rows)
            self.clear_column(pane)
        return "break"

    def _column_key(self, e):
        pane = e.widget.pane
        if not pane.column or e.keysym in MODIFIERS:
            return None
        ctrl, alt = bool(e.state & CTRL), bool(e.state & ALT)
        key = e.keysym.lower()
        if key == "escape":
            self.clear_column(pane)
        elif key == "backspace":
            self._column_erase(pane, False)
        elif key == "delete":
            self._column_erase(pane, True)
        elif ctrl and not alt and key == "c":
            self._column_clip(pane)
        elif ctrl and not alt and key == "x":
            self._column_clip(pane, True)
        elif ctrl and not alt and key == "v":
            self._column_paste(pane)
        elif key == "tab":
            self._column_type(pane, "\t")
        elif e.char and e.char.isprintable() and ((ctrl and alt) or not ctrl):
            self._column_type(pane, e.char)
        elif alt and key == "c":
            return None                 # the column editor keeps the block
        else:
            self.clear_column(pane)
            return None
        return "break"

    # -- column editor -----------------------------------------------------
    def column_editor(self):
        pane = self.active
        if pane is None:
            return
        if not pane.column:
            # use the selected lines, at the column where the selection starts
            sel = pane.text.tag_ranges("sel")
            start = str(sel[0]) if sel else pane.text.index("insert")
            first, last = self._selected_lines(pane.text)
            col = int(start.split(".")[1])
            pane.column = [first, col, last, col]
            pane.text.tag_remove("sel", "1.0", "end")
            self.draw_column(pane)
        c = self.colors()
        win = tk.Toplevel(self.root, bg=c["panel"], padx=18, pady=14)
        win.title("Column Editor")
        win.resizable(False, False)
        win.transient(self.root)
        mode = tk.StringVar(value="text")
        value = tk.StringVar()
        start, step = tk.StringVar(value="1"), tk.StringVar(value="1")
        zeros = tk.BooleanVar(value=False)
        look = dict(bg=c["panel"], fg=c["text"], font=(self.ui_font, 10))
        radio = dict(look, selectcolor=c["panel_alt"],
                     activebackground=c["panel"], activeforeground=c["text"])
        tk.Radiobutton(win, text="Text", variable=mode, value="text",
                       **radio).grid(row=0, column=0, sticky="w")
        entry = tk.Entry(win, textvariable=value, width=24)
        entry.grid(row=0, column=1, columnspan=3, sticky="we", pady=3)
        tk.Radiobutton(win, text="Numbers", variable=mode, value="number",
                       **radio).grid(row=1, column=0, sticky="w")
        for i, (label, var) in enumerate((("Start", start), ("Step", step))):
            tk.Label(win, text=label, **look).grid(row=1 + i, column=1,
                                                   sticky="e", padx=4)
            tk.Entry(win, textvariable=var, width=10).grid(
                row=1 + i, column=2, sticky="w", pady=3)
        tk.Checkbutton(win, text="Leading zeros", variable=zeros,
                       **radio).grid(row=3, column=1, columnspan=2, sticky="w")

        def apply(_e=None):
            if not pane.column:
                win.destroy()
                return
            top, bottom, _l, _r = self._block(pane)
            count = bottom - top + 1
            if mode.get() == "text":
                values = [value.get()] * count
            else:
                try:
                    values = number_column(int(start.get()), int(step.get()),
                                           count, zeros.get())
                except ValueError:
                    messagebox.showerror("Column Editor",
                                         "Start and step must be whole numbers.",
                                         parent=win)
                    return
            self.column_write(pane, values)
            self.clear_column(pane)
            win.destroy()

        buttons = tk.Frame(win, bg=c["panel"])
        buttons.grid(row=4, column=0, columnspan=4, sticky="e", pady=(10, 0))
        tk.Button(buttons, text="Cancel", width=9,
                  command=win.destroy).pack(side=tk.RIGHT)
        tk.Button(buttons, text="Insert", width=9,
                  command=apply).pack(side=tk.RIGHT, padx=6)
        win.bind("<Return>", apply)
        win.bind("<Escape>", lambda e: win.destroy())
        entry.focus_set()
        self.column_dialog = (win, mode, value, start, step, zeros, apply)

    def column_shortcuts(self):
        return {f"<{ALT_NAME}-c>": self.column_editor}

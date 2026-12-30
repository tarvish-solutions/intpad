"""Themed check boxes, radio buttons and small dialogs.

The system's own controls look different on every platform and ignore the
app's colours (macOS most of all), so these are drawn on canvases.
"""
import tkinter as tk
from tkinter import font as tkfont

from intpad_ui import HAND, PillButton, button_look, surface


class Check(tk.Canvas):
    """A check box, or with `value` given, a radio button."""

    def __init__(self, parent, text, variable, colors, font, command=None,
                 bg_key="panel", value=None):
        self.c, self.bg_key, self.text = colors, bg_key, text
        self.variable, self.value, self.command = variable, value, command
        self._font = tkfont.Font(family=font[0], size=font[1])
        height = max(20, self._font.metrics("linespace") + 4)
        super().__init__(parent, width=self._font.measure(text) + 28,
                         height=height, highlightthickness=0, bd=0,
                         bg=colors[bg_key], cursor=HAND, takefocus=1)
        self._h = height
        self.bind("<Button-1>", self.toggle)
        self.bind("<space>", self.toggle)
        self.bind("<FocusIn>", lambda e: self.draw())
        self.bind("<FocusOut>", lambda e: self.draw())
        trace = variable.trace_add("write", lambda *a: self.draw())
        self.bind("<Destroy>",
                  lambda e: variable.trace_remove("write", trace))
        self.draw()

    def checked(self):
        current = self.variable.get()
        return current == self.value if self.value is not None else bool(current)

    def toggle(self, _event=None):
        self.variable.set(self.value if self.value is not None
                          else not self.variable.get())
        if self.command:
            self.command()

    def recolor(self, colors):
        self.c = colors
        self.configure(bg=colors[self.bg_key])
        self.draw()

    def draw(self):
        c, mid = self.c, self._h / 2
        self.delete("all")
        on = self.checked()
        radio = self.value is not None
        bg = c[self.bg_key]
        face, _fg = button_look(c, "accent" if on else "soft", "normal", bg)
        top, bottom, edge, shadow, gloss = face
        if not on:
            edge = c["control"]
        if self.focus_get() is self:
            edge = c["accent"]
        ink, marks = c["accent_text"], ()
        if on and radio:
            marks = ((10, 9.5, 10, 9.5, 7, ink),)
        elif on:
            marks = ((5.5, 9.8, 8.6, 12.8, 2, ink),
                     (8.6, 12.8, 14.6, 6.4, 2, ink))
        self._box = surface(self, 20, 21, 9 if radio else 5, top, bottom, edge,
                            bg, shadow, gloss, marks)
        self.create_image(0, int(mid - 10), image=self._box, anchor="nw")
        self.create_text(24, mid, text=self.text, anchor="w", fill=c["text"],
                         font=self._font)


def entry(parent, variable, colors, font, width=24):
    """A flat text field with a thin border and an accent focus ring."""
    return tk.Entry(parent, textvariable=variable, width=width, font=font,
                    relief=tk.FLAT, bd=6, bg=colors["panel"],
                    fg=colors["text"], insertbackground=colors["accent"],
                    selectbackground=colors["selection"],
                    selectforeground=colors["text"], highlightthickness=1,
                    highlightbackground=colors["control"],
                    highlightcolor=colors["accent"])


def ask_text(app, title, prompt, initial="", parent=None):
    """A themed one-line question. Returns the answer, or None if cancelled."""
    c, parent = app.colors(), parent or app.root
    win = tk.Toplevel(parent, bg=c["panel"], padx=20, pady=16)
    win.title(title)
    win.resizable(False, False)
    win.transient(parent)
    tk.Label(win, text=prompt, bg=c["panel"], fg=c["text"],
             font=(app.ui_font, 11)).pack(anchor="w", pady=(0, 8))
    value, answer = tk.StringVar(value=initial), []
    field = entry(win, value, c, (app.ui_font, 11), width=34)
    field.pack(fill=tk.X)

    def accept(_event=None):
        answer.append(value.get())
        win.destroy()

    row = tk.Frame(win, bg=c["panel"])
    row.pack(fill=tk.X, pady=(14, 0))
    for text, command, kind in (("OK", accept, "accent"),
                                ("Cancel", win.destroy, "soft")):
        PillButton(row, text, command, (app.ui_font, 10), c, kind, "panel",
                   padx=20, pady=6).pack(side=tk.RIGHT, padx=(8, 0))
    win.bind("<Return>", accept)
    win.bind("<Escape>", lambda e: win.destroy())
    win.geometry(f"+{parent.winfo_rootx() + 160}+{parent.winfo_rooty() + 140}")
    field.focus_set()
    field.select_range(0, tk.END)
    try:
        win.grab_set()
    except tk.TclError:
        pass                    # another window holds the grab
    win.wait_window()
    return answer[0] if answer else None


def ask_number(app, title, prompt, low, high):
    """ask_text for a whole number between low and high."""
    note, text = "", ""
    while True:
        text = ask_text(app, title, prompt + note, text)
        if text is None:
            return None
        try:
            number = int(text.strip())
        except ValueError:
            number = None
        if number is not None and low <= number <= high:
            return number
        note = f"\nPlease enter a whole number from {low} to {high}."

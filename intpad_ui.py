"""Premium UI pieces for IntPad++: rounded pill buttons and the History dialog."""
import difflib
import math
import re
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
from functools import lru_cache
from tkinter import messagebox as _native_box

HAND = "pointinghand" if sys.platform == "darwin" else "hand2"


# Tk smooths canvas curves differently on every platform (and not at all on
# Windows and Linux), so every rounded shape is painted as a smoothed image.
# That makes Mac, Windows and Linux look the same.
@lru_cache(maxsize=512)
def _corner(r, bw, fill, outline, bg):
    """Pixel rows of an anti-aliased top-left corner of radius r."""
    n = 4                                     # n x n samples per pixel

    def rgb(h):
        return [int(h[i:i + 2], 16) for i in (1, 3, 5)]
    cols = [rgb(bg), rgb(outline), rgb(fill)]
    rows = []
    for y in range(r):
        row = []
        for x in range(r):
            hits = [0, 0, 0]
            for sy in range(n):
                for sx in range(n):
                    d = math.hypot(r - x - (sx + .5) / n, r - y - (sy + .5) / n)
                    hits[0 if d > r else 1 if d > r - bw else 2] += 1
            row.append("#%02x%02x%02x" % tuple(
                round(sum(hits[k] * cols[k][i] for k in range(3)) / (n * n))
                for i in range(3)))
        rows.append(row)
    return rows


def round_rect(cv, x1, y1, x2, y2, r, fill, outline, bg, width=1, tags=()):
    """Draw a rounded rectangle on canvas cv, which sits on colour bg."""
    x1, y1, x2, y2 = (int(round(v)) for v in (x1, y1, x2, y2))
    w, h = max(1, x2 - x1), max(1, y2 - y1)
    r = max(0, min(int(round(r)), w // 2, h // 2))

    def hexed(color):                         # accept named colours too
        return "#%02x%02x%02x" % tuple(v >> 8 for v in cv.winfo_rgb(color))
    fill, outline, bg = hexed(fill), hexed(outline), hexed(bg)
    img = tk.PhotoImage(master=cv, width=w, height=h)
    img.put(outline, to=(0, 0, w, h))
    if w > 2 * width and h > 2 * width:
        img.put(fill, to=(width, width, w - width, h - width))
    if r:
        rows = _corner(r, width, fill, outline, bg)
        for flip_x in (False, True):
            for flip_y in (False, True):
                data = " ".join(
                    "{%s}" % " ".join(row[::-1] if flip_x else row)
                    for row in (rows[::-1] if flip_y else rows))
                img.put(data, to=(w - r if flip_x else 0, h - r if flip_y else 0))
    item = cv.create_image(x1, y1, image=img, anchor="nw", tags=tags)
    # Tk forgets an image nobody holds: keep those still on the canvas.
    keep = {k: v for k, v in getattr(cv, "_images", {}).items() if cv.type(k)}
    keep[item] = img
    cv._images = keep
    return item


def _mix(a, b, t):
    """Blend hex color a toward b by t (0..1)."""
    def rgb(h):
        h = h.lstrip("#")
        return [int(h[i:i + 2], 16) for i in (0, 2, 4)]
    ra, rb = rgb(a), rgb(b)
    return "#%02x%02x%02x" % tuple(int(x + (y - x) * t) for x, y in zip(ra, rb))


WHITE, BLACK = "#ffffff", "#000000"


def ui_scale(widget):
    """How much larger than 96 dpi the screen draws."""
    return max(1.0, widget.winfo_fpixels("1i") / 96)


def text_lift(widget, font):
    """How far above its line box's middle a label's capitals look centred.

    Tk centres the whole line box, but most fonts leave more room above the
    capitals than below the baseline, so centred labels look low.
    """
    size = font.actual("size")
    em = -size if size < 0 else widget.winfo_fpixels(f"{size}p")
    ascent, line = font.metrics("ascent"), font.metrics("linespace")
    return round(ascent - .36 * em - line / 2)


def surface(cv, w, h, radius, top, bottom, edge, bg, shadow=0.0, gloss=0.0,
            strokes=()):
    """A smooth raised surface as an image: the face of every button.

    A rounded rectangle one pixel inside w x h with a top-to-bottom gradient, a
    1px edge, a light line under its top edge (gloss) and a soft shadow below.
    strokes adds round-ended lines, (x1, y1, x2, y2, width, colour).
    """
    key = (w, h, radius, top, bottom, edge, bg, shadow, gloss, strokes)
    root = cv._root()
    cache = getattr(root, "_surfaces", None)
    if cache is None or len(cache) > 800:
        cache = root._surfaces = {}
    if key in cache:
        return cache[key]

    def rgb(color):
        return [v >> 8 for v in cv.winfo_rgb(color)]

    def mix(a, b, t):
        return [x + (y - x) * t for x, y in zip(a, b)]

    def clamp(v):
        return 0.0 if v < 0 else 1.0 if v > 1 else v

    ctop, cbottom, cedge, cbg = rgb(top), rgb(bottom), rgb(edge), rgb(bg)
    white, black = rgb(WHITE), rgb(BLACK)
    lines = [(s[:5], rgb(s[5])) for s in strokes]
    x1, y1, x2, y2 = 1, 1, w - 1, h - 2
    r = max(0.0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))

    def outside(x, y):
        """Distance from the rounded rectangle; negative means inside."""
        qx = abs(x - (x1 + x2) / 2) - (x2 - x1) / 2 + r
        qy = abs(y - (y1 + y2) / 2) - (y2 - y1) / 2 + r
        return (math.hypot(max(qx, 0), max(qy, 0))
                + min(max(qx, qy), 0) - r)

    def pixel(px, py):
        x, y = px + .5, py + .5
        color = cbg
        d = outside(x, y)
        if shadow:
            soft = clamp(1 - (outside(x, y - 1.2) + .8) / 2.4)
            color = mix(color, black, shadow * soft)
        cover = clamp(.5 - d)
        if cover:
            face = mix(ctop, cbottom, clamp((y - y1) / max(1, y2 - y1)))
            if gloss and outside(x, y - 1) > -1:
                face = mix(face, white, gloss)
            face = mix(face, cedge, clamp(d + 1.5))
            color = mix(color, face, cover)
        for (ax, ay, bx, by, width), ink in lines:
            dx, dy = bx - ax, by - ay
            t = clamp(((x - ax) * dx + (y - ay) * dy) / ((dx * dx + dy * dy) or 1))
            near = math.hypot(x - ax - t * dx, y - ay - t * dy) - width / 2
            color = mix(color, ink, clamp(.5 - near))
        return "#%02x%02x%02x" % tuple(round(v) for v in color)

    rows = []
    # Without strokes both ends mirror each other and the middle is one colour
    # per row, so only the left corner needs working out.
    edge_cols = int(r) + 3
    for py in range(h):
        if lines or w <= 2 * edge_cols + 1:
            row = [pixel(px, py) for px in range(w)]
        else:
            left = [pixel(px, py) for px in range(edge_cols)]
            middle = [pixel(edge_cols, py)] * (w - 2 * edge_cols)
            row = left + middle + left[::-1]
        rows.append("{%s}" % " ".join(row))
    img = tk.PhotoImage(master=cv, width=w, height=h)
    img.put(" ".join(rows))
    cache[key] = img
    return img


def button_look(c, kind, state, bg):
    """Colours of a button: (face, text colour). face is None when flat.

    face holds the surface() arguments top, bottom, edge, shadow and gloss.
    """
    """Light and neutral: plain words, or a white key with a fine border."""
    dark = sum(int(c["bg"][i:i + 2], 16) for i in (1, 3, 5)) < 384
    def flat(fill, edge=None):
        return (fill, fill, edge or fill, 0.0, 0.0)
    pressed = _mix(c["soft"], c["text"], .07)
    if kind in ("accent", "chip"):      # the main button, or one switched on
        face = _mix(c["panel"], WHITE, .08) if dark else c["panel"]
        fill = {"normal": face, "hover": c["soft"], "press": pressed}[state]
        edge = _mix(c["border"], c["text"], .09)
        shadow = 0.0 if state == "press" else (.30 if dark else .09)
        return (fill, fill, edge, shadow, 0.0), c["text"]
    if kind in ("ghost", "tool"):           # plain words until you point
        if state == "normal":
            return None, c["muted"] if kind == "ghost" else c["text"]
        return flat(c["soft"] if state == "hover" else pressed), c["text"]
    fill = {"normal": c["panel"], "hover": c["soft"], "press": pressed}[state]
    edge = _mix(c["border"], c["text"], .06)
    return flat(fill, edge), c["text"]


class PillButton(tk.Canvas):
    """The app's button: a smooth, softly raised rounded rectangle.

    kind: 'accent' (primary), 'soft' and 'tool' (secondary), 'ghost' (flat
    until hovered), 'chip' (a small tag). anchor='w' left-aligns the text for
    full-width rows.
    """

    def __init__(self, parent, text, command, font, colors, kind="tool",
                 bg_key="panel_alt", padx=14, pady=6, anchor="center",
                 icon=None):
        self.icon, self._icon_size = icon, 0
        self._font = tkfont.Font(family=font[0], size=font[1],
                                 weight=font[2] if len(font) > 2 else "normal")
        self._bold = tkfont.Font(family=font[0], size=font[1], weight="bold")
        self._padx, self._anchor = padx, anchor
        self.text, self.command, self.kind = text, command, kind
        self.bg_key, self.c = bg_key, colors
        self.state = "normal"
        h = self._font.metrics("linespace") + 2 * pady + 3
        if icon:
            self._icon_size = self._font.metrics("linespace")
        w = self._natural(text, h)
        super().__init__(parent, width=w, height=h, highlightthickness=0,
                         bd=0, bg=colors[bg_key], cursor=HAND)
        self.bind("<Enter>", lambda e: self._set("hover"))
        self.bind("<Leave>", lambda e: self._set("normal"))
        self.bind("<ButtonPress-1>", lambda e: self._set("press"))
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Configure>", self._resized)
        self._pw, self._ph = w, h
        self.draw()

    def _natural(self, text, height):
        widest = max(self._font.measure(text), self._bold.measure(text))
        if self.icon:
            widest += self._icon_size + (6 if text else 0)
        return max(height, widest + 2 * self._padx)     # "+" stays square

    def _resized(self, event):
        if event.width > 1 and event.width != self._pw:
            self._pw = event.width
            self.draw()

    def set_text(self, text):
        self.text = text
        self._pw = self._natural(text, self._ph)
        self.configure(width=self._pw)
        self.draw()

    def _set(self, state):
        self.state = state
        self.draw()

    def _release(self, event):
        inside = 0 <= event.x <= self._pw and 0 <= event.y <= self._ph
        self._set("hover" if inside else "normal")
        if inside and self.command:
            self.command()

    def recolor(self, colors):
        self.c = colors
        self.configure(bg=colors[self.bg_key])
        self.draw()

    def draw(self):
        c, w, h = self.c, self._pw, self._ph
        self.delete("all")
        bg = c[self.bg_key]
        face, fg = button_look(c, self.kind, self.state, bg)
        if self.state != "normal" and self.kind == "ghost":
            fg = c["text"]
        if face:
            top, bottom, edge, shadow, gloss = face
            radius = (8 if h >= 28 * ui_scale(self) else 6) * ui_scale(self)
            self._face = surface(self, w, h, radius, top, bottom, edge, bg,
                                 shadow, gloss)
            self.create_image(0, 0, image=self._face, anchor="nw")
        font = self._bold if self.kind in ("accent", "chip") else self._font
        y = (h - 1) // 2 - text_lift(self, font) + (self.state == "press")
        x = self._padx if self._anchor == "w" else w / 2
        if self.icon:
            size = self._icon_size
            gap = 6 if self.text else 0
            left = (w - size - gap - font.measure(self.text)) / 2
            fill = face[0] if face else bg
            k = size / 66                 # the strokes live on a 100 x 100 disc
            # Some drawings reach past the icon's width; the picture is made
            # big enough to hold all of it, without moving the words.
            reach = max(
                (max(abs(s[1] - 50), abs(s[2] - 50)) + s[3] if s[0] == "ring"
                 else max(abs(v - 50) for v in s[1:5])) * k
                for s in ICON_STROKES[self.icon])
            box = min(h, max(size, int(2 * reach + 4)))
            box += (box - size) % 2     # keep it centred on whole pixels
            mid = box / 2
            strokes = [(s[0], *((v - 50) * k + mid for v in s[1:3]),
                        *([s[3] * k, max(1.3, s[4] * k)] if s[0] == "ring" else
                          [(s[3] - 50) * k + mid,
                           (s[4] - 50) * k + mid, max(1.3, s[5] * k)]))
                       for s in ICON_STROKES[self.icon]]
            self._glyph = smooth_icon(self, box, fill, fill, fg, strokes)
            self.create_image(left + (size - box) // 2, (h - box) // 2,
                              image=self._glyph, anchor="nw")
            x = left + size + gap + font.measure(self.text) / 2
        self.create_text(x, y, text=self.text, fill=fg, font=font,
                         anchor=self._anchor)


def work_area(window):
    """The usable part of the screen a window is on, or None if unknown.

    Screens to the left of or above the main one have negative positions, so
    a position must never simply be kept above zero.
    """
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Info(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                    ("work", wintypes.RECT), ("flags", wintypes.DWORD)]
    user = ctypes.WinDLL("user32")
    user.GetParent.restype = user.MonitorFromWindow.restype = wintypes.HANDLE
    user.GetParent.argtypes = [wintypes.HWND]
    user.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    hwnd = user.GetParent(window.winfo_id()) or window.winfo_id()
    info = Info(size=ctypes.sizeof(Info))
    if not user.GetMonitorInfoW(user.MonitorFromWindow(hwnd, 2),
                                ctypes.byref(info)):
        return None
    r = info.work
    return r.left, r.top, r.right, r.bottom


def place_dialog(win, parent=None, size=None):
    """Put a dialog in the middle of its window, in front, where it is seen."""
    parent = (parent or win.master).winfo_toplevel()
    if parent.state() in ("iconic", "withdrawn") and parent is win._root():
        parent.deiconify()          # a question must not wait out of sight
    parent.lift()
    win.update_idletasks()
    width, height = size or (win.winfo_reqwidth(), win.winfo_reqheight())
    if parent.winfo_viewable():
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 3
    else:
        x = (win.winfo_screenwidth() - width) // 2
        y = (win.winfo_screenheight() - height) // 3
    area = work_area(parent)
    if area:
        x = max(area[0], min(x, area[2] - width - 18))
        y = max(area[1], min(y, area[3] - height - 42))
    spot = f"{width}x{height}+{x}+{y}" if size else f"+{x}+{y}"
    win.geometry(spot)
    win.lift()
    win.focus_force()
    return spot


class messagebox:
    """Message boxes drawn with the app's own buttons.

    The same calls as tkinter.messagebox, which is still used before the app
    has told us its colours (messagebox.app).
    """

    app = None
    open_box = None             # the question now waiting for an answer

    @classmethod
    def _ask(cls, name, title, message, buttons, cancel, parent):
        app = cls.app
        waiting = cls.open_box
        if waiting is not None and waiting.winfo_exists():
            waiting.lift()      # answer that one first
            waiting.focus_force()
            waiting.bell()
            return cancel
        if app is None or not app.root.winfo_exists():
            return getattr(_native_box, name)(title, message, parent=parent)
        c, ui = app.colors(), app.ui_font
        parent = (parent or app.root).winfo_toplevel()
        if parent.state() == "iconic":
            # opened while minimized, the box was covered when the window came
            # back, and the window ignored every click
            parent.deiconify()
            parent.update()
        win = tk.Toplevel(parent, bg=c["panel"], padx=24, pady=20)
        win.title(title)
        win.resizable(False, False)
        if parent.state() != "withdrawn":
            win.transient(parent)
        tk.Label(win, text=title, bg=c["panel"], fg=c["text"], anchor="w",
                 font=(ui, 14, "bold")).pack(fill=tk.X)
        tk.Label(win, text=message, bg=c["panel"], fg=c["muted"], anchor="w",
                 justify="left", wraplength=int(420 * ui_scale(win)),
                 font=(ui, 11)).pack(fill=tk.X, pady=(8, 0))
        answer = [cancel]

        def choose(value):
            answer[0] = value
            win.destroy()

        row = tk.Frame(win, bg=c["panel"])
        row.pack(fill=tk.X, pady=(20, 0))
        for i, (text, value) in reversed(list(enumerate(buttons))):
            PillButton(row, text, lambda v=value: choose(v), (ui, 10), c,
                       "accent" if i == 0 else "soft", "panel", padx=22,
                       pady=7).pack(side=tk.RIGHT, padx=(8, 0))
        win.bind("<Return>", lambda e: choose(buttons[0][1]))
        win.bind("<Escape>", lambda e: choose(cancel))
        win.protocol("WM_DELETE_WINDOW", lambda: choose(cancel))
        win.update_idletasks()
        width = max(win.winfo_reqwidth(), int(360 * ui_scale(win)))
        spot = place_dialog(win, parent, (width, win.winfo_reqheight()))
        # stays above the app. Windows may move a box when this is set, so
        # it is put back afterwards
        if sys.platform != "darwin":
            win.attributes("-topmost", True)
            win.update_idletasks()
            win.geometry(spot)
        cls.open_box = win      # a click or a return to the app brings it up

        def forward(event=None):
            if win.winfo_exists():
                win.lift()
                win.focus_force()
        win.bind("<ButtonPress>", lambda e: forward()
                 if e.widget.winfo_toplevel() is win
                 and not (0 <= e.x_root - win.winfo_rootx() < win.winfo_width()
                          and 0 <= e.y_root - win.winfo_rooty()
                          < win.winfo_height()) else None, add="+")
        returned = parent.bind("<FocusIn>", forward, add="+")
        try:
            win.grab_set()
        except tk.TclError:
            pass                    # another window holds the grab
        win.wait_window()
        cls.open_box = None
        if parent.winfo_exists() and returned:
            parent.unbind("<FocusIn>", returned)
        return answer[0]

    @classmethod
    def showinfo(cls, title, message, parent=None):
        cls._ask("showinfo", title, message, [("OK", "ok")], "ok", parent)

    @classmethod
    def showwarning(cls, title, message, parent=None):
        cls._ask("showwarning", title, message, [("OK", "ok")], "ok", parent)

    @classmethod
    def showerror(cls, title, message, parent=None):
        cls._ask("showerror", title, message, [("OK", "ok")], "ok", parent)

    @classmethod
    def askyesno(cls, title, message, parent=None):
        return cls._ask("askyesno", title, message,
                        [("Yes", True), ("No", False)], False, parent)

    @classmethod
    def askyesnocancel(cls, title, message, parent=None):
        return cls._ask("askyesnocancel", title, message,
                        [("Yes", True), ("No", False), ("Cancel", None)],
                        None, parent)


def _human_size(n):
    return f"{n} B" if n < 1024 else f"{n / 1024:.1f} KB"


class HistoryDialog:
    """Browse the last saved versions of a file, compare, restore."""

    def __init__(self, app, pane):
        self.app, self.pane = app, pane
        self.c = app.colors()
        c = self.c
        self.entries = app.versions.list(pane.path)
        self.top = tk.Toplevel(app.root)
        self.top.title(f"Version history  -  {pane.title()}")
        self.top.configure(bg=c["bg"])
        self.top.minsize(760, 440)
        self.top.transient(app.root)
        place_dialog(self.top, app.root, (980, 600))
        ui = app.ui_font

        head = tk.Frame(self.top, bg=c["bg"])
        head.pack(fill=tk.X, padx=22, pady=(18, 8))
        tk.Label(head, text="Version history", bg=c["bg"], fg=c["text"],
                 font=(ui, 17, "bold")).pack(anchor="w")
        self.sub = tk.Label(
            head, bg=c["bg"], fg=c["muted"], font=(ui, 10), anchor="w",
            text=f"IntPad++ keeps your last {app.versions.keep} saved versions "
                 "of this file. Each Save stores the version it replaces.")
        self.sub.pack(anchor="w", pady=(2, 0))

        body = tk.Frame(self.top, bg=c["bg"])
        body.pack(fill=tk.BOTH, expand=True, padx=22, pady=(4, 0))

        left = tk.Frame(body, bg=c["panel"], highlightthickness=1,
                        highlightbackground=c["border"], width=270)
        left.pack(side=tk.LEFT, fill=tk.Y)
        left.pack_propagate(False)
        self.listbox = tk.Listbox(
            left, bg=c["panel"], fg=c["text"], relief=tk.FLAT, bd=0,
            highlightthickness=0, activestyle="none", font=(ui, 11),
            selectbackground=c["selection"], selectforeground=c["text"])
        self.listbox.pack(fill=tk.BOTH, expand=True, padx=6, pady=8)

        right = tk.Frame(body, bg=c["panel"], highlightthickness=1,
                         highlightbackground=c["border"])
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(14, 0))
        self.legend = tk.Label(right, bg=c["panel"], fg=c["muted"],
                               font=(ui, 9), anchor="w", justify="left")
        self.legend.pack(fill=tk.X, padx=14, pady=(10, 4))
        self.view = tk.Text(
            right, wrap=tk.NONE, bg=c["editor_bg"], fg=c["editor_fg"],
            relief=tk.FLAT, bd=0, padx=14, pady=8, font=(app.mono_font, 10),
            highlightthickness=0)
        self.view.pack(fill=tk.BOTH, expand=True)
        self.view.tag_configure("add", background="#d7f5df" if app.theme == "light"
                                else "#17382a", foreground=c["text"])
        self.view.tag_configure("del", background="#fde0de" if app.theme == "light"
                                else "#4a1f22", foreground=c["text"])
        self.view.tag_configure("gap", foreground=c["muted"])

        foot = tk.Frame(self.top, bg=c["bg"])
        foot.pack(side=tk.BOTTOM, fill=tk.X, padx=22, pady=14, before=body)

        def pill(text, cmd, kind="tool"):
            b = PillButton(foot, text, cmd, (ui, 10), c, kind=kind,
                           bg_key="bg", padx=16, pady=7)
            b.pack(side=tk.LEFT, padx=(0, 8))
            return b
        pill("Restore this version", self.restore, "accent")
        pill("Open in new tab", self.open_tab, "soft")
        pill("Copy text", self.copy, "soft")

        self.keep_var = tk.IntVar(value=app.versions.keep)
        tk.Label(foot, text="Keep last", bg=c["bg"], fg=c["muted"],
                 font=(ui, 10)).pack(side=tk.LEFT, padx=(18, 4))
        def step(by):
            self.keep_var.set(max(1, min(10, self.keep_var.get() + by)))
            self.change_keep()
        PillButton(foot, "\u2212", lambda: step(-1), (ui, 11), c, "soft", "bg",
                   9, 3).pack(side=tk.LEFT)
        tk.Label(foot, textvariable=self.keep_var, width=3, bg=c["bg"],
                 fg=c["text"], font=(ui, 11)).pack(side=tk.LEFT)
        PillButton(foot, "+", lambda: step(1), (ui, 11), c, "soft", "bg",
                   9, 3).pack(side=tk.LEFT)
        tk.Label(foot, text="versions", bg=c["bg"], fg=c["muted"],
                 font=(ui, 10)).pack(side=tk.LEFT, padx=(4, 0))
        PillButton(foot, "Close", self.top.destroy, (ui, 10), c, "ghost",
                   "bg", 16, 7).pack(side=tk.RIGHT)

        self.listbox.bind("<<ListboxSelect>>", lambda e: self.show())
        self.fill_list()
        self.top.bind("<Escape>", lambda e: self.top.destroy())

    # -- list / selection --------------------------------------------------
    def fill_list(self):
        self.listbox.delete(0, tk.END)
        self.listbox.insert(tk.END, "   Current (in editor)")
        for i, e in enumerate(self.entries, 1):
            when = time.strftime("%b %d, %H:%M", time.localtime(e["ts"]))
            self.listbox.insert(
                tk.END, f"   Version {i}   {when}   {_human_size(e['size'])}")
        self.listbox.selection_set(1 if self.entries else 0)
        self.show()

    def selected(self):
        sel = self.listbox.curselection()
        idx = sel[0] if sel else 0
        return None if idx == 0 else self.entries[idx - 1]

    def entry_text(self):
        e = self.selected()
        return None if e is None else self.app.versions.read(e)

    def show(self):
        v = self.view
        v.configure(state=tk.NORMAL)
        v.delete("1.0", tk.END)
        current = self.pane.get_text()
        old = self.entry_text()
        if old is None:
            self.legend.configure(text="This is the text currently in the "
                                  "editor. Pick a version on the left to "
                                  "compare.")
            v.insert("1.0", current)
        elif not self.entries:
            v.insert("1.0", "")
        else:
            a = old.replace("\r\n", "\n").split("\n")
            b = current.replace("\r\n", "\n").split("\n")
            added = removed = 0
            sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
            for op, i1, i2, j1, j2 in sm.get_opcodes():
                if op == "equal":
                    n = i2 - i1
                    if n > 8:
                        for ln in a[i1:i1 + 3]:
                            v.insert(tk.END, "  " + ln + "\n")
                        v.insert(tk.END, f"  ... {n - 6} unchanged lines ...\n",
                                 "gap")
                        for ln in a[i2 - 3:i2]:
                            v.insert(tk.END, "  " + ln + "\n")
                    else:
                        for ln in a[i1:i2]:
                            v.insert(tk.END, "  " + ln + "\n")
                    continue
                for ln in a[i1:i2]:
                    v.insert(tk.END, "- " + ln + "\n", "del")
                    removed += 1
                for ln in b[j1:j2]:
                    v.insert(tk.END, "+ " + ln + "\n", "add")
                    added += 1
            if not added and not removed:
                v.insert("1.0", "This version is identical to the current "
                         "text.")
            self.legend.configure(
                text=f"Red = only in this version ({removed} lines)    "
                     f"Green = only in your current text ({added} lines)")
        v.configure(state=tk.DISABLED)

    # -- actions -----------------------------------------------------------
    def restore(self):
        old = self.entry_text()
        if old is None:
            messagebox.showinfo("Version history", "Select a version first.",
                                parent=self.top)
            return
        app, pane = self.app, self.pane
        app.versions.snapshot(pane.path, pane.get_text())   # keep what we replace
        replace_text(pane.text, "1.0", tk.END,
                     old.rstrip("\n") if not old.endswith("\n\n") else old)
        pane.dirty = True
        app.refresh_tabs()
        app.update_status()
        app.status("Restored an earlier version. Save to keep it "
                   "(your previous text is in History).")
        self.entries = app.versions.list(pane.path)
        self.fill_list()

    def open_tab(self):
        old = self.entry_text()
        if old is None:
            return
        self.app.open_text_tab(old, title="Version of " + self.pane.title())

    def copy(self):
        old = self.entry_text()
        old = self.pane.get_text() if old is None else old
        self.top.clipboard_clear()
        self.top.clipboard_append(old)
        self.app.status("Copied version text to clipboard")

    def change_keep(self):
        try:
            n = max(1, min(10, int(self.keep_var.get())))
        except (tk.TclError, ValueError):
            return
        self.app.versions.keep = n
        self.app.config["versions_keep"] = n
        self.app.save_config_now()
        self.app.versions.prune(self.pane.path)
        self.entries = self.app.versions.list(self.pane.path)
        self.fill_list()


class SegControl(tk.Canvas):
    """Equal-width segmented control: a raised button sliding in a track."""

    def __init__(self, parent, labels, command, font, colors, bg_key="panel"):
        self.labels, self.command, self.c, self.bg_key = labels, command, colors, bg_key
        self.sel, self.hover = 0, None
        self._font = tkfont.Font(family=font[0], size=font[1], weight="bold")
        height = self._font.metrics("linespace") + 14
        super().__init__(parent, height=height, highlightthickness=0, bd=0,
                         bg=colors[bg_key], cursor=HAND)
        self._h = height
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<ButtonPress-1>", self._click)
        self.bind("<Motion>", lambda e: self._over(self._at(e.x)))
        self.bind("<Leave>", lambda e: self._over(None))

    def select(self, i, fire=False):
        self.sel = i
        self.draw()
        if fire and self.command:
            self.command(i)

    def _at(self, x):
        n = len(self.labels)
        return min(n - 1, max(0, int(x / max(self.winfo_width(), 1) * n)))

    def _over(self, i):
        if i != self.hover:
            self.hover = i
            self.draw()

    def _click(self, e):
        self.select(self._at(e.x), True)

    def recolor(self, colors):
        self.c = colors
        self.configure(bg=colors[self.bg_key])
        self.draw()

    def draw(self):
        c, h = self.c, self._h
        w = max(self.winfo_width(), 60)
        self.delete("all")
        scale = ui_scale(self)
        track = _mix(c[self.bg_key], c["text"], .065)
        self._track = surface(self, w, h, 10 * scale, track, track,
                              _mix(c[self.bg_key], c["text"], .11),
                              c[self.bg_key])
        self.create_image(0, 0, image=self._track, anchor="nw")
        seg = (w - 8) / len(self.labels)
        face, _fg = button_look(c, "soft", "normal", track)
        top, bottom, edge, shadow, gloss = face
        self._thumb = surface(self, int(seg), h - 6, 7 * scale, top, bottom,
                              edge, track, shadow, gloss)
        self.create_image(int(4 + self.sel * seg), 3, image=self._thumb,
                          anchor="nw")
        for i, text in enumerate(self.labels):
            lit = i == self.sel or i == self.hover
            y = (h - 2) // 2 - text_lift(self, self._font)
            self.create_text(4 + seg * (i + .5), y, text=text,
                             font=self._font,
                             fill=c["text"] if lit else c["muted"])


class RoundedField(tk.Canvas):
    """Rounded search field with a magnifier and accent focus ring."""

    def __init__(self, parent, textvariable, font, colors, bg_key="panel",
                 on_return=None):
        self.c, self.bg_key, self.focused = colors, bg_key, False
        super().__init__(parent, height=40, highlightthickness=0, bd=0,
                         bg=colors[bg_key])
        self.entry = tk.Entry(self, textvariable=textvariable, relief=tk.FLAT,
                              bd=0, highlightthickness=0, font=(font[0], 12),
                              bg=colors["panel_alt"], fg=colors["text"],
                              insertbackground=colors["accent"])
        self._win = self.create_window(36, 20, window=self.entry, anchor="w")
        self.entry.bind("<FocusIn>", lambda e: self._focus(True))
        self.entry.bind("<FocusOut>", lambda e: self._focus(False))
        if on_return:
            self.entry.bind("<Return>", lambda e: on_return())
        self.bind("<Configure>", lambda e: self.draw())

    def _focus(self, on):
        self.focused = on
        self.draw()

    def recolor(self, colors):
        self.c = colors
        self.configure(bg=colors[self.bg_key])
        self.entry.configure(bg=colors["panel_alt"], fg=colors["text"],
                             insertbackground=colors["accent"])
        self.draw()

    def draw(self):
        c, w, h = self.c, max(self.winfo_width(), 80), 40
        self.delete("bg")
        ring = c["accent"] if self.focused else c["border"]
        round_rect(self, 1, 1, w - 1, h - 1, 12, c["panel_alt"], ring,
                   c[self.bg_key], width=2 if self.focused else 1, tags="bg")
        self.create_text(18, h / 2, text="⌕", fill=c["muted"],
                         font=("Helvetica Neue", 16), tags="bg")
        self.tag_lower("bg")
        self.itemconfigure(self._win, width=max(40, w - 50))


class FillDialog:
    """Fill <PLACEHOLDERS> / ${VARS} in a command, preview, copy."""

    def __init__(self, app, src, names):
        from intpad_tools import fill_placeholders
        self.app, self.src, self.names = app, src, names
        self.fill = fill_placeholders
        c = app.colors()
        ui = app.ui_font
        self.top = tk.Toplevel(app.root)
        self.top.title("Fill placeholders")
        self.top.configure(bg=c["bg"])
        self.top.transient(app.root)
        place_dialog(self.top, app.root, (760, 560))
        tk.Label(self.top, text="Fill placeholders", bg=c["bg"], fg=c["text"],
                 font=(ui, 17, "bold")).pack(anchor="w", padx=22, pady=(18, 2))
        tk.Label(self.top, bg=c["bg"], fg=c["muted"], font=(ui, 10),
                 text="Type values once; IntPad++ builds the final command and "
                      "copies it. Values stay in memory only.",
                 ).pack(anchor="w", padx=22)
        form = tk.Frame(self.top, bg=c["bg"])
        form.pack(fill=tk.X, padx=22, pady=12)
        self.vars = {}
        for i, name in enumerate(names):
            tk.Label(form, text=name, bg=c["bg"], fg=c["muted"],
                     font=(ui, 10, "bold"), width=18, anchor="w"
                     ).grid(row=i, column=0, sticky="w", pady=4)
            var = tk.StringVar(value=app._ph_values.get(name, ""))
            var.trace_add("write", lambda *a: self.refresh())
            ent = tk.Entry(form, textvariable=var, font=(ui, 12), relief=tk.FLAT,
                           bg=c["panel_alt"], fg=c["text"],
                           insertbackground=c["accent"], highlightthickness=1,
                           highlightbackground=c["border"],
                           highlightcolor=c["accent"])
            ent.grid(row=i, column=1, sticky="ew", pady=4, ipady=6, padx=(6, 0))
            self.vars[name] = var
            if i == 0:
                ent.focus_set()
        form.columnconfigure(1, weight=1)
        self.preview = tk.Text(
            self.top, wrap=tk.WORD, height=10, bg=c["editor_bg"],
            fg=c["editor_fg"], relief=tk.FLAT, bd=0, padx=14, pady=10,
            font=(app.mono_font, 11), highlightthickness=1,
            highlightbackground=c["border"])
        self.preview.pack(fill=tk.BOTH, expand=True, padx=22)
        foot = tk.Frame(self.top, bg=c["bg"])
        foot.pack(fill=tk.X, padx=22, pady=14)
        PillButton(foot, "Copy result", self.copy, (ui, 10), c, "accent",
                   "bg", 18, 7).pack(side=tk.LEFT)
        PillButton(foot, "Cancel", self.top.destroy, (ui, 10), c, "ghost",
                   "bg", 16, 7).pack(side=tk.LEFT, padx=8)
        self.top.bind("<Escape>", lambda e: self.top.destroy())
        self.top.bind("<Return>", lambda e: self.copy())
        self.refresh()

    def values(self):
        return {n: v.get() for n, v in self.vars.items()}

    def refresh(self):
        self.preview.configure(state=tk.NORMAL)
        self.preview.delete("1.0", tk.END)
        self.preview.insert("1.0", self.fill(self.src, self.values()))
        self.preview.configure(state=tk.DISABLED)

    def copy(self):
        vals = self.values()
        self.app._ph_values.update({k: v for k, v in vals.items() if v})
        out = self.fill(self.src, vals)
        self.top.clipboard_clear()
        self.top.clipboard_append(out)
        missing = [n for n, v in vals.items() if not v]
        self.app.status("Copied command" + (
            f" ({len(missing)} placeholder(s) left unfilled)" if missing else ""))
        self.top.destroy()


class SlimScrollbar(tk.Canvas):
    """Thin overlay scrollbar: rounded thumb, fades when idle, no arrows."""

    def __init__(self, parent, orient, command, colors, bg_key="editor_bg",
                 thick=12):
        self.vertical = orient.startswith("v")
        self.command, self.c, self.bg_key, self.thick = command, colors, bg_key, thick
        self.first, self.last = 0.0, 1.0
        self.enabled, self._hover, self._drag = True, False, None
        self._active, self._fade, self._place, self._shown = False, None, None, False
        super().__init__(parent, highlightthickness=0, bd=0,
                         bg=colors[bg_key], cursor="arrow",
                         width=thick if self.vertical else 1,
                         height=1 if self.vertical else thick)
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._motion)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Configure>", lambda e: self.redraw())

    # -- placement / visibility --
    def attach(self, **place):
        self._place = place
        self._visibility()

    def set_enabled(self, on):
        self.enabled = bool(on)
        self._visibility()

    def _needed(self):
        return self.enabled and (self.first > 0.0005 or self.last < 0.9995)

    def _visibility(self):
        if self._place is None:
            return
        if self._needed():
            if not self._shown:
                self.place(**self._place)
                tk.Misc.lift(self)
                self._shown = True
        elif self._shown:
            self.place_forget()
            self._shown = False

    # -- tk scrollbar protocol --
    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self._visibility()
        self._active = True
        if self._fade:
            self.after_cancel(self._fade)
        self._fade = self.after(900, self._calm)
        self.redraw()

    def _calm(self):
        self._fade, self._active = None, False
        self.redraw()

    def recolor(self, colors):
        self.c = colors
        self.configure(bg=colors[self.bg_key])
        self.redraw()

    # -- drawing --
    def _geom(self):
        size = self.winfo_height() if self.vertical else self.winfo_width()
        pad = 4
        length = max(10, size - 2 * pad)
        frac = max(0.0, min(1.0, self.last - self.first))
        tl = min(length, max(34, length * frac))
        span = max(1.0, length - tl)
        start = pad + (self.first / (1 - frac) * span if frac < 1 else 0)
        return pad, length, tl, span, start, frac

    def redraw(self):
        self.delete("all")
        if not self._needed():
            return
        pad, length, tl, span, start, frac = self._geom()
        c = self.c
        bg = c[self.bg_key]
        if self._drag is not None:
            col, w = _mix(bg, c["muted"], 1.0), 10
        elif self._hover:
            col, w = _mix(bg, c["muted"], 0.8), 10
        elif self._active:
            col, w = _mix(bg, c["muted"], 0.65), 8
        else:
            col, w = _mix(bg, c["muted"], 0.45), 8
        mid = self.thick / 2
        x1, x2 = mid - w / 2, mid + w / 2
        box = ((x1, start, x2, start + tl) if self.vertical
               else (start, x1, start + tl, x2))
        round_rect(self, *box, w / 2, col, col, bg)

    # -- interaction --
    def _set_hover(self, on):
        self._hover = on
        self.redraw()

    def _pos(self, e):
        return e.y if self.vertical else e.x

    def _press(self, e):
        pad, length, tl, span, start, frac = self._geom()
        p = self._pos(e)
        if start <= p <= start + tl:
            self._drag = p - start
        else:
            self.command("scroll", -1 if p < start else 1, "pages")
        self.redraw()

    def _motion(self, e):
        if self._drag is None:
            return
        pad, length, tl, span, start, frac = self._geom()
        new_start = self._pos(e) - self._drag
        ratio = (new_start - pad) / span if span else 0
        self.command("moveto", max(0.0, min(1.0, ratio)) * (1 - frac))

    def _release(self, _e):
        self._drag = None
        self.redraw()


def replace_text(widget, start, end, new):
    """Swap a stretch of text so that one Undo brings the old text back."""
    was = widget.cget("autoseparators")
    widget.configure(autoseparators=False)
    widget.edit_separator()
    widget.delete(start, end)
    widget.insert(start, new)
    widget.edit_separator()
    widget.configure(autoseparators=was)


# shortcuts that stay on the Control key on a Mac, as they are bound that way
_MAC_CONTROL = r"Space|F5|F3|Shift\+F3|Alt\+[IFDL]\b|(?:Shift\+)?Tab"


def key_names(text, platform=None):
    """Shortcuts written as Windows ones, renamed to the keys of a Mac."""
    if (platform or sys.platform) != "darwin":
        return text
    text = text.replace("Ctrl+H", "Cmd+Option+F")       # Cmd+H hides the app
    text = re.sub(rf"Ctrl\+(?={_MAC_CONTROL})", "Control+", text)
    return text.replace("Ctrl+", "Cmd+").replace("Alt+", "Option+")


def line_up(table):
    """"keys  what they do" lines, with the second column level."""
    rows = [re.split(r" {2,}| (?=Previous tab)", line, maxsplit=1)
            for line in table.rstrip("\n").split("\n")]
    width = max(len(r[0]) for r in rows if len(r) > 1) + 2
    return "\n".join(r[0].ljust(width) + r[1] if len(r) > 1 else r[0]
                     for r in rows)


UNSAVED_DOT = "#5f7fff"       # marks a tab with unsaved text


class TabPill(tk.Canvas):
    """Rounded document tab (TextEdit-style): title, dirty dot, close on hover."""

    H = 30
    color = None            # a stripe the user chose for this tab

    def __init__(self, parent, title, dirty, active, colors, font,
                 on_select, on_close, bg_key="panel_alt", on_menu=None,
                 on_drag=None):
        self.name, self.dirty, self.active = title, dirty, active
        self.on_menu, self.on_drag, self._pressed = on_menu, on_drag, None
        self.c, self.bg_key = colors, bg_key
        self.on_select, self.on_close = on_select, on_close
        self._f = tkfont.Font(family=font[0], size=font[1],
                              weight="bold" if active else "normal")
        self.w = min(240, self._f.measure(title) + 56)
        self.hover = self.close_hover = False
        super().__init__(parent, width=self.w, height=self.H,
                         highlightthickness=0, bd=0, bg=colors[bg_key],
                         cursor=HAND)
        self.bind("<Enter>", lambda e: self._h(True))
        self.bind("<Leave>", lambda e: self._h(False))
        self.bind("<Motion>", self._move)
        self.bind("<ButtonPress-1>", self._click)
        for button in (("<Button-2>", "<Button-3>", "<Control-Button-1>")
                       if sys.platform == "darwin" else ("<Button-3>",)):
            self.bind(button, self._menu)
        if sys.platform != "darwin":
            self.bind("<ButtonPress-2>", lambda e: self.on_close())
        self.bind("<ButtonRelease-1>", self._release)
        self.draw()

    def _h(self, on):
        self.hover = on
        if not on:
            self.close_hover = False
        self.draw()

    def _move(self, e):
        ch = e.x > self.w - 28
        if ch != self.close_hover:
            self.close_hover = ch
            self.draw()

    def _click(self, e):
        if e.x > self.w - 28:
            self.on_close()
        else:
            self._pressed = e.x_root

    def _release(self, e):
        start, self._pressed = self._pressed, None
        if start is None:
            return
        if self.on_drag and abs(e.x_root - start) > 12:
            self.on_drag(e.x_root)
        else:
            self.on_select()

    def _menu(self, e):
        if self.on_menu:
            self.on_menu(e)
        return "break"

    def draw(self):
        c, w, h = self.c, self.w, self.H
        self.delete("all")
        if self.active:
            fill, line, fg = c["panel"], c["border"], c["text"]
        elif self.hover:
            fill, line, fg = c["border"], c["border"], c["text"]
        else:
            fill, line, fg = c[self.bg_key], c[self.bg_key], c["muted"]
        if self.active:
            face, _fg = button_look(c, "soft", "normal", c[self.bg_key])
            top, bottom, edge, shadow, gloss = face
            fill = bottom
        else:
            top = bottom = edge = fill
            shadow = gloss = 0.0
        self._face = surface(self, w, h, 8 * ui_scale(self), top, bottom, edge,
                             c[self.bg_key], shadow, gloss)
        self.create_image(0, 0, image=self._face, anchor="nw")
        shown = self.name
        while self._f.measure(shown) > w - 56 and len(shown) > 4:
            shown = shown[:-2]
        if shown != self.name:
            shown = shown.rstrip() + "\u2026"
        left = 14
        if self.dirty:
            round_rect(self, 12, h / 2 - 3, 18, h / 2 + 3, 3, UNSAVED_DOT,
                       UNSAVED_DOT, fill)
            left = 24
        self.create_text(left, (h - 1) // 2 - text_lift(self, self._f),
                         text=shown, anchor="w", fill=fg,
                         font=self._f)
        if self.active or self.hover:
            under = _mix(top, bottom, .5)
            disc = c["selection"] if self.close_hover else under
            col = c["text"] if self.close_hover else c["muted"]
            self._close = surface(
                self, 18, 19, 6, disc, disc, disc, under,
                strokes=((6, 6, 12, 12, 1.6, col), (6, 12, 12, 6, 1.6, col)))
            self.create_image(w - 25, h // 2 - 9, image=self._close,
                              anchor="nw")

    def recolor(self, colors):
        self.c = colors
        self.configure(bg=colors[self.bg_key])
        self.draw()
        if self.color:
            self.create_line(12, h - 3, w - 12, h - 3, fill=self.color,
                             width=3, capstyle=tk.ROUND)


def smooth_icon(master, size, bg, disc, ink, strokes):
    """An anti-aliased icon: a filled disc with thick strokes on it.

    Tk does not smooth ovals or lines on Windows and Linux, so the icon is
    painted pixel by pixel. strokes holds ("ring", cx, cy, radius, width) and
    ("line", x1, y1, x2, y2, width); line ends are round.
    """
    def rgb(color):
        return [v >> 8 for v in master.winfo_rgb(color)]
    back, fill, pen = rgb(bg), rgb(disc), rgb(ink)

    def distance(shape, x, y):
        """How far (x, y) is outside the stroke; negative means inside."""
        if shape[0] == "ring":
            _, cx, cy, r, w = shape
            return abs(math.hypot(x - cx, y - cy) - r) - w / 2
        _, x1, y1, x2, y2, w = shape
        dx, dy = x2 - x1, y2 - y1
        t = ((x - x1) * dx + (y - y1) * dy) / ((dx * dx + dy * dy) or 1)
        t = max(0.0, min(1.0, t))
        return math.hypot(x - x1 - t * dx, y - y1 - t * dy) - w / 2

    def mix(under, over, amount):
        return [a + (b - a) * amount for a, b in zip(under, over)]

    middle, rows = size / 2, []
    for py in range(size):
        row = []
        for px in range(size):
            x, y = px + .5, py + .5
            edge = math.hypot(x - middle, y - middle) - (middle - 1)
            color = mix(back, fill, max(0.0, min(1.0, .5 - edge)))
            near = min((distance(s, x, y) for s in strokes), default=9)
            color = mix(color, pen, max(0.0, min(1.0, .5 - near)))
            row.append("#%02x%02x%02x" % tuple(round(v) for v in color))
        rows.append("{%s}" % " ".join(row))
    img = tk.PhotoImage(master=master, width=size, height=size)
    img.put(" ".join(rows))
    return img


def _path(width, *points):
    return [("line", *a, *b, width) for a, b in zip(points, points[1:])]


# drawn on a 100 x 100 disc
def _thin(*points):
    return _path(5, *points)


ICON_STROKES = {
    "cut": [("ring", 30, 70, 10, 5), ("ring", 70, 70, 10, 5)]
           + _thin((36, 62), (68, 20)) + _thin((64, 62), (32, 20)),
    "copy": _thin((36, 36), (80, 36), (80, 80), (36, 80), (36, 36))
            + _thin((36, 64), (20, 64), (20, 20), (64, 20), (64, 36)),
    "paste": _thin((36, 24), (24, 24), (24, 82), (76, 82), (76, 24), (64, 24))
             + _thin((37, 18), (63, 18), (63, 31), (37, 31), (37, 18)),
    "replace": _thin((20, 34), (76, 34), (64, 22)) + _thin((76, 34), (64, 46))
               + _thin((80, 66), (24, 66), (36, 54))
               + _thin((24, 66), (36, 78)),
    "zoomout": [("ring", 43, 43, 22, 5)] + _thin((59, 59), (80, 80))
               + _thin((33, 43), (53, 43)),
    "zoomin": [("ring", 43, 43, 22, 5)] + _thin((59, 59), (80, 80))
              + _thin((33, 43), (53, 43)) + _thin((43, 33), (43, 53)),
    "beautify": _thin((36, 20), (27, 24), (27, 44), (19, 50), (27, 56),
                      (27, 76), (36, 80))
                + _thin((64, 20), (73, 24), (73, 44), (81, 50), (73, 56),
                        (73, 76), (64, 80)),
    "clock": [("ring", 50, 50, 29, 5)] + _thin((50, 32), (50, 50), (63, 58)),
    "folders": _thin((14, 34), (26, 34), (32, 41), (46, 41), (46, 68),
                     (14, 68), (14, 34))
               + _thin((54, 34), (66, 34), (72, 41), (86, 41), (86, 68),
                       (54, 68), (54, 34)),
    "theme": [("ring", 50, 50, 28, 5)]
             + [("line", x, 26, x, 74, 6) for x in (54, 60, 66)],
    "spark": _thin((42, 18), (50, 44), (76, 52), (50, 60), (42, 86), (34, 60),
                   (10, 52), (34, 44), (42, 18))
             + _thin((76, 14), (76, 34)) + _thin((66, 24), (86, 24)),
    "new": _thin((50, 22), (50, 78)) + _thin((22, 50), (78, 50)),
    "open": _thin((20, 28), (40, 28), (48, 38), (80, 38), (80, 74), (20, 74),
                  (20, 28)),
    "save": _thin((50, 18), (50, 58)) + _thin((36, 45), (50, 59), (64, 45))
            + _thin((20, 62), (20, 78), (80, 78), (80, 62)),
    "undo": _thin((38, 24), (22, 40), (38, 56))
            + _thin((22, 40), (60, 40), (73, 46), (78, 58), (73, 70), (60, 76),
                    (42, 76)),
    "redo": _thin((62, 24), (78, 40), (62, 56))
            + _thin((78, 40), (40, 40), (27, 46), (22, 58), (27, 70), (40, 76),
                    (58, 76)),
    "find": [("ring", 43, 43, 22, 5)] + _thin((59, 59), (80, 80)),
    "compare": _thin((18, 22), (41, 22), (41, 78), (18, 78), (18, 22))
               + _thin((59, 22), (82, 22), (82, 78), (59, 78), (59, 22)),
    "wrap": _thin((18, 28), (82, 28))
            + _thin((18, 50), (70, 50), (81, 55), (81, 67), (70, 72), (50, 72))
            + _thin((59, 63), (50, 72), (59, 81)) + _thin((18, 72), (32, 72)),
    "smart": [("ring", 41, 56, 21, 5)] + _thin((56, 71), (74, 86))
             + _thin((73, 12), (73, 42)) + _thin((58, 27), (88, 27)),
    "search": [("ring", 44, 42, 16, 6)] + _path(7, (56, 54), (73, 71))
              + _path(3, (73, 22), (73, 36)) + _path(3, (66, 29), (80, 29)),
    "history": [("ring", 50, 50, 26, 6)]
               + _path(6, (50, 34), (50, 50), (62, 57)),
    "shield": _path(6, (50, 22), (73, 32), (71, 59), (50, 79), (29, 59),
                    (27, 32), (50, 22))
              + _path(6, (39, 49), (47, 58), (63, 40)),
}


class WelcomeWindow:
    """First-run tour (mode='tour') and About card (mode='about')."""

    SLIDES = [
        ("search", "Search by meaning",
         "Ask in plain words - “how do I remove a node”, "
         "“problems last week”. IntPad++ understands similar words, typos, "
         "dates and intent, and searches thousands of notes on your device."),
        ("history", "Never lose a version",
         "Every save keeps your last versions of the file. Compare them in "
         "colour and restore one with a click."),
        ("shield", "Smart, safe copy and paste",
         "Secrets are underlined and can be hidden. Pasting cleans smart quotes "
         "and $ prompts. Right-click a command to fill its <placeholders> and "
         "copy it ready to run."),
    ]

    def __init__(self, app, mode="tour", on_close=None):
        self.app, self.mode, self.on_close = app, mode, on_close
        self.c = app.colors()
        self.i = 0 if mode == "tour" else len(self.SLIDES)
        self._type_job = None
        c = self.c
        top = self.top = tk.Toplevel(app.root)
        top.title("Welcome to IntPad++" if mode == "tour" else "About IntPad++")
        top.configure(bg=c["bg"])
        w, h = 620, 500
        x = app.root.winfo_rootx() + (app.root.winfo_width() - w) // 2
        y = app.root.winfo_rooty() + max(30, (app.root.winfo_height() - h) // 3)
        top.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
        top.resizable(False, False)
        top.transient(app.root)
        top.protocol("WM_DELETE_WINDOW", self.close)
        top.bind("<Escape>", lambda e: self.close())
        top.bind("<Right>", lambda e: self.next())
        top.bind("<Left>", lambda e: self.back())
        top.bind("<Return>", lambda e: self.next())

        self.icon = tk.Canvas(top, width=120, height=120, bg=c["bg"],
                              highlightthickness=0)
        self.icon.pack(pady=(34, 6))
        self.title = tk.Label(top, bg=c["bg"], fg=c["text"],
                              font=(app.ui_font, 24, "bold"))
        self.title.pack()
        self.caption = tk.Label(top, bg=c["bg"], fg=c["accent"],
                                font=(app.ui_font, 11, "bold"))
        self.caption.pack(pady=(2, 10))
        self.body = tk.Label(top, bg=c["bg"], fg=c["muted"], wraplength=500,
                             justify="center", font=(app.ui_font, 12))
        self.body.pack(padx=40)
        # Fixed-size text box: the full line is laid out up front, so typing
        # never makes the words jump around (a centred Label re-centres on
        # every character).
        self.sign = tk.Text(top, bg=c["bg"], fg=c["text"], height=3, width=52,
                            wrap="word", bd=0, highlightthickness=0,
                            relief="flat", padx=0, pady=0, cursor="arrow",
                            font=(app.ui_font, 13), takefocus=0,
                            insertwidth=0, state="disabled")
        self.sign.tag_configure("c", justify="center")
        self.sign.tag_configure("done", foreground=c["text"])
        self.sign.tag_configure("todo", foreground=c["bg"])
        self.sign.tag_configure("cur", foreground=c["bg"],
                                background=c["accent"])
        self.sign.pack(pady=(14, 0), padx=40)
        self.dots = tk.Canvas(top, width=120, height=14, bg=c["bg"],
                              highlightthickness=0)
        self.dots.pack(side=tk.BOTTOM, pady=(0, 16))
        self.nav = tk.Frame(top, bg=c["bg"])
        self.nav.pack(side=tk.BOTTOM, pady=(0, 8))
        self.render()
        # Larger Windows text scaling needs more than 500px: grow to fit.
        top.update_idletasks()
        need = top.winfo_reqheight()
        if need > h:
            top.geometry(f"{w}x{need}+{max(0, x)}+{max(0, y - (need - h) // 2)}")
        top.focus_set()

    # -- navigation --
    def total(self):
        return len(self.SLIDES) + 1          # last slide = the maker

    def next(self):
        if self.i >= self.total() - 1:
            self.close()
        else:
            self.i += 1
            self.render()

    def back(self):
        if self.mode == "tour" and self.i > 0:
            self.i -= 1
            self.render()

    def close(self):
        if self._type_job:
            self.top.after_cancel(self._type_job)
        if self.on_close:
            self.on_close()
        self.top.destroy()

    # -- drawing --
    def render(self):
        c, app = self.c, self.app
        if self._type_job:
            self.top.after_cancel(self._type_job)
            self._type_job = None
        last = self.i >= len(self.SLIDES)
        for wdg in self.nav.winfo_children():
            wdg.destroy()
        self._sign_set("", "")
        if not last:
            kind, title, body = self.SLIDES[self.i]
            self.title.configure(text=title)
            self.caption.configure(text="")
            self.body.configure(text=body)
            self._icon(kind)
        else:
            from_about = self.mode == "about"
            self.title.configure(text="IntPad++")
            self.caption.configure(text=app.caption)
            self.body.configure(
                text=("Version " + app.version + "\n"
                      "Runs fully on your device. No account, no tracking."
                      if from_about else
                      "You're ready. Smart search starts with one folder:\n"
                      + app.notes_folder_hint() + "\n"
                      "Add your own with Search \u25b8 Add Folder to Library."))
            self._icon("initial")
            if from_about:          # developer line lives in About only
                self._type(app.dev_signature)
        PillButton_ = PillButton
        if self.mode == "tour" and self.i > 0:
            PillButton_(self.nav, "Back", self.back, (app.ui_font, 11), c,
                        "ghost", "bg", 20, 8).pack(side=tk.LEFT, padx=6)
        if self.mode == "tour" and not last:
            PillButton_(self.nav, "Skip", self.close, (app.ui_font, 11), c,
                        "ghost", "bg", 20, 8).pack(side=tk.LEFT, padx=6)
        label = ("Next" if not last else
                 ("Start writing" if self.mode == "tour" else "Close"))
        PillButton_(self.nav, label, self.next, (app.ui_font, 11), c, "accent",
                    "bg", 26, 8).pack(side=tk.LEFT, padx=6)
        self.dots.delete("all")
        if self.mode == "tour":
            n = self.total()
            x0 = 60 - (n - 1) * 9
            for k in range(n):
                dot = c["accent"] if k == self.i else c["border"]
                round_rect(self.dots, x0 + k * 18 - 4, 3, x0 + k * 18 + 4, 11,
                           4, dot, dot, c["bg"])

    def _type(self, text, k=0):
        if k > len(text):
            return
        # typed part | block cursor on the next letter (like a terminal) | rest
        # hidden in the background colour so the layout never shifts
        done = text[:k]
        cur = text[k:k + 1] if k < len(text) else ""
        rest = text[k + 1:]
        self._sign_set(done, cur, rest)
        if k < len(text):
            self._type_job = self.top.after(
                28 if cur.strip() else 60, lambda: self._type(text, k + 1))

    def _sign_set(self, done, cur, rest=""):
        t = self.sign
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", done, ("done",))
        t.insert("end", cur, ("cur",) if cur.strip() else ("todo",))
        t.insert("end", rest, ("todo",))
        t.tag_add("c", "1.0", "end")
        t.configure(state="disabled")

    def _icon(self, kind):
        c, cv = self.c, self.icon
        cv.delete("all")
        cv.configure(bg=c["bg"])
        if kind not in ICON_STROKES and self.app.logo_path().exists():
            self._icon_image = tk.PhotoImage(
                master=cv, file=str(self.app.logo_path()))
            cv.create_image(60, 60, image=self._icon_image)
            return
        self._icon_image = smooth_icon(
            cv, 100, c["bg"], c["selection"], c["accent"],
            ICON_STROKES.get(kind, []))
        cv.create_image(10, 10, image=self._icon_image, anchor="nw")
        if kind not in ICON_STROKES:          # the app's initial
            cv.create_text(60, 59, text="I", fill=c["accent"],
                           font=(self.app.ui_font, 40, "bold"))

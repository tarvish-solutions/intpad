"""Premium UI pieces for IntPad++: rounded pill buttons and the History dialog."""
import difflib
import math
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
from functools import lru_cache
from tkinter import messagebox

HAND = "pointinghand" if sys.platform == "darwin" else "hand2"


# Tk on Windows and Linux draws canvas curves without anti-aliasing, so rounded
# corners look jagged. There they are painted as small smoothed images instead.
SMOOTH_WITH_IMAGES = sys.platform != "darwin"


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


def rounded_points(x1, y1, x2, y2, r, steps=12):
    """Outline of a rounded rectangle, clockwise from the top-left corner."""
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    points = []
    for cx, cy, start in ((x1 + r, y1 + r, 180), (x2 - r, y1 + r, 270),
                          (x2 - r, y2 - r, 0), (x1 + r, y2 - r, 90)):
        for i in range(steps + 1):
            angle = math.radians(start + 90 * i / steps)
            points += [cx + r * math.cos(angle), cy + r * math.sin(angle)]
    return points


def round_rect(cv, x1, y1, x2, y2, r, fill, outline, bg, width=1, tags=()):
    """Draw a rounded rectangle on canvas cv, which sits on colour bg."""
    if not SMOOTH_WITH_IMAGES:
        # macOS smooths polygons itself, so trace real quarter circles. (Tk's
        # smooth=True spline gives lopsided, pinched corners.)
        return cv.create_polygon(rounded_points(x1, y1, x2, y2, r), fill=fill,
                                 outline=outline, width=width, tags=tags)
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


class PillButton(tk.Canvas):
    """Rounded, hover-aware button drawn on a canvas.

    kind: 'tool' (quiet), 'accent' (filled, primary), 'soft' (filled,
    secondary), 'ghost' (muted text).
    """

    def __init__(self, parent, text, command, font, colors, kind="tool",
                 bg_key="panel_alt", padx=14, pady=6):
        self._font = tkfont.Font(family=font[0], size=font[1],
                                 weight=font[2] if len(font) > 2 else "normal")
        self._bold = tkfont.Font(family=font[0], size=font[1], weight="bold")
        self._padx = padx
        self.text, self.command, self.kind = text, command, kind
        self.bg_key, self.c = bg_key, colors
        self.state = "normal"
        w = max(self._font.measure(text), self._bold.measure(text)) + 2 * padx
        h = self._font.metrics("linespace") + 2 * pady
        super().__init__(parent, width=w, height=h, highlightthickness=0,
                         bd=0, bg=colors[bg_key], cursor=HAND)
        self.bind("<Enter>", lambda e: self._set("hover"))
        self.bind("<Leave>", lambda e: self._set("normal"))
        self.bind("<ButtonPress-1>", lambda e: self._set("press"))
        self.bind("<ButtonRelease-1>", self._release)
        self._pw, self._ph = w, h
        self.draw()

    def set_text(self, text):
        self.text = text
        w = max(self._font.measure(text), self._bold.measure(text)) + 2 * self._padx
        self._pw = w
        self.configure(width=w)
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
        if self.kind == "accent":
            fill = {"normal": c["accent"], "hover": c["accent_hover"],
                    "press": c["accent_hover"]}[self.state]
            fg, font = c["accent_text"], self._bold
        elif self.kind == "soft":
            fill = c["soft"] if self.state == "normal" else c["selection"]
            fg, font = c["text"], self._font
        else:
            fill = {"normal": c[self.bg_key], "hover": c["border"],
                    "press": c["selection"]}[self.state]
            fg = c["muted"] if self.kind == "ghost" else c["text"]
            if self.state != "normal":
                fg = c["text"]
            font = self._font
        round_rect(self, 1, 1, w - 1, h - 1,
                   button_radius(h / 2 - 1), fill, fill, c[self.bg_key])
        self.create_text(w / 2, h / 2, text=self.text, fill=fg, font=font)


def button_radius(radius):
    """Buttons have square corners on macOS and rounded ones elsewhere."""
    return 0 if sys.platform == "darwin" else radius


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
        self.top.geometry("980x600")
        self.top.minsize(760, 440)
        self.top.transient(app.root)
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
        pane.text.delete("1.0", tk.END)
        pane.text.insert("1.0", old.rstrip("\n") if not old.endswith("\n\n")
                         else old)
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
    """Equal-width segmented control (Apple style)."""

    def __init__(self, parent, labels, command, font, colors, bg_key="panel"):
        self.labels, self.command, self.c, self.bg_key = labels, command, colors, bg_key
        self.sel = 0
        self._font = tkfont.Font(family=font[0], size=font[1], weight="bold")
        super().__init__(parent, height=34, highlightthickness=0, bd=0,
                         bg=colors[bg_key], cursor=HAND)
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<ButtonPress-1>", self._click)

    def select(self, i, fire=False):
        self.sel = i
        self.draw()
        if fire and self.command:
            self.command(i)

    def _click(self, e):
        n = len(self.labels)
        i = min(n - 1, max(0, int(e.x / max(self.winfo_width(), 1) * n)))
        self.select(i, True)

    def recolor(self, colors):
        self.c = colors
        self.configure(bg=colors[self.bg_key])
        self.draw()

    def draw(self):
        c, w, h = self.c, max(self.winfo_width(), 60), 34
        self.delete("all")
        round_rect(self, 1, 1, w - 1, h - 1, button_radius(10), c["panel_alt"],
                   c["panel_alt"],
                   c[self.bg_key])
        n = len(self.labels)
        seg = (w - 6) / n
        x1 = 3 + self.sel * seg
        round_rect(self, x1, 3, x1 + seg, h - 3, button_radius(8), c["panel"],
                   c["border"],
                   c["panel_alt"])
        for i, text in enumerate(self.labels):
            self.create_text(3 + seg * (i + .5), h / 2, text=text,
                             font=self._font,
                             fill=c["text"] if i == self.sel else c["muted"])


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
        self.top.geometry("760x560")
        self.top.transient(app.root)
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
            col, w = c["accent"], 8
        elif self._hover:
            col, w = _mix(bg, c["muted"], 0.85), 8
        elif self._active:
            col, w = _mix(bg, c["muted"], 0.6), 6
        else:
            col, w = _mix(bg, c["muted"], 0.32), 6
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


class TabPill(tk.Canvas):
    """Rounded document tab (TextEdit-style): title, dirty dot, close on hover."""

    H = 30

    def __init__(self, parent, title, dirty, active, colors, font,
                 on_select, on_close, bg_key="panel_alt"):
        self.name, self.dirty, self.active = title, dirty, active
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
        self.bind("<ButtonPress-2>", lambda e: self.on_close())
        self.bind("<ButtonPress-3>", lambda e: self.on_select())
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
            self.on_select()

    def draw(self):
        c, w, h = self.c, self.w, self.H
        self.delete("all")
        if self.active:
            fill, line, fg = c["panel"], c["border"], c["text"]
        elif self.hover:
            fill, line, fg = c["border"], c["border"], c["text"]
        else:
            fill, line, fg = c[self.bg_key], c[self.bg_key], c["muted"]
        round_rect(self, 1, 2, w - 1, h - 2, 9, fill, line, c[self.bg_key])
        shown = self.name
        while self._f.measure(shown) > w - 56 and len(shown) > 4:
            shown = shown[:-2]
        if shown != self.name:
            shown = shown.rstrip() + "\u2026"
        left = 14
        if self.dirty:
            round_rect(self, 12, h / 2 - 3, 18, h / 2 + 3, 3, c["accent"],
                       c["accent"], fill)
            left = 24
        self.create_text(left, h / 2, text=shown, anchor="w", fill=fg,
                         font=self._f)
        if self.active or self.hover:
            cx, cy = w - 16, h / 2
            if self.close_hover:
                round_rect(self, cx - 8, cy - 8, cx + 8, cy + 8, 8,
                           c["selection"], c["selection"], fill)
            col = c["text"] if self.close_hover else c["muted"]
            self.create_line(cx - 3, cy - 3, cx + 3, cy + 3, fill=col, width=1.6)
            self.create_line(cx - 3, cy + 3, cx + 3, cy - 3, fill=col, width=1.6)

    def recolor(self, colors):
        self.c = colors
        self.configure(bg=colors[self.bg_key])
        self.draw()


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
ICON_STROKES = {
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

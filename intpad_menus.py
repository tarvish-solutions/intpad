"""Menus drawn like the rest of the app, on Windows and Linux.

The system's own menus cannot be restyled, so the menus are still built as
ordinary tk.Menu objects and this module draws them: the menu bar becomes a
row of buttons and every popup is a rounded, themed panel. The Mac keeps its
menu bar at the top of the screen.
"""
import sys
import tkinter as tk

from intpad_ui import PillButton, ui_scale


def _text(menu, index, option, default=""):
    try:
        return str(menu.entrycget(index, option))
    except tk.TclError:
        return default


def read_entries(menu):
    """The visible entries of a tk.Menu as dictionaries."""
    command = str(menu.cget("postcommand"))
    if command:
        menu.tk.call(command)           # lets the menu fill itself first
    last = menu.index("end")
    out = []
    for i in range(0 if last is None else last + 1):
        kind = menu.type(i)
        if kind == "tearoff":
            continue
        entry = {"index": i, "kind": kind}
        if kind != "separator":
            entry["label"] = _text(menu, i, "label")
            entry["accelerator"] = _text(menu, i, "accelerator")
            entry["enabled"] = _text(menu, i, "state") != "disabled"
        if kind in ("checkbutton", "radiobutton"):
            variable = _text(menu, i, "variable")
            wanted = _text(menu, i, "value" if kind == "radiobutton"
                           else "onvalue", "1")
            try:
                value = menu.getvar(variable)
            except tk.TclError:
                value = None
            if isinstance(value, bool):
                value = int(value)
            entry["on"] = str(value) == wanted
        if kind == "cascade":
            entry["menu"] = menu.nametowidget(_text(menu, i, "menu"))
        out.append(entry)
    return out


def _round_window(window):
    """Windows 11 rounds the corners and adds the soft shadow itself."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id()) \
            or window.winfo_id()
        value = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 33, ctypes.byref(value), ctypes.sizeof(value))
    except (OSError, AttributeError):
        pass


def title_bar(window, colors, dark):
    """Give the window's title bar the colour of the app (Windows 11)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())

        def put(attribute, number):
            value = ctypes.c_int(number)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))

        def bgr(colour):
            return int(colour[5:7] + colour[3:5] + colour[1:3], 16)
        put(20, int(dark))
        put(35, bgr(colors["panel_alt"]))
        put(36, bgr(colors["text"]))
    except (OSError, AttributeError, ValueError):
        pass


class Popup:
    """One open menu; a submenu is a Popup that belongs to another."""

    def __init__(self, app, menu, x, y, parent=None, beside=None):
        self.app, self.menu, self.parent = app, menu, parent
        self.child = self.child_row = None
        self.rows, self.current = [], -1
        c = self.c = app.colors()
        holder = parent.top if parent else app.root
        top = self.top = tk.Toplevel(holder, bg=c["border"])
        top.withdraw()
        top.overrideredirect(True)
        body = tk.Frame(top, bg=c["panel"], padx=5, pady=5)
        body.pack(padx=1, pady=1)
        self._fill(body, read_entries(menu))
        top.update_idletasks()
        width, height = top.winfo_reqwidth(), top.winfo_reqheight()
        screen_w, screen_h = top.winfo_screenwidth(), top.winfo_screenheight()
        if x + width > screen_w - 8:
            x = (beside - width) if beside is not None else screen_w - width - 8
        y = max(8, min(y, screen_h - height - 48))
        top.geometry(f"+{max(0, x)}+{y}")
        _round_window(top)
        top.deiconify()
        top.attributes("-topmost", True)
        top.lift()
        top.bind("<KeyPress>", self._key)

    def _fill(self, body, entries):
        c, font = self.c, (self.app.ui_font, 10)
        scale = ui_scale(body)
        # a very long menu is split into columns so that it stays on screen
        room = int((body.winfo_screenheight() - 120) / (27 * scale))
        column = used = 0
        frame = tk.Frame(body, bg=c["panel"])
        frame.grid(row=0, column=0, sticky="n")
        marks = any("on" in e for e in entries)
        for entry in entries:
            if used >= room:
                column, used = column + 1, 0
                frame = tk.Frame(body, bg=c["panel"])
                frame.grid(row=0, column=column, sticky="n", padx=(6, 0))
            used += 1
            if entry["kind"] == "separator":
                tk.Frame(frame, height=1, bg=c["border"]).pack(
                    fill=tk.X, padx=6, pady=4)
                continue
            row = tk.Frame(frame, bg=c["panel"], cursor="arrow")
            row.pack(fill=tk.X)
            colour = c["text"] if entry["enabled"] else c["control"]
            parts = []

            def label(value, side, fg, width=None, padx=0):
                w = tk.Label(row, text=value, bg=c["panel"], fg=fg, font=font,
                             anchor="w", bd=0, pady=3)
                if width:
                    w.configure(width=width)
                w.pack(side=side, padx=padx)
                parts.append(w)
            if marks:
                label("\u2713" if entry.get("on") else "", tk.LEFT, colour,
                      width=2, padx=(6, 0))
            label(entry["label"], tk.LEFT, colour,
                  padx=(2 if marks else 10, 10))
            if entry["kind"] == "cascade":
                label("\u203a", tk.RIGHT, c["muted"], padx=(16, 8))
            elif entry["accelerator"]:
                shortcut = entry["accelerator"].replace("Control", "Ctrl")
                label(shortcut, tk.RIGHT, c["muted"], padx=(24, 10))
            entry["widgets"] = [row] + parts
            n = len(self.rows)
            self.rows.append(entry)
            for widget in entry["widgets"]:
                widget.bind("<Enter>", lambda e, n=n: self.select(n, True))
                widget.bind("<ButtonRelease-1>",
                            lambda e, n=n: self.activate(n))

    # -- choosing ----------------------------------------------------------
    def _paint(self, n, on):
        entry = self.rows[n]
        colour = self.c["soft"] if on and entry["enabled"] else self.c["panel"]
        for widget in entry["widgets"]:
            widget.configure(bg=colour)

    def select(self, n, pointer=False):
        if 0 <= self.current < len(self.rows):
            self._paint(self.current, False)
        self.current = n
        self._paint(n, True)
        entry = self.rows[n]
        if pointer and self.child_row != n:
            self.close_child()
            if entry["kind"] == "cascade" and entry["enabled"]:
                self.open_child(n)

    def open_child(self, n):
        self.close_child()
        row = self.rows[n]["widgets"][0]
        right = self.top.winfo_rootx() + self.top.winfo_width() - 4
        self.child = Popup(self.app, self.rows[n]["menu"], right,
                           row.winfo_rooty() - 6, parent=self,
                           beside=self.top.winfo_rootx() + 4)
        self.child_row = n

    def close_child(self):
        if self.child:
            self.child.close()
            self.child = self.child_row = None

    def activate(self, n):
        entry = self.rows[n]
        if not entry["enabled"]:
            return
        if entry["kind"] == "cascade":
            self.open_child(n)
            self.child.step(1)
            self.child.top.focus_force()
            return
        self.app.close_menus()
        # run it once the menu is gone and the editor has the keyboard again
        self.app.root.after(1, self.menu.invoke, entry["index"])

    def step(self, direction):
        if not any(e["enabled"] for e in self.rows):
            return
        n = self.current
        while True:
            n = (n + direction) % len(self.rows) if n >= 0 else \
                (0 if direction > 0 else len(self.rows) - 1)
            if self.rows[n]["enabled"]:
                break
        self.close_child()
        self.select(n)

    def _key(self, e):
        if e.keysym == "Escape":
            if self.parent:
                self.parent.close_child()
                self.parent.top.focus_force()
            else:
                self.app.close_menus()
        elif e.keysym in ("Down", "Up"):
            self.step(1 if e.keysym == "Down" else -1)
        elif e.keysym in ("Return", "space") and self.current >= 0:
            self.activate(self.current)
        elif e.keysym == "Right" and self.current >= 0 and \
                self.rows[self.current]["kind"] == "cascade":
            self.activate(self.current)
        elif e.keysym == "Right":
            self.app.step_menubar(1)
        elif e.keysym == "Left":
            if self.parent:
                self.parent.close_child()
                self.parent.top.focus_force()
            else:
                self.app.step_menubar(-1)
        return "break"

    def chain(self):
        popup = self
        while popup:
            yield popup
            popup = popup.child

    def close(self):
        self.close_child()
        self.top.destroy()


class MenuFeatures:
    def setup_menus(self, menubar):
        """Show the menus in the app's style; False leaves the system's."""
        self.popup = None
        self.menu_buttons = []
        self._menu_focus = None
        self._menu_owner = -1
        if self.is_mac:
            return False
        app = self

        def tk_popup(menu, x, y, entry=""):     # every right-click menu too
            app.open_menu(menu, x, y)
        tk.Menu.tk_popup = tk_popup
        c = self.colors()
        bar = self.menubar = tk.Frame(self.root, bg=c["panel_alt"])
        bar.pack(fill=tk.X, side=tk.TOP, before=self.toolbar, padx=6)
        for i in range(menubar.index("end") + 1):
            if menubar.type(i) != "cascade":
                continue
            menu = menubar.nametowidget(menubar.entrycget(i, "menu"))
            n = len(self.menu_buttons)
            button = PillButton(
                bar, menubar.entrycget(i, "label"),
                lambda n=n: self.open_menubar(n), (self.ui_font, 10), c,
                "tool", "panel_alt", padx=9, pady=2)
            button.pack(side=tk.LEFT, pady=(3, 0))
            self.menu_buttons.append((button, menu))
            self._pills.append(button)
        self.root.bind("<F10>", lambda e: self.open_menubar(0), add="+")
        self.root.bind("<Configure>", self._menus_moved, add="+")
        return True

    def open_menu(self, menu, x, y, owner=-1):
        self.close_menus(restore=False)
        if self._menu_focus is None:
            self._menu_focus = self.root.focus_lastfor()
        self._menu_owner = owner
        popup = self.popup = Popup(self, menu, int(x), int(y))
        top = popup.top
        top.focus_force()
        try:
            top.grab_set()              # clicks elsewhere come here
        except tk.TclError:
            pass
        top.bind("<ButtonPress>", self._menu_click, add="+")
        top.bind("<Motion>", self._menu_motion, add="+")
        top.bind("<FocusOut>", lambda e: self.root.after(60, self._menu_blur,
                                                         popup), add="+")

    def open_menubar(self, n):
        button, menu = self.menu_buttons[n]
        self.open_menu(menu, button.winfo_rootx(),
                       button.winfo_rooty() + button.winfo_height() + 2, n)
        button.kind = "chip"
        button.draw()

    def step_menubar(self, direction):
        if self._menu_owner >= 0:
            self.open_menubar((self._menu_owner + direction)
                              % len(self.menu_buttons))

    def close_menus(self, restore=True):
        popup, self.popup = getattr(self, "popup", None), None
        for button, _menu in getattr(self, "menu_buttons", []):
            if button.kind != "tool":
                button.kind = "tool"
                button.draw()
        if popup is not None:
            try:
                popup.top.grab_release()
                popup.close()
            except tk.TclError:
                pass
        if restore:
            focus, self._menu_focus = getattr(self, "_menu_focus", None), None
            if focus is not None and focus.winfo_exists():
                focus.focus_set()

    def _inside(self, widget, x, y):
        return (widget.winfo_rootx() <= x < widget.winfo_rootx()
                + widget.winfo_width() and widget.winfo_rooty() <= y
                < widget.winfo_rooty() + widget.winfo_height())

    def _menu_click(self, e):
        if self.popup and not any(self._inside(p.top, e.x_root, e.y_root)
                                  for p in self.popup.chain()):
            self.close_menus()

    def _menu_motion(self, e):
        if self._menu_owner < 0:
            return
        for n, (button, _menu) in enumerate(self.menu_buttons):
            if n != self._menu_owner and self._inside(button, e.x_root,
                                                      e.y_root):
                self.open_menubar(n)
                return

    def _menu_blur(self, popup):
        """Another program was clicked: put the menu away."""
        if self.popup is popup and self.root.focus_displayof() is None:
            self.close_menus()

    def _menus_moved(self, e):
        if e.widget is self.root and self.popup:
            place = (self.root.winfo_x(), self.root.winfo_y(),
                     self.root.winfo_width(), self.root.winfo_height())
            if place != getattr(self, "_menu_place", place):
                self.close_menus()
            self._menu_place = place

"""Smooth scrolling for every text view, up and down and sideways.

A wheel step is spread over a few frames. Tk 8.6 on Windows ignores sideways
touchpad swipes and tilt wheels, so those messages are read here as well.
"""
import sys
import tkinter as tk

from intpad_ui import ui_scale

FRAME = 10          # milliseconds
SHARE = .34         # of the remaining distance moved each frame


class Glide:
    """The distance each view still has to travel."""

    def __init__(self, root):
        self.root = root
        self.left = {}                      # widget -> [x, y] pixels
        self.job = None
        self.scale = ui_scale(root)

    def push(self, widget, dx=0.0, dy=0.0):
        rest = self.left.setdefault(widget, [0.0, 0.0])
        for axis, value in enumerate((dx, dy)):
            if value:
                if rest[axis] * value < 0:  # turning round stops at once
                    rest[axis] = 0.0
                rest[axis] += value
        if self.job is None:
            self._step()

    def _step(self):
        self.job = None
        for widget, rest in list(self.left.items()):
            move = [0, 0]
            for axis in (0, 1):
                if abs(rest[axis]) < 1:
                    rest[axis] = 0.0
                    continue
                step = rest[axis] * SHARE
                if abs(step) < 1:
                    step = 1 if rest[axis] > 0 else -1
                move[axis] = int(step)
                rest[axis] -= move[axis]
            try:
                if move[0]:
                    widget.xview_scroll(move[0], "pixels")
                if move[1]:
                    widget.yview_scroll(move[1], "pixels")
            except tk.TclError:             # the view has been closed
                rest[0] = rest[1] = 0.0
            if not rest[0] and not rest[1]:
                del self.left[widget]
        if self.left:
            self.job = self.root.after(FRAME, self._step)

    def pixels(self, delta):
        """How far a wheel movement should travel."""
        if sys.platform == "darwin":
            return -delta * 9.0
        return -delta / 120 * 80 * self.scale

    def wheel(self, widget, event, sideways=False):
        number = getattr(event, "num", None)
        if number in (4, 5):
            delta = 120 if number == 4 else -120
        else:
            delta = event.delta
        distance = self.pixels(delta)
        if sideways:
            if str(widget.cget("wrap")) == "none":
                self.push(widget, dx=distance)
        else:
            self.push(widget, dy=distance)
        return "break"


def install(root):
    """Give every Text widget smooth wheel scrolling."""
    glide = Glide(root)

    def bind(sequence, sideways):
        root.bind_class("Text", sequence,
                        lambda e: glide.wheel(e.widget, e, sideways))
    bind("<MouseWheel>", False)
    bind("<Shift-MouseWheel>", True)
    if sys.platform.startswith("linux"):
        for button in (4, 5):
            bind(f"<Button-{button}>", False)
            bind(f"<Shift-Button-{button}>", True)
    return glide


# -- sideways swipes on Windows --------------------------------------------
WM_MOUSEHWHEEL = 0x020E


class SideWheel:
    """Collect sideways wheel messages and hand them to a callback.

    The window procedure only notes the number: calling into Tk from inside
    it is not safe, so a timer does the scrolling.
    """

    def __init__(self, root, moved):
        import ctypes
        from ctypes import wintypes
        self.root, self.moved, self.queue = root, moved, []
        self.ct = ctypes
        self.user = ctypes.WinDLL("user32")
        self.common = ctypes.WinDLL("comctl32")
        result = wintypes.LPARAM
        kind = ctypes.WINFUNCTYPE(
            result, wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
            wintypes.LPARAM, ctypes.c_size_t, ctypes.c_size_t)
        default = self.common.DefSubclassProc
        default.restype = result
        default.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                            wintypes.LPARAM]
        self.user.GetParent.restype = wintypes.HWND
        self.user.GetParent.argtypes = [wintypes.HWND]

        def procedure(hwnd, message, wparam, lparam, _id, _data):
            if message == WM_MOUSEHWHEEL:
                delta = (wparam >> 16) & 0xFFFF
                self.queue.append(delta - 0x10000 if delta > 0x7FFF else delta)
                return 0
            if message == 0x0082:       # the window is going away
                self.common.RemoveWindowSubclass(hwnd, self.procedure, 1)
                self.hooked.discard(hwnd)
            return default(hwnd, message, wparam, lparam)
        self.procedure = kind(procedure)        # must stay alive
        self.common.SetWindowSubclass.argtypes = [
            wintypes.HWND, kind, ctypes.c_size_t, ctypes.c_size_t]
        self.common.RemoveWindowSubclass.argtypes = [
            wintypes.HWND, kind, ctypes.c_size_t]
        self.hooked = set()
        self._poll()

    def watch(self, widget):
        """Listen to one widget's own window.

        Tk does not pass these messages on to the window around it, so each
        widget that the pointer can be over is watched itself.
        """
        hwnd = widget.winfo_id()
        if hwnd and hwnd not in self.hooked:
            self.common.SetWindowSubclass(hwnd, self.procedure, 1, 0)
            self.hooked.add(hwnd)

    def _poll(self):
        busy = bool(self.queue)
        if busy:
            total, self.queue[:] = sum(self.queue), []
            self.moved(total)
        self.root.after(FRAME if busy else 40, self._poll)


def side_wheel(root, glide):
    """Start listening; None where it is not needed or not possible."""
    if sys.platform != "win32":
        return None

    def moved(delta):
        x, y = root.winfo_pointerxy()
        widget = root.winfo_containing(x, y)
        if widget is None:
            return
        distance = delta / 120 * 80 * glide.scale   # right is positive
        if widget.winfo_class() == "Text":
            if str(widget.cget("wrap")) == "none":
                widget.event_generate("<<SideScroll>>")
                glide.push(widget, dx=distance)
            return
        while widget is not None:       # a tab inside the tab strip
            if getattr(widget, "side_scroll", None):
                widget.side_scroll(distance)
                return
            widget = widget.master
    try:
        watcher = SideWheel(root, moved)
    except (OSError, AttributeError):
        return None

    def seen(event):
        if isinstance(event.widget, tk.Misc):
            watcher.watch(event.widget)
    for kind in ("Text", "Canvas", "Frame"):
        for sequence in ("<Map>", "<Enter>"):
            root.bind_class(kind, sequence, seen, add="+")
    return watcher

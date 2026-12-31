"""Split view: two editors side by side or one above the other.

The second view is a Tk "peer" of a document's text widget, so it shares the
text, undo history and highlighting while keeping its own cursor and scroll
position. It can show the current tab again or any other open tab.
SplitFeatures is mixed into the main application class.
"""
import tkinter as tk

import intpad_longline
from intpad_ui import PillButton


class PeerText(tk.Text):
    """A second window onto the text held by another Text widget."""

    def __init__(self, master, source, **options):
        self.widgetName = "text"
        tk.BaseWidget._setup(self, master, {})
        args = []
        for name, value in options.items():
            args += ["-" + name, value]
        self.tk.call(source._w, "peer", "create", self._w, *args)


def _shared(name):
    return property(lambda self: getattr(self.source, name),
                    lambda self, value: setattr(self.source, name, value))


def make_view_class(EditorPane):
    class SplitPane(EditorPane):
        """An EditorPane that edits another pane's document."""
        path = _shared("path")
        dirty = _shared("dirty")
        eol = _shared("eol")
        language = _shared("language")
        disk_time = _shared("disk_time")
        untitled_name = _shared("untitled_name")

        def __init__(self, app, source):
            self.source = source
            tk.Frame.__init__(self, app.editor_host, bg=app.colors()["panel"])
            self.setup(app, "")

        @property
        def doc(self):
            return self.source

        def create_text(self, **options):
            view = PeerText(self.text_frame, self.source.text, **options)
            if getattr(self.source.text, "soft", False):
                intpad_longline.install(view)
                view.configure(wrap=tk.CHAR)
            return view

        def load(self, _text):
            pass                        # the text is already there

        def schedule_secrets(self):
            pass                        # the main view does the scanning

        def title(self):
            return self.source.title()
    return SplitPane


class SplitFeatures:
    def setup_split(self):
        self.split_view = None
        self.split_box = None
        self.split_mode = None          # "side" or "stacked"
        self.split_ratio = 0.5

    def all_views(self):
        return self.docs + ([self.split_view] if self.split_view else [])

    def place_panes(self):
        side = self.split_mode == "side"
        ratio = self.split_ratio if self.split_mode else 1.0
        # Markdown tabs have a bar above, and may share the width with a preview
        md = self.markdown_pane()
        top = self.md_bar_height if md is not None else 0
        half = md is not None and self.markdown_mode() == "split"
        # Only the tab on show follows the window's size. The others keep a
        # fixed one underneath: with a hundred tabs, resizing all of them on
        # every step made the app stall.
        width = max(1, self.editor_host.winfo_width())
        height = max(1, self.editor_host.winfo_height() - top)
        for pane in self.docs:
            if pane is self.main_pane:
                pane.place_forget()
                pane.place(x=0, y=top,
                           relwidth=0.5 if half else ratio if side else 1,
                           relheight=1 if side or not self.split_mode
                           else ratio, height=-top)
                continue
            if getattr(getattr(pane, "text", None), "soft", False):
                pane.place_forget()     # too costly to keep laid out, hidden
                continue
            info = pane.place_info()
            if not info or info.get("relwidth"):
                pane.place_forget()
                pane.place(x=0, y=top, width=width, height=height)
        if self.active is not None and self.main_pane is not None:
            self.main_pane.lift()
        if not self.split_mode:
            return
        box = self.split_box
        box.place_forget()
        if side:
            box.place(relx=ratio, rely=0, relwidth=1 - ratio, relheight=1)
        else:
            box.place(relx=0, rely=ratio, relwidth=1, relheight=1 - ratio)
        box.lift()

    md_bar_height = 44

    def split(self, mode="side", source=None):
        if source is None:                  # keep what the view shows
            source = (self.split_view.source if self.split_view
                      else self.main_pane)
        if source is None or getattr(source, "large", False):
            return
        self.close_split()
        c = self.colors()
        self.split_mode = mode
        box = self.split_box = tk.Frame(self.editor_host, bg=c["panel"])
        side = mode == "side"
        sash = tk.Frame(box, bg=c["border"],
                        cursor="sb_h_double_arrow" if side
                        else "sb_v_double_arrow")
        if side:
            sash.configure(width=5)
            sash.pack(side=tk.LEFT, fill=tk.Y)
        else:
            sash.configure(height=5)
            sash.pack(side=tk.TOP, fill=tk.X)
        sash.bind("<B1-Motion>", self._drag_sash)

        head = tk.Frame(box, bg=c["panel_alt"])
        head.pack(side=tk.TOP, fill=tk.X)
        picker = PillButton(head, "", None, (self.ui_font, 10), c, "ghost",
                            "panel_alt", padx=10, pady=3)
        menu = tk.Menu(picker, tearoff=0)

        def fill():
            menu.delete(0, tk.END)
            for pane in self.docs:
                menu.add_command(
                    label=pane.title(),
                    command=lambda p=pane: self.split(self.split_mode, p))
        def popup():
            fill()
            menu.tk_popup(picker.winfo_rootx(),
                          picker.winfo_rooty() + picker.winfo_height())
        picker.command = popup
        picker.pack(side=tk.LEFT, padx=4, pady=2)
        close = PillButton(head, "\u2715", self.close_split,
                           (self.ui_font, 10), c, "ghost", "panel_alt",
                           padx=7, pady=3)
        close.pack(side=tk.RIGHT, padx=4, pady=2)
        self.split_head = (head, picker, close, sash)

        view = self.split_view = self.view_class(self, source)
        view.pack(in_=box, side=tk.TOP, fill=tk.BOTH, expand=True)
        view.lift()
        self._md_state = None
        self.update_markdown()              # the preview gives way to the split
        self.place_panes()
        view.lift()
        self.style_split()
        view.text.mark_set("insert", source.text.index("insert"))
        view.text.see("insert")
        view.text.focus_set()
        self.set_active(view)

    def style_split(self):
        if not self.split_view:
            return
        c = self.colors()
        head, picker, close, sash = self.split_head
        self.split_box.configure(bg=c["panel"])
        sash.configure(bg=c["border"])
        head.configure(bg=c["panel_alt"])
        picker.recolor(c)
        picker.set_text(self.split_view.doc.title() + "  \u25be")
        close.recolor(c)

    def _drag_sash(self, e):
        host = self.editor_host
        if self.split_mode == "side":
            at = (e.x_root - host.winfo_rootx()) / max(1, host.winfo_width())
        else:
            at = (e.y_root - host.winfo_rooty()) / max(1, host.winfo_height())
        self.split_ratio = min(0.8, max(0.2, at))
        self.place_panes()

    def close_split(self):
        if not self.split_view:
            return
        view, self.split_view = self.split_view, None
        was_active = self.active is view
        view.destroy()
        self.split_box.destroy()
        self.split_box = self.split_mode = None
        if was_active:
            self.active = None
            self.set_active(view.source)
        self.place_panes()

    def split_side(self):
        self.split("side")

    def split_stacked(self):
        self.split("stacked")

    def open_in_other_view(self):
        if self.active is not None:
            self.split(self.split_mode or "side", self.active.doc)

    def doc_changed(self, doc):
        self.markdown_changed(doc)
        for view in self.all_views():
            if view.doc is doc:
                view.schedule_gutter()

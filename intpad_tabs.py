"""Tab actions: the right-click menu, drag to reorder, closing many at once
and dropping files onto the window.

TabFeatures is mixed into the main application class.
"""
import tkinter as tk
from pathlib import Path

from intpad_ui import messagebox

try:                        # file drag and drop needs the tkdnd extension
    from tkinterdnd2 import DND_FILES, TkinterDnD
except ImportError:
    DND_FILES = TkinterDnD = None


class TabFeatures:
    def select_tab(self, pane):
        """Show a tab and give it the keyboard."""
        self.set_active(pane)
        if self.active is pane:
            pane.text.focus_set()

    def bind_new_tab_space(self, *widgets):
        """Double-click on the empty part of the tab bar opens a new tab."""
        for widget in widgets:
            widget.bind("<Double-Button-1>",
                        lambda e: e.widget is not None and self.new_tab())

    def drop_tab(self, pane, x_root):
        """A tab was dragged along the strip and let go."""
        if pane not in self.docs:
            return
        others = [p for p in self.docs if p is not pane]
        at = sum(1 for p in others
                 if p._tab.winfo_rootx() + p._tab.winfo_width() / 2 < x_root)
        others.insert(at, pane)
        self.docs = others
        self.refresh_tabs()

    def tab_menu(self, pane, event):
        self.select_tab(pane)
        menu = tk.Menu(self.root, tearoff=0)
        for label, command in (
                ("Close", lambda: self.close_pane(pane)),
                ("Close Others", lambda: self.close_tabs("others")),
                ("Close All Unchanged", self.close_all_unchanged),
                ("Close All", self.close_all),
                (None, None),
                ("Save", self.save_active),
                ("Save As...", self.save_active_as),
                ("Rename or Move...", self.rename_file),
                (None, None),
                ("Copy Full Path", self.copy_file_path),
                ("Open Containing Folder", self.open_containing_folder),
                ("Read-Only On / Off", self.toggle_read_only),
                ("Show in Other View", self.open_in_other_view)):
            if label is None:
                menu.add_separator()
            else:
                menu.add_command(label=label, command=command)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _drop_panes(self, panes):
        """Close tabs without asking; the caller has settled unsaved work."""
        keep = self.active.doc if self.active else None
        if self.split_view and self.split_view.source in panes:
            self.close_split()
        for pane in panes:
            if pane.path:
                self.closed_paths.append(pane.path)
            self.docs.remove(pane)
            pane.destroy()
        self.active = self.main_pane = None
        if not self.docs:
            self.new_tab()
        else:
            self.select_tab(keep if keep in self.docs else self.docs[-1])
        self.refresh_tabs()

    def close_all_unchanged(self):
        clean = [p for p in self.docs if not p.dirty]
        if not clean:
            self.status("Every open tab has unsaved changes")
            return
        self._drop_panes(clean)
        self.status(f"Closed {len(clean)} unchanged tab(s)")

    def close_all(self):
        unsaved = [p for p in self.docs if p.dirty]
        if unsaved:
            names = "\n".join(p.title().rstrip(" *") for p in unsaved[:10])
            if len(unsaved) > 10:
                names += f"\n... and {len(unsaved) - 10} more"
            answer = messagebox.askyesnocancel(
                "Close All",
                f"{len(unsaved)} tab(s) have unsaved changes:\n\n{names}\n\n"
                "Yes saves them all. No closes them and DISCARDS the changes.")
            if answer is None:
                return
            if answer:
                for pane in unsaved:
                    self.select_tab(pane)
                    if not self.save_pane(pane):
                        return
        self._drop_panes(list(self.docs))

    # -- drag and drop -----------------------------------------------------
    def setup_drop(self):
        self.drop_ready = False
        if TkinterDnD is None:
            return
        try:
            TkinterDnD._require(self.root)
            self.drop_ready = True
        except Exception:
            return
        self.accept_drop(self.tabbar, self.tab_canvas, self.tab_inner,
                         self.editor_host, self.statusbar)

    def accept_drop(self, *widgets):
        if not getattr(self, "drop_ready", False):
            return
        for widget in widgets:
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", self._on_drop)

    def _on_drop(self, event):
        paths = self.root.tk.splitlist(event.data)
        # open after the drag finishes, so a question box cannot freeze it
        self.root.after(30, self.open_dropped, paths)
        return event.action

    def open_dropped(self, paths):
        for path in paths:
            if Path(path).is_file():
                self.open_path(path)
            elif Path(path).is_dir():
                self.show_workspace(path)

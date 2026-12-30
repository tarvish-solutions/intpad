"""Macro recording and playback.

A macro is a list of steps: ["text", "abc"], ["key", keysym, state] for
editing keys, and ["cmd", name] for editor commands from menus or shortcuts.
MacroFeatures is mixed into the main application class.
"""
import sys
import tkinter as tk
from tkinter import messagebox, simpledialog

# editor commands a macro can remember
RECORDABLE = (
    "sort_ascending", "sort_descending", "remove_duplicate_lines",
    "remove_empty_lines", "trim_trailing_space", "join_lines",
    "move_line_up", "move_line_down", "duplicate_line", "delete_line",
    "toggle_comment", "toggle_bookmark", "next_bookmark",
    "previous_bookmark", "insert_date_time", "select_all",
    "delete_selection", "find_next", "find_previous",
)
EDIT_KEYS = {"Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next",
             "BackSpace", "Delete", "Return", "Tab", "ISO_Left_Tab"}
SHIFT = 0x1
# macOS: Command (0x8) acts as Ctrl, and Option is 0x10
CTRL = 0xC if sys.platform == "darwin" else 0x4
ALT = {"win32": 0x20000, "darwin": 0x10}.get(sys.platform, 0x8)


class MacroFeatures:
    def setup_macros(self):
        """Call before menus and key bindings are made."""
        self.recording = None
        self._replaying = False
        self.macro = self.config.get("macro", [])
        for name in RECORDABLE:
            self._make_recordable(name)
        self.root.bind_class("IntPadMacro", "<KeyPress>", self._record_key)

    def _make_recordable(self, name):
        original = getattr(self, name)

        def run():
            if self.recording is not None and not self._replaying:
                self.recording.append(["cmd", name])
            return original()
        setattr(self, name, run)

    def _record_key(self, e):
        if self.recording is None or self._replaying:
            return None
        if getattr(e.widget.pane, "column", None):
            return None                     # column typing is not recorded
        key = "Return" if e.keysym == "KP_Enter" else e.keysym
        ctrl, alt = bool(e.state & CTRL), bool(e.state & ALT)
        altgr = ctrl and alt
        if key in EDIT_KEYS:
            if not alt:
                self.recording.append(["key", key, e.state & (SHIFT | CTRL)])
        elif ctrl and not alt and key.lower() in ("a", "c", "x", "v", "y", "z"):
            self.recording.append(["key", key, e.state & (SHIFT | CTRL)])
        elif e.char and e.char.isprintable() and (altgr or not (ctrl or alt)):
            if self.recording and self.recording[-1][0] == "text":
                self.recording[-1][1] += e.char
            else:
                self.recording.append(["text", e.char])
        return None

    def toggle_recording(self):
        if self.recording is None:
            self.recording = []
            self.status("\u25cf Recording macro. Ctrl+Shift+R stops.")
            return
        steps, self.recording = self.recording, None
        if steps:
            self.macro = steps
            self.config["macro"] = steps
            self.save_config_now()
            self.status("Macro recorded. Ctrl+Shift+P plays it.")
        else:
            self.status("Nothing was recorded")

    def _play_once(self, text, steps):
        for step in steps:
            if step[0] == "text":
                if text.tag_ranges("sel"):
                    text.delete("sel.first", "sel.last")
                text.insert("insert", step[1])
                text.see("insert")
            elif step[0] == "key":
                text.event_generate("<KeyPress>", keysym=step[1], state=step[2])
            elif step[0] == "cmd" and step[1] in RECORDABLE:
                getattr(self, step[1])()

    def _play(self, steps, times=1, to_end=False):
        pane = self.active
        if self.recording is not None:
            self.status("Stop recording first (Ctrl+Shift+R)")
            return
        if pane is None or not steps:
            self.status("No macro yet. Ctrl+Shift+R starts recording.")
            return
        text = pane.text
        text.focus_force()
        text.update_idletasks()
        text.edit_separator()
        text.configure(autoseparators=False)
        self._replaying = True
        done = 0
        try:
            while done < (100000 if to_end else times):
                line = int(text.index("insert").split(".")[0])
                total = int(text.index("end-1c").split(".")[0])
                self._play_once(text, steps)
                done += 1
                if to_end:
                    now = int(text.index("insert").split(".")[0])
                    count = int(text.index("end-1c").split(".")[0])
                    if count >= total and (now <= line or now - line < count - total + 1):
                        break
                    if count < total and now >= count:
                        break
        finally:
            self._replaying = False
            text.configure(autoseparators=True)
            text.edit_separator()
        self.status(f"Macro played {done} time(s)")

    def play_macro(self):
        self._play(self.macro)

    def play_macro_many(self):
        times = simpledialog.askinteger(
            "Run Macro", "How many times?", parent=self.root,
            minvalue=1, maxvalue=100000)
        if times:
            self._play(self.macro, times)

    def play_macro_to_end(self):
        self._play(self.macro, to_end=True)

    def save_macro(self):
        if not self.macro:
            messagebox.showinfo("Save macro", "Record a macro first.")
            return
        name = simpledialog.askstring("Save Macro", "Name for this macro:",
                                      parent=self.root)
        if name and name.strip():
            self.config.setdefault("macros", {})[name.strip()] = self.macro
            self.save_config_now()
            self.status(f"Saved macro '{name.strip()}'")

    def delete_saved_macro(self, name):
        if messagebox.askyesno("Delete macro", f"Delete the macro '{name}'?"):
            self.config.get("macros", {}).pop(name, None)
            self.save_config_now()

    def macro_shortcuts(self):
        m = "Command" if sys.platform == "darwin" else "Control"
        return {f"<{m}-Shift-R>": self.toggle_recording,
                f"<{m}-Shift-P>": self.play_macro}

    def macro_menu(self, parent):
        menu = tk.Menu(parent, tearoff=0)

        def fill():
            menu.delete(0, tk.END)
            menu.add_command(
                label="Stop Recording" if self.recording is not None
                else "Start Recording", accelerator="Ctrl+Shift+R",
                command=self.toggle_recording)
            menu.add_command(label="Play", accelerator="Ctrl+Shift+P",
                             command=self.play_macro)
            menu.add_command(label="Run Several Times...",
                             command=self.play_macro_many)
            menu.add_command(label="Run to End of File",
                             command=self.play_macro_to_end)
            menu.add_separator()
            menu.add_command(label="Save Recorded Macro...",
                             command=self.save_macro)
            saved = self.config.get("macros", {})
            if saved:
                remove = tk.Menu(menu, tearoff=0)
                for name in sorted(saved):
                    menu.add_command(
                        label=name,
                        command=lambda n=name: self._play(saved[n]))
                    remove.add_command(
                        label=name,
                        command=lambda n=name: self.delete_saved_macro(n))
                menu.add_cascade(label="Delete Saved Macro", menu=remove)

        menu.configure(postcommand=fill)
        fill()
        return menu

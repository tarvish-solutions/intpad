"""The rest of the View menu: post-it and distraction free modes, symbols,
hiding lines, fold levels, scrolling two views together and text direction.

ViewMenuFeatures is mixed into the main application class.
"""
import os
import subprocess
import sys
import tkinter as tk
import webbrowser
from pathlib import Path

from intpad_ui import PillButton
from intpad_views import fold_end

BROWSER_TYPES = {".htm", ".html", ".xhtml", ".svg", ".xml"}
EOL_NAMES = {"CRLF": "CR LF", "CR": "CR", "LF": "LF"}


def fold_blocks(lines):
    """(first line index, last line index, level) of every indented block."""
    blocks, open_ends = [], []
    for i in range(len(lines)):
        while open_ends and i > open_ends[-1]:
            open_ends.pop()
        end = fold_end(lines, i)
        if end is not None:
            open_ends.append(end)
            blocks.append((i, end, len(open_ends)))
    return blocks


class ViewMenuFeatures:
    # -- menu --------------------------------------------------------------
    def extra_view_menu(self, view):
        self.quiet_mode = None          # "postit" or "free"
        self._quiet_saved = None
        self.show_eol_var = tk.BooleanVar(value=bool(self.config.get("show_eol")))
        self.sync_v_var = tk.BooleanVar(value=False)
        self.sync_h_var = tk.BooleanVar(value=False)
        self.monitor_var = tk.BooleanVar(value=False)
        self._eol_labels, self._sync_last, self._sync_job = [], None, None

        def sub(label, parent=view):
            menu = tk.Menu(parent, tearoff=0)
            parent.add_cascade(label=label, menu=menu)
            return menu

        view.add_separator()
        view.add_command(label="Post-It", accelerator="F12",
                         command=lambda: self.quiet("postit"))
        view.add_command(label="Distraction Free Mode",
                         command=lambda: self.quiet("free"))
        current = sub("View Current File in")
        current.add_command(label="Web Browser", command=self.view_in_browser)
        current.add_command(label="Markdown Preview",
                            command=lambda: self.set_markdown_mode("preview"))
        current.add_command(label="New Window",
                            command=self.view_in_new_window)

        symbols = sub("Show Symbol")
        symbols.add_checkbutton(label="Show Spaces and Tabs",
                                variable=self.spaces_var,
                                command=self.toggle_spaces)
        symbols.add_checkbutton(label="Show End of Line",
                                variable=self.show_eol_var,
                                command=self.toggle_eol)
        symbols.add_command(label="Show All Characters",
                            command=self.show_all_characters)

        move = sub("Move/Clone Current Document")
        move.add_command(label="Move to Other View",
                         command=self.move_to_other_view)
        move.add_command(label="Clone to Other View",
                         command=self.open_in_other_view)
        move.add_command(label="Open in New Window",
                         command=self.view_in_new_window)

        tabs = sub("Tab")
        for n in range(1, 10):
            tabs.add_command(label=f"Tab {n}",
                             command=lambda n=n: self.go_to_tab(n - 1))
        tabs.add_separator()
        tabs.add_command(label="First Tab", command=lambda: self.go_to_tab(0))
        tabs.add_command(label="Last Tab", command=lambda: self.go_to_tab(-1))
        tabs.add_command(label="Next Tab", command=self.next_tab)
        tabs.add_command(label="Previous Tab", command=self.prev_tab)
        tabs.add_command(label="Move Tab Forward",
                         command=lambda: self.shift_tab(1))
        tabs.add_command(label="Move Tab Backward",
                         command=lambda: self.shift_tab(-1))

        view.add_command(label="Focus on Another View", accelerator="F8",
                         command=self.focus_other_view)
        view.add_command(label="Hide Lines", accelerator="Alt+H",
                         command=self.hide_lines)
        view.add_command(label="Show Hidden Lines",
                         command=self.show_hidden_lines)
        view.add_command(label="Fold Current Level",
                         command=self.fold_current)
        view.add_command(label="Unfold Current Level",
                         command=self.unfold_current)
        for label, fold in (("Fold Level", True), ("Unfold Level", False)):
            levels = sub(label)
            for n in range(1, 9):
                levels.add_command(
                    label=str(n),
                    command=lambda n=n, f=fold: self.fold_level(n, f))

        view.add_separator()
        view.add_command(label="Summary...", command=self.show_summary)
        view.add_command(label="Folder as Workspace...",
                         command=self.open_workspace)
        view.add_command(label="Function List...", accelerator="F4",
                         command=self.function_list)
        view.add_separator()
        view.add_checkbutton(label="Synchronize Vertical Scrolling",
                             variable=self.sync_v_var, command=self._sync_start)
        sync_v = view.index("end")
        view.add_checkbutton(label="Synchronize Horizontal Scrolling",
                             variable=self.sync_h_var, command=self._sync_start)
        sync_h = view.index("end")
        view.add_separator()
        view.add_command(label="Text Direction RTL",
                         command=lambda: self.text_direction(True))
        view.add_command(label="Text Direction LTR",
                         command=lambda: self.text_direction(False))
        view.add_separator()
        view.add_checkbutton(label="Monitoring (tail -f)",
                             variable=self.monitor_var,
                             command=self.toggle_monitoring)
        monitor = view.index("end")

        def states():
            pane = self.active.doc if self.active else None
            for index in (sync_v, sync_h):
                view.entryconfigure(
                    index, state="normal" if self.split_view else "disabled")
            self.monitor_var.set(bool(getattr(pane, "monitoring", False)))
            view.entryconfigure(
                monitor, state="normal" if pane and pane.path else "disabled")
        view.configure(postcommand=states)
        self.root.after(400, self._symbol_tick)

    def view_shortcuts(self):
        return {"<F12>": lambda: self.quiet(self.quiet_mode or "postit"),
                "<F8>": self.focus_other_view,
                "<Alt-h>": self.hide_lines,
                "<Alt-Key-0>": self.fold_all,
                "<Alt-parenright>": self.unfold_all}

    # -- post-it and distraction free ---------------------------------------
    def quiet(self, mode):
        """Show the text alone. Calling it again brings everything back."""
        if self.quiet_mode:
            self._leave_quiet()
            return
        root = self.root
        saved = [(w, w.pack_info()) for w in root.pack_slaves()]
        self._quiet_saved = {
            "packed": saved, "dock": bool(self.dock_var.get()),
            "top": bool(root.attributes("-topmost")),
            "full": bool(root.attributes("-fullscreen")),
            "padx": {p: p.text.cget("padx") for p in self.all_views()}}
        self.quiet_mode = mode
        for widget, _info in saved:
            if widget is not self.vpaned:
                widget.pack_forget()
        if self.dock_var.get():
            self.dock_var.set(False)
            self.toggle_dock()
        if mode == "postit":
            root.attributes("-topmost", True)
        else:
            root.attributes("-fullscreen", True)
            root.update_idletasks()
            margin = max(20, root.winfo_width() // 6)
            for pane in self.all_views():
                pane.text.configure(padx=margin)
        c = self.colors()
        self._quiet_exit = PillButton(
            root, "Exit  F12", lambda: self.quiet(mode), (self.ui_font, 9), c,
            "soft", "panel", padx=10, pady=3)
        self._quiet_exit.place(relx=1.0, x=-22, y=8, anchor="ne")

    def _leave_quiet(self):
        saved, root = self._quiet_saved, self.root
        self.quiet_mode = None
        self._quiet_exit.destroy()
        for widget in root.pack_slaves():
            widget.pack_forget()
        for widget, info in saved["packed"]:
            if widget.winfo_exists():
                info.pop("in", None)
                widget.pack(**info)
        root.attributes("-topmost", saved["top"])
        root.attributes("-fullscreen", saved["full"])
        for pane in self.all_views():
            pane.text.configure(padx=saved["padx"].get(
                pane, next(iter(saved["padx"].values()), 8)))
        if saved["dock"] != bool(self.dock_var.get()):
            self.dock_var.set(saved["dock"])
            self.toggle_dock()

    # -- the current file elsewhere -----------------------------------------
    def view_in_browser(self):
        pane = self.active.doc if self.active else None
        if pane is None or not pane.path \
                or Path(pane.path).suffix.lower() not in BROWSER_TYPES:
            self.status("Save this as an HTML, SVG or XML file first")
            return
        webbrowser.open(Path(pane.path).resolve().as_uri())

    def view_in_new_window(self):
        pane = self.active.doc if self.active else None
        if pane is None or not pane.path or not Path(pane.path).is_file():
            self.status("Save the file first")
            return
        program = [sys.executable]
        if not getattr(sys, "frozen", False):
            program.append(str(Path(__file__).with_name("smart_notepad.py")))
        subprocess.Popen(program + [pane.path], env=dict(
            os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"))

    # -- views and tabs -----------------------------------------------------
    def move_to_other_view(self):
        """Show this tab on the other side, and another one here."""
        pane = self.active.doc if self.active else None
        if pane is None or len(self.docs) < 2:
            self.status("Open a second tab first")
            return
        at = self.docs.index(pane)
        other = self.docs[at - 1 if at else 1]
        self.close_split()
        self.select_tab(other)
        self.split(self.split_mode or "side", pane)

    def focus_other_view(self):
        if not self.split_view:
            self.status("Split the view first")
            return
        to = self.main_pane if self.active is self.split_view \
            else self.split_view
        self.set_active(to)
        to.text.focus_set()

    def go_to_tab(self, index):
        if -len(self.docs) <= index < len(self.docs):
            self.select_tab(self.docs[index])

    def shift_tab(self, step):
        if self.active:
            self.move_tab(self.active.doc, step)

    # -- hiding and folding --------------------------------------------------
    def hide_lines(self):
        pane = self.active
        if pane is None or getattr(pane, "large", False):
            return
        text = pane.text
        if text.tag_ranges("sel"):
            first = int(text.index("sel.first").split(".")[0])
            last = int(text.index("sel.last -1c").split(".")[0])
        else:
            first = last = int(text.index("insert").split(".")[0])
        end = int(text.index("end-1c").split(".")[0])
        if first == 1 and last >= end:
            self.status("Leave at least one line showing")
            return
        tag = f"fold:hidden{first}"
        text.tag_configure(tag, elide=True)
        text.tag_add(tag, f"{first}.0", f"{last + 1}.0")
        text.tag_remove("sel", "1.0", "end")
        text.mark_set("insert", f"{max(1, first - 1)}.end" if first > 1
                      else f"{last + 1}.0")
        pane.schedule_gutter()
        self.status(f"Hid {last - first + 1} line(s): "
                    "View > Show Hidden Lines brings them back")

    def show_hidden_lines(self):
        if self.active:
            for tag in self.fold_tags(self.active):
                if tag.startswith("fold:hidden"):
                    self.active.text.tag_delete(tag)
            self.active.schedule_gutter()

    def _fold(self, pane, first, end):
        tag = f"fold:{first + 1}"
        pane.text.tag_configure(tag, elide=True)
        pane.text.tag_add(tag, f"{first + 2}.0", f"{end + 2}.0")

    def _block_at_cursor(self, pane):
        line = int(pane.text.index("insert").split(".")[0]) - 1
        inside = [b for b in fold_blocks(pane.get_text().split("\n"))
                  if b[0] <= line <= b[1]]
        return inside[-1] if inside else None

    def fold_current(self):
        pane = self.active
        if pane is None or getattr(pane, "large", False):
            return
        block = self._block_at_cursor(pane)
        if block is None:
            self.status("The cursor is not inside an indented block")
            return
        pane.text.mark_set("insert", f"{block[0] + 1}.end")
        self._fold(pane, block[0], block[1])
        pane.schedule_gutter()

    def unfold_current(self):
        pane = self.active
        if pane is None or getattr(pane, "large", False):
            return
        block = self._block_at_cursor(pane)
        if block:
            pane.text.tag_delete(f"fold:{block[0] + 1}")
            pane.schedule_gutter()

    def fold_level(self, level, fold):
        pane = self.active
        if pane is None or getattr(pane, "large", False):
            return
        for first, end, depth in fold_blocks(pane.get_text().split("\n")):
            if depth == level:
                if fold:
                    self._fold(pane, first, end)
                else:
                    pane.text.tag_delete(f"fold:{first + 1}")
        pane.schedule_gutter()

    # -- symbols and direction ----------------------------------------------
    def toggle_eol(self):
        self.config["show_eol"] = bool(self.show_eol_var.get())
        self.save_config_now()
        self._draw_eol()

    def show_all_characters(self):
        on = not (self.show_eol_var.get() and self.spaces_var.get())
        self.show_eol_var.set(on)
        self.spaces_var.set(on)
        self.toggle_spaces()
        self.toggle_eol()

    def _draw_eol(self):
        for mark in self._eol_labels:
            mark.destroy()
        self._eol_labels = []
        pane = self.active
        self._eol_key = None
        if not self.show_eol_var.get() or pane is None \
                or getattr(pane, "large", False):
            return
        text, c = pane.text, self.colors()
        name = EOL_NAMES.get(pane.eol, "LF")
        first = int(text.index("@0,0").split(".")[0])
        last = int(text.index(f"@0,{text.winfo_height()}").split(".")[0])
        end = int(text.index("end-1c").split(".")[0])
        for n in range(first, min(last + 1, end)):
            box = text.bbox(f"{n}.end")
            if not box:
                continue
            mark = tk.Label(text, text=name, bd=0, padx=2, pady=0,
                            bg=c["border"], fg=c["muted"],
                            font=(self.ui_font, 7))
            mark.place(x=box[0] + 3, y=box[1] + box[3] // 2, anchor="w")
            self._eol_labels.append(mark)

    def text_direction(self, right):
        """Lines start from the right, for right-to-left languages."""
        pane = self.active.doc if self.active else None
        if pane is None:
            return
        pane.rtl = right
        for view in self.all_views():
            if view.doc is pane:
                view.text.tag_configure("rtl", justify="right")
                view.text.tag_remove("rtl", "1.0", "end")
                if right:
                    view.text.tag_add("rtl", "1.0", "end")

    def _symbol_tick(self):
        try:
            pane = self.active
            if pane is not None and getattr(pane.doc, "rtl", False):
                pane.text.tag_configure("rtl", justify="right")
                pane.text.tag_add("rtl", "1.0", "end")
            if pane is not None and self.show_eol_var.get():
                key = (str(pane), pane.text.index("@0,0"), pane.eol,
                       pane.text.xview()[0], pane.text.winfo_width(),
                       pane.get_text())
                if key != getattr(self, "_eol_key", None):
                    self._draw_eol()
                    self._eol_key = key
            elif self._eol_labels:
                self._draw_eol()
        except tk.TclError:
            pass
        self.root.after(150, self._symbol_tick)

    # -- scrolling two views together ----------------------------------------
    def _sync_start(self):
        self._sync_last = None
        if self._sync_job is None:
            self._sync_tick()

    def _sync_tick(self):
        self._sync_job = None
        vertical, sideways = self.sync_v_var.get(), self.sync_h_var.get()
        if not (vertical or sideways):
            return
        if self.split_view and self.main_pane:
            texts = [self.main_pane.text, self.split_view.text]
            now = [(t.yview()[0], t.xview()[0]) for t in texts]
            last = self._sync_last
            if last and last[0] == texts:
                for i, other in ((0, 1), (1, 0)):
                    dy = now[i][0] - last[1][i][0]
                    dx = now[i][1] - last[1][i][1]
                    if (vertical and dy) or (sideways and dx):
                        if vertical and dy:
                            texts[other].yview_moveto(now[other][0] + dy)
                        if sideways and dx:
                            texts[other].xview_moveto(now[other][1] + dx)
                        texts[other].update_idletasks()
                        now[other] = (texts[other].yview()[0],
                                      texts[other].xview()[0])
                        break
            self._sync_last = (texts, now)
        self._sync_job = self.root.after(30, self._sync_tick)

"""Make it yours: colours and font (Style Configurator) and keyboard shortcuts
(Shortcut Mapper). CustomFeatures is mixed into the main application class.
"""
import sys
import tkinter as tk
from tkinter import colorchooser, font as tkfont, ttk

from intpad_mackeys import translate
from intpad_ui import PillButton, messagebox

MOD = "Command" if sys.platform == "darwin" else "Control"

COLOURS = (("editor_bg", "Editor background"), ("editor_fg", "Text"),
           ("selection", "Selection"), ("curline", "Current line"),
           ("gutter_bg", "Line number background"),
           ("gutter_fg", "Line numbers"), ("kw", "Keywords"),
           ("str", "Strings"), ("com", "Comments"), ("num", "Numbers"),
           ("tag", "HTML / XML tags"), ("accent", "Accent"))


def key_name(sequence):
    """<Control-Shift-K> as Ctrl+Shift+K."""
    names = {"Control": "Ctrl", "Command": "Cmd", "slash": "/", "plus": "+",
             "minus": "-", "equal": "=", "space": "Space", "Prior": "PageUp",
             "Next": "PageDown"}
    parts = sequence.strip("<>").split("-")
    parts = [names.get(p, p) for p in parts]
    if len(parts[-1]) == 1:
        parts[-1] = parts[-1].upper()
    return "+".join(parts)


def sequence_from(event):
    """The binding for a pressed key, or None for a key on its own."""
    key = event.keysym
    if key.startswith(("Shift_", "Control_", "Alt_", "Meta_", "Super_",
                       "Win_", "Caps", "Num_")):
        return None
    mods = []
    if event.state & 0x4:
        mods.append("Control")
    if sys.platform == "darwin" and event.state & 0x8:
        mods.append("Command")
    alt = 0x20000 if sys.platform == "win32" else (
        0x10 if sys.platform == "darwin" else 0x8)
    if event.state & alt:
        mods.append("Alt")
    function = key.startswith("F") and key[1:].isdigit()
    if not mods and not function:
        return None                     # plain typing is not a shortcut
    if event.state & 0x1:
        mods.append("Shift")
        if len(key) == 1:
            key = key.upper()
    elif len(key) == 1:
        key = key.lower()
    return "<" + "-".join(mods + [key]) + ">"


class CustomFeatures:
    def setup_custom(self, themes):
        self._themes = themes
        self._theme_defaults = {k: dict(v) for k, v in themes.items()}
        self._apply_colour_overrides()

    def _apply_colour_overrides(self):
        for name, theme in self._themes.items():
            theme.update(self._theme_defaults[name])
            theme.update(self.config.get("colors", {}).get(name, {}))

    # -- colours and font ----------------------------------------------------
    def set_colour(self, key, value):
        colours = self.config.setdefault("colors", {})
        colours.setdefault(self.theme, {})[key] = value
        self._restyle()

    def reset_colours(self):
        self.config.get("colors", {}).pop(self.theme, None)
        self._restyle()

    def _restyle(self):
        self.save_config_now()
        self._apply_colour_overrides()
        self.apply_theme()

    def set_editor_font(self, family):
        self.mono_font = family
        self.config["editor_font"] = family
        self.save_config_now()
        self._apply_font()

    def style_configurator(self):
        win, c = self._tool_window("Style Configurator", "460x640")
        font = (self.ui_font, 10)
        tk.Label(win, text=f"Colours for the {self.theme} theme",
                 bg=c["panel"], fg=c["muted"], font=font, anchor="w"
                 ).pack(fill=tk.X, pady=(0, 6))
        swatches = {}

        def pick(key, label):
            chosen = colorchooser.askcolor(
                self.colors()[key], title=label, parent=win)[1]
            if chosen:
                self.set_colour(key, chosen)
                swatches[key].configure(bg=chosen)
        for key, label in COLOURS:
            row = tk.Frame(win, bg=c["panel"])
            row.pack(fill=tk.X, pady=2)
            tk.Label(row, text=label, bg=c["panel"], fg=c["text"], font=font
                     ).pack(side=tk.LEFT)
            swatch = tk.Label(row, width=8, bg=c[key], cursor="hand2",
                              relief=tk.SOLID, bd=1)
            swatch.pack(side=tk.RIGHT)
            swatch.bind("<Button-1>", lambda e, k=key, t=label: pick(k, t))
            swatches[key] = swatch
        row = tk.Frame(win, bg=c["panel"])
        row.pack(fill=tk.X, pady=(10, 2))
        tk.Label(row, text="Editor font", bg=c["panel"], fg=c["text"],
                 font=font).pack(side=tk.LEFT)
        family = tk.StringVar(value=self.mono_font)
        choose = ttk.Combobox(row, textvariable=family, state="readonly",
                              values=sorted(set(tkfont.families())), width=28)
        choose.pack(side=tk.RIGHT)
        choose.bind("<<ComboboxSelected>>",
                    lambda e: self.set_editor_font(family.get()))

        def reset():
            self.reset_colours()
            for key, swatch in swatches.items():
                swatch.configure(bg=self.colors()[key])
        PillButton(win, "Reset Colours", reset, font, c, "soft", "panel"
                   ).pack(anchor="w", pady=(12, 0))
        win.swatches = swatches
        return win

    # -- shortcuts --------------------------------------------------------------
    def shortcut_commands(self):
        """(default key, description) for every shortcut that can be moved."""
        names = {
            f"<{MOD}-n>": "New tab", f"<{MOD}-o>": "Open file",
            f"<{MOD}-s>": "Save", f"<{MOD}-Shift-S>": "Save as",
            f"<{MOD}-Alt-s>": "Save all", f"<{MOD}-w>": "Close tab",
            f"<{MOD}-Shift-W>": "Close all", f"<{MOD}-f>": "Find",
            f"<{MOD}-Shift-H>": "Version history",
            f"<{MOD}-Alt-f>" if MOD == "Command" else f"<{MOD}-h>": "Replace",
            f"<{MOD}-g>": "Go to line", f"<{MOD}-B>": "Beautify",
            f"<{MOD}-Shift-F>": "Smart Search",
            f"<{MOD}-d>": "Duplicate line", f"<{MOD}-Shift-K>": "Delete line",
            f"<{MOD}-slash>": "Toggle comment", f"<{MOD}-plus>": "Zoom in",
            f"<{MOD}-minus>": "Zoom out", f"<{MOD}-0>": "Reset zoom",
            "<Control-Tab>": "Next tab",
            "<Control-Shift-Tab>": "Previous tab", f"<{MOD}-q>": "Exit",
            "<F3>": "Find next", "<Shift-F3>": "Find previous",
            f"<{MOD}-j>": "Join lines", "<Alt-Up>": "Move line up",
            "<Alt-Down>": "Move line down",
            f"<{MOD}-F2>": "Toggle bookmark", "<F2>": "Next bookmark",
            "<Shift-F2>": "Previous bookmark",
            f"<{MOD}-Shift-T>": "Reopen closed tab",
            "<Control-space>": "Complete word", "<F5>": "Insert date and time",
            "<F12>": "Post-It mode", "<F8>": "Focus other view",
            "<Alt-h>": "Hide lines", "<Alt-Key-0>": "Fold all",
            "<Alt-parenright>": "Unfold all",
            "<Alt-B>": "Begin/End select in column mode",
            "<Control-Alt-space>": "Path completion",
            "<Control-F5>": "Run a program", "<Alt-F1>": "PHP help",
            "<Alt-F3>": "Wikipedia search",
            "<Alt-F6>": "Open selected path in new window",
            "<Control-F3>": "Find selected word",
            "<Control-Shift-F3>": "Find selected word backwards",
            "<Alt-f>": "Fold / unfold", "<F11>": "Full screen",
            "<F4>": "Function list", "<Control-Alt-f>": "Find in files",
            "<Control-Alt-i>": "Incremental search",
            "<Control-Alt-d>": "Add next match to cursors",
            "<Control-Alt-l>": "Cursor on every match",
        }
        return list(names.items())

    def remapped(self, bindings):
        """Apply the user's own keys to the default table."""
        keys = self.config.get("keys", {})
        moved = {new: bindings[old] for old, new in keys.items()
                 if old in bindings and new}
        for old, func in bindings.items():
            if old not in keys and old not in moved:
                moved[old] = func
        return moved

    def set_shortcut(self, default, new):
        """Move a command to another key. False if the key is taken."""
        keys = dict(self.config.get("keys", {}))
        for other, label in self.shortcut_commands():
            if other != default and keys.get(other, other) == new:
                messagebox.showwarning(
                    "Shortcut", f"{key_name(new)} is already used by "
                    f"'{label}'.")
                return False
        old_sequences = list(self._shortcut_bindings())
        if sys.platform == "darwin":
            old_sequences = list(translate(dict.fromkeys(old_sequences))[0])
        if new == default:
            keys.pop(default, None)
        else:
            keys[default] = new
        self.config["keys"] = keys
        self.save_config_now()
        widgets = [self.root] + [p.text for p in self.all_views()]
        for widget in widgets:
            for sequence in old_sequences:
                try:
                    widget.unbind(sequence)
                except tk.TclError:
                    pass
        self._bind_shortcuts()
        for pane in self.all_views():
            self.bind_pane_shortcuts(pane.text)
        return True

    def shortcut_mapper(self):
        win, c = self._tool_window("Shortcut Mapper", "480x600")
        font = (self.ui_font, 10)
        tk.Label(win, text="Double-click a command, then press the new keys.",
                 bg=c["panel"], fg=c["muted"], font=font, anchor="w"
                 ).pack(fill=tk.X, pady=(0, 6))
        frame, box = self._result_list(win, c)
        commands = self.shortcut_commands()
        state = {"waiting": None}
        status = tk.StringVar(value="")

        def fill():
            keys = self.config.get("keys", {})
            box.delete(0, tk.END)
            for default, label in commands:
                box.insert(tk.END, f"{label:<30}{key_name(keys.get(default, default))}")

        def begin(_e=None):
            picked = box.curselection()
            if picked:
                state["waiting"] = picked[0]
                status.set(f"Press the new keys for "
                           f"'{commands[picked[0]][1]}' (Esc cancels)")

        def pressed(event):
            if state["waiting"] is None:
                return None
            if event.keysym == "Escape":
                state["waiting"] = None
                status.set("")
                return "break"
            sequence = sequence_from(event)
            if sequence:
                default = commands[state["waiting"]][0]
                state["waiting"] = None
                if self.set_shortcut(default, sequence):
                    status.set(f"Saved: {key_name(sequence)}")
                fill()
            return "break"

        def reset():
            for default, _label in commands:
                if default in self.config.get("keys", {}):
                    self.set_shortcut(default, default)
            fill()
            status.set("All shortcuts are back to their defaults")
        frame.pack(fill=tk.BOTH, expand=True)
        box.bind("<Double-Button-1>", begin)
        box.bind("<Return>", begin)
        box.bind("<KeyPress>", pressed)
        tk.Label(win, textvariable=status, bg=c["panel"], fg=c["text"],
                 font=font, anchor="w").pack(fill=tk.X, pady=4)
        PillButton(win, "Reset All", reset, font, c, "soft", "panel"
                   ).pack(anchor="w")
        fill()
        win.results = box
        return win

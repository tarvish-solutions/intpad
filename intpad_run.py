"""The Run menu: run a program on the current file, and look words up.

A command is split into words first and the $(...) values are filled in
afterwards, with no shell in between, so text from a document can never turn
into a second command. RunFeatures is mixed into the main application class.
"""
import os
import re
import shlex
import subprocess
import sys
import tkinter as tk
import urllib.parse
import webbrowser
from pathlib import Path
from tkinter import simpledialog

from intpad_ui import key_names, PillButton, RoundedField, messagebox, place_dialog

VARIABLES = ("FULL_CURRENT_PATH", "CURRENT_DIRECTORY", "FILE_NAME",
             "CURRENT_WORD")
BATCH_UNSAFE = set('&|<>^%"!\r\n')


def split_command(command, values):
    """The words of a command line with $(NAME) replaced by its value."""
    windows = os.name == "nt"
    words = shlex.split(command, posix=not windows)
    if windows:                     # this mode leaves the quotes on
        words = [w.replace('"', "") for w in words]
    used = []

    def fill(match):
        value = values.get(match.group(1))
        if value is None:
            return match.group()
        used.append(value)
        return value
    words = [re.sub(r"\$\((\w+)\)", fill, w) for w in words]
    # Windows hands batch files to its shell, which reads these characters
    if windows and words and words[0].lower().endswith((".bat", ".cmd")) \
            and any(BATCH_UNSAFE & set(v) for v in used):
        raise ValueError("That text contains characters a batch file would "
                         "treat as commands.")
    return words


class RunFeatures:
    # -- the menu ----------------------------------------------------------
    def run_menu(self, parent):
        menu = tk.Menu(parent, tearoff=0)

        def fill():
            menu.delete(0, tk.END)
            for child in list(menu.winfo_children()):
                child.destroy()
            menu.add_command(label="Run...", accelerator=key_names("Ctrl+F5"),
                             command=self.run_dialog)
            saved = self.config.get("run_commands", [])
            if saved:
                menu.add_separator()
                for item in saved:
                    menu.add_command(
                        label=item["name"],
                        command=lambda c=item["command"]: self.run_command(c))
            menu.add_separator()
            menu.add_command(label="Get PHP Help", accelerator="Alt+F1",
                             command=self.php_help)
            menu.add_command(label="Wikipedia Search", accelerator="Alt+F3",
                             command=self.wikipedia_search)
            menu.add_command(label="Open Selected File Path in New Window",
                             accelerator="Alt+F6",
                             command=self.open_selected_path)
            menu.add_separator()
            menu.add_command(label="Modify Shortcuts...",
                             command=self.shortcut_mapper)
            remove = tk.Menu(menu, tearoff=0)
            for i, item in enumerate(saved):
                remove.add_command(label=item["name"],
                                   command=lambda i=i: self.delete_command(i))
            menu.add_cascade(label="Delete Saved Command", menu=remove,
                             state="normal" if saved else "disabled")

        menu.configure(postcommand=fill)
        fill()
        return menu

    def run_shortcuts(self):
        return {"<Control-F5>": self.run_dialog,
                "<Alt-F1>": self.php_help,
                "<Alt-F3>": self.wikipedia_search,
                "<Alt-F6>": self.open_selected_path}

    # -- running -----------------------------------------------------------
    def current_word(self):
        if self.active is None:
            return ""
        text = self.active.text
        if text.tag_ranges("sel"):
            return text.get("sel.first", "sel.last").strip()
        line = text.get("insert linestart", "insert lineend")
        at = int(text.index("insert").split(".")[1])
        for m in re.finditer(r"\w+", line):
            if m.start() <= at <= m.end():
                return m.group()
        return ""

    def run_values(self):
        path = self.active.doc.path if self.active else None
        return {"FULL_CURRENT_PATH": path,
                "CURRENT_DIRECTORY": str(Path(path).parent) if path else None,
                "FILE_NAME": Path(path).name if path else None,
                "CURRENT_WORD": self.current_word() or None}

    def run_command(self, command):
        values = self.run_values()
        missing = [n for n in VARIABLES
                   if f"$({n})" in command and not values[n]]
        if missing:
            messagebox.showinfo(
                "Run", "Select a word first." if missing == ["CURRENT_WORD"]
                else "Save this file first: the command uses its path.")
            return False
        try:
            if re.match(r"\s*https?://", command, re.I):
                quoted = {k: urllib.parse.quote(v or "", safe="")
                          for k, v in values.items()}
                webbrowser.open(re.sub(
                    r"\$\((\w+)\)",
                    lambda m: quoted.get(m.group(1), m.group()),
                    command.strip()))
            else:
                words = split_command(command, values)
                if not words:
                    return False
                subprocess.Popen(words, cwd=values["CURRENT_DIRECTORY"])
        except (OSError, ValueError) as exc:
            messagebox.showerror("Run failed", str(exc))
            return False
        self.status(f"Started: {command}")
        return True

    def run_dialog(self):
        c = self.colors()
        win = tk.Toplevel(self.root, bg=c["panel"], padx=20, pady=16)
        win.title("Run")
        win.transient(self.root)
        win.resizable(False, False)
        font = (self.ui_font, 10)
        tk.Label(win, text="Program to run, or a web address", bg=c["panel"],
                 fg=c["text"], font=font, anchor="w").pack(fill=tk.X)
        var = tk.StringVar(value=self.config.get("run_last", ""))

        def go():
            command = var.get().strip()
            if command:
                self.config["run_last"] = command
                self.save_config_now()
                if self.run_command(command):
                    win.destroy()

        def keep():
            command = var.get().strip()
            if not command:
                return
            name = simpledialog.askstring("Save command", "Name:", parent=win)
            if name and name.strip():
                self.save_command(name.strip(), command)
                win.destroy()

        field = RoundedField(win, var, (self.ui_font, 11), c, "panel", go)
        field.pack(fill=tk.X, pady=8, ipadx=180)
        tk.Label(win, bg=c["panel"], fg=c["muted"], font=(self.ui_font, 9),
                 justify="left", anchor="w",
                 text="You can use " + ", ".join(
                     f"$({n})" for n in VARIABLES[:2]) + ",\n" + ", ".join(
                     f"$({n})" for n in VARIABLES[2:])
                 ).pack(fill=tk.X)
        row = tk.Frame(win, bg=c["panel"])
        row.pack(fill=tk.X, pady=(14, 0))
        for text, command, kind in (("Cancel", win.destroy, "tool"),
                                    ("Save...", keep, "soft"),
                                    ("Run", go, "accent")):
            PillButton(row, text, command, font, c, kind, "panel",
                       padx=16, pady=7).pack(side=tk.RIGHT, padx=(8, 0))
        win.bind("<Escape>", lambda e: win.destroy())
        place_dialog(win, self.root)
        field.entry.focus_set()
        return win

    def save_command(self, name, command):
        saved = [i for i in self.config.get("run_commands", [])
                 if i["name"] != name]
        saved.append({"name": name, "command": command})
        self.config["run_commands"] = saved
        self.save_config_now()
        self.status(f"Saved “{name}” to the Run menu")

    def delete_command(self, index):
        saved = self.config.get("run_commands", [])
        if 0 <= index < len(saved):
            name = saved.pop(index)["name"]
            self.save_config_now()
            self.status(f"Removed “{name}” from the Run menu")

    # -- looking things up -------------------------------------------------
    def _look_up(self, address):
        word = self.current_word()
        if not word:
            self.status("Put the cursor on a word, or select some text first")
            return
        webbrowser.open(address + urllib.parse.quote(word[:200], safe=""))

    def php_help(self):
        self._look_up("https://www.php.net/")

    def wikipedia_search(self):
        self._look_up("https://en.wikipedia.org/wiki/Special:Search?search=")

    def open_selected_path(self):
        chosen = self.current_word()
        if self.active and not self.active.text.tag_ranges("sel"):
            chosen = self.active.text.get("insert linestart", "insert lineend")
        chosen = os.path.expandvars(chosen.strip().strip("\"'"))
        path = Path(os.path.expanduser(chosen)) if chosen else None
        if path and not path.is_absolute() and self.active.doc.path:
            path = Path(self.active.doc.path).parent / path
        try:
            found = bool(path) and path.is_file()
        except OSError:
            found = False
        if not found:
            self.status("Select the full path of an existing file first")
            return False
        program = [sys.executable]
        if not getattr(sys, "frozen", False):
            program.append(str(Path(__file__).with_name("smart_notepad.py")))
        env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
        subprocess.Popen(program + [str(path.resolve())], env=env)
        return True

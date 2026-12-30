"""Plugins: Python files in the user's plugins folder.

A plugin defines register(api). See PLUGINS.md for the API.
PluginFeatures is mixed into the main application class.
"""
import importlib.util
import shutil
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog
from intpad_ui import messagebox

# Listed so the packaged app carries them: plugins are loaded at run time, so
# the build cannot see what they import.
import base64, csv, difflib, hashlib, html, json, textwrap, uuid  # noqa: F401,E401
import urllib.parse  # noqa: F401
import xml.dom.minidom  # noqa: F401

EXAMPLES = {
    "format_json.py": '''"""Format JSON."""
import json


def register(api):
    def run():
        try:
            data = json.loads(api.get_text())
        except ValueError as exc:
            api.message(f"Not valid JSON: {exc}")
            return
        api.replace_text(json.dumps(data, indent=2, ensure_ascii=False))

    api.add_command("Format JSON", run)
''',
    "word_count.py": '''"""Count words, characters and lines."""


def register(api):
    def run():
        text = api.get_text()
        api.message(f"{len(text.split())} words\\n{len(text)} characters\\n"
                    f"{len(text.splitlines())} lines")

    api.add_command("Word Count", run)
''',
    "base64_tools.py": '''"""Base64 encode and decode."""
import base64


def register(api):
    def encode():
        api.replace_text(base64.b64encode(api.get_text().encode()).decode())

    def decode():
        try:
            raw = base64.b64decode(api.get_text().strip(), validate=True)
            api.replace_text(raw.decode("utf-8"))
        except ValueError:
            api.message("That is not Base64 text.")

    api.add_command("Base64 Encode", encode)
    api.add_command("Base64 Decode", decode)
''',
}


class PluginAPI:
    """What a plugin is given. Everything acts on the current tab."""

    def __init__(self, app, name):
        self._app = app
        self.name = name

    def add_command(self, label, func):
        """Add an entry to the Plugins menu."""
        self._app.plugin_commands.append((self.name, str(label), func))

    def on_save(self, func):
        """func(path) runs after a file is saved."""
        self._app.plugin_save_hooks.append((self.name, func))

    def _range(self):
        text = self._app.active.text
        if text.tag_ranges("sel"):
            return "sel.first", "sel.last"
        return "1.0", "end-1c"

    def get_text(self):
        """The selected text, or the whole document."""
        return self._app.active.text.get(*self._range())

    def replace_text(self, value):
        """Replace what get_text() returned, as one undo step."""
        text = self._app.active.text
        start, end = self._range()
        start, end = text.index(start), text.index(end)
        text.edit_separator()
        text.configure(autoseparators=False)
        text.delete(start, end)
        text.insert(start, value)
        text.configure(autoseparators=True)
        text.edit_separator()

    def insert(self, value):
        self._app.active.text.insert("insert", value)

    def path(self):
        return self._app.active.path

    def new_tab(self, value=""):
        self._app.new_tab(text=value)

    def message(self, value):
        messagebox.showinfo(self.name, str(value), parent=self._app.root)

    def status(self, value):
        self._app.status(str(value))


class PluginFeatures:
    def setup_plugins(self, folder):
        self.plugin_dir = Path(folder)
        self.load_plugins()

    def load_plugins(self):
        """Run every plugin's register(); a broken one is reported, not fatal."""
        self.plugin_commands = []
        self.plugin_save_hooks = []
        self.plugin_errors = []
        self.plugin_names = []
        for path in sorted(self.plugin_dir.glob("*.py")):
            if path.name.startswith("_"):
                continue
            name = path.stem.replace("_", " ").title()
            try:
                spec = importlib.util.spec_from_file_location(
                    f"intpad_plugin_{path.stem}", path)
                module = importlib.util.module_from_spec(spec)
                # compiled here so no __pycache__ lands in the plugins folder
                code = compile(path.read_bytes(), str(path), "exec")
                exec(code, module.__dict__)
                module.register(PluginAPI(self, name))
                self.plugin_names.append(name)
            except Exception:
                self.plugin_errors.append(
                    f"{path.name}: {traceback.format_exc(limit=1).strip()}")

    def _run_plugin(self, name, func, *args):
        if self.active is None:
            return
        try:
            func(*args)
        except Exception as exc:
            messagebox.showerror("Plugin error", f"{name} failed:\n{exc}")

    def plugins_saved(self, path):
        for name, func in self.plugin_save_hooks:
            self._run_plugin(name, func, path)

    def add_plugin(self):
        source = filedialog.askopenfilename(
            title="Add plugin", filetypes=[("Python plugin", "*.py")])
        if not source:
            return
        if not messagebox.askyesno(
                "Add plugin",
                f"A plugin is a program: it can do anything you can do on this "
                f"computer.\n\nOnly add plugins you trust. Add "
                f"{Path(source).name}?", icon="warning"):
            return
        try:
            self.plugin_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, self.plugin_dir / Path(source).name)
        except OSError as exc:
            messagebox.showerror("Add plugin", str(exc))
            return
        self.reload_plugins()

    def add_example_plugins(self):
        self.plugin_dir.mkdir(parents=True, exist_ok=True)
        for filename, source in EXAMPLES.items():
            target = self.plugin_dir / filename
            if not target.exists():
                target.write_text(source, encoding="utf-8")
        self.reload_plugins()

    def open_plugin_folder(self):
        self.plugin_dir.mkdir(parents=True, exist_ok=True)
        marker = next(self.plugin_dir.glob("*.py"), self.plugin_dir)
        self.reveal(str(marker))

    def reload_plugins(self):
        self.load_plugins()
        if self.plugin_errors:
            messagebox.showerror("Plugins", "\n\n".join(self.plugin_errors))
        self.status(f"{len(self.plugin_names)} plugin(s) loaded")

    def plugin_menu(self, parent):
        menu = tk.Menu(parent, tearoff=0)

        def fill():
            menu.delete(0, tk.END)
            for name, label, func in self.plugin_commands:
                menu.add_command(
                    label=label,
                    command=lambda n=name, f=func: self._run_plugin(n, f))
            if self.plugin_commands:
                menu.add_separator()
            menu.add_command(label="Add Plugin...", command=self.add_plugin)
            menu.add_command(label="Add Example Plugins",
                             command=self.add_example_plugins)
            menu.add_command(label="Open Plugins Folder",
                             command=self.open_plugin_folder)
            menu.add_command(label="Reload Plugins",
                             command=self.reload_plugins)
            if self.plugin_errors:
                menu.add_command(
                    label=f"{len(self.plugin_errors)} plugin(s) failed...",
                    command=lambda: messagebox.showerror(
                        "Plugins", "\n\n".join(self.plugin_errors)))

        menu.configure(postcommand=fill)
        fill()
        return menu

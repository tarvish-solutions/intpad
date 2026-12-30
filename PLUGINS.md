# IntPad++ plugins

A plugin is one `.py` file in the plugins folder (Plugins > Open Plugins
Folder). It is loaded at startup, or with Plugins > Reload Plugins.

**A plugin is a program.** It can do anything you can do on your computer, so
add only plugins you trust.

```python
def register(api):
    def shout():
        api.replace_text(api.get_text().upper())

    api.add_command("Shout", shout)
```

Plugins > Add Example Plugins installs Format JSON, Word Count and Base64.

| Call | What it does |
| --- | --- |
| `api.add_command(label, func)` | adds an entry to the Plugins menu |
| `api.on_save(func)` | runs `func(path)` after a file is saved |
| `api.get_text()` | the selected text, or the whole document |
| `api.replace_text(value)` | replaces that text, as one undo step |
| `api.insert(value)` | inserts at the cursor |
| `api.path()` | the current file's path, or `None` |
| `api.new_tab(value)` | opens a tab with this text |
| `api.message(value)` | shows a message box |
| `api.status(value)` | writes to the status bar |

The installed app carries only part of Python's standard library. `json`, `re`,
`csv`, `base64`, `hashlib`, `textwrap`, `difflib`, `html`, `uuid`,
`urllib.parse`, `xml.dom.minidom` and `datetime` are safe to import. Other
packages may work when running from source but not in the installed app.

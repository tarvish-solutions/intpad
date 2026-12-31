"""Bring over the open tabs of Notepad, Notepad++ and Nextpad++.

Their files are only ever read. A tab is a dict: "path" for a file on disk,
"text" for unsaved text (both when a saved file has unsaved edits), and
"title" for a note that was never saved.
"""
import glob
import os
import plistlib
import sys
import tkinter as tk
import xml.etree.ElementTree as ET
import zlib

from intpad_ui import PillButton, messagebox, place_dialog

LIMIT = 20 * 1024 * 1024        # larger backups are left where they are


def _read_text(path):
    """The text of a backup file, or None if it cannot be read."""
    try:
        if os.path.getsize(path) > LIMIT:
            return None
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return None
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", "replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", "replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _tab(path, backup, title):
    """One tab from a session entry, or None if nothing is left of it."""
    text = _read_text(backup) if backup else None
    if path and os.path.isabs(path) and os.path.isfile(path):
        return {"path": path, "text": text, "title": os.path.basename(path)}
    if text is not None:
        name = title or os.path.basename(path or "") or "Imported note"
        return {"path": None, "text": text, "title": name}
    return None


def npp_tabs(session_xml):
    tabs = []
    for node in ET.parse(session_xml).getroot().iter("File"):
        name = node.get("filename") or ""
        tab = _tab(name, node.get("backupFilePath"), name)
        if tab:
            tabs.append(tab)
    return tabs


def nextpad_tabs(session_plist):
    with open(session_plist, "rb") as handle:
        session = plistlib.load(handle)
    tabs = []
    for info in session.get("tabs", []):
        number = info.get("untitledIndex")
        title = info.get("customTabName") or (f"new {number}" if number else "")
        tab = _tab(info.get("filePath"), info.get("backupFilePath"), title)
        if tab:
            tabs.append(tab)
    return tabs


# -- Windows Notepad ------------------------------------------------------
# Its TabState files are not documented by Microsoft. The layout follows
# github.com/ogmini/Notepad-State-Library.
class _Reader:
    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, count):
        if count < 0 or self.at + count > len(self.data):
            raise ValueError("file ends early")
        part = self.data[self.at:self.at + count]
        self.at += count
        return part

    def number(self):
        value = shift = 0
        while True:
            byte = self.take(1)[0]
            value |= (byte & 0x7F) << shift
            if not byte & 0x80:
                return value
            shift += 7
            if shift > 63:
                raise ValueError("bad number")


def _parse_notepad(data, config):
    """One tab file read with one of the known settings-block layouts."""
    read = _Reader(data)
    if read.take(2) != b"NP":
        raise ValueError("not a Notepad tab")
    read.number()
    kind = read.number()
    if kind not in (0, 1):
        raise ValueError("not a tab")
    path = None
    if kind == 1:
        path = read.take(read.number() * 2).decode("utf-16-le")
        read.number()                   # size on disk
        read.take(2)                    # encoding, line ending
        read.number()                   # time of first change
        read.take(32 + 2)               # hash of the saved file
    else:
        read.take(1)
    read.number()                       # selection
    read.number()
    if config:
        read.take(config[0])
        if config[1]:
            read.take(read.number())    # later settings, with their length
    units = bytearray(read.take(read.number() * 2))
    read.take(1)
    check = read.take(4)
    if zlib.crc32(data[3:read.at - 4]).to_bytes(4, "big") != check:
        raise ValueError("checksum differs")
    changed = False
    while read.at < len(data):          # edits not yet folded into the text
        start = read.at
        where, removed, added = read.number(), read.number(), read.number()
        new = read.take(added * 2)
        check = read.take(4)
        if zlib.crc32(data[start:read.at - 4]).to_bytes(4, "big") != check:
            raise ValueError("checksum differs")
        units[where * 2:(where + removed) * 2] = new
        changed = True
    text = units.decode("utf-16-le", "replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return path, text, changed


def notepad_tab(data):
    for config in ((3, True), (3, False), (2, False), None):
        try:
            path, text, changed = _parse_notepad(data, config)
        except (ValueError, UnicodeDecodeError):
            continue
        if path:
            edited = text if (changed or text) else None
            if os.path.isfile(path):
                return {"path": path, "text": edited,
                        "title": os.path.basename(path)}
            if edited is None:
                return None
            return {"path": None, "text": edited,
                    "title": os.path.basename(path)}
        if not text.strip():
            return None
        title = text.strip().split("\n", 1)[0][:30]
        return {"path": None, "text": text, "title": title}
    raise ValueError("unknown Notepad tab layout")


def notepad_tabs(folder):
    tabs, unread = [], 0
    for name in sorted(glob.glob(os.path.join(folder, "*.bin")),
                       key=os.path.getmtime):
        if name.lower().endswith((".0.bin", ".1.bin")):
            continue                    # window details, not tabs
        try:
            if os.path.getsize(name) > LIMIT:
                raise ValueError("too large")
            with open(name, "rb") as handle:
                tab = notepad_tab(handle.read())
        except (OSError, ValueError):
            unread += 1
            continue
        if tab:
            tabs.append(tab)
    if unread and not tabs:
        raise ValueError("Notepad's tabs are in a layout this version "
                         "cannot read.")
    return tabs


def places():
    """(editor, reader, file or folder) for the editors found here."""
    home = os.path.expanduser("~")
    found = []
    if sys.platform == "win32":
        roaming = os.environ.get("APPDATA", "")
        local = os.environ.get("LOCALAPPDATA", "")
        found += [
            ("Notepad", notepad_tabs, os.path.join(
                local, "Packages", "Microsoft.WindowsNotepad_8wekyb3d8bbwe",
                "LocalState", "TabState")),
            ("Notepad++", npp_tabs,
             os.path.join(roaming, "Notepad++", "session.xml")),
        ]
    elif sys.platform == "darwin":
        base = os.path.join(home, "Library", "Application Support")
        found.append(("Nextpad++", nextpad_tabs,
                      os.path.join(base, "Nextpad++", "session.plist")))
    else:
        found.append(("Notepad++", npp_tabs, os.path.join(
            home, ".config", "notepad++", "session.xml")))
    return [f for f in found if os.path.exists(f[2])]


class ImportFeatures:
    def find_importable(self):
        """[(editor, tabs, problem)] for every editor found."""
        found = []
        for name, reader, where in places():
            try:
                found.append((name, reader(where), ""))
            except Exception as err:    # a damaged file must not stop the rest
                found.append((name, [], str(err)))
        return found

    def import_tabs(self, tabs):
        """Open the given tabs. Returns how many were added."""
        # notes already here; each one stands for one earlier copy, so that
        # two different notes with the same text both come across
        here = [p.get_text() for p in self.docs if p.doc.path is None]

        def brought(text):
            if text in here:
                here.remove(text)
                return True
            return False

        def is_open(path):
            return any(p.doc.path and os.path.exists(p.doc.path)
                       and os.path.samefile(p.doc.path, path)
                       for p in self.docs)

        count = 0
        for tab in tabs:
            if tab["path"]:
                was_open = is_open(tab["path"])
                self.open_path(tab["path"])
                pane = self.active
                if pane.doc.path is None or not os.path.samefile(
                        pane.doc.path, tab["path"]):
                    continue
                count += not was_open
                text = tab["text"]
                if (text is not None and text != pane.get_text()
                        and not brought(text)):
                    self.new_tab(text=text,
                                 title=f"{tab['title']} (unsaved changes)")
                    self.active.doc.dirty = True
                    count += 1
            elif not brought(tab["text"]):
                self.new_tab(text=tab["text"], title=tab["title"])
                self.active.doc.dirty = True
                count += 1
        self.refresh_tabs()
        return count

    def import_dialog(self):
        found = self.find_importable()
        if not found:
            messagebox.showinfo(
                "Import tabs",
                "No open tabs from Notepad, Notepad++ or Nextpad++ were found "
                "on this computer.")
            return None
        c, font = self.colors(), (self.ui_font, 10)
        win = tk.Toplevel(self.root, bg=c["panel"], padx=22, pady=18)
        win.title("Import tabs")
        win.resizable(False, False)
        win.transient(self.root)
        tk.Label(win, text="Import open tabs from", bg=c["panel"],
                 fg=c["text"], font=(self.ui_font, 13, "bold")).pack(anchor="w")
        picks = []
        for name, tabs, problem in found:
            pick = tk.BooleanVar(win, value=bool(tabs))
            unsaved = sum(1 for t in tabs if t["text"] is not None)
            text = (f"{name}: {problem}" if problem else
                    f"{name}: {len(tabs)} tabs, {unsaved} with unsaved text")
            tk.Checkbutton(win, text=text, variable=pick, bg=c["panel"],
                           fg=c["text"], selectcolor=c["panel"], font=font,
                           activebackground=c["panel"], anchor="w",
                           justify="left", wraplength=420,
                           state="normal" if tabs else "disabled"
                           ).pack(anchor="w", pady=(8, 0))
            picks.append((pick, tabs))
        tk.Label(win, text="The other editors are not changed.",
                 bg=c["panel"], fg=c["muted"], font=(self.ui_font, 9)
                 ).pack(anchor="w", pady=(10, 0))

        def go():
            chosen = [t for pick, tabs in picks if pick.get() for t in tabs]
            win.destroy()
            count = self.import_tabs(chosen)
            messagebox.showinfo("Import tabs", f"Opened {count} tabs.")

        row = tk.Frame(win, bg=c["panel"])
        row.pack(fill=tk.X, pady=(16, 0))
        for text, command, kind in (("Import", go, "accent"),
                                    ("Cancel", win.destroy, "soft")):
            PillButton(row, text, command, font, c, kind, "panel", padx=20,
                       pady=6).pack(side=tk.RIGHT, padx=(8, 0))
        win.bind("<Escape>", lambda e: win.destroy())
        place_dialog(win, self.root)
        return win

"""Spell check using what the computer already has, so nothing is downloaded.

Windows: the system spell checker. Mac and Linux: hunspell or aspell if
installed, otherwise the system word list. SpellFeatures is mixed into the
main application class.
"""
import re
import shutil
import subprocess
import sys
import tkinter as tk
from pathlib import Path

WORD = re.compile(r"(?<![\w.@/\\-])[A-Za-z]+(?:'[A-Za-z]+)?(?![\w@/\\-]|\.\w)")


def words_in(line):
    """(column, word) for the words worth checking, not code or names."""
    for m in WORD.finditer(line):
        word = m.group()
        if len(word) > 1 and (word.islower() or word[1:].islower()):
            yield m.start(), word


class WindowsSpeller:
    """The spell checker built into Windows 8 and later, through COM."""

    def __init__(self, language="en-US"):
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD),
                        ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]
        self.GUID = GUID
        ole = self.ole = ctypes.OleDLL("ole32")
        ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ole.CoTaskMemFree.restype = None
        try:
            ole.CoInitialize(None)
        except OSError:
            pass                        # already set up by Tk

        def guid(text):
            g = GUID()
            ole.CLSIDFromString(text, ctypes.byref(g))
            return g
        factory = ctypes.c_void_p()
        ole.CoCreateInstance(
            ctypes.byref(guid("{7AB36653-1796-484B-BDFA-E74F1DB7C1DC}")),
            None, 1,
            ctypes.byref(guid("{8E018A9D-2415-4677-BF08-794EA61F94BB}")),
            ctypes.byref(factory))
        self.checker = ctypes.c_void_p()
        self._call(factory, 5, (wintypes.LPCWSTR, language),
                   (ctypes.c_void_p, ctypes.byref(self.checker)))
        self._release(factory)

    def _call(self, obj, slot, *args):
        ct = self.ct
        table = ct.cast(ct.cast(obj, ct.POINTER(ct.c_void_p))[0],
                        ct.POINTER(ct.c_void_p))
        kinds = [ct.c_void_p if hasattr(v, "_obj") else k for k, v in args]
        method = ct.WINFUNCTYPE(ct.c_long, ct.c_void_p, *kinds)(table[slot])
        result = method(obj, *[v for _k, v in args])
        if result < 0:
            raise OSError(f"spell checker error {result & 0xffffffff:08x}")
        return result

    def _release(self, obj):
        ct = self.ct
        table = ct.cast(ct.cast(obj, ct.POINTER(ct.c_void_p))[0],
                        ct.POINTER(ct.c_void_p))
        ct.WINFUNCTYPE(ct.c_ulong, ct.c_void_p)(table[2])(obj)

    def wrong(self, words):
        """The misspelled ones among a list of words."""
        ct = self.ct
        text = " ".join(words)
        errors = ct.c_void_p()
        self._call(self.checker, 4, (self.wt.LPCWSTR, text),
                   (ct.c_void_p, ct.byref(errors)))
        bad = set()
        while True:
            error = ct.c_void_p()
            self._call(errors, 3, (ct.c_void_p, ct.byref(error)))
            if not error:
                break
            start, length = ct.c_ulong(), ct.c_ulong()
            self._call(error, 3, (ct.c_void_p, ct.byref(start)))
            self._call(error, 4, (ct.c_void_p, ct.byref(length)))
            bad.add(text[start.value:start.value + length.value])
            self._release(error)
        self._release(errors)
        return bad

    def suggest(self, word):
        ct = self.ct
        items = ct.c_void_p()
        self._call(self.checker, 5, (self.wt.LPCWSTR, word),
                   (ct.c_void_p, ct.byref(items)))
        out = []
        while len(out) < 6:
            value, got = ct.c_void_p(), ct.c_ulong()
            self._call(items, 3, (ct.c_ulong, 1),
                       (ct.c_void_p, ct.byref(value)),
                       (ct.c_void_p, ct.byref(got)))
            if not got.value:
                break
            out.append(ct.wstring_at(value))
            self.ole.CoTaskMemFree(value)
        self._release(items)
        return out


class CommandSpeller:
    """hunspell or aspell, both of which speak the same pipe protocol."""

    def __init__(self, command):
        self.command = command
        self.suggestions = {}
        self._run(["test"])             # fails early without a dictionary

    def _run(self, words):
        done = subprocess.run(
            self.command + ["-a"], input="".join(f"^{w}\n" for w in words),
            capture_output=True, text=True, timeout=10, check=True)
        bad = set()
        for line in done.stdout.split("\n"):
            if line.startswith(("&", "#")):
                head, _, tail = line.partition(":")
                word = head.split()[1]
                bad.add(word)
                self.suggestions[word] = [s.strip() for s in
                                          tail.split(",") if s.strip()][:6]
        return bad

    def wrong(self, words):
        return self._run(words)

    def suggest(self, word):
        return self.suggestions.get(word, [])


class ListSpeller:
    """A plain word list, such as /usr/share/dict/words."""

    def __init__(self, path):
        self.known = {w.strip().lower()
                      for w in Path(path).read_text(errors="replace").split()}

    def _ok(self, word):
        w = word.lower()
        if w in self.known or w.split("'")[0] in self.known:
            return True
        for end, put in (("s", ""), ("es", ""), ("ed", ""), ("ed", "e"),
                         ("ing", ""), ("ing", "e"), ("ies", "y"), ("ly", "")):
            if w.endswith(end) and w[:-len(end)] + put in self.known:
                return True
        return False

    def wrong(self, words):
        return {w for w in words if not self._ok(w)}

    def suggest(self, word):
        import difflib
        near = [w for w in self.known
                if w[:1] == word[:1].lower() and abs(len(w) - len(word)) < 3]
        return difflib.get_close_matches(word.lower(), near, n=6)


def find_speller():
    if sys.platform == "win32":
        try:
            return WindowsSpeller()
        except (OSError, AttributeError):
            return None
    for command in (["hunspell", "-d", "en_US"], ["aspell", "--lang=en_US"]):
        if shutil.which(command[0]):
            try:
                return CommandSpeller(command)
            except (OSError, subprocess.SubprocessError):
                pass
    for path in ("/usr/share/dict/words", "/usr/share/dict/web2"):
        if Path(path).is_file():
            return ListSpeller(path)
    return None


class SpellFeatures:
    def setup_spell(self):
        self.spell_var = tk.BooleanVar(value=bool(self.config.get("spell")))
        self._speller = False               # not looked for yet
        self._spell_cache = {}
        self._ignored = set(self.config.get("dictionary", []))
        self._spell_seen = None
        self.root.after(1500, self._spell_tick)

    def speller(self):
        if self._speller is False:
            self._speller = find_speller()
        return self._speller

    def toggle_spell(self):
        if self.spell_var.get() and self.speller() is None:
            self.spell_var.set(False)
            self.status("No spell checker found. On Linux, install "
                        "hunspell-en-us.")
            return
        self.config["spell"] = bool(self.spell_var.get())
        self.save_config_now()
        self._spell_seen = None
        if not self.spell_var.get():
            for pane in self.all_views():
                pane.text.tag_remove("misspelled", "1.0", "end")
        self.check_spelling()

    def _spell_tick(self):
        try:
            self.check_spelling()
        finally:
            self.root.after(800, self._spell_tick)

    def check_spelling(self):
        """Underline wrong words in the lines on screen."""
        pane = self.active
        if (pane is None or not self.spell_var.get()
                or getattr(pane, "large", False) or self.speller() is None):
            return
        text = pane.text
        first = int(text.index("@0,0").split(".")[0])
        last = int(text.index(f"@0,{text.winfo_height()}").split(".")[0])
        shown = [(n, text.get(f"{n}.0", f"{n}.end")[:2000])
                 for n in range(first, last + 1)]
        key = (pane, tuple(shown), len(self._ignored))
        if key == self._spell_seen:
            return
        self._spell_seen = key
        found = [(n, col, w) for n, line in shown for col, w in words_in(line)]
        unknown = sorted({w for _n, _c, w in found
                          if w not in self._spell_cache})
        if unknown:
            try:
                bad = self.speller().wrong(unknown)
            except Exception as exc:
                self.spell_var.set(False)
                self.status(f"Spell check stopped: {exc}")
                return
            for word in unknown:
                self._spell_cache[word] = word not in bad
        text.tag_configure("misspelled", underline=True)
        try:
            text.tag_configure("misspelled", underlinefg="#ff453a")
        except tk.TclError:
            pass
        text.tag_remove("misspelled", "1.0", "end")
        for n, col, word in found:
            if not self._spell_cache.get(word, True) and \
                    word not in self._ignored:
                text.tag_add("misspelled", f"{n}.{col}",
                             f"{n}.{col + len(word)}")

    def add_word(self, word):
        self._ignored.add(word)
        self.config["dictionary"] = sorted(self._ignored)
        self.save_config_now()
        self.check_spelling()

    def spelling_menu(self, menu, pane, index):
        """Suggestions on top of the right-click menu."""
        text = pane.text
        if "misspelled" not in text.tag_names(index):
            return
        start, end = text.tag_prevrange("misspelled", f"{index}+1c")
        word = text.get(start, end)

        def use(new):
            text.edit_separator()
            text.delete(start, end)
            text.insert(start, new)
            text.edit_separator()
        items = self.speller().suggest(word)
        at = 0
        for new in items or ["(no suggestions)"]:
            menu.insert_command(
                at, label=new, state="normal" if items else "disabled",
                command=lambda n=new: use(n))
            at += 1
        menu.insert_command(at, label=f"Add '{word}' to Dictionary",
                            command=lambda: self.add_word(word))
        menu.insert_separator(at + 1)

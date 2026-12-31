"""Editing tools in the style of Notepad++: line operations, bookmarks,
auto-indent, brace matching, word completion and file helpers.

EditFeatures is mixed into the main application class.
"""
import re
import sys
import time
import tkinter as tk
from pathlib import Path
from intpad_ui import key_names, messagebox, replace_text

PAIRS = {"(": ")", "[": "]", "{": "}"}
CLOSERS = {v: k for k, v in PAIRS.items()}
WORD = re.compile(r"\w{3,}")


def sort_lines(lines, reverse=False):
    return sorted(lines, key=lambda s: (s.casefold(), s), reverse=reverse)


def unique_lines(lines):
    return list(dict.fromkeys(lines))


def nonblank_lines(lines):
    return [s for s in lines if s.strip()]


def trimmed_lines(lines):
    return [s.rstrip() for s in lines]


def joined_line(lines):
    parts = [lines[0].rstrip()] + [s.strip() for s in lines[1:]]
    return [" ".join(p for p in parts if p)]


class EditFeatures:
    # -- helpers ---------------------------------------------------------
    def _selected_lines(self, text):
        """(first, last) line numbers covered by the selection or cursor."""
        sel = text.tag_ranges("sel")
        if not sel:
            line = int(text.index("insert").split(".")[0])
            return line, line
        first = int(str(sel[0]).split(".")[0])
        last, col = (int(v) for v in str(sel[1]).split("."))
        if col == 0 and last > first:
            last -= 1
        return first, last

    def _replace_lines(self, text, first, last, lines, select=True):
        """Swap lines first..last for new ones, as a single undo step."""
        was = text.cget("autoseparators")
        text.configure(autoseparators=False)
        text.edit_separator()
        text.delete(f"{first}.0", f"{last}.end")
        text.insert(f"{first}.0", "\n".join(lines))
        text.edit_separator()
        text.configure(autoseparators=was)
        if select:
            text.tag_remove("sel", "1.0", "end")
            end = first + max(len(lines), 1) - 1
            text.tag_add("sel", f"{first}.0", f"{end}.end")
            text.mark_set("insert", f"{end}.end")

    def _line_operation(self, change, whole_if_no_selection=True):
        pane = self.active
        if pane is None:
            return
        text = pane.text
        had_selection = bool(text.tag_ranges("sel"))
        if had_selection or not whole_if_no_selection:
            first, last = self._selected_lines(text)
        else:
            first, last = 1, int(text.index("end-1c").split(".")[0])
            # keep the file's final newline out of the operation
            if last > 1 and not text.get(f"{last}.0", f"{last}.end"):
                last -= 1
        lines = text.get(f"{first}.0", f"{last}.end").split("\n")
        new = change(lines)
        if new != lines:
            self._replace_lines(text, first, last, new, select=had_selection)
        self.status(f"{len(lines)} line(s) in, {len(new)} out")

    def sort_ascending(self):
        self._line_operation(sort_lines)

    def sort_descending(self):
        self._line_operation(lambda s: sort_lines(s, reverse=True))

    def remove_duplicate_lines(self):
        self._line_operation(unique_lines)

    def remove_empty_lines(self):
        self._line_operation(nonblank_lines)

    def trim_trailing_space(self):
        self._line_operation(trimmed_lines)

    def join_lines(self):
        pane = self.active
        if pane is None:
            return
        first, last = self._selected_lines(pane.text)
        if first == last:                       # join with the line below
            last = min(last + 1, int(pane.text.index("end-1c").split(".")[0]))
        lines = pane.text.get(f"{first}.0", f"{last}.end").split("\n")
        self._replace_lines(pane.text, first, last, joined_line(lines),
                            select=False)

    def move_lines(self, step):
        pane = self.active
        if pane is None:
            return
        text = pane.text
        first, last = self._selected_lines(text)
        total = int(text.index("end-1c").split(".")[0])
        if (step < 0 and first == 1) or (step > 0 and last == total):
            return
        row, col = (int(v) for v in text.index("insert").split("."))
        a, b = (first - 1, last) if step < 0 else (first, last + 1)
        lines = text.get(f"{a}.0", f"{b}.end").split("\n")
        lines = lines[1:] + lines[:1] if step < 0 else lines[-1:] + lines[:-1]
        marked = self._bookmark_lines(text)
        self._replace_lines(text, a, b, lines, select=False)
        text.tag_remove("sel", "1.0", "end")
        if first != last:
            text.tag_add("sel", f"{first + step}.0", f"{last + step}.end")
        text.mark_set("insert", f"{row + step}.{col}")
        text.see("insert")
        for n in marked:                        # bookmarks travel with text
            if first <= n <= last:
                n += step
            elif a <= n <= b:
                n = b if step < 0 else a
            text.tag_add("bookmark", f"{n}.0", f"{n}.0+1c")
        pane.schedule_gutter()

    def move_line_up(self):
        self.move_lines(-1)

    def move_line_down(self):
        self.move_lines(1)

    # -- indentation -----------------------------------------------------
    def _indent_unit(self, text):
        sample = text.get("1.0", "400.0")
        if re.search(r"^\t", sample, re.M):
            return "\t"
        widths = [len(m) for m in re.findall(r"^( {2,8})\S", sample, re.M)]
        return " " * min(widths) if widths else "\t"

    def on_tab(self, text):
        """Tab with a multi-line selection indents it."""
        if not text.tag_ranges("sel"):
            return None                         # ordinary tab character
        first, last = self._selected_lines(text)
        if first == last:
            return None
        unit = self._indent_unit(text)
        lines = text.get(f"{first}.0", f"{last}.end").split("\n")
        self._replace_lines(text, first, last,
                            [unit + s if s else s for s in lines])
        return "break"

    def on_shift_tab(self, text):
        first, last = self._selected_lines(text)
        width = self.tab_size
        lines = text.get(f"{first}.0", f"{last}.end").split("\n")
        new = [re.sub(r"^(\t| {1,%d})" % width, "", s) for s in lines]
        if new != lines:
            self._replace_lines(text, first, last, new,
                                select=bool(text.tag_ranges("sel")))
        return "break"

    def on_return(self, text):
        """New line keeps the indentation, one level deeper after : { [ (."""
        before = text.get("insert linestart", "insert")
        indent = before[:len(before) - len(before.lstrip(" \t"))]
        if before.rstrip().endswith(("{", "[", "(", ":")):
            indent += self._indent_unit(text)
        if text.tag_ranges("sel"):
            text.delete("sel.first", "sel.last")
        text.insert("insert", "\n" + indent)
        text.see("insert")
        return "break"

    # -- bookmarks -------------------------------------------------------
    def _bookmark_lines(self, text):
        ranges = text.tag_ranges("bookmark")
        return sorted({int(str(i).split(".")[0]) for i in ranges[0::2]})

    def toggle_bookmark(self):
        pane = self.active
        if pane is None:
            return
        line = int(pane.text.index("insert").split(".")[0])
        if line in self._bookmark_lines(pane.text):
            pane.text.tag_remove("bookmark", f"{line}.0", f"{line}.end+1c")
        else:
            pane.text.tag_add("bookmark", f"{line}.0", f"{line}.0+1c")
        pane.schedule_gutter()

    def _go_bookmark(self, step):
        pane = self.active
        if pane is None:
            return
        marks = self._bookmark_lines(pane.text)
        if not marks:
            self.status(key_names("No bookmarks. Ctrl+F2 adds one."))
            return
        here = int(pane.text.index("insert").split(".")[0])
        if step > 0:
            line = next((n for n in marks if n > here), marks[0])
        else:
            line = next((n for n in reversed(marks) if n < here), marks[-1])
        self._jump_to_line(pane, line)

    def next_bookmark(self):
        self._go_bookmark(1)

    def previous_bookmark(self):
        self._go_bookmark(-1)

    def clear_bookmarks(self):
        if self.active:
            self.active.text.tag_remove("bookmark", "1.0", "end")
            self.active.schedule_gutter()

    # -- brace matching --------------------------------------------------
    def match_braces(self, text):
        text.tag_remove("brace", "1.0", "end")
        for at in ("insert-1c", "insert"):
            ch = text.get(at)
            if ch in PAIRS or ch in CLOSERS:
                break
        else:
            return
        start = text.index(at)
        forward = ch in PAIRS
        other = PAIRS[ch] if forward else CLOSERS[ch]
        # look at most 20,000 characters away, so large files stay quick
        chunk = (text.get(start, f"{start}+20000c") if forward
                 else text.get(f"{start}-20000c", f"{start}+1c")[::-1])
        depth = 0
        for offset, c in enumerate(chunk):
            depth += (c == ch) - (c == other)
            if depth == 0:
                end = f"{start}{'+' if forward else '-'}{offset}c"
                text.tag_add("brace", start)
                text.tag_add("brace", end)
                return

    # -- word completion -------------------------------------------------
    def complete_word(self):
        pane = self.active
        if pane is None:
            return
        text = pane.text
        head = re.search(r"\w*$", text.get("insert linestart", "insert")).group()
        if not head:
            return
        found = sorted({w for p in self.docs for w in WORD.findall(p.get_text())
                        if w.startswith(head) and w != head}, key=str.casefold)
        if not found:
            self.status(f"No words start with '{head}'")
            return

        def use(word):
            text.insert("insert", word[len(head):])
        if len(found) == 1:
            use(found[0])
            return
        menu = tk.Menu(text, tearoff=0)
        for word in found[:15]:
            menu.add_command(label=word, command=lambda w=word: use(w))
        x, y, _w, h = text.bbox("insert") or (0, 0, 0, 16)
        try:
            menu.tk_popup(text.winfo_rootx() + x, text.winfo_rooty() + y + h)
        finally:
            menu.grab_release()

    # -- files -----------------------------------------------------------
    @staticmethod
    def disk_stamp(path):
        try:
            return Path(path).stat().st_mtime_ns
        except (OSError, TypeError):
            return None

    def reload_from_disk(self, ask=True):
        pane = self.active
        if pane is None or not pane.path or getattr(pane, "large", False):
            return
        if ask and pane.dirty and not messagebox.askyesno(
                "Reload", "Discard your unsaved changes and reload the file?"):
            return
        try:
            text = self.read_text_file(pane.path)
        except OSError as exc:
            messagebox.showerror("Reload failed", str(exc))
            return
        row = pane.text.index("insert")
        replace_text(pane.text, "1.0", "end", text)
        pane.text.mark_set("insert", row)
        pane.text.see(row)
        pane.text.edit_modified(False)
        pane.dirty = False
        pane.disk_time = self.disk_stamp(pane.path)
        self.refresh_tabs()
        self.status(f"Reloaded {pane.path}")

    def watch_disk(self):
        """Offer to reload when another program changes the open file."""
        pane = self.active
        # the question waits until the window is back on screen
        if (pane is not None and pane.path
                and self.root.state() not in ("iconic", "withdrawn")
                and not getattr(pane, "large", False)
                and not getattr(pane, "monitoring", False)):
            now = self.disk_stamp(pane.path)
            if now and pane.disk_time and now != pane.disk_time:
                pane.disk_time = now          # ask once per change
                note = ("\n\nYour unsaved changes would be lost."
                        if pane.dirty else "")
                if messagebox.askyesno(
                        "File changed",
                        f"{Path(pane.path).name} was changed by another "
                        f"program. Reload it?{note}"):
                    self.reload_from_disk(ask=False)
        self.root.after(2000, self.watch_disk)

    def reopen_closed_tab(self):
        while self.closed_paths:
            path = self.closed_paths.pop()
            if Path(path).exists():
                self.open_path(path)
                return
        self.status("No closed file to reopen")

    def copy_file_path(self):
        pane = self.active
        if pane is None or not pane.path:
            self.status("Save the file first: it has no path yet")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(pane.path)
        self.status(f"Copied {pane.path}")

    def open_containing_folder(self):
        pane = self.active
        if pane is None or not pane.path:
            self.status("Save the file first: it has no folder yet")
            return
        self.reveal(pane.path)

    def insert_date_time(self):
        if self.active:
            self.active.text.insert("insert", time.strftime("%Y-%m-%d %H:%M"))

    # -- menus and keys --------------------------------------------------
    def edit_shortcuts(self):
        m = "Command" if sys.platform == "darwin" else "Control"
        return {
            f"<{m}-j>": self.join_lines,
            "<Alt-Up>": self.move_line_up,
            "<Alt-Down>": self.move_line_down,
            f"<{m}-F2>": self.toggle_bookmark,
            "<F2>": self.next_bookmark,
            "<Shift-F2>": self.previous_bookmark,
            f"<{m}-Shift-T>": self.reopen_closed_tab,
            "<Control-space>": self.complete_word,
            "<Control-F3>": self.find_word,
            "<Control-Shift-F3>": self.find_word_back,
            "<Alt-f>": self.toggle_fold,
            "<F5>": self.insert_date_time,
            **self.npp_shortcuts(),
        }

    def line_menu(self, parent):
        menu = tk.Menu(parent, tearoff=0)
        for label, key, cmd in (
                ("Move Line Up", "Alt+Up", self.move_line_up),
                ("Move Line Down", "Alt+Down", self.move_line_down),
                ("Join Lines", "Ctrl+J", self.join_lines),
                (None, None, None),
                ("Sort Lines A to Z", "", self.sort_ascending),
                ("Sort Lines Z to A", "", self.sort_descending),
                ("Remove Duplicate Lines", "", self.remove_duplicate_lines),
                ("Remove Empty Lines", "", self.remove_empty_lines),
                ("Trim Trailing Spaces", "", self.trim_trailing_space)):
            if label is None:
                menu.add_separator()
            else:
                menu.add_command(label=label, command=cmd,
                                 accelerator=key_names(key))
        return menu

    def bookmark_menu(self, parent):
        menu = tk.Menu(parent, tearoff=0)
        for label, key, cmd in (
                ("Toggle Bookmark", "Ctrl+F2", self.toggle_bookmark),
                ("Next Bookmark", "F2", self.next_bookmark),
                ("Previous Bookmark", "Shift+F2", self.previous_bookmark),
                ("Clear All Bookmarks", "", self.clear_bookmarks)):
            menu.add_command(label=label, command=cmd,
                                 accelerator=key_names(key))
        menu.add_separator()
        for label, cmd in self.bookmarked_menu_items():
            menu.add_command(label=label, command=cmd)
        return menu

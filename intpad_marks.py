"""Highlighting every match, and Notepad++ style bookmarked-line actions.

MarkFeatures is mixed into the main application class.
"""
import re
import tkinter as tk

MAX_MARKS = 5000
SHADES = {"light": {"occur": "#c9f2c7", "found": "#ffb454"},
          "dark": {"occur": "#2f5a36", "found": "#8a5a12"}}


class MarkFeatures:
    def style_marks(self, pane):
        shades = SHADES.get(self.theme, SHADES["light"])
        for tag, colour in shades.items():
            pane.text.tag_configure(tag, background=colour)
            pane.text.tag_raise(tag)
        pane.text.tag_raise("sel")
        # keep the selection visible while the Find window has the keyboard
        pane.text.configure(
            inactiveselectbackground=self.colors()["selection"])

    # -- highlighting ------------------------------------------------------
    def clear_occurrences(self, pane):
        for tag in ("occur", "found"):
            pane.text.tag_remove(tag, "1.0", "end")

    def mark_occurrences(self, pane, pattern, matches=None):
        """Shade every match of a pattern; returns how many there are."""
        self.clear_occurrences(pane)
        if matches is None:
            matches = list(pattern.finditer(pane.get_text()))
        self.style_marks(pane)
        at, line, start_of_line = 0, 1, 0
        content = pane.get_text()
        for m in matches[:MAX_MARKS]:
            newlines = content.count("\n", at, m.start())
            if newlines:
                line += newlines
                start_of_line = content.rfind("\n", at, m.start()) + 1
            at = m.start()
            first = f"{line}.{m.start() - start_of_line}"
            pane.text.tag_add("occur", first, f"{first}+{m.end() - m.start()}c")
        return len(matches)

    def show_found(self, pane, match, matches):
        self.mark_occurrences(pane, None, matches)
        pane.select_range(match.start(), match.end())
        pane.text.tag_add("found", "sel.first", "sel.last")

    def selected_word(self, pane):
        """The selection, or the word at the cursor, if it is one line."""
        ranges = pane.text.tag_ranges("sel")
        if ranges:
            text = pane.text.get(ranges[0], ranges[1])
        else:
            before = pane.text.get("insert linestart", "insert")
            after = pane.text.get("insert", "insert lineend")
            text = (re.search(r"\w*$", before).group()
                    + re.match(r"\w*", after).group())
        return text if text and "\n" not in text else ""

    def highlight_word(self, pane):
        """Double-click on a word: show everywhere else it appears."""
        word = self.selected_word(pane).strip()
        if len(word) < 2 or len(pane.get_text()) > 2_000_000:
            return
        pattern = (rf"(?<!\w){re.escape(word)}(?!\w)" if word.isidentifier()
                   else re.escape(word))
        count = self.mark_occurrences(pane, re.compile(pattern))
        self.status(f"'{word[:40]}' appears {count} time(s)")

    def find_word(self, step=1):
        """Ctrl+F3: jump to the next use of the selected word."""
        pane = self.active
        if pane is None or getattr(pane, "large", False):
            return
        word = self.selected_word(pane)
        if not word:
            return
        matches = list(re.finditer(re.escape(word), pane.get_text(),
                                   re.IGNORECASE))
        ranges = pane.text.tag_ranges("sel")
        here = pane.offset(ranges[0] if ranges else "insert")
        if step > 0:
            here = pane.offset(ranges[1]) if ranges else here
            match = next((m for m in matches if m.start() >= here), matches[0])
        else:
            match = next((m for m in reversed(matches) if m.end() <= here),
                         matches[-1])
        self.show_found(pane, match, matches)
        self.status(f"{matches.index(match) + 1} of {len(matches)}")

    def find_word_back(self):
        self.find_word(-1)

    def mark_all(self):
        """Find window: highlight every match and bookmark its line."""
        pane = self.active
        pattern = self._find_pattern()
        if pane is None or pattern is None or getattr(pane, "large", False):
            return
        count = self.mark_occurrences(pane, pattern)
        content = pane.get_text()
        line, at, lines = 1, 0, set()
        for m in pattern.finditer(content):
            line += content.count("\n", at, m.start())
            at = m.start()
            lines.add(line)
        for n in lines:
            pane.text.tag_add("bookmark", f"{n}.0", f"{n}.0+1c")
        pane.schedule_gutter()
        note = f"Marked {count} match(es) on {len(lines)} line(s)"
        self.dialog.set_status(note)
        self.status(note)

    # -- bookmarked lines ----------------------------------------------------
    def toggle_bookmark_at(self, pane, line):
        if line in self._bookmark_lines(pane.text):
            pane.text.tag_remove("bookmark", f"{line}.0", f"{line}.end+1c")
        else:
            pane.text.tag_add("bookmark", f"{line}.0", f"{line}.0+1c")
        pane.schedule_gutter()

    def bookmarked_text(self):
        pane = self.active
        if pane is None:
            return None, [], ""
        lines = self._bookmark_lines(pane.text)
        if not lines:
            self.status("No bookmarked lines. Click a line number to add one.")
        return pane, lines, "".join(pane.line_text(n) + "\n" for n in lines)

    def copy_bookmarked(self):
        pane, lines, text = self.bookmarked_text()
        if lines:
            pane.clip(text, f"Copied {len(lines)} bookmarked line(s)")
        return lines

    def cut_bookmarked(self):
        if self.copy_bookmarked():
            self.delete_bookmarked()

    def bookmarked_to_tab(self):
        _pane, lines, text = self.bookmarked_text()
        if lines:
            self.new_tab(text=text)

    def _rewrite(self, pane, lines):
        """Replace the whole text as one undo step."""
        if getattr(pane, "read_only", False):
            self.status("This tab is read-only")
            return False
        last = int(pane.text.index("end-1c").split(".")[0])
        self._replace_lines(pane.text, 1, last, lines, select=False)
        pane.text.tag_remove("bookmark", "1.0", "end")
        pane.schedule_gutter()
        return True

    def _keep_lines(self, keep_marked):
        pane, lines, _text = self.bookmarked_text()
        if not lines:
            return
        marked = set(lines)
        rows = pane.get_text().split("\n")
        kept = [row for n, row in enumerate(rows, 1)
                if (n in marked) == keep_marked]
        if self._rewrite(pane, kept):
            self.status(f"Removed {len(rows) - len(kept)} line(s)")

    def delete_bookmarked(self):
        self._keep_lines(False)

    def delete_unbookmarked(self):
        self._keep_lines(True)

    def paste_over_bookmarked(self):
        pane, lines, _text = self.bookmarked_text()
        if not lines:
            return
        try:
            new = self.root.clipboard_get().replace("\r\n", "\n").rstrip("\n")
        except tk.TclError:
            self.status("The clipboard has no text")
            return
        marked = set(lines)
        rows = [new if n in marked else row
                for n, row in enumerate(pane.get_text().split("\n"), 1)]
        self._rewrite(pane, rows)

    def invert_bookmarks(self):
        pane = self.active
        if pane is None:
            return
        marked = set(self._bookmark_lines(pane.text))
        total = int(pane.text.index("end-1c").split(".")[0])
        pane.text.tag_remove("bookmark", "1.0", "end")
        for n in range(1, total + 1):
            if n not in marked:
                pane.text.tag_add("bookmark", f"{n}.0", f"{n}.0+1c")
        pane.schedule_gutter()

    def bookmarked_menu_items(self):
        return (("Copy Bookmarked Lines", self.copy_bookmarked),
                ("Cut Bookmarked Lines", self.cut_bookmarked),
                ("Paste Over Bookmarked Lines", self.paste_over_bookmarked),
                ("Copy Bookmarked to New Tab", self.bookmarked_to_tab),
                ("Delete Bookmarked Lines", self.delete_bookmarked),
                ("Delete Other Lines", self.delete_unbookmarked),
                ("Invert Bookmarks", self.invert_bookmarks))

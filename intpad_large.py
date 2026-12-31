"""Viewer for very large files (logs, dumps): opens at once at any size.

The file is memory-mapped and only the lines on screen are put in the editor,
so a 10 GB file needs no more memory than a small one. Line numbers are
counted, and searches run, in the background. The view is read-only.
"""
import mmap
import os
import re
import threading
import tkinter as tk
from bisect import bisect_right
from tkinter import font as tkfont

LARGE_FILE = 30_000_000         # bytes; bigger files open in this viewer
BLOCK = 4_000_000               # one line-count checkpoint per block
MAX_ROW = 4000                  # longer lines continue on the next row
OVERLAP = 65_536                # a match may straddle two search blocks


def make_large_class(EditorPane):
    class LargeFilePane(EditorPane):
        large = True
        read_only = True

        def __init__(self, app, path):
            self.file = open(path, "rb")
            self.mm = mmap.mmap(self.file.fileno(), 0, access=mmap.ACCESS_READ)
            self.size = len(self.mm)
            self.top_offset = 0
            self.end_offset = 0
            self.starts = []
            self.counts = [0]           # newlines before block i
            self.total_lines = None
            self.closed = False
            self.search_job = 0
            super().__init__(app, path=path, text="")
            self.language = "Plain Text"
            self.encoding = "utf-8"
            self.text.configure(wrap=tk.NONE, state=tk.DISABLED, undo=False)
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.text.bind(seq, self._wheel)
            for key, args in (("<Prior>", (-1, "pages")),
                              ("<Next>", (1, "pages")),
                              ("<Up>", (-1, "units")), ("<Down>", (1, "units"))):
                self.text.bind(key, lambda e, a=args:
                               (self._scroll_text("scroll", *a), "break")[1])
            mod = "Command" if app.is_mac else "Control"
            self.text.bind(f"<{mod}-Home>", lambda e: (self.go(0), "break")[1])
            self.text.bind(f"<{mod}-End>",
                           lambda e: (self.go_end(), "break")[1])
            self.text.bind("<Button-1>", lambda e: self.text.focus_set(), "+")
            self.text.bind("<Configure>", lambda e: self.fill(), "+")
            threading.Thread(target=self._count_lines, daemon=True).start()
            self.after(300, self._watch_count)
            self.fill()

        # -- line numbers, counted in the background ------------------------
        def _count_lines(self):
            try:
                with open(self.path, "rb") as f:
                    total = 0
                    while not self.closed:
                        block = f.read(BLOCK)
                        if not block:
                            break
                        total += block.count(b"\n")
                        self.counts.append(total)
                self.total_lines = self.counts[-1] + 1
            except OSError:
                pass

        def _watch_count(self):
            if self.closed:
                return
            self.draw_gutter()
            if self.total_lines is None:
                done = min(100, len(self.counts) * BLOCK * 100 // self.size)
                self.app.status(f"Counting lines... {done}%")
                self.after(300, self._watch_count)
            else:
                self.app.status(
                    f"Large file: {self.size / 1e6:,.0f} MB, "
                    f"{self.total_lines:,} lines (read-only view)")
                self.app.update_status()

        def line_of(self, offset):
            """1-based line number, or None while still counting."""
            block = offset // BLOCK
            if block >= len(self.counts):
                return None
            return (self.counts[block]
                    + self.mm[block * BLOCK:offset].count(b"\n") + 1)

        def offset_of_line(self, line):
            want = max(0, line - 1)     # newlines that come before the line
            if want == 0:
                return 0
            block = max(0, bisect_right(self.counts, want - 1) - 1)
            seen, pos = self.counts[block], block * BLOCK
            while seen < want:
                pos = self.mm.find(b"\n", pos) + 1
                if pos == 0:
                    return self.row_before(self.size)
                seen += 1
            return pos

        # -- rows ------------------------------------------------------------
        def row_end(self, pos):
            """(end of the text on this row, start of the next row)."""
            end = self.mm.find(b"\n", pos, pos + MAX_ROW)
            if end >= 0:
                return end, end + 1
            end = min(pos + MAX_ROW, self.size)
            return end, end

        def row_before(self, pos):
            if pos <= 0:
                return 0
            found = self.mm.rfind(b"\n", max(0, pos - 1 - MAX_ROW), pos - 1)
            return found + 1 if found >= 0 else max(0, pos - MAX_ROW)

        def rows_on_screen(self):
            space = tkfont.Font(font=self.text.cget("font")).metrics("linespace")
            return max(5, (self.text.winfo_height() - 32) // (space + 4))

        def fill(self):
            """Put the lines that are on screen into the editor."""
            pos, rows, self.starts = self.top_offset, [], []
            for _ in range(self.rows_on_screen()):
                if pos >= self.size:
                    break
                end, following = self.row_end(pos)
                self.starts.append(pos)
                rows.append(self.mm[pos:end].decode(
                    self.encoding, errors="replace").rstrip("\r")
                    .replace("\0", " "))
                pos = following
            self.end_offset = pos
            self.text.configure(state=tk.NORMAL)
            self.text.delete("1.0", tk.END)
            self.text.insert("1.0", "\n".join(rows))
            self.text.configure(state=tk.DISABLED)
            self.vscroll.set(self.top_offset / self.size,
                             self.end_offset / self.size)
            self.draw_gutter()

        def go(self, offset):
            """Show the row that holds this byte at the top."""
            offset = max(0, min(offset, self.size - 1))
            found = self.mm.rfind(b"\n", max(0, offset - MAX_ROW), offset)
            self.top_offset = found + 1 if found >= 0 else (
                0 if offset <= MAX_ROW else offset)
            self.fill()
            self.app.update_status()

        def go_end(self):
            pos = self.size
            for _ in range(self.rows_on_screen() - 1):
                pos = self.row_before(pos)
            self.top_offset = pos
            self.fill()

        def go_line(self, line):
            if self.total_lines is None and line > self.counts[-1]:
                self.app.status("Still counting lines: try again in a moment")
                return
            self.go(self.offset_of_line(line))

        # -- scrolling ---------------------------------------------------------
        def _sync_scroll(self, first, last):
            pass                            # the file position sets the bar

        def _scroll_text(self, *args):
            if args[0] == "moveto":
                self.go(int(float(args[1]) * self.size))
                return
            step = int(args[1])
            if args[2].startswith("page"):
                step *= max(1, self.rows_on_screen() - 2)
            pos = self.top_offset
            for _ in range(abs(step)):
                if step < 0:
                    pos = self.row_before(pos)
                else:
                    following = self.row_end(pos)[1]
                    if following >= self.size:
                        break
                    pos = following
            self.top_offset = pos
            self.fill()

        def _wheel(self, e):
            up = getattr(e, "num", None) == 4 or getattr(e, "delta", 0) > 0
            self._scroll_text("scroll", -3 if up else 3, "units")
            return "break"

        def draw_gutter(self):
            self._gutter_job = None
            if self.closed or not self.app.show_line_numbers:
                return
            c = self.app.colors()
            self.gutter.delete("all")
            number = self.line_of(self.top_offset) if self.starts else None
            digits = len(str(self.total_lines or number or 1))
            width = max(42, digits * 9 + 16)
            if int(self.gutter.cget("width")) != width:
                self.gutter.configure(width=width)
            for row, start in enumerate(self.starts, 1):
                line = self.text.dlineinfo(f"{row}.0")
                if line is None or number is None:
                    break
                new_line = start == 0 or self.mm[start - 1:start] == b"\n"
                if row > 1 and new_line:
                    number += 1
                if new_line:
                    self.gutter.create_text(
                        width - 10, line[1], anchor="ne", text=str(number),
                        fill=c["gutter_fg"], font=(self.app.mono_font, 9))

        # -- searching ---------------------------------------------------------
        def find(self, pattern, forward=True):
            """Look for a compiled str pattern from the current position."""
            raw = re.compile(pattern.pattern.encode(self.encoding, "replace"),
                             pattern.flags & re.IGNORECASE)
            ranges = self.text.tag_ranges("sel")
            start = self.top_offset
            if ranges:
                row, col = map(int, str(ranges[0]).split("."))
                before = self.text.get(f"{row}.0", f"{row}.{col}")
                if 0 < row <= len(self.starts):
                    start = self.starts[row - 1] + len(before.encode(
                        self.encoding, "replace")) + (1 if forward else 0)
            self.search_job += 1
            job, result = self.search_job, {}
            threading.Thread(target=self._search,
                             args=(raw, start, forward, job, result),
                             daemon=True).start()
            self.app.status("Searching...")
            self.after(50, self._searched, job, result)

        def _search(self, raw, start, forward, job, result):
            def stopped():
                return self.closed or job != self.search_job
            try:
                for wrapped in (False, True):
                    if forward:
                        pos = 0 if wrapped else start
                        while pos < self.size and not stopped():
                            m = raw.search(self.mm[pos:pos + BLOCK + OVERLAP])
                            if m:
                                result["hit"] = (pos + m.start(),
                                                 m.end() - m.start(), wrapped)
                                return
                            pos += BLOCK
                    else:
                        end = self.size if wrapped else start
                        while end > 0 and not stopped():
                            pos = max(0, end - BLOCK)
                            last = None
                            for last in raw.finditer(self.mm[pos:end]):
                                pass
                            if last:
                                result["hit"] = (pos + last.start(),
                                                 last.end() - last.start(),
                                                 wrapped)
                                return
                            end = pos + OVERLAP if pos else 0
                result["hit"] = None
            except (ValueError, OSError):       # closed while searching
                result["hit"] = None

        def _searched(self, job, result):
            if self.closed or job != self.search_job:
                return
            if "hit" not in result:
                self.after(50, self._searched, job, result)
                return
            if result["hit"] is None:
                self.app.status("No matches")
                return
            offset, length, wrapped = result["hit"]
            self.show_offset(offset, length)
            line = self.line_of(offset)
            self.app.status(("Found" if not wrapped else "Found (wrapped)")
                            + (f" on line {line:,}" if line else ""))

        def show_offset(self, offset, length):
            line_start = self.mm.rfind(b"\n", max(0, offset - MAX_ROW),
                                       offset) + 1 or max(0, offset - MAX_ROW)
            pos = line_start
            for _ in range(5):
                pos = self.row_before(pos)
            self.top_offset = pos
            self.fill()
            for row, start in reversed(list(enumerate(self.starts, 1))):
                if start <= offset:
                    col = len(self.mm[start:offset].decode(
                        self.encoding, errors="replace"))
                    width = len(self.mm[offset:offset + length].decode(
                        self.encoding, errors="replace"))
                    first = f"{row}.{col}"
                    self.text.tag_remove("sel", "1.0", "end")
                    self.text.tag_add("sel", first, f"{first}+{width}c")
                    self.text.mark_set("insert", first)
                    self.text.see(first)
                    break
            self.app.update_status()

        # -- the rest of the editor must leave this tab alone ----------------
        def load(self, _text):
            pass

        def get_text(self):
            return ""

        def apply_wrap(self):
            self.text.configure(wrap=tk.NONE)
            self.hscroll.set_enabled(True)

        def set_font(self, size):
            self.text.configure(font=(self.app.mono_font, size))
            self.fill()

        def schedule_highlight(self):
            pass

        def schedule_secrets(self):
            pass

        def _on_modified(self, _event=None):
            self.text.edit_modified(False)

        def destroy(self):
            self.closed = True
            try:
                self.mm.close()
                self.file.close()
            except (OSError, ValueError, BufferError):
                pass
            super().destroy()

    return LargeFilePane

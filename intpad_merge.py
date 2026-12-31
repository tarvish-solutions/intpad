"""Three-way merge: two changed copies of one original become one text.

Changes that do not touch each other are combined; where both sides changed
the same lines differently you choose which to keep.
"""
import difflib
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from intpad_ui import PillButton, messagebox

MARKS = ("<<<<<<< left", "=======", ">>>>>>> right")


def _changes(base, other):
    matcher = difflib.SequenceMatcher(None, base, other, autojunk=False)
    return [(i1, i2, other[j1:j2])
            for tag, i1, i2, j1, j2 in matcher.get_opcodes() if tag != "equal"]


def _apply(base, lo, hi, changes):
    out, at = [], lo
    for i1, i2, new in changes:
        out += base[at:i1] + new
        at = i2
    return out + base[at:hi]


def merge3(base, left, right):
    """Merge lists of lines: (merged lines, number of conflicts)."""
    sides = (_changes(base, left), _changes(base, right))
    at = [0, 0]
    out, done, conflicts = [], 0, 0
    while any(at[s] < len(sides[s]) for s in (0, 1)):
        s = min((s for s in (0, 1) if at[s] < len(sides[s])),
                key=lambda s: sides[s][at[s]][:2])
        lo, hi = sides[s][at[s]][0], sides[s][at[s]][1]
        group = ([], [])
        grew = True
        while grew:                     # gather everything that overlaps
            grew = False
            for side in (0, 1):
                if at[side] < len(sides[side]) and sides[side][at[side]][0] <= hi:
                    change = sides[side][at[side]]
                    group[side].append(change)
                    hi = max(hi, change[1])
                    at[side] += 1
                    grew = True
        out += base[done:lo]
        mine = _apply(base, lo, hi, group[0])
        theirs = _apply(base, lo, hi, group[1])
        if not group[1] or mine == theirs:
            out += mine
        elif not group[0]:
            out += theirs
        else:
            conflicts += 1
            out += [MARKS[0]] + mine + [MARKS[1]] + theirs + [MARKS[2]]
        done = hi
    return out + base[done:], conflicts


class MergeWindow:
    def __init__(self, app):
        self.app = app
        c = app.colors()
        top = self.top = tk.Toplevel(app.root, bg=c["panel"])
        top.title("3-Way Merge - IntPad++")
        top.geometry("900x640")
        font = (app.ui_font, 10)
        self.paths = [None, None, None]
        self.names = []
        pick = tk.Frame(top, bg=c["panel"], padx=10, pady=8)
        pick.pack(fill=tk.X)
        for i, label in enumerate(("Original", "Left changes", "Right changes")):
            row = tk.Frame(pick, bg=c["panel"])
            row.pack(fill=tk.X, pady=2)
            PillButton(row, f"{label}...", lambda i=i: self.choose(i), font, c,
                       "soft", "panel", padx=10).pack(side=tk.LEFT)
            name = tk.StringVar(value="(not chosen)")
            tk.Label(row, textvariable=name, bg=c["panel"], fg=c["muted"],
                     font=font, anchor="w").pack(side=tk.LEFT, padx=8)
            self.names.append(name)
        bar = tk.Frame(top, bg=c["panel_alt"])
        bar.pack(fill=tk.X)
        for text, command, kind in (
                ("Merge", self.merge, "accent"),
                ("\u2193 Next Conflict", self.next_conflict, "tool"),
                ("Take Left", lambda: self.resolve("left"), "tool"),
                ("Take Right", lambda: self.resolve("right"), "tool"),
                ("Take Both", lambda: self.resolve("both"), "tool"),
                ("Save Result...", self.save, "soft"),
                ("Open in Tab", self.to_tab, "soft")):
            PillButton(bar, text, command, font, c, kind, "panel_alt",
                       padx=10, pady=4).pack(side=tk.LEFT, padx=3, pady=6)
        self.summary = tk.StringVar(value="Choose the three files, then Merge.")
        tk.Label(top, textvariable=self.summary, bg=c["panel"], fg=c["muted"],
                 font=font, anchor="w", padx=10).pack(fill=tk.X)
        self.text = tk.Text(top, wrap="none", undo=True, bg=c["editor_bg"],
                            fg=c["editor_fg"], insertbackground=c["editor_fg"],
                            font=(app.mono_font, app.font_size), bd=0, padx=10)
        self.text.pack(fill=tk.BOTH, expand=True)
        self.text.tag_configure("conflict", background=c["selection"])

    def choose(self, i, path=None):
        path = path or filedialog.askopenfilename(parent=self.top)
        if path:
            self.paths[i] = path
            self.names[i].set(path)

    def merge(self):
        if not all(self.paths):
            self.summary.set("Choose all three files first.")
            return
        try:
            texts = [self.app.read_text_file(p).split("\n") for p in self.paths]
        except OSError as exc:
            messagebox.showerror("Merge", str(exc), parent=self.top)
            return
        lines, count = merge3(*texts)
        self.text.delete("1.0", "end")
        self.text.insert("1.0", "\n".join(lines))
        self.text.edit_reset()
        self.paint()
        self.summary.set(f"Merged with {count} conflict(s) to resolve." if count
                         else "Merged cleanly: no conflicts.")
        self.next_conflict()

    def conflicts(self):
        """(start line, middle line, end line) of each unresolved conflict."""
        lines = self.text.get("1.0", "end-1c").split("\n")
        found, start, middle = [], None, None
        for n, line in enumerate(lines, 1):
            if line == MARKS[0]:
                start, middle = n, None
            elif line == MARKS[1] and start:
                middle = n
            elif line == MARKS[2] and middle:
                found.append((start, middle, n))
                start = middle = None
        return found

    def paint(self):
        self.text.tag_remove("conflict", "1.0", "end")
        for start, _middle, end in self.conflicts():
            self.text.tag_add("conflict", f"{start}.0", f"{end + 1}.0")

    def next_conflict(self):
        found = self.conflicts()
        if not found:
            return
        here = int(self.text.index("insert").split(".")[0])
        start = next((c[0] for c in found if c[0] > here), found[0][0])
        self.text.mark_set("insert", f"{start}.0")
        self.text.see(f"{found[-1][2] if len(found) == 1 else start}.0")
        self.text.see(f"{start}.0")

    def resolve(self, which):
        found = self.conflicts()
        if not found:
            self.summary.set("No conflicts left.")
            return
        here = int(self.text.index("insert").split(".")[0])
        start, middle, end = next((c for c in found if c[2] >= here), found[0])
        rows = self.text.get("1.0", "end-1c").split("\n")
        mine, theirs = rows[start:middle - 1], rows[middle:end - 1]
        keep = {"left": mine, "right": theirs, "both": mine + theirs}[which]
        self.text.edit_separator()
        self.text.delete(f"{start}.0", f"{end + 1}.0")
        if keep:
            self.text.insert(f"{start}.0", "\n".join(keep) + "\n")
        self.text.edit_separator()
        self.paint()
        left = len(self.conflicts())
        self.summary.set(f"{left} conflict(s) left." if left
                         else "All conflicts resolved.")

    def result(self):
        return self.text.get("1.0", "end-1c")

    def save(self, path=None):
        if self.conflicts() and not messagebox.askyesno(
                "Merge", "Some conflicts are unresolved. Save anyway?",
                parent=self.top):
            return
        path = path or filedialog.asksaveasfilename(parent=self.top)
        if path:
            try:
                Path(path).write_text(self.result(), encoding="utf-8")
                self.summary.set(f"Saved {path}")
            except OSError as exc:
                messagebox.showerror("Merge", str(exc), parent=self.top)

    def to_tab(self):
        self.app.new_tab(text=self.result())

"""Compare tables (CSV/TSV), raw bytes and pictures."""
import csv
import io
import mmap
import os
import tkinter as tk
from tkinter import ttk

from intpad_panels import HEX_WIDTH, hex_rows
from intpad_ui import PillButton

TABLES = {".csv", ".tsv", ".tab"}
PICTURES = {".png", ".gif", ".ppm", ".pgm"}


def read_table(text, path=""):
    if path.lower().endswith((".tsv", ".tab")):
        delimiter = "\t"
    else:
        try:
            delimiter = csv.Sniffer().sniff(text[:4000], ",;\t|").delimiter
        except csv.Error:
            delimiter = ","
    return list(csv.reader(io.StringIO(text), delimiter=delimiter))


def compare_tables(left, right, key=0):
    """(header, [(status, key, left row, right row, differing columns)]).

    Rows are paired by the value in the key column, whatever their order."""
    header = left[0] if left else (right[0] if right else [])

    def index(rows):
        out, seen = {}, {}
        for row in rows[1:]:
            name = row[key] if key < len(row) else ""
            seen[name] = seen.get(name, 0) + 1
            out[name, seen[name]] = row
        return out
    a, b = index(left), index(right)
    result = []
    for k in list(a) + [k for k in b if k not in a]:
        x, y = a.get(k), b.get(k)
        columns = []
        if x is None:
            status = "right"
        elif y is None:
            status = "left"
        else:
            width = max(len(x), len(y))
            columns = [i for i in range(width)
                       if (x[i] if i < len(x) else "")
                       != (y[i] if i < len(y) else "")]
            status = "different" if columns else "same"
        result.append((status, k[0], x, y, columns))
    return header, result


class TableCompareWindow:
    def __init__(self, app, left, right, names=("Left", "Right")):
        self.app, self.data = app, (left, right)
        c = app.colors()
        top = self.top = tk.Toplevel(app.root, bg=c["panel"])
        top.title(f"Compare Tables: {names[0]} / {names[1]} - IntPad++")
        top.geometry("980x560")
        bar = tk.Frame(top, bg=c["panel"], padx=10, pady=8)
        bar.pack(fill=tk.X)
        header = left[0] if left else []
        tk.Label(bar, text="Match rows by", bg=c["panel"], fg=c["muted"],
                 font=(app.ui_font, 10)).pack(side=tk.LEFT)
        self.key = ttk.Combobox(bar, state="readonly", values=header or ["1"])
        self.key.current(0)
        self.key.pack(side=tk.LEFT, padx=8)
        self.key.bind("<<ComboboxSelected>>", lambda e: self.fill())
        self.summary = tk.StringVar()
        tk.Label(bar, textvariable=self.summary, bg=c["panel"], fg=c["text"],
                 font=(app.ui_font, 10)).pack(side=tk.LEFT, padx=10)
        self.tree = ttk.Treeview(top, columns=("result", "key", "detail"),
                                 show="headings")
        for name, text, width in (("result", "Result", 100),
                                  ("key", "Row", 160),
                                  ("detail", "Differences", 700)):
            self.tree.heading(name, text=text, anchor="w")
            self.tree.column(name, width=width, stretch=name == "detail")
        for tag, colour in (("different", "#d9822b"), ("left", "#2f8f46"),
                            ("right", "#2f6fb0")):
            self.tree.tag_configure(tag, foreground=colour)
        self.tree.pack(fill=tk.BOTH, expand=True)
        self.fill()

    def fill(self):
        header, rows = compare_tables(*self.data, key=self.key.current())
        self.results = rows
        self.tree.delete(*self.tree.get_children())
        label = {"different": "Different", "left": "Left only",
                 "right": "Right only"}
        shown = [r for r in rows if r[0] != "same"]
        for status, key, x, y, columns in shown[:5000]:
            if status == "different":
                detail = ";   ".join(
                    f"{header[i] if i < len(header) else i + 1}: "
                    f"{x[i] if i < len(x) else ''} \u2192 "
                    f"{y[i] if i < len(y) else ''}" for i in columns)
            else:
                detail = ", ".join(x or y)
            self.tree.insert("", "end", tags=(status,),
                             values=(label[status], key, detail))
        self.summary.set(f"{len(shown)} differing row(s), "
                         f"{len(rows) - len(shown)} identical")


def first_difference(a, b, start=0):
    """Offset of the first differing byte at or after start, else None."""
    size = min(len(a), len(b))
    at = start
    while at < size:
        x, y = a[at:at + 65536], b[at:at + 65536]
        if x != y:
            return at + next(i for i, (p, q) in enumerate(zip(x, y)) if p != q)
        at += 65536
    if len(a) != len(b) and start <= size:
        return size
    return None


class HexCompareWindow:
    def __init__(self, app, left_path, right_path):
        c = app.colors()
        top = self.top = tk.Toplevel(app.root, bg=c["panel"])
        top.title("Compare Bytes - IntPad++")
        top.geometry("1360x600")
        self.handles, self.data = [], []
        for path in (left_path, right_path):
            if path and os.path.getsize(path):
                f = open(path, "rb")
                m = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
                self.handles += [m, f]
                self.data.append(m)
            else:
                self.data.append(b"")
        bar = tk.Frame(top, bg=c["panel"], padx=10, pady=6)
        bar.pack(fill=tk.X)
        PillButton(bar, "\u2193 Next Difference", self.next_difference,
                   (app.ui_font, 10), c, "accent", "panel").pack(side=tk.LEFT)
        self.summary = tk.StringVar()
        tk.Label(bar, textvariable=self.summary, bg=c["panel"], fg=c["muted"],
                 font=(app.ui_font, 10)).pack(side=tk.LEFT, padx=10)
        body = tk.Frame(top, bg=c["border"])
        body.pack(fill=tk.BOTH, expand=True)
        self.total = max(1, -(-max(map(len, self.data)) // HEX_WIDTH))
        self.scroll_bar = tk.Scrollbar(body, command=self.scroll)
        self.scroll_bar.pack(side=tk.RIGHT, fill=tk.Y)
        self.texts = []
        for _side in range(2):
            text = tk.Text(body, wrap="none", width=80, bg=c["editor_bg"],
                           fg=c["editor_fg"], font=(app.mono_font, 9), bd=0)
            text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=1)
            text.tag_configure("diff", background=c["highlight"])
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                text.bind(seq, self.wheel)
            self.texts.append(text)
        top.bind("<Destroy>", self.close)
        self.at, self.found = 0, -1
        same = first_difference(*self.data) is None
        self.summary.set("The files are identical." if same else
                         f"{len(self.data[0]):,} and {len(self.data[1]):,} bytes")
        self.show(0)

    def show(self, row):
        self.at = max(0, min(row, self.total - 1))
        columns = [hex_rows(d, self.at * HEX_WIDTH, 45) for d in self.data]
        for side, text in enumerate(self.texts):
            text.configure(state="normal")
            text.delete("1.0", "end")
            text.insert("1.0", "\n".join(columns[side]))
            for i, line in enumerate(columns[side]):
                other = columns[1 - side]
                if i >= len(other) or other[i] != line:
                    text.tag_add("diff", f"{i + 1}.0", f"{i + 1}.end")
            text.configure(state="disabled")
        self.scroll_bar.set(self.at / self.total,
                            min(1.0, (self.at + 30) / self.total))

    def scroll(self, *args):
        if args[0] == "moveto":
            self.show(int(float(args[1]) * self.total))
        else:
            self.show(self.at + int(args[1]) * (25 if args[2] == "pages" else 1))

    def wheel(self, e):
        up = getattr(e, "num", None) == 4 or getattr(e, "delta", 0) > 0
        self.show(self.at + (-3 if up else 3))
        return "break"

    def next_difference(self):
        start = 0 if self.found < 0 else (self.found // HEX_WIDTH + 1) * HEX_WIDTH
        found = first_difference(*self.data, start)
        if found is None:
            self.summary.set("No more differences.")
            self.found = -1
            return
        self.found = found
        self.show(found // HEX_WIDTH - 3)
        self.summary.set(f"Difference at byte {found:,} (0x{found:X})")

    def close(self, e):
        if e.widget is self.top:
            for handle in self.handles:
                handle.close()
            self.handles = []


class PictureCompareWindow:
    """Left, right, and the pixels that differ marked in red."""

    def __init__(self, app, left_path, right_path):
        c = app.colors()
        top = self.top = tk.Toplevel(app.root, bg=c["panel"])
        top.title("Compare Pictures - IntPad++")
        images = [tk.PhotoImage(master=top, file=p)
                  for p in (left_path, right_path)]
        sizes = [(i.width(), i.height()) for i in images]
        self.changed = None
        shown = list(images)
        note = f"Left {sizes[0][0]}x{sizes[0][1]}, right {sizes[1][0]}x{sizes[1][1]}"
        width = min(s[0] for s in sizes)
        height = min(s[1] for s in sizes)
        if width * height <= 4_000_000:
            diff = tk.PhotoImage(master=top, width=width, height=height)
            rows_a, rows_b = [self.pixels(i, width, height) for i in images]
            self.changed, out = 0, []
            for a, b in zip(rows_a, rows_b):
                row = []
                for p, q in zip(a, b):
                    if p == q:
                        grey = 170 + (int(p[1:3], 16) + int(p[3:5], 16)
                                      + int(p[5:7], 16)) // 12
                        row.append(f"#{grey:02x}{grey:02x}{grey:02x}")
                    else:
                        self.changed += 1
                        row.append("#ff2020")
                out.append("{" + " ".join(row) + "}")
            diff.put(" ".join(out))
            shown.append(diff)
            note += f"; {self.changed:,} pixel(s) differ"
        else:
            note += "; too large to mark the differences"
        tk.Label(top, text=note, bg=c["panel"], fg=c["text"],
                 font=(app.ui_font, 10), pady=6).pack()
        row = tk.Frame(top, bg=c["panel"])
        row.pack(padx=8, pady=8)
        room = max(200, (top.winfo_screenwidth() - 120) // len(shown))
        step = max(1, -(-max(s[0] for s in sizes) // room),
                   -(-max(s[1] for s in sizes) // 600))
        self.images = [i.subsample(step) for i in shown]
        for image in self.images:
            tk.Label(row, image=image, bg=c["border"], bd=1).pack(
                side=tk.LEFT, padx=4)

    @staticmethod
    def pixels(image, width, height):
        data = image.tk.call(image.name, "data", "-from", 0, 0, width, height)
        return [image.tk.splitlist(row) for row in image.tk.splitlist(data)]

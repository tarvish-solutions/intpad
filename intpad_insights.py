"""Small smart tools built on the bundled meaning model.

The model only measures how alike two pieces of text are, so these tools pick,
group and match your own lines; they never write new text and never change
the document. Everything runs on the computer. InsightFeatures is mixed into
the main application class.
"""
import re
import tkinter as tk

import intpad_meaning
from intpad_ui import PillButton, messagebox
from intpad_widgets import entry

MAX_UNITS = 800


def units(text, limit=MAX_UNITS):
    """(line number, piece): lines, with long ones cut into sentences."""
    out = []
    for number, line in enumerate(text.split("\n"), 1):
        line = line.strip()
        if not re.search(r"\w\w", line):
            continue
        parts = (re.split(r"(?<=[.!?])\s+", line) if len(line) > 160
                 else [line])
        for part in parts:
            out.append((number, part))
            if len(out) >= limit:
                return out
    return out


def _embed(model, pieces):
    return [(n, t, v) for n, t in pieces
            if (v := model.vector(t)) is not None]


def _centre(vectors):
    total = [sum(column) for column in zip(*vectors)]
    length = sum(v * v for v in total) ** .5 or 1.0
    return [v / length for v in total]


def key_points(model, text, count=7):
    """The lines that say most about the whole, without repeating each other."""
    found = _embed(model, units(text))
    if not found:
        return []
    centre = _centre([v for _n, _t, v in found])
    scored = [(intpad_meaning.dot(v, centre)
               * min(1.0, len(t.split()) / 6), n, t, v) for n, t, v in found]
    chosen = []
    while scored and len(chosen) < count:
        def value(item):
            alike = max((intpad_meaning.dot(item[3], c[3]) for c in chosen),
                        default=0.0)
            return item[0] - .6 * alike, alike
        best = max(scored, key=lambda item: value(item)[0])
        if value(best)[1] < .95:
            chosen.append(best)
        scored.remove(best)
    return [(n, t) for _s, n, t, _v in sorted(chosen, key=lambda c: c[1])]


def suggest_name(model, text):
    """A short file name taken from the line that best describes the text."""
    found = _embed(model, units(text[:20_000], 120))
    if not found:
        return ""
    centre = _centre([v for _n, _t, v in found])
    best = max(enumerate(found), key=lambda pair:
               intpad_meaning.dot(pair[1][2], centre)
               + (.25 if pair[0] == 0 else 0))[1][1]
    words = re.findall(r"[A-Za-z0-9]+", best)[:5]
    return "_".join(words).lower()[:40]


def similar_lines(model, text, threshold=.92):
    """Groups of lines that repeat each other, exactly or nearly."""
    found = _embed(model, [(n, line.strip()) for n, line in
                           enumerate(text.split("\n"), 1)
                           if len(line.split()) >= 3][:MAX_UNITS])
    groups, used = [], set()
    for i, (n, t, v) in enumerate(found):
        if i in used:
            continue
        group = [(n, t)]
        for j in range(i + 1, len(found)):
            m, other, w = found[j]
            if j not in used and (other == t
                                  or intpad_meaning.dot(v, w) >= threshold):
                used.add(j)
                group.append((m, other))
        if len(group) > 1:
            groups.append(group)
    return groups


def topics(model, text, threshold=.5):
    """Lines gathered by what they are about: [[(line number, text)]]."""
    groups = []                     # [sum of vectors, members]
    for n, t, v in _embed(model, units(text)):
        best, score = None, threshold
        for group in groups:
            alike = intpad_meaning.dot(v, _centre([group[0]]))
            if alike >= score:
                best, score = group, alike
        if best:
            best[0] = [a + b for a, b in zip(best[0], v)]
            best[1].append((n, t))
        else:
            groups.append([v, [(n, t)]])
    return sorted((g[1] for g in groups), key=len, reverse=True)


def ask(model, text, question, count=15):
    """The lines closest in meaning to the question, best first."""
    query = model.vector(question)
    if query is None:
        return []
    words = set(re.findall(r"\w{3,}", question.lower()))
    scored = []
    for n, t, v in _embed(model, units(text)):
        shared = len(words & set(re.findall(r"\w{3,}", t.lower())))
        score = intpad_meaning.dot(query, v) + .12 * shared
        if score > .2:
            scored.append((score, n, t))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [(n, t) for _s, n, t in scored[:count]]


class InsightFeatures:
    def smart_tools_menu(self, parent):
        menu = tk.Menu(parent, tearoff=0)
        menu.add_command(label="Ask This File...", command=self.ask_file)
        menu.add_command(label="Key Points", command=self.show_key_points)
        menu.add_command(label="Group by Topic", command=self.show_topics)
        menu.add_command(label="Find Similar Lines",
                         command=self.show_similar)
        menu.add_command(label="Suggest a File Name",
                         command=self.name_tab)
        return menu

    def _model_and_text(self):
        model = intpad_meaning.load()
        pane = self.active.doc if self.active else None
        if model is None or pane is None or getattr(pane, "large", False):
            self.status("Smart tools need a normal text document")
            return None, None
        text = pane.get_text()
        if not text.strip():
            self.status("This document is empty")
            return None, None
        return model, text

    def suggested_name(self, pane):
        """For saving an untitled tab; empty if nothing fits."""
        model = intpad_meaning.load()
        if model is None or getattr(pane, "large", False):
            return ""
        return suggest_name(model, pane.get_text())

    def name_tab(self):
        model, text = self._model_and_text()
        if model is None:
            return
        name = suggest_name(model, text)
        pane = self.active.doc
        if not name:
            self.status("No name could be suggested")
        elif pane.path:
            messagebox.showinfo("Suggested name", name + ".txt")
        else:
            pane.untitled_name = name
            self.refresh_tabs()
            self.status(f"Tab named '{name}'. Save uses it as the file name.")

    def _results(self, title, rows, footer=()):
        """rows: (label, line number or None). Clicking a row goes there."""
        pane = self.active.doc
        win, c = self._tool_window(title, "560x520")
        frame, box = self._result_list(win, c)
        for label, _line in rows:
            box.insert(tk.END, label)

        def go(_e=None):
            picked = box.curselection()
            line = rows[picked[0]][1] if picked else None
            if line and pane in self.docs:
                self.select_tab(pane)
                pane.text.tag_remove("sel", "1.0", "end")
                pane.text.tag_add("sel", f"{line}.0", f"{line}.end")
                pane.text.mark_set("insert", f"{line}.0")
                pane.text.see(f"{line}.0")
        bar = tk.Frame(win, bg=c["panel"])
        bar.pack(side=tk.BOTTOM, fill=tk.X, pady=(8, 0))
        for label, command in footer:
            PillButton(bar, label, command, (self.ui_font, 10), c, "soft",
                       "panel", padx=12).pack(side=tk.LEFT, padx=(0, 6))
        frame.pack(fill=tk.BOTH, expand=True)
        box.bind("<<ListboxSelect>>", go)
        win.results, win.go = box, go
        return win

    def show_key_points(self):
        model, text = self._model_and_text()
        if model is None:
            return None
        points = key_points(model, text)
        return self._results(
            "Key Points", [(t, n) for n, t in points],
            (("Open in New Tab", lambda: self.new_tab(
                text="".join(f"- {t}\n" for _n, t in points))),))

    def show_topics(self):
        model, text = self._model_and_text()
        if model is None:
            return None
        rows, out = [], []
        for i, group in enumerate(topics(model, text), 1):
            title = key_points(model, "\n".join(t for _n, t in group), 1)
            head = f"Topic {i}: " + (title[0][1] if title else "")[:60]
            rows.append((head, None))
            rows += [("      " + t, n) for n, t in group]
            out.append(head + "\n" + "".join(f"  {t}\n" for _n, t in group))
        return self._results(
            "Group by Topic", rows,
            (("Open in New Tab",
              lambda: self.new_tab(text="\n".join(out))),))

    def show_similar(self):
        model, text = self._model_and_text()
        if model is None:
            return None
        rows = []
        for i, group in enumerate(similar_lines(model, text), 1):
            rows.append((f"Group {i}: {len(group)} alike lines", None))
            rows += [(f"      line {n}:  {t}", n) for n, t in group]
        return self._results("Similar Lines",
                             rows or [("No repeated lines found.", None)])

    def ask_file(self):
        model, text = self._model_and_text()
        if model is None:
            return None
        pane = self.active.doc
        win, c = self._tool_window("Ask This File", "560x520")
        top = tk.Frame(win, bg=c["panel"])
        top.pack(fill=tk.X, pady=(0, 8))
        question = tk.StringVar()
        field = entry(top, question, c, (self.ui_font, 11))
        field.pack(side=tk.LEFT, fill=tk.X, expand=True)
        frame, box = self._result_list(win, c)
        found = []

        def run(_e=None):
            found[:] = ask(model, pane.get_text(), question.get())
            box.delete(0, tk.END)
            for n, t in found:
                box.insert(tk.END, f"{n}:  {t}")
            if not found:
                box.insert(tk.END, "Nothing close to that in this file.")

        def go(_e=None):
            picked = box.curselection()
            if picked and picked[0] < len(found) and pane in self.docs:
                line = found[picked[0]][0]
                self.select_tab(pane)
                pane.text.tag_remove("sel", "1.0", "end")
                pane.text.tag_add("sel", f"{line}.0", f"{line}.end")
                pane.text.see(f"{line}.0")
        PillButton(top, "Ask", run, (self.ui_font, 10), c, "soft", "panel"
                   ).pack(side=tk.LEFT, padx=(8, 0))
        frame.pack(fill=tk.BOTH, expand=True)
        field.bind("<Return>", run)
        box.bind("<<ListboxSelect>>", go)
        field.focus_set()
        win.question, win.run, win.results = question, run, box
        return win

"""Beautify JSON and XML.

Both only change the white space between items: numbers, strings, attributes
and text stay exactly as they were written.
FormatFeatures is mixed into the main application class.
"""
import json
import re
import xml.parsers.expat

_JSON_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[{}\[\],:]|[^\s{}\[\],:"]+')
_XML_TOKEN = re.compile(
    r"<!--.*?-->|<!\[CDATA\[.*?\]\]>|<\?.*?\?>"
    r"|<!DOCTYPE(?:[^\[>]|\[.*?\])*>"
    r"""|<(?:[^<>"']|"[^"]*"|'[^']*')*>|[^<]+""", re.S)


class FormatError(ValueError):
    def __init__(self, message, line):
        super().__init__(f"{message} (line {line})")
        self.line = line


def format_json(text, indent=2):
    try:
        json.loads(text)
    except json.JSONDecodeError as exc:
        raise FormatError(f"Not valid JSON: {exc.msg}", exc.lineno) from None
    tokens = _JSON_TOKEN.findall(text)
    out, depth, i = [], 0, 0
    while i < len(tokens):
        token = tokens[i]
        if token in "{[":
            close = "}" if token == "{" else "]"
            if i + 1 < len(tokens) and tokens[i + 1] == close:
                out.append(token + close)
                i += 1
            else:
                depth += 1
                out.append(token + "\n" + " " * indent * depth)
        elif token in "}]":
            depth -= 1
            out.append("\n" + " " * indent * depth + token)
        elif token == ",":
            out.append(",\n" + " " * indent * depth)
        elif token == ":":
            out.append(": ")
        else:
            out.append(token)
        i += 1
    return "".join(out)


class _Node:
    def __init__(self, start):
        self.start = self.end = start
        self.open = self.close = ""
        self.children = []          # _Node elements and str tokens


def format_xml(text, indent=2):
    source = text.strip()
    parser = xml.parsers.expat.ParserCreate()
    try:
        parser.Parse(source.encode("utf-8"), True)
    except xml.parsers.expat.ExpatError as exc:
        line = exc.lineno + text[:len(text) - len(text.lstrip())].count("\n")
        message = xml.parsers.expat.ErrorString(exc.code)
        raise FormatError(f"Not valid XML: {message}", line) from None

    top = _Node(0)
    stack = [top]
    for match in _XML_TOKEN.finditer(source):
        token = match.group()
        if token.startswith("</"):
            node = stack.pop()
            node.close, node.end = token, match.end()
        elif (token.startswith("<") and token[1] not in "!?"
              and not token.endswith("/>")):
            node = _Node(match.start())
            node.open = token
            stack[-1].children.append(node)
            stack.append(node)
        else:
            stack[-1].children.append(token)

    lines = []

    def write(item, depth):
        pad = " " * indent * depth
        if isinstance(item, str):
            if item.strip():
                lines.append(pad + item.strip())
            return
        words = [c for c in item.children if isinstance(c, str)
                 and c.strip() and (not c.startswith("<")
                                    or c.startswith("<![CDATA["))]
        # an element holding text is left as written: spaces may matter there
        if words or not any(not isinstance(c, str) or c.strip()
                            for c in item.children):
            lines.append(pad + source[item.start:item.end])
            return
        lines.append(pad + item.open)
        for child in item.children:
            write(child, depth + 1)
        lines.append(pad + item.close)

    for child in top.children:
        write(child, 0)
    return "\n".join(lines)


def kind_of(text, language):
    """"JSON", "XML" or None for a text in the given editor language."""
    if language in ("JSON", "XML"):
        return language
    first = text.lstrip()[:1]
    return {"{": "JSON", "[": "JSON", "<": "XML"}.get(first)


class FormatFeatures:
    def beautify(self):
        """Indent the selection, or the whole document, as JSON or XML."""
        pane = self.active
        if pane is None:
            return
        widget = pane.text
        selected = bool(widget.tag_ranges("sel"))
        start = widget.index("sel.first" if selected else "1.0")
        end = widget.index("sel.last" if selected else "end-1c")
        text = widget.get(start, end)
        kind = kind_of(text, None if selected else pane.language)
        if kind is None:
            self.status("Beautify works on JSON and XML.")
            return
        try:
            result = (format_json if kind == "JSON" else format_xml)(text)
        except FormatError as exc:
            line = int(start.split(".")[0]) + exc.line - 1
            widget.mark_set("insert", f"{line}.0")
            widget.see("insert")
            self.status(str(exc))
            self.show_problem("Beautify", str(exc))
            return
        except RecursionError:
            self.status("That file is nested too deeply to beautify.")
            return
        if text.endswith("\n"):
            result += "\n"
        widget.edit_separator()
        widget.configure(autoseparators=False)
        widget.delete(start, end)
        widget.insert(start, result)
        widget.configure(autoseparators=True)
        widget.edit_separator()
        if not selected and pane.language != kind:
            self.set_language(kind)
            self.lang_var.set(kind)
        self.status(f"Beautified {kind}. Undo brings back the old layout.")

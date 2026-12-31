"""Turn site/manual.md into site/manual.html. Run after editing the manual."""
import html
import re
from pathlib import Path

SITE = Path(__file__).parent / "site"

STYLE = """
:root{--bg:#fbfbfd;--card:#fff;--text:#1d1d1f;--muted:#6e6e73;--line:#e5e5ea;--accent:#5b5bd6}
@media (prefers-color-scheme:dark){:root{--bg:#000;--card:#1c1c1e;--text:#f5f5f7;--muted:#98989d;--line:#2c2c2e;--accent:#8a8af0}}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--text);font:17px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Ubuntu,sans-serif}
main{max-width:860px;margin:0 auto;padding:0 24px 80px}
nav{display:flex;justify-content:space-between;padding:22px 0;font-weight:600}
a{color:var(--accent)}nav a{color:var(--muted);text-decoration:none;font-size:15px}
h1{font-size:42px;letter-spacing:-.02em;margin:30px 0 12px}
h2{font-size:30px;margin:56px 0 14px;border-bottom:1px solid var(--line);padding-bottom:8px}
h3{font-size:21px;margin:30px 0 10px}
.toc{display:flex;flex-wrap:wrap;gap:8px 18px;font-size:15px;margin:24px 0}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);font-size:15px}
th,td{text-align:left;vertical-align:top;padding:9px 12px;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
th{color:var(--muted);font-weight:600}td:first-child{width:55%}
img{display:block;max-width:100%;height:auto;margin:20px auto;border:1px solid var(--line);border-radius:12px}
"""


def inline(text):
    text = html.escape(text, quote=False)
    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)",
                  r'<img src="\2" alt="\1" loading="lazy">', text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)


def convert(source):
    out, sections, lines, i = [], [], source.splitlines(), 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            text = line[level:].strip()
            slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
            if level == 2:
                sections.append((slug, text))
            out.append(f'<h{level} id="{slug}">{inline(text)}</h{level}>')
            i += 1
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip("|").split("|")])
                i += 1
            cells = lambda row, tag: "".join(
                f"<{tag}>{inline(c)}</{tag}>" for c in row)
            out.append("<table><tr>" + cells(rows[0], "th") + "</tr>"
                       + "".join(f"<tr>{cells(r, 'td')}</tr>"
                                 for r in rows[2:]) + "</table>")
        elif re.match(r"(- |\d+\. )", line):
            tag = "ul" if line.startswith("- ") else "ol"
            items = []
            while i < len(lines) and re.match(r"(- |\d+\. )", lines[i]):
                item = re.sub(r"^(- |\d+\. )", "", lines[i])
                items.append(f"<li>{inline(item)}</li>")
                i += 1
            out.append(f"<{tag}>{''.join(items)}</{tag}>")
        else:
            out.append(f"<p>{inline(line)}</p>")
            i += 1
    toc = "".join(f'<a href="#{s}">{html.escape(t)}</a>' for s, t in sections)
    first = next(n for n, part in enumerate(out) if part.startswith("<h2"))
    out.insert(first, f'<div class="toc">{toc}</div>')
    return "\n".join(out)


def main():
    body = convert((SITE / "manual.md").read_text(encoding="utf-8"))
    (SITE / "manual.html").write_text(
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>IntPad++ user manual</title>\n"
        '<link rel="icon" href="icon.png?v=2">\n'
        f"<style>{STYLE}</style>\n</head>\n<body>\n<main>\n"
        '<nav><a href="index.html">IntPad++</a>'
        '<a href="index.html#download">Download</a></nav>\n'
        f"{body}\n</main>\n</body>\n</html>\n", encoding="utf-8")


if __name__ == "__main__":
    main()

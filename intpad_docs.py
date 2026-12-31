"""The text inside documents and media files, so that they can be compared:
Word, Excel, PowerPoint, OpenDocument, PDF, MP3 tags and program versions.

Only the Python standard library is used. PDF reading covers the usual text
PDFs; scanned pages and encrypted files have no text to give.
"""
import re
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree

DOCUMENTS = {".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp", ".pdf",
             ".mp3", ".exe", ".dll"}
LIMIT = 200_000_000


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _xml(archive, name):
    if archive.getinfo(name).file_size > LIMIT:
        raise ValueError("The document is too large to compare")
    return ElementTree.fromstring(archive.read(name))


def _paragraphs(root, paragraph, texts=("t",)):
    out = []
    for node in root.iter():
        if _local(node.tag) in paragraph:
            parts = []
            for child in node.iter():
                kind = _local(child.tag)
                if kind in texts:
                    parts.append(child.text or "")
                elif kind == "tab":
                    parts.append("\t")
                elif kind == "br":
                    parts.append("\n")
            out.append("".join(parts))
    return out


def _numbered(names, pattern):
    found = [(int(m.group(1)), n) for n in names
             if (m := re.fullmatch(pattern, n))]
    return [n for _i, n in sorted(found)]


def _docx(z):
    return "\n".join(_paragraphs(_xml(z, "word/document.xml"), {"p"}))


def _pptx(z):
    out = []
    for i, name in enumerate(_numbered(z.namelist(),
                                       r"ppt/slides/slide(\d+)\.xml"), 1):
        out.append(f"--- Slide {i} ---")
        out += _paragraphs(_xml(z, name), {"p"})
    return "\n".join(out)


def _column(ref):
    n = 0
    for ch in re.match(r"[A-Z]*", ref).group():
        n = n * 26 + ord(ch) - 64
    return n - 1


def _xlsx(z):
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for item in _xml(z, "xl/sharedStrings.xml"):
            shared.append("".join(t.text or "" for t in item.iter()
                                  if _local(t.tag) == "t"))
    titles = [s.get("name") for s in _xml(z, "xl/workbook.xml").iter()
              if _local(s.tag) == "sheet"]
    out = []
    for i, name in enumerate(_numbered(z.namelist(),
                                       r"xl/worksheets/sheet(\d+)\.xml")):
        out.append(f"--- {titles[i] if i < len(titles) else name} ---")
        for row in _xml(z, name).iter():
            if _local(row.tag) != "row":
                continue
            cells = []
            for cell in row:
                values = {_local(c.tag): c for c in cell}
                if cell.get("t") == "s" and "v" in values:
                    value = shared[int(values["v"].text)]
                elif cell.get("t") == "inlineStr":
                    value = "".join(t.text or "" for t in cell.iter()
                                    if _local(t.tag) == "t")
                else:
                    value = values["v"].text if "v" in values else ""
                    if "f" in values and values["f"].text:
                        value = f"={values['f'].text} ({value})"
                at = _column(cell.get("r", "")) if cell.get("r") else len(cells)
                cells += [""] * (at - len(cells))
                cells.append(value or "")
            out.append("\t".join(cells))
    return "\n".join(out)


def _opendocument(z):
    root = _xml(z, "content.xml")
    out = []
    for node in root.iter():
        if _local(node.tag) in ("p", "h"):
            out.append("".join(node.itertext()))
    return "\n".join(out)


# -- PDF -------------------------------------------------------------------
_OBJ = re.compile(rb"(\d+)\s+\d+\s+obj\b(.*?)endobj", re.S)
_REF = rb"(\d+)\s+\d+\s+R"
_TOKEN = re.compile(rb"\((?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*\)|<<|>>|"
                    rb"<[0-9A-Fa-f\s]*>|\[|\]|/[^\s/\[\]()<>]*|"
                    rb"[^\s/\[\]()<>]+", re.S)


def _stream(body):
    m = re.search(rb"stream\r?\n(.*?)\r?\n?endstream", body, re.S)
    if not m:
        return b""
    data = m.group(1)
    if b"/FlateDecode" in body[:m.start()]:
        try:
            data = zlib.decompressobj().decompress(data, LIMIT)
        except zlib.error:
            return b""
    elif b"/Filter" in body[:m.start()]:
        return b""                      # pictures and the like
    return data


def _objects(data):
    objects = {int(m[1]): m[2] for m in _OBJ.finditer(data)}
    for body in list(objects.values()):
        if b"/ObjStm" not in body:
            continue
        inner = _stream(body)
        first = int(re.search(rb"/First\s+(\d+)", body)[1])
        head = inner[:first].split()
        pairs = [(int(head[i]), int(head[i + 1]))
                 for i in range(0, len(head) - 1, 2)]
        for i, (number, at) in enumerate(pairs):
            end = pairs[i + 1][1] if i + 1 < len(pairs) else len(inner)
            objects.setdefault(number, inner[first + at:first + end])
    return objects


def _value(objects, body, key):
    """The text of /key in a dictionary, following one reference."""
    m = re.search(rb"/" + key + rb"(?![A-Za-z])\s*", body)
    if not m:
        return b""
    rest = body[m.end():]
    ref = re.match(_REF, rest)
    if ref:
        return objects.get(int(ref[1]), b"")
    if rest.startswith(b"<<"):
        depth = 0
        for t in re.finditer(rb"<<|>>", rest):
            depth += 1 if t[0] == b"<<" else -1
            if not depth:
                return rest[:t.end()]
    if rest.startswith(b"["):
        return rest[:rest.find(b"]") + 1]
    return rest.split(b"/")[0]


def _cmap(text):
    table, width = {}, 2

    def uni(h):
        return bytes.fromhex(h.decode()).decode("utf-16-be", "replace")
    m = re.search(rb"begincodespacerange\s*<([0-9A-Fa-f]+)>", text)
    if m:
        width = len(m[1]) // 2
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", text, re.S):
        for a, b in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            table[int(a, 16)] = uni(b)
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", text, re.S):
        for a, b, to in re.findall(
                rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*"
                rb"(<[0-9A-Fa-f]+>|\[[^\]]*\])", block):
            low, high = int(a, 16), min(int(b, 16), int(a, 16) + 65535)
            if to.startswith(b"["):
                for code, h in zip(range(low, high + 1),
                                   re.findall(rb"<([0-9A-Fa-f]+)>", to)):
                    table[code] = uni(h)
            else:
                first = uni(to[1:-1])
                for code in range(low, high + 1):
                    table[code] = first[:-1] + chr(
                        ord(first[-1]) + code - low)
    return width, table


def _string(token):
    if token.startswith(b"<"):
        h = re.sub(rb"\s", b"", token[1:-1]).decode()
        return bytes.fromhex(h + "0" * (len(h) % 2))
    escapes = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b",
               b"f": b"\f"}

    def unescape(m):
        c = m[1]
        if c[:1].isdigit():
            return bytes([int(c, 8) & 255])
        if c in (b"\n", b"\r\n", b"\r"):
            return b""
        return escapes.get(c, c)
    return re.sub(rb"\\([0-7]{1,3}|\r\n|.)", unescape, token[1:-1], flags=re.S)


def _decode(raw, font):
    if font:
        width, table = font
        return "".join(table.get(int.from_bytes(raw[i:i + width], "big"), "")
                       for i in range(0, len(raw), width))
    return raw.decode("cp1252", "replace")


def _page_text(content, fonts):
    lines, line, args, font, y = [], [], [], None, None

    def flush():
        text = "".join(line).rstrip()
        if text:
            lines.append(text)
        line.clear()

    def number(token):
        try:
            return float(token)
        except (ValueError, TypeError):
            return 0.0
    for m in _TOKEN.finditer(content):
        t = m[0]
        if (t[:1] in b"(</[]" or t[:1].isdigit() or t[:1] in b"+-.") \
                and t not in (b"<<", b">>"):
            args.append(t)
            continue
        if t == b"Tf" and len(args) >= 2:
            font = fonts.get(args[-2][1:])
        elif t in (b"Td", b"TD") and len(args) >= 2:
            if number(args[-1]):
                flush()
            elif line:
                line.append(" ")
        elif t == b"Tm" and len(args) >= 6:
            if y is not None and abs(number(args[-1]) - y) > 1:
                flush()
            elif line:
                line.append(" ")
            y = number(args[-1])
        elif t in (b"T*", b"ET"):
            flush()
        elif t in (b"Tj", b"'", b'"') and args:
            if t != b"Tj":
                flush()
            line.append(_decode(_string(args[-1]), font))
        elif t == b"TJ":
            for item in args:
                if item[:1] in (b"(", b"<"):
                    line.append(_decode(_string(item), font))
                elif number(item) < -180:       # a wide gap is a space
                    line.append(" ")
        args = []
    flush()
    return lines


def pdf_text(data):
    if not data.startswith(b"%PDF"):
        raise ValueError("Not a PDF file")
    if re.search(rb"/Encrypt\s+" + _REF, data):
        raise ValueError("The PDF is password protected")
    objects = _objects(data)
    pages = []

    def walk(number, resources, seen):
        if number in seen:
            return
        seen.add(number)
        body = objects.get(number, b"")
        resources = _value(objects, body, b"Resources") or resources
        kids = re.search(rb"/Kids\s*\[([^\]]*)\]", body)
        if kids:
            for kid in re.findall(_REF, kids[1]):
                walk(int(kid), resources, seen)
        else:
            pages.append((body, resources))
    for body in objects.values():
        if re.search(rb"/Type\s*/Catalog", body):
            root = re.search(rb"/Pages\s+" + _REF, body)
            if root:
                walk(int(root[1]), b"", set())
            break
    out = []
    for i, (body, resources) in enumerate(pages, 1):
        fonts = {}
        entries = _value(objects, resources, b"Font")
        for name, ref in re.findall(rb"/([^\s/<>]+)\s+" + _REF, entries):
            unicode_map = _value(objects, objects.get(int(ref), b""),
                                 b"ToUnicode")
            if unicode_map:
                fonts[name] = _cmap(_stream(unicode_map))
        contents = re.search(rb"/Contents\s*(\[[^\]]*\]|" + _REF + rb")", body)
        refs = re.findall(_REF, contents[1]) if contents else []
        if len(refs) == 1 and objects.get(int(refs[0]), b"").strip()[:1] == b"[":
            refs = re.findall(_REF, objects[int(refs[0])])
        content = b"\n".join(_stream(objects.get(int(r), b"")) for r in refs)
        out.append(f"--- Page {i} ---")
        out += _page_text(content, fonts)
    if len(out) == len(pages):
        raise ValueError("No text found in this PDF (it may be scanned pages)")
    return "\n".join(out)


# -- music and programs ----------------------------------------------------
def mp3_tags(data):
    names = {"TIT2": "Title", "TPE1": "Artist", "TALB": "Album",
             "TRCK": "Track", "TYER": "Year", "TDRC": "Date",
             "TCON": "Genre", "TPE2": "Album artist", "TCOM": "Composer"}
    out = []
    if data[:3] == b"ID3" and data[3] in (3, 4):
        def size(b, safe):
            if safe:
                return b[0] << 21 | b[1] << 14 | b[2] << 7 | b[3]
            return int.from_bytes(b, "big")
        end, at = 10 + size(data[6:10], True), 10
        while at + 10 <= min(end, len(data)):
            frame = data[at:at + 4].decode("latin-1")
            n = size(data[at + 4:at + 8], data[3] == 4)
            if not frame.strip("\0") or n <= 0:
                break
            body = data[at + 10:at + 10 + n]
            if frame.startswith("T"):
                codec = ("latin-1", "utf-16", "utf-16-be", "utf-8")[body[0] & 3]
                value = body[1:].decode(codec, "replace").strip("\0")
                out.append(f"{names.get(frame, frame)}: {value}")
            at += 10 + n
    elif data[-128:-125] == b"TAG":
        tag = data[-128:]
        for label, a, b in (("Title", 3, 33), ("Artist", 33, 63),
                            ("Album", 63, 93), ("Year", 93, 97)):
            out.append(f"{label}: "
                       f"{tag[a:b].split(bytes(1))[0].decode('latin-1')}")
    out.append(f"Size: {len(data):,} bytes")
    return "\n".join(out)


def program_version(data):
    out = []
    at = data.find("VS_VERSION_INFO".encode("utf-16-le"))
    for key in ("FileDescription", "FileVersion", "ProductName",
                "ProductVersion", "CompanyName", "OriginalFilename",
                "LegalCopyright"):
        mark = (key + "\0").encode("utf-16-le")
        found = data.find(mark, at) if at >= 0 else -1
        if found < 0:
            continue
        i = found + len(mark)
        while data[i:i + 2] == b"\0\0":
            i += 2
        value = data[i:i + 600].decode("utf-16-le", "replace").split("\0")[0]
        out.append(f"{key}: {value}")
    out.append(f"Size: {len(data):,} bytes")
    out.append(f"CRC32: {zlib.crc32(data):08X}")
    return "\n".join(out)


def extract_text(path):
    """The comparable text of a document; ValueError if it cannot be read."""
    kind = Path(path).suffix.lower()
    if Path(path).stat().st_size > LIMIT:
        raise ValueError("The file is too large to compare as a document")
    try:
        if kind == ".pdf":
            return pdf_text(Path(path).read_bytes()) + "\n"
        if kind == ".mp3":
            return mp3_tags(Path(path).read_bytes()) + "\n"
        if kind in (".exe", ".dll"):
            return program_version(Path(path).read_bytes()) + "\n"
        read = {".docx": _docx, ".xlsx": _xlsx, ".pptx": _pptx}.get(
            kind, _opendocument)
        with zipfile.ZipFile(path) as z:
            return read(z) + "\n"
    except (zipfile.BadZipFile, KeyError, IndexError, TypeError,
            ElementTree.ParseError) as exc:
        raise ValueError(f"Could not read {Path(path).name}: {exc}") from exc

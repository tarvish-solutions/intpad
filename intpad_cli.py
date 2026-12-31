"""Compare and merge from the command line, without opening a window:

    IntPad --report out.html left right
    IntPad --merge base left right output

The exit code is 0 for identical or cleanly merged, 1 for differences or
conflicts, 2 for a failure.
"""
import difflib
import os
from pathlib import Path

from intpad_docs import DOCUMENTS, extract_text
from intpad_folder import Side, compare_folders, folder_report
from intpad_foldermerge import merge_file, merge_folders


def _lines(path):
    if Path(path).suffix.lower() in DOCUMENTS:
        return extract_text(path).splitlines()
    data = Path(path).read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16").splitlines()
    try:
        return data.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        return data.decode("latin-1").splitlines()


def report(out, left, right):
    if os.path.isdir(left) and os.path.isdir(right):
        rows = compare_folders(Side(left), Side(right))
        folder_report(rows, left, right, out)
        return int(any(r[1] != "same" for r in rows))
    a, b = _lines(left), _lines(right)
    if str(out).lower().endswith((".diff", ".patch")):
        text = "".join(line + "\n" for line in difflib.unified_diff(
            a, b, left, right, lineterm=""))
    else:
        text = "<!doctype html><meta charset=utf-8>" + difflib.HtmlDiff(
            wrapcolumn=90).make_file(a, b, left, right)
    Path(out).write_text(text, encoding="utf-8")
    return int(a != b)


def merge(base, left, right, output):
    if os.path.isdir(base):
        rows = merge_folders(base, left, right, output)
        return int(any(a in ("conflict", "binary", "modify-delete")
                       for _r, a in rows))
    action, data = merge_file(*(Path(p).read_bytes()
                                for p in (base, left, right)))
    if data is not None:
        Path(output).write_bytes(data)
    return int(action in ("conflict", "binary", "modify-delete"))


def run_command_line(args):
    """An exit code if args were a command handled here, else None."""
    commands = {"--report": (report, 3), "--merge": (merge, 4)}
    if not args or args[0] not in commands:
        return None
    function, count = commands[args[0]]
    if len(args) != count + 1:
        return 2
    try:
        return function(*args[1:])
    except (OSError, ValueError):
        return 2

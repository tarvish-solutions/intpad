"""Build the Ubuntu / Debian package and put it on the website.

    python build_deb.py

IntPad++ is pure Python, so the package holds the source and depends on the
system's python3 and python3-tk. That means it can be built on any computer,
including Windows, and one file works on every processor type.
"""

import io
import re
import shutil
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODULES = ["smart_notepad.py", "smart_engine.py", "intpad_ui.py",
           "intpad_edit.py", "intpad_macro.py", "intpad_column.py",
           "intpad_split.py", "intpad_plugins.py",
           "intpad_versions.py", "intpad_tools.py"]
APP = "usr/share/intpad"

LAUNCHER = """#!/bin/sh
exec python3 /usr/share/intpad/smart_notepad.py "$@"
"""

DESKTOP = """[Desktop Entry]
Type=Application
Name=IntPad++
Comment=Smart notepad with natural-language search
Exec=intpad %F
Icon=intpad
Terminal=false
Categories=Utility;TextEditor;
MimeType=text/plain;
"""

CONTROL = """Package: intpad
Version: {version}
Section: editors
Priority: optional
Architecture: all
Depends: python3 (>= 3.10), python3-tk
Installed-Size: {size}
Maintainer: Vikas Konaparthi
Description: Smart notepad with natural-language search
 A Notepad++-style editor that searches your notes by meaning, keeps
 versions of every save and stays entirely on your computer.
"""


def text(path: Path) -> bytes:
    """File contents with Unix line endings."""
    return path.read_bytes().replace(b"\r\n", b"\n")


def tar_gz(files):
    """files: list of (path, bytes, mode). Parent folders are added."""
    out = io.BytesIO()
    now = int(time.time())
    with tarfile.open(fileobj=out, mode="w:gz", format=tarfile.GNU_FORMAT) as tar:
        def add(name, data=None, mode=0o755):
            info = tarfile.TarInfo(name)
            info.mtime, info.mode = now, mode
            info.uname = info.gname = "root"
            if data is None:
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            else:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))

        folders = set()
        for name, data, mode in files:
            parts = name.split("/")[:-1]
            for i in range(1, len(parts) + 1):
                folder = "/".join(parts[:i])
                if folder not in folders:
                    folders.add(folder)
                    add("./" + folder)
            add("./" + name, data, mode)
    return out.getvalue()


def ar(members):
    """The outer .deb container is a plain "ar" archive."""
    out = bytearray(b"!<arch>\n")
    now = int(time.time())
    for name, data in members:
        header = f"{name:<16}{now:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n"
        out += header.encode("ascii") + data
        if len(data) % 2:
            out += b"\n"
    return bytes(out)


def main():
    source = (ROOT / "smart_notepad.py").read_text(encoding="utf-8-sig")
    version = re.search(r'^APP_VERSION = "([^"]+)"', source, re.M).group(1)

    files = [(f"{APP}/{m}", text(ROOT / m), 0o644) for m in MODULES]
    icon = (ROOT / "assets" / "icon.png").read_bytes()
    files += [
        (f"{APP}/assets/icon.png", icon, 0o644),
        ("usr/share/icons/hicolor/512x512/apps/intpad.png", icon, 0o644),
        ("usr/share/applications/intpad.desktop", DESKTOP.encode(), 0o644),
        ("usr/bin/intpad", LAUNCHER.encode(), 0o755),
        ("usr/share/doc/intpad/copyright", text(ROOT / "LICENSE"), 0o644),
    ]
    size = sum(len(data) for _, data, _ in files) // 1024 + 1
    control = CONTROL.format(version=version, size=size).encode()

    deb = ar([
        ("debian-binary", b"2.0\n"),
        ("control.tar.gz", tar_gz([("control", control, 0o644)])),
        ("data.tar.gz", tar_gz(files)),
    ])
    name = f"intpad_{version}_all.deb"
    (ROOT / "dist").mkdir(exist_ok=True)
    (ROOT / "dist" / name).write_bytes(deb)

    downloads = ROOT / "site" / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "dist" / name, downloads / name)

    page = ROOT / "site" / "index.html"
    html = page.read_bytes().decode("utf-8")
    kb = max(1, round(len(deb) / 1024))
    html, found = re.subn(
        r'(linux:\{[^\r\n]*?)file:"[^"]*",size:"[^"]*"\}',
        rf'\g<1>file:"downloads/{name}",size:" {kb}K"}}', html)
    if found != 1:
        raise SystemExit("Could not find the Linux entry in site/index.html")
    page.write_bytes(html.encode("utf-8"))
    print(f"Built dist/{name} ({kb} KB) and updated the website")


if __name__ == "__main__":
    main()

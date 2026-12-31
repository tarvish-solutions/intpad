"""Build the Ubuntu / Debian package.

    pip install pyinstaller      (in a virtual environment, with python3-tk)
    python3 build_deb.py

The package carries its own Python and Tk, so the people installing it need
neither. That means it must be built on Linux, for that machine's processor
type. Build on the oldest system you want to support.
"""

import io
import re
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LAUNCHER = """#!/bin/sh
exec /usr/lib/intpad/IntPad "$@"
"""

DESKTOP = """[Desktop Entry]
Type=Application
Name=IntPad++
Comment=Smart notepad with natural-language search
Exec=intpad %F
Icon=intpad
Terminal=false
Categories=Utility;TextEditor;
MimeType=text/plain;text/markdown;
"""

CONTROL = """Package: intpad
Version: {version}
Section: editors
Priority: optional
Architecture: {arch}
Depends: libc6 (>= 2.35), libx11-6, libfontconfig1
Installed-Size: {size}
Maintainer: Vikas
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


def build_binary() -> Path:
    """One self-contained executable holding the app, Python and Tk."""
    work = ROOT / "build" / "linux"
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
         "--onefile", "--name", "IntPad",
         "--distpath", str(work), "--workpath", str(work / "work"),
         "--specpath", str(work),
         "--add-data", f"{ROOT / 'assets' / 'icon.png'}:assets",
         "--add-data", f"{ROOT / 'assets' / 'logo.png'}:assets",
         "--add-data", f"{ROOT / 'assets' / 'meaning.bin'}:assets",
         "--collect-all", "tkinterdnd2",
         str(ROOT / "smart_notepad.py")], check=True)
    return work / "IntPad"


def main():
    if not sys.platform.startswith("linux"):
        raise SystemExit("The Linux package must be built on Linux.")
    source = (ROOT / "smart_notepad.py").read_text(encoding="utf-8-sig")
    version = re.search(r'^APP_VERSION = "([^"]+)"', source, re.M).group(1)
    arch = subprocess.run(["dpkg", "--print-architecture"], check=True,
                          capture_output=True, text=True).stdout.strip()

    files = [("usr/lib/intpad/IntPad", build_binary().read_bytes(), 0o755)]
    icon = (ROOT / "assets" / "icon.png").read_bytes()
    files += [
        ("usr/share/icons/hicolor/512x512/apps/intpad.png", icon, 0o644),
        ("usr/share/applications/intpad.desktop", DESKTOP.encode(), 0o644),
        ("usr/bin/intpad", LAUNCHER.encode(), 0o755),
        ("usr/share/doc/intpad/copyright", text(ROOT / "LICENSE"), 0o644),
    ]
    size = sum(len(data) for _, data, _ in files) // 1024 + 1
    control = CONTROL.format(version=version, size=size, arch=arch).encode()

    deb = ar([
        ("debian-binary", b"2.0\n"),
        ("control.tar.gz", tar_gz([("control", control, 0o644)])),
        ("data.tar.gz", tar_gz(files)),
    ])
    name = f"intpad++_{version}_{arch}.deb"
    (ROOT / "dist").mkdir(exist_ok=True)
    (ROOT / "dist" / name).write_bytes(deb)

    print(f"Built dist/{name} ({max(1, round(len(deb) / 1024))} KB)")


if __name__ == "__main__":
    main()

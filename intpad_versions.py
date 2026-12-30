"""Local version history for IntPad: keeps the last N saved versions per file.

Snapshots are plain-text copies stored under the app's config directory, never
next to your files. Nothing is sent anywhere.
"""
import hashlib
import json
import time
from pathlib import Path

MAX_BYTES = 2_000_000


class VersionStore:
    def __init__(self, base: Path, keep: int = 3):
        self.base = Path(base)
        self.keep = max(1, int(keep))

    # -- paths -------------------------------------------------------------
    def _folder(self, path) -> Path:
        key = hashlib.sha1(str(Path(path).resolve()).encode("utf-8")).hexdigest()
        return self.base / key[:20]

    # -- api ---------------------------------------------------------------
    def list(self, path):
        """Newest first: [{'id','ts','size','file'}]."""
        folder = self._folder(path)
        out = []
        if folder.is_dir():
            for f in folder.glob("v-*.txt"):
                try:
                    ts = int(f.stem.split("-", 1)[1]) / 1000.0
                    out.append({"id": f.stem, "ts": ts,
                                "size": f.stat().st_size, "file": f})
                except (ValueError, OSError):
                    continue
        out.sort(key=lambda e: e["ts"], reverse=True)
        return out

    def read(self, entry) -> str:
        return Path(entry["file"]).read_text(encoding="utf-8", errors="replace")

    def snapshot(self, path, text: str, new_text=None) -> bool:
        """Store `text` (the content being replaced). Returns True if stored."""
        if text is None or len(text.encode("utf-8", "ignore")) > MAX_BYTES:
            return False
        norm = text.replace("\r\n", "\n")
        if new_text is not None and norm == new_text.replace("\r\n", "\n"):
            return False                     # saving without changes
        existing = self.list(path)
        if existing:
            try:
                if self.read(existing[0]).replace("\r\n", "\n") == norm:
                    return False             # identical to newest snapshot
            except OSError:
                pass
        folder = self._folder(path)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = int(time.time() * 1000)
        (folder / f"v-{stamp}.txt").write_text(text, encoding="utf-8")
        try:
            (folder / "meta.json").write_text(
                json.dumps({"path": str(Path(path).resolve())}),
                encoding="utf-8")
        except OSError:
            pass
        self.prune(path)
        return True

    def prune(self, path):
        for entry in self.list(path)[self.keep:]:
            try:
                Path(entry["file"]).unlink()
            except OSError:
                pass

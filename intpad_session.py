"""Remember every tab between runs, saved or not.

Unsaved text is copied to a backup folder every couple of seconds, so closing
the app (or a crash) loses nothing and nobody is asked to save on the way out.
SessionFeatures is mixed into the main application class.
"""
import json
import os
import re
import uuid
from pathlib import Path

EVERY_MS = 2000


def lock_file(path):
    """Open and lock a file; None if another IntPad++ already holds it."""
    try:
        handle = open(path, "a+b")
    except OSError:
        return None
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def write_atomic(path, text):
    tmp = Path(str(path) + ".tmp")
    with open(tmp, "w", encoding="utf-8", errors="surrogatepass",
              newline="") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class SessionFeatures:
    def setup_session(self, folder):
        self.session_dir = Path(folder)
        self.backup_dir = self.session_dir / "backup"
        try:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        # only one window keeps the session, so two never overwrite each other
        self._session_lock = lock_file(self.session_dir / "session.lock")
        self._session_ready = False
        self._session_last = None
        self._my_backups = set()     # only these are ever deleted

    def release_session(self):
        if self._session_lock:
            self._session_lock.close()
            self._session_lock = None

    def _backup(self, pane):
        """Write the unsaved text of a tab, if it changed since last time."""
        if not getattr(pane, "backup_id", None):
            pane.backup_id = uuid.uuid4().hex
        target = self.backup_dir / (pane.backup_id + ".txt")
        text = pane.get_text()
        stamp = (len(text), hash(text))
        if getattr(pane, "backed_up", None) != stamp or not target.exists():
            write_atomic(target, text)
            pane.backed_up = stamp
        return target.name

    def save_session_state(self):
        """Write the list of tabs. False means unsaved text is not safe."""
        if not self._session_lock or not self._session_ready:
            return False
        try:
            tabs, keep, active = [], set(), 0
            current = self.active.doc if self.active else None
            for pane in self.docs:
                large = getattr(pane, "large", False)
                unsaved = not large and (pane.dirty or not pane.path)
                if not pane.path and not pane.get_text():
                    continue
                tab = {"path": pane.path, "name": pane.untitled_name,
                       "dirty": bool(pane.dirty), "eol": pane.eol,
                       "encoding": getattr(pane, "encoding", "utf-8"),
                       "language": pane.language,
                       "read_only": getattr(pane, "read_only", False),
                       "disk_time": pane.disk_time,
                       "cursor": pane.text.index("insert"),
                       "bookmarks": self._bookmark_lines(pane.text),
                       "pinned": getattr(pane, "pinned", False),
                       "color": getattr(pane, "tab_color", None),
                       "backup": None}
                if unsaved:
                    tab["backup"] = self._backup(pane)
                    keep.add(tab["backup"])
                if pane is current:
                    active = len(tabs)
                tabs.append(tab)
            data = json.dumps({"tabs": tabs, "active": active,
                               "seq": self.untitled_seq})
            if data != self._session_last:
                write_atomic(self.session_dir / "session.json", data)
                self._session_last = data
            for name in self._my_backups - keep:
                (self.backup_dir / name).unlink(missing_ok=True)
            self._my_backups = keep
            return True
        except Exception as exc:
            self.status(f"Could not back up unsaved tabs: {exc}")
            return False

    def _session_tick(self):
        self.save_session_state()
        self.root.after(EVERY_MS, self._session_tick)

    def restore_session_state(self):
        """Reopen last time's tabs. False if there was no saved session."""
        if not self._session_lock:
            return False
        saved = self.session_dir / "session.json"
        try:
            data = json.loads(saved.read_text(encoding="utf-8"))
        except OSError:
            return False
        except ValueError:          # damaged: put it aside, keep the backups
            os.replace(saved, str(saved) + ".damaged")
            return False
        opened, active = [], None
        for i, tab in enumerate(data.get("tabs", [])):
            try:
                pane = self._restore_tab(tab)
            except Exception as exc:
                self.status(f"Could not restore a tab: {exc}")
                continue
            if pane:
                opened.append(pane)
                if i == data.get("active"):
                    active = pane
        numbers = [int(m.group(1)) for p in opened if not p.path
                   for m in [re.match(r"new (\d+)$", p.untitled_name)] if m]
        self.untitled_seq = max([self.untitled_seq, data.get("seq", 0)]
                                + numbers) if opened else 0
        if opened:
            self.select_tab(active or opened[-1])
            self.refresh_tabs()     # show pins and colours
        return bool(opened)

    def _restore_tab(self, tab):
        path, backup = tab.get("path"), tab.get("backup")
        text = None
        if backup:
            source = self.backup_dir / Path(backup).name
            if source.is_file():
                with open(source, encoding="utf-8", errors="surrogatepass",
                          newline="") as f:
                    text = f.read()
        if text is None:                        # nothing unsaved: just reopen
            if not path or not Path(path).is_file():
                return None
            pane = self.open_path(path, activate=False)
            if pane is None:
                return None
        else:
            pane = self.new_tab(text=text, eol=tab.get("eol", "LF"),
                                activate=False)
            pane.path = path
            pane.untitled_name = tab.get("name") or pane.untitled_name
            pane.encoding = tab.get("encoding", "utf-8")
            pane.backup_id = Path(backup).stem
            self._my_backups.add(Path(backup).name)
            pane.dirty = bool(tab.get("dirty"))
            pane.disk_time = tab.get("disk_time")
            pane.set_language(tab.get("language", "Plain Text"))
        for line in tab.get("bookmarks", []):
            pane.text.tag_add("bookmark", f"{line}.0", f"{line}.0+1c")
        if tab.get("cursor"):
            pane.text.mark_set("insert", tab["cursor"])
            pane.text.see("insert")
        if tab.get("read_only") and not getattr(pane, "large", False):
            pane.read_only = True
            self._apply_read_only(pane)
        pane.pinned = bool(tab.get("pinned"))
        pane.tab_color = tab.get("color")
        pane.schedule_gutter()
        return pane

"""IntPad smart search engine - understands plain-English questions.

Keyword ranking plus a small offline meaning model (intpad_meaning):
  * meaning matching: finds notes that share no words with the question
  * light stemming + camelCase / snake_case splitting
  * concept map (synonyms, abbreviations, devops vocabulary)
  * typo correction against the vocabulary of your own notes
  * BM25 ranking with filename boost and word-proximity bonus
  * intent detection (how-to, troubleshoot, define, list)
  * date understanding (today, last week, october 2026, recent ...)
  * negation ("without x", "not x") and "exact phrases"
  * extractive answers (best lines) and refine suggestions
Everything runs locally and offline.
"""
import zlib
import difflib
import json
import math
import os
import re
import sqlite3
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import intpad_meaning

# --------------------------------------------------------------------------
# Language helpers
# --------------------------------------------------------------------------
STOP = set("""
a an the and or but if then else of to in on at by for with from into onto
as is are was were be been being am do does did done have has had having
i me my we our you your he she it its they them their this that these those
what which who whom whose when where why how can could should would will
shall may might must just also very too so than not no nor only own same
some any all each every both few more most other such there here about
please tell show give find get got want need let us up down out over under
again further once while during before after above below between through
is'nt don't doesn't didn't won't
notes note everything anything stuff things thing write wrote written writing
whatever somewhere something
""".split())

QUESTION_WORDS = {"how", "what", "why", "where", "when", "which", "who"}

CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
WORD = re.compile(r"[A-Za-z0-9_]+")


def stem(w: str) -> str:
    """Very small suffix stripper (deterministic, consistent for index+query)."""
    if len(w) <= 3 or w.isdigit():
        return w
    if w.endswith(("ss", "us", "is")):
        return w
    for suf, rep in (("ization", "ize"), ("ational", "ate"), ("ations", "ate"),
                     ("ation", "ate"), ("ements", ""), ("ement", ""),
                     ("ingly", ""), ("edly", ""), ("ies", "y"), ("sses", "ss"),
                     ("ments", ""), ("ment", ""), ("ing", ""), ("ers", ""),
                     ("ed", ""), ("er", ""), ("es", ""), ("ly", ""), ("s", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            r = w[:-len(suf)] + rep
            if rep == "" and len(r) > 3 and r[-1] == r[-2] and r[-1] not in "lsz":
                r = r[:-1]
            return r
    return w


def split_tokens(text: str):
    """Yield (surface_lower, [stems]) honouring camelCase / snake_case."""
    out = []
    for raw in WORD.findall(text):
        low = raw.lower()
        stems = [stem(low)]
        parts = []
        if "_" in raw:
            parts = [p for p in raw.split("_") if p]
        if CAMEL.search(raw):
            parts = [p for p in CAMEL.split(raw.replace("_", " ")) if p]
        if len(parts) > 1:
            stems += [stem(p.lower()) for p in parts if len(p) > 1]
        out.append((low, stems))
    return out


# --------------------------------------------------------------------------
# Concept map: words that mean (almost) the same thing
# --------------------------------------------------------------------------
SYNONYM_GROUPS = [
    "delete remove drop destroy erase purge terminate decommission clean cleanup",
    "create add make new provision generate build setup",
    "start run launch execute begin boot trigger invoke",
    "stop halt kill shutdown pause abort cancel",
    "restart reboot reload bounce recycle redeploy",
    "show list display view get fetch print check status describe",
    "update change modify edit alter patch adjust set configure tweak",
    "install deploy rollout release ship publish apply",
    "error fail failure failed exception issue problem bug crash fault broken outage incident",
    "fix resolve solve workaround remedy mitigate repair troubleshoot debug",
    "cause reason rootcause rca why because",
    "config configuration settings setting setup conf cfg properties params parameters options",
    "connect connection login signin auth authenticate authorization credentials access",
    "password secret token key credential passphrase",
    "backup snapshot restore recover archive dump export",
    "scale resize grow shrink expand autoscale replicas",
    "kubernetes k8s kube kubectl cluster pod pods namespace helm",
    "docker container image containers dockerfile",
    "opensearch os elasticsearch es elastic kibana",
    "database db sql mysql postgres postgresql rds query table schema",
    "server host node machine instance vm ec2 box",
    "log logs logging logger trace tracing audit",
    "alert alarm alerting alerts notification monitor monitoring pager pagerduty",
    "memory ram heap oom memleak",
    "cpu processor compute core cores load",
    "disk storage volume ebs space capacity filesystem",
    "network networking vpc subnet dns firewall port ip",
    "proxy gateway loadbalancer lb ingress envoy nginx haproxy",
    "jenkins pipeline ci cd job build jobs",
    "git github repo repository commit branch merge pr pull",
    "shard shards index indices indexes replica partition",
    "template templates mapping mappings settings",
    "lambda function serverless faas",
    "secret secrets vault kms encrypt encryption",
    "permission permissions role roles policy iam acl rbac",
    "cert certificate certificates tls ssl https",
    "doc docs document documentation readme guide manual wiki",
    "note notes memo reminder todo task tasks",
    "meeting call sync standup discussion",
    "rollback revert undo downgrade",
    "upgrade update migrate migration bump",
    "performance slow latency speed throughput timeout lag",
    "test testing tests qa verify validate validation",
    "staging stage preprod uat nonprod",
    "production prod live",
    "exclude skip ignore omit blacklist",
    "include allow whitelist permit enable",
    "disable off deactivate turn",
    "arm arm64 graviton aarch64",
    "api endpoint rest http request curl",
    "email mail smtp inbox",
    "cost billing price pricing budget spend expense",
    "user users account accounts customer customers tenant",
    "script scripts automation cron schedule scheduled",
]

_SYN = defaultdict(set)   # stem -> set(stems)
for _g in SYNONYM_GROUPS:
    _stems = {stem(w) for w in _g.split()}
    for _s in _stems:
        _SYN[_s] |= _stems
for _s in list(_SYN):
    _SYN[_s].discard(_s)

# --------------------------------------------------------------------------
# Query understanding
# --------------------------------------------------------------------------
MONTHS = {m: i + 1 for i, m in enumerate(
    "january february march april may june july august september october "
    "november december".split())}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})

HOWTO = {"how", "steps", "step", "procedure", "command", "commands", "cmd",
         "syntax", "usage", "example", "examples", "run", "tutorial", "guide"}
TROUBLE = {"error", "errors", "fail", "failed", "failing", "issue", "problem",
           "fix", "bug", "crash", "broken", "exception", "troubleshoot",
           "debug", "why", "cause", "rca", "outage", "incident"}
DEFINE = {"what", "define", "meaning", "explain", "definition", "describe"}

CODEY = re.compile(
    r"^\s*(\$|>|#!|curl|kubectl|helm|aws|docker|git|sudo|ssh|scp|PUT|GET|POST|"
    r"DELETE|python3?|pip|npm|mvn|gradle|terraform|ansible|cat|grep|sed|awk|"
    r"ls|cd|export|echo|systemctl|vi|vim|tar)\b|--\w|\|\s|\s-[a-zA-Z]\s|"
    r"[A-Za-z_]+\(.*\)|^\s{4,}\S",
    re.I)


def _month_range(month, year, now):
    year = year or now.year
    start = datetime(year, month, 1)
    end = datetime(year + (month == 12), (month % 12) + 1, 1)
    return start.timestamp(), end.timestamp()


def parse_time(q: str, now=None):
    """Return (start_ts, end_ts, label, query_without_time, hard_filter)."""
    now = now or datetime.now()
    low = q.lower()
    today0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    rules = [
        (r"\btoday\b", today0, now + timedelta(days=1), "today", True),
        (r"\byesterday\b", today0 - timedelta(days=1), today0, "yesterday", True),
        (r"\b(this|current) week\b", today0 - timedelta(days=today0.weekday()),
         now + timedelta(days=1), "this week", True),
        (r"\blast week\b", today0 - timedelta(days=today0.weekday() + 7),
         today0 - timedelta(days=today0.weekday()), "last week", True),
        (r"\b(this|current) month\b", today0.replace(day=1),
         now + timedelta(days=1), "this month", True),
        (r"\blast month\b",
         (today0.replace(day=1) - timedelta(days=1)).replace(day=1),
         today0.replace(day=1), "last month", True),
        (r"\b(this|current) year\b", today0.replace(month=1, day=1),
         now + timedelta(days=1), "this year", True),
        (r"\b(recent|recently|latest|newest|lately)\b",
         today0 - timedelta(days=30), now + timedelta(days=1),
         "recent (30 days)", False),
    ]
    for pat, a, b, label, hard in rules:
        m = re.search(pat, low)
        if m:
            return (a.timestamp(), b.timestamp(), label,
                    (q[:m.start()] + " " + q[m.end():]), hard)
    m = re.search(r"\blast (\d+) (day|week|month)s?\b", low)
    if m:
        n = int(m.group(1))
        days = n * {"day": 1, "week": 7, "month": 30}[m.group(2)]
        return ((today0 - timedelta(days=days)).timestamp(),
                (now + timedelta(days=1)).timestamp(),
                f"last {n} {m.group(2)}(s)",
                q[:m.start()] + " " + q[m.end():], True)
    m = re.search(r"\b(in|during|from|on)?\s*(%s)\b(?:\s+(20\d\d))?"
                  % "|".join(sorted(MONTHS, key=len, reverse=True)), low)
    if m and (m.group(1) or m.group(3) or len(m.group(2)) > 3):
        if m.group(2) == "may" and not (m.group(1) or m.group(3)):
            return None, None, None, q, False
        a, b = _month_range(MONTHS[m.group(2)],
                            int(m.group(3)) if m.group(3) else None, now)
        label = m.group(2).title() + (f" {m.group(3)}" if m.group(3) else "")
        return a, b, label, q[:m.start()] + " " + q[m.end():], True
    m = re.search(r"\b(?:in|during|from)\s+(20\d\d)\b", low)
    if m:
        y = int(m.group(1))
        return (datetime(y, 1, 1).timestamp(), datetime(y + 1, 1, 1).timestamp(),
                str(y), q[:m.start()] + " " + q[m.end():], True)
    return None, None, None, q, False


# --------------------------------------------------------------------------
# On-disk index (SQLite). Incremental, handles big files and many notes.
# --------------------------------------------------------------------------
SKIP_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".icns", ".webp", ".heic",
    ".tif", ".tiff", ".psd", ".mp3", ".mp4", ".mov", ".avi", ".mkv", ".wav",
    ".flac", ".zip", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".tar",
    ".dmg", ".iso", ".pkg", ".exe", ".dll", ".so", ".dylib", ".o", ".a",
    ".class", ".jar", ".pyc", ".pyo", ".whl", ".woff", ".woff2", ".ttf",
    ".otf", ".eot", ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt",
    ".pptx", ".pages", ".numbers", ".key", ".db", ".sqlite", ".bin", ".lock",
}

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS files(
    id INTEGER PRIMARY KEY, path TEXT UNIQUE, mtime REAL, size INTEGER,
    title TEXT);
CREATE TABLE IF NOT EXISTS chunks(
    id INTEGER PRIMARY KEY, file_id INTEGER, start INTEGER, end_ INTEGER,
    len INTEGER, text TEXT);
CREATE INDEX IF NOT EXISTS chunks_file ON chunks(file_id);
CREATE TABLE IF NOT EXISTS postings(
    term TEXT, chunk_id INTEGER, tf INTEGER,
    PRIMARY KEY(term, chunk_id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS post_chunk ON postings(chunk_id);
CREATE TABLE IF NOT EXISTS terms(term TEXT PRIMARY KEY, surface TEXT) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
"""


def decode_text(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    return text[1:] if text.startswith("﻿") else text


def _split_long(line, size=480):
    out, i, n = [], 0, len(line)
    while i < n:
        j = min(n, i + size)
        if j < n:
            k = max(line.rfind(" ", i, j), line.rfind(",", i, j),
                    line.rfind(";", i, j))
            if k > i + size * 0.5:
                j = k + 1
        out.append(line[i:j])
        i = j
    return out


def _chunk(text, max_chars=520):
    """Paragraph-sized pieces with char offsets (handles giant single lines)."""
    chunks = []
    for m in re.finditer(r"(?s)(.+?)(?:\r?\n[ \t]*\r?\n|\Z)", text):
        raw = m.group(1)
        stripped = raw.strip()
        if not stripped:
            continue
        start = m.start(1) + (len(raw) - len(raw.lstrip()))
        if len(stripped) <= max_chars:
            chunks.append((stripped, start))
            continue
        buf, buf_start, cursor = [], start, start
        pieces = []
        for line in stripped.split("\n"):
            pieces.extend(_split_long(line) if len(line) > max_chars * 1.5
                          else [line])
        for line in pieces:
            pos = text.find(line, cursor)
            pos = cursor if pos < 0 else pos
            if buf and sum(len(x) + 1 for x in buf) + len(line) > max_chars:
                chunks.append(("\n".join(buf).strip(), buf_start))
                buf, buf_start = [], pos
            if not buf:
                buf_start = pos
            buf.append(line)
            cursor = pos + len(line)
        if buf and "".join(buf).strip():
            chunks.append(("\n".join(buf).strip(), buf_start))
    return chunks


def _batches(seq, n=800):
    seq = list(seq)
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


class SmartIndex:
    K1, B = 1.4, 0.75
    NEAR = 0.30             # similarity at which meaning alone is a match

    def __init__(self, db_path):
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.last_analysis = {}
        self._surf = {}
        conn = self._conn()
        conn.executescript(SCHEMA)
        conn.execute("CREATE TABLE IF NOT EXISTS vectors"
                     "(chunk_id INTEGER PRIMARY KEY, v BLOB)")
        conn.commit()
        conn.close()
        self._load_stats()

    # -- plumbing ----------------------------------------------------------
    def _conn(self):
        c = sqlite3.connect(self.db_path, timeout=60)
        c.execute("PRAGMA synchronous=NORMAL")
        return c

    def _meta(self, conn, key, default=None):
        row = conn.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
        return row[0] if row else default

    def _load_stats(self):
        conn = self._conn()
        try:
            self.doc_count = int(self._meta(conn, "chunks", 0))
            self.file_count = int(self._meta(conn, "files", 0))
            self.avg_len = float(self._meta(conn, "avg_len", 1.0)) or 1.0
            self._topics = json.loads(self._meta(conn, "topics", "[]"))
        finally:
            conn.close()

    def is_empty(self):
        return self.doc_count == 0

    @property
    def chunks(self):                       # backwards compatible truthiness
        return range(self.doc_count)

    # -- indexing ----------------------------------------------------------
    def sync(self, folders, progress=None, cancel=None, force=False,
             max_file_bytes=200_000_000, max_files=300_000, skip_dirs=()):
        """Bring the index in line with the folders. Only changed files are
        re-read. Safe to call from a background thread."""
        conn = self._conn()
        try:
            if force:
                conn.executescript(
                    "DELETE FROM postings; DELETE FROM chunks; "
                    "DELETE FROM files; DELETE FROM terms; "
                    "DELETE FROM vectors;")
            existing = {r[1]: (r[0], r[2], r[3]) for r in conn.execute(
                "SELECT id, path, mtime, size FROM files "
                "WHERE path NOT LIKE 'tab:%'")}
            seen, scanned, changed = set(), 0, 0
            for root in folders:
                if not os.path.isdir(root):
                    continue
                for dirpath, dirnames, filenames in os.walk(root):
                    dirnames[:] = [d for d in dirnames
                                   if d not in skip_dirs and not d.startswith(".")]
                    for fn in filenames:
                        if fn.startswith(".") or len(seen) >= max_files:
                            continue
                        if cancel and cancel():
                            raise InterruptedError
                        path = os.path.join(dirpath, fn)
                        if path in seen:
                            continue
                        seen.add(path)
                        scanned += 1
                        try:
                            st = os.stat(path)
                        except OSError:
                            continue
                        rec = existing.get(path)
                        if rec and rec[1] == st.st_mtime and rec[2] == st.st_size:
                            continue
                        if self._index_path(conn, path, st, rec, max_file_bytes):
                            changed += 1
                        if changed % 25 == 0:
                            conn.commit()
                        if progress and scanned % 40 == 0:
                            progress({"scanned": scanned, "changed": changed})
            removed = 0
            for path, (fid, _m, _s) in existing.items():
                if path not in seen:
                    self._delete_file(conn, fid)
                    removed += 1
            conn.commit()
            self._add_vectors(conn, progress, cancel, scanned, changed)
            if changed or removed or force:
                self._finish_stats(conn)
                conn.commit()
        finally:
            conn.close()
        self._surf.clear()
        self._load_stats()
        if progress:
            progress({"scanned": scanned, "changed": changed})
        return {"files": self.file_count, "chunks": self.doc_count,
                "changed": changed, "removed": removed}

    def _index_path(self, conn, path, st, rec, max_bytes):
        if rec:
            self._delete_file(conn, rec[0])
        title = " ".join(s for _, ss in split_tokens(
            Path(path).stem.replace("-", " ")) for s in ss)
        cur = conn.execute(
            "INSERT INTO files(path, mtime, size, title) VALUES(?,?,?,?)",
            (path, st.st_mtime, st.st_size, title))
        fid = cur.lastrowid
        if (Path(path).suffix.lower() in SKIP_EXT or st.st_size == 0
                or st.st_size > max_bytes):
            return False                        # remembered, never re-read
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError:
            return False
        if b"\0" in raw[:8192] and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            return False
        text = decode_text(raw)
        del raw
        self._index_text(conn, fid, text)
        return True

    def paths(self):
        conn = self._conn()
        try:
            return [r[0] for r in conn.execute("SELECT path FROM files")]
        finally:
            conn.close()

    def embed_open(self, pause=0.0005):
        """Add the meaning vectors sync_open was told to leave for later."""
        conn = self._conn()
        try:
            self._add_vectors(conn, None, None, 0, 0, pause)
            conn.commit()
        finally:
            conn.close()

    def sync_open(self, documents, vectors=True):
        """Keep the text of open tabs searchable: {"tab:1": (title, text)}."""
        conn = self._conn()
        try:
            existing = {r[1]: (r[0], r[2]) for r in conn.execute(
                "SELECT id, path, size FROM files WHERE path LIKE 'tab:%'")}
            changed = False
            for key, (fid, _size) in existing.items():
                if key not in documents:
                    self._delete_file(conn, fid)
                    changed = True
            for key, (title, text) in documents.items():
                mark = zlib.crc32(
                    f"{title}\n{text}".encode("utf-8", "replace"))
                old = existing.get(key)
                if old and old[1] == mark:
                    continue
                if old:
                    self._delete_file(conn, old[0])
                words = " ".join(s for _, ss in split_tokens(
                    Path(title).stem.replace("-", " ")) for s in ss)
                fid = conn.execute(
                    "INSERT INTO files(path, mtime, size, title) "
                    "VALUES(?,?,?,?)", (key, time.time(), mark, words)
                ).lastrowid
                self._index_text(conn, fid, text)
                changed = True
            conn.commit()
            if changed:
                if vectors:
                    self._add_vectors(conn, None, None, 0, 0)
                self._finish_stats(conn)
                conn.commit()
        finally:
            conn.close()
        if changed:
            self._surf.clear()
            self._load_stats()
        return changed

    def _index_text(self, conn, fid, text):
        surf, rows = {}, []
        for body, start in _chunk(text):
            seq = []
            for low, stems in split_tokens(body):
                if low in STOP or len(low) > 40:
                    continue
                seq.extend(stems)
                surf.setdefault(stems[0], low)
            if not seq:
                continue
            cid = conn.execute(
                "INSERT INTO chunks(file_id, start, end_, len, text) "
                "VALUES(?,?,?,?,?)",
                (fid, start, start + len(body), len(seq), body)).lastrowid
            conn.execute("DELETE FROM vectors WHERE chunk_id=?", (cid,))
            rows.extend((t, cid, n) for t, n in Counter(seq).items())
            if len(rows) > 30000:
                conn.executemany("INSERT OR REPLACE INTO postings VALUES(?,?,?)", rows)
                rows = []
        if rows:
            conn.executemany("INSERT OR REPLACE INTO postings VALUES(?,?,?)", rows)
        conn.executemany("INSERT OR IGNORE INTO terms VALUES(?,?)", surf.items())

    def _add_vectors(self, conn, progress, cancel, scanned, changed,
                     pause=0.0):
        """Give every passage that has none its meaning vector."""
        model = intpad_meaning.load()
        while model:
            batch = conn.execute(
                "SELECT c.id, c.text, f.title FROM chunks c "
                "JOIN files f ON f.id = c.file_id LEFT JOIN vectors v "
                "ON v.chunk_id = c.id WHERE v.chunk_id IS NULL LIMIT 200"
            ).fetchall()
            if not batch:
                return
            rows = []
            for cid, text, title in batch:
                rows.append((cid, model.pack(f"{title}\n{text}")))
                if pause:           # in the background: let the window work
                    time.sleep(pause)
            conn.executemany("INSERT OR REPLACE INTO vectors VALUES(?,?)",
                             rows)
            conn.commit()
            if cancel and cancel():
                raise InterruptedError
            if progress:
                progress({"scanned": scanned, "changed": changed})

    def _delete_file(self, conn, fid):
        conn.execute("DELETE FROM vectors WHERE chunk_id IN "
                     "(SELECT id FROM chunks WHERE file_id=?)", (fid,))
        conn.execute("DELETE FROM postings WHERE chunk_id IN "
                     "(SELECT id FROM chunks WHERE file_id=?)", (fid,))
        conn.execute("DELETE FROM chunks WHERE file_id=?", (fid,))
        conn.execute("DELETE FROM files WHERE id=?", (fid,))

    def _finish_stats(self, conn):
        n, avg = conn.execute("SELECT COUNT(*), AVG(len) FROM chunks").fetchone()
        nf = conn.execute("SELECT COUNT(DISTINCT file_id) FROM chunks").fetchone()[0]
        limit = max(3, int((n or 0) * 0.4))
        topics = []
        for term, c in conn.execute(
                "SELECT term, COUNT(*) c FROM postings GROUP BY term "
                "HAVING c >= 2 AND c <= ? ORDER BY c DESC LIMIT 400", (limit,)):
            row = conn.execute("SELECT surface FROM terms WHERE term=?",
                               (term,)).fetchone()
            word = row[0] if row else term
            if len(word) >= 5 and word.isalpha() and word not in STOP:
                topics.append([word, c])
        for k, v in (("chunks", n or 0), ("files", nf), ("avg_len", avg or 1.0),
                     ("topics", json.dumps(topics))):
            conn.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, str(v)))

    def top_topics(self, n=8):
        seen, out = set(), []
        for word, _c in self._topics:
            k = stem(word)
            if k not in seen:
                seen.add(k)
                out.append(word)
            if len(out) >= n:
                break
        return out

    # -- lookups -----------------------------------------------------------
    def _has(self, conn, s, cache):
        if s not in cache:
            cache[s] = conn.execute(
                "SELECT 1 FROM postings WHERE term=? LIMIT 1", (s,)
            ).fetchone() is not None
        return cache[s]

    def _surface(self, conn, s):
        if s not in self._surf:
            row = conn.execute("SELECT surface FROM terms WHERE term=?",
                               (s,)).fetchone()
            self._surf[s] = row[0] if row else s
        return self._surf[s]

    def _df(self, conn, s, cache):
        if s not in cache:
            cache[s] = conn.execute(
                "SELECT COUNT(*) FROM postings WHERE term=?", (s,)).fetchone()[0]
        return cache[s]

    def _idf(self, conn, s, cache):
        n = self._df(conn, s, cache)
        return math.log(1 + (self.doc_count - n + 0.5) / (n + 0.5))

    def _correct(self, conn, s, has):
        if len(s) < 4 or self._has(conn, s, has):
            return None
        lo, hi = s[0], chr(ord(s[0]) + 1)
        cands = [r[0] for r in conn.execute(
            "SELECT term FROM terms WHERE term >= ? AND term < ? AND "
            "length(term) BETWEEN ? AND ? LIMIT 8000",
            (lo, hi, len(s) - 2, len(s) + 2))]
        if not cands:
            cands = [r[0] for r in conn.execute(
                "SELECT term FROM terms WHERE length(term) BETWEEN ? AND ? "
                "LIMIT 8000", (len(s) - 1, len(s) + 1))]
        best = [b for b in difflib.get_close_matches(s, cands, n=3, cutoff=0.78)
                if self._has(conn, b, has)]
        return best or None

    # -- query understanding ------------------------------------------------
    def understand(self, query, conn=None, has=None):
        own = conn is None
        conn = conn or self._conn()
        has = {} if has is None else has
        try:
            return self._understand(query, conn, has)
        finally:
            if own:
                conn.close()

    def _understand(self, query, conn, has):
        info = {"corrections": {}, "expanded": [], "intent": None,
                "time": None, "negative": set(), "phrases": [],
                "concepts": [], "ignored": []}
        q = query.strip()
        for m in re.finditer(r'"([^"]{2,})"', q):
            info["phrases"].append(m.group(1).lower())
        q = re.sub(r'"[^"]*"', " ", q)

        start, end, label, q2, hard = parse_time(q)
        if label:
            info["time"] = (start, end, label, hard)
            q = q2

        neg_rx = (r"\b(?:without|not|except|excluding|minus)\s+"
                  r"([A-Za-z0-9_\-]+)")
        neg = re.search(neg_rx, q, re.I)
        while neg:
            info["negative"].add(stem(neg.group(1).lower()))
            q = q[:neg.start()] + " " + q[neg.end():]
            neg = re.search(neg_rx, q, re.I)

        words = [w.lower() for w in WORD.findall(q)]
        wordset = set(words)
        if wordset & TROUBLE:
            info["intent"] = "troubleshoot"
        elif wordset & HOWTO or ("how" in wordset):
            info["intent"] = "how-to"
        elif wordset & DEFINE:
            info["intent"] = "definition"

        seen = set()
        for low, stems in split_tokens(q):
            if low in STOP or low in QUESTION_WORDS or len(low) < 2:
                continue
            main = stems[0]
            if main in seen:
                continue
            seen.add(main)
            variants = {main: 1.0}
            fixes = self._correct(conn, main, has)
            if fixes:
                info["corrections"][low] = self._surface(conn, fixes[0])
                for f in fixes:
                    variants[f] = 0.85
            for s in list(variants):
                for syn in _SYN.get(s, ()):
                    if syn not in variants and self._has(conn, syn, has):
                        variants[syn] = 0.55
                        info["expanded"].append(self._surface(conn, syn))
            for extra in stems[1:]:
                variants.setdefault(extra, 0.5)
            info["concepts"].append({"word": low, "variants": variants})
        info["expanded"] = list(dict.fromkeys(info["expanded"]))[:10]
        return info

    # -- search ------------------------------------------------------------
    def search(self, query, top_k=12):
        self.last_analysis = {}
        if self.is_empty() or not query.strip():
            return []
        conn = self._conn()
        try:
            has, dfc = {}, {}
            info = self._understand(query, conn, has)
            concepts = info["concepts"]
            if not concepts and not info["phrases"] and info["time"]:
                results = self._recent(conn, info, top_k)
                self._finish(conn, info, results, [], query, dfc)
                return results
            results = self._run(conn, info, True, False, dfc)
            tips = []
            t = info["time"]
            if t and t[3] and not results:
                results = self._run(conn, info, False, False, dfc)
                if results:
                    tips.append(f"Nothing matched in “{t[2]}”, so I "
                                "searched all dates instead.")
            if not results and len(concepts) > 1:
                results = self._run(conn, info, False, True, dfc)
                if results:
                    tips.append("No note had every word, so these match the "
                                "most important ones.")
            results = self._add_meaning(conn, info, results, tips)
            results = self._diversify(results, top_k)
            self._finish(conn, info, results, tips, query, dfc)
            return results
        finally:
            conn.close()

    def _add_meaning(self, conn, info, results, tips):
        """Blend keyword ranking with closeness in meaning.

        Vectors are read from disk as they are compared, not kept in memory.
        """
        model = intpad_meaning.load()
        if not model or info["phrases"] or not info["concepts"]:
            return results
        query = model.vector(" ".join(
            info["corrections"].get(c["word"], c["word"])
            for c in info["concepts"]))
        if not query:
            return results
        t = info["time"] if info["time"] and info["time"][3] else None
        neg = set()
        for ns in info["negative"]:
            neg.update(r[0] for r in conn.execute(
                "SELECT chunk_id FROM postings WHERE term=?", (ns,)))
        near, sims = [], {}
        wanted = {(r["source"], r["start"]): r for r in results}
        for cid, blob, start, path, mtime in conn.execute(
                "SELECT v.chunk_id, v.v, c.start, f.path, f.mtime FROM vectors v "
                "JOIN chunks c ON c.id = v.chunk_id "
                "JOIN files f ON f.id = c.file_id"):
            if cid in neg or (t and not t[0] <= mtime < t[1]):
                continue
            sim = intpad_meaning.similarity(query, blob)
            if (path, start) in wanted:
                sims[path, start] = sim
            elif sim >= self.NEAR:
                near.append((sim, cid))
        top = max((r["score"] for r in results), default=0.0)
        best = max([s for s, _c in near] + list(sims.values()), default=0.0)
        for key, r in wanted.items():
            r["score"] = 0.5 * r["score"] / (top or 1) + sims.get(key, 0.0)
        near.sort(reverse=True)
        added = 0
        for sim, cid in near[:50]:
            if sim < best * 0.7:
                break
            path, text, start, end, mtime = conn.execute(
                "SELECT f.path, c.text, c.start, c.end_, f.mtime FROM chunks c "
                "JOIN files f ON f.id = c.file_id WHERE c.id=?", (cid,)).fetchone()
            results.append({"score": sim, "coverage": 1.0, "source": path,
                            "text": text, "start": start, "end": end,
                            "mtime": mtime, "_hits": set()})
            added += 1
        if added:
            tips.append("Also showing notes that are close in meaning")
        return results

    def _recent(self, conn, info, top_k):
        a, b = info["time"][0], info["time"][1]
        out = []
        for path, text, start, end, mtime in conn.execute(
                "SELECT f.path, c.text, c.start, c.end_, f.mtime FROM files f "
                "JOIN chunks c ON c.file_id = f.id WHERE f.mtime >= ? AND "
                "f.mtime < ? AND c.start = (SELECT MIN(start) FROM chunks "
                "WHERE file_id = f.id) ORDER BY f.mtime DESC LIMIT ?",
                (a, b, top_k)):
            out.append({"score": 1.0, "coverage": 1.0, "source": path,
                        "text": text, "start": start, "end": end,
                        "mtime": mtime, "_hits": set()})
        return out

    def _run(self, conn, info, apply_time, relaxed, dfc):
        concepts = info["concepts"]
        t = info["time"] if apply_time else None
        if not concepts:
            return self._run_phrases(conn, info)
        stems = set()
        for con in concepts:
            stems |= set(con["variants"])
        cand = defaultdict(dict)
        for s in stems:
            for cid, tf in conn.execute(
                    "SELECT chunk_id, tf FROM postings WHERE term=? LIMIT 80000",
                    (s,)):
                cand[cid][s] = tf
        if not cand:
            return []
        neg = set()
        for ns in info["negative"]:
            neg.update(r[0] for r in conn.execute(
                "SELECT chunk_id FROM postings WHERE term=? LIMIT 300000", (ns,)))
        ids = [cid for cid in cand if cid not in neg]
        if len(ids) > 30000:
            ids.sort(key=lambda i: sum(cand[i].values()), reverse=True)
            ids = ids[:30000]
        meta = {}
        for batch in _batches(ids):
            q = ",".join("?" * len(batch))
            for row in conn.execute(
                    f"SELECT id, file_id, len, start, end_ FROM chunks "
                    f"WHERE id IN ({q})", batch):
                meta[row[0]] = row[1:]
        files = {}
        fids = {m[0] for m in meta.values()}
        for batch in _batches(fids):
            q = ",".join("?" * len(batch))
            for fid, path, mtime, title in conn.execute(
                    f"SELECT id, path, mtime, title FROM files WHERE id IN ({q})",
                    batch):
                files[fid] = (path, mtime, set((title or "").split()))
        idf = {s: self._idf(conn, s, dfc) for s in stems}
        n_con = max(len(concepts), 1)
        avg = self.avg_len or 1.0
        scored = []
        for cid in ids:
            m = meta.get(cid)
            if not m or m[0] not in files:
                continue
            fid, ln, start, end = m
            path, mtime, title_set = files[fid]
            if t and t[3] and not (t[0] <= mtime < t[1]):
                continue
            tfs = cand[cid]
            total = matched = 0.0
            hits, anchors = [], []
            for cidx, con in enumerate(concepts):
                best, best_w, best_s = 0.0, 0.0, None
                for s, w in con["variants"].items():
                    tf = tfs.get(s, 0)
                    v = 0.0
                    if tf:
                        v = idf[s] * tf * (self.K1 + 1) / (
                            tf + self.K1 * (1 - self.B + self.B * ln / avg))
                    if s in title_set:
                        v += 0.6 * idf[s] + 0.4
                    v *= w
                    if v > best:
                        best, best_w, best_s = v, w, s
                if best_s:
                    total += best
                    matched += 1.0 if best_w >= 0.8 else 0.6
                    hits.append(best_s)
                    anchors.append((cidx, best_s))
            if not hits:
                continue
            coverage = matched / n_con
            if not relaxed and coverage < 0.5:
                continue
            score = total * (0.35 + 0.65 * coverage)
            t_hits = sum(1 for con in concepts if any(
                v in title_set and w >= 0.8 for v, w in con["variants"].items()))
            if t_hits:
                score *= 1 + 2.5 * (t_hits / n_con) ** 2
            scored.append((score, cid, coverage, hits, anchors, path, mtime,
                           start, end))
        scored.sort(key=lambda x: x[0], reverse=True)
        top = scored[:250]
        texts = {}
        for batch in _batches([x[1] for x in top]):
            q = ",".join("?" * len(batch))
            for cid, text in conn.execute(
                    f"SELECT id, text FROM chunks WHERE id IN ({q})", batch):
                texts[cid] = text
        intent = info["intent"]
        out = []
        for score, cid, coverage, hits, anchors, path, mtime, start, end in top:
            text = texts.get(cid, "")
            low = text.lower()
            phrase = sum(1 for p in info["phrases"] if p in low)
            score += phrase * 2.0
            if len(anchors) >= 2:
                span = self._min_span(text, anchors)
                score *= 1 + 0.35 * min(1.0, 3.0 * len(anchors) / max(span, 1))
            if intent == "how-to":
                code = sum(1 for ln_ in text.split("\n") if CODEY.search(ln_))
                score *= 1 + 0.35 * min(1.0, code / 3.0)
            elif intent == "troubleshoot":
                if re.search(r"\b(fix|cause|resolv|workaround|solution|root cause"
                             r"|because|error|exception|fail)", low):
                    score *= 1.2
            elif intent == "definition":
                if re.search(r"\b(is|are|means|refers to)\b|:\s", low[:200]):
                    score *= 1.15
            if info["time"] and not info["time"][3]:
                age = max(0, (time.time() - mtime) / 86400)
                score *= 1 + 0.3 * max(0.0, 1 - age / 60)
            out.append({"score": score, "coverage": coverage, "source": path,
                        "text": text, "start": start, "end": end,
                        "mtime": mtime, "_hits": set(hits)})
        return out

    def _run_phrases(self, conn, info):
        out = []
        for p in info["phrases"][:1]:
            for path, text, start, end, mtime in conn.execute(
                    "SELECT f.path, c.text, c.start, c.end_, f.mtime FROM chunks c "
                    "JOIN files f ON f.id = c.file_id WHERE lower(c.text) LIKE ? "
                    "LIMIT 300", ("%" + p.replace("%", "") + "%",)):
                out.append({"score": 2.0, "coverage": 1.0, "source": path,
                            "text": text, "start": start, "end": end,
                            "mtime": mtime, "_hits": set()})
        return out

    @staticmethod
    def _min_span(text, anchors):
        want = {s for _, s in anchors}
        pos, i = defaultdict(list), 0
        for low, stems in split_tokens(text):
            if low in STOP:
                continue
            for s in stems:
                if s in want and len(pos[s]) < 40:
                    pos[s].append(i)
                i += 1
        pts = []
        for cid, s in anchors:
            for p in pos.get(s, ()):
                pts.append((p, cid))
        pts.sort()
        need = len({cid for cid, _ in anchors})
        have, best, left = Counter(), 10 ** 6, 0
        for right, (p, cid) in enumerate(pts):
            have[cid] += 1
            while len(have) == need and left <= right:
                best = min(best, p - pts[left][0] + 1)
                lcid = pts[left][1]
                have[lcid] -= 1
                if not have[lcid]:
                    del have[lcid]
                left += 1
        return best

    def _diversify(self, results, top_k):
        results.sort(key=lambda r: r["score"], reverse=True)
        per_file, out = Counter(), []
        for r in results:
            if per_file[r["source"]] >= 4:
                continue
            per_file[r["source"]] += 1
            out.append(r)
            if len(out) >= top_k:
                break
        return out

    # -- guidance ----------------------------------------------------------
    def _finish(self, conn, info, results, tips, query, dfc):
        concepts = info["concepts"]
        top = results[0]["score"] if results else 1.0
        for r in results:
            rel = r["score"] / top if top else 0
            r["score"] = 1.5 * rel * (0.55 + 0.45 * results[0]["coverage"])
            r["answer"] = self._answer(r, concepts)
            r["hits"] = sorted({self._surface(conn, h) for h in r["_hits"]})
            r["_stems"] = set(r["_hits"])

        qstems = set()
        for con in concepts:
            qstems |= set(con["variants"])
        counts, surf = Counter(), {}
        for r in results[:10]:
            seen_here = set()
            for low, stems in split_tokens(r["text"]):
                s = stems[0]
                if (low in STOP or s in qstems or len(low) < 4 or not low.isalpha()
                        or s in info["negative"] or s in seen_here):
                    continue
                seen_here.add(s)
                counts[s] += 1
                surf.setdefault(s, low)
        ranked = sorted(((n * self._idf(conn, s, dfc), s)
                         for s, n in counts.items() if n >= 2), reverse=True)
        chips = [surf[s] for _, s in ranked[:6]]

        lines = []
        if concepts:
            lines.append("Showing results for " + " · ".join(
                c["word"] for c in concepts))
        elif info["time"]:
            lines.append("Showing your notes from " + info["time"][2])
        if info["intent"]:
            lines.append({"how-to": "Prioritising steps and commands",
                          "troubleshoot": "Prioritising causes and fixes",
                          "definition": "Prioritising explanations"}
                         [info["intent"]])
        if info["time"] and concepts:
            lines.append("Limited to " + info["time"][2])
        if info["negative"]:
            lines.append("Leaving out: " + ", ".join(sorted(info["negative"])))
        if info["corrections"]:
            lines.append("Spelling corrected: " + ", ".join(
                f"{a} → {b}" for a, b in info["corrections"].items()))
        if info["expanded"]:
            lines.append("Also including similar words: " +
                         ", ".join(info["expanded"][:5]))
        lines += tips
        if not results:
            lines = self._no_result_help(info, query)
            chips = self._closest_terms(conn, info)

        files = Counter(Path(r["source"]).name for r in results)
        self.last_analysis = {"guide": "\n".join(lines), "chips": chips,
                              "files": files.most_common(4), "info": info}

    def _no_result_help(self, info, query):
        help_ = ["Nothing matched yet. A few things to try:"]
        if len(info["concepts"]) > 2:
            help_.append("• Use fewer words - just the key subject and action")
        help_.append("• Try a related word; common synonyms are already included")
        if info["negative"]:
            help_.append("• Remove the “not” part")
        if info["time"] and info["time"][3]:
            help_.append("• Remove the date range")
        help_.append(f"{self.file_count} notes searched. Add more from "
                     "Settings ▸ Add Folder to Library.")
        return help_

    def _closest_terms(self, conn, info):
        out = []
        for con in info["concepts"]:
            w = con["word"]
            cands = [r[0] for r in conn.execute(
                "SELECT surface FROM terms WHERE length(surface) BETWEEN ? AND ? "
                "LIMIT 8000", (len(w) - 2, len(w) + 2))]
            for m in difflib.get_close_matches(w, cands, n=3, cutoff=0.6):
                if m not in out:
                    out.append(m)
        return out[:6]

    def _answer(self, r, concepts):
        lines = [ln for ln in r["text"].split("\n") if ln.strip()]
        if len(lines) <= 1:
            return ""
        scored = []
        for i, ln in enumerate(lines):
            stems = {st for _, sts in split_tokens(ln) for st in sts}
            s = 0.0
            for con in concepts:
                s += max((wt for v, wt in con["variants"].items() if v in stems),
                         default=0.0)
            scored.append((s, i))
        best_s, bi = max(scored)
        if best_s <= 0:
            return ""
        lo, hi = max(0, bi - 1), min(len(lines), bi + 2)
        text = "\n".join(lines[lo:hi])
        return text if len(text) < len(r["text"]) - 20 else ""

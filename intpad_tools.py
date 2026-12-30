"""Smart text tools for IntPad (all local, rule-based).

* Secret Guard      - find API keys / tokens / passwords, mask or copy redacted
* Placeholder Fill  - turn <NODE_IP>, ${VAR}, {{name}} into a fill-in form
* Clean Paste       - fix smart quotes, $ prompts, invisible characters
* Topic words       - pick the most telling words of a passage for related-note search
"""
import re
from collections import Counter

# --------------------------------------------------------------------------
# Secret Guard
# --------------------------------------------------------------------------
SECRET_PATTERNS = [
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("AWS secret key", re.compile(
        r"(?i)aws_?secret_?(?:access_?)?key[\"'\s:=]+([A-Za-z0-9/+=]{40})")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("Private key", re.compile(
        r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----[\s\S]*?"
        r"(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("Bearer token", re.compile(r"(?i)\bbearer\s+([A-Za-z0-9._~+/-]{20,}=*)")),
    ("Password / secret", re.compile(
        r"(?i)\b(?:pass(?:word|wd)?|secret|api[_-]?key|token|auth)\b"
        r"[\"']?\s*[:=]\s*[\"']?([^\s\"'<>,;]{6,})")),
    ("URL with credentials", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s/:@]+:([^\s/@]{3,})@")),
]
_PLACEHOLDER_VALUE = re.compile(r"^(?:\$\{?\w+\}?|<[^>]+>|\{\{.*\}\}|x{3,}|\*{3,}|changeme|password|example)$", re.I)


def find_secrets(text, limit=200):
    """Return sorted [(start, end, kind)] of secret values (not their labels)."""
    found = []
    for kind, rx in SECRET_PATTERNS:
        for m in rx.finditer(text):
            g = 1 if rx.groups else 0
            s, e = m.start(g), m.end(g)
            if _PLACEHOLDER_VALUE.match(text[s:e].strip()):
                continue
            found.append((s, e, kind))
            if len(found) >= limit * 3:
                break
    found.sort()
    merged = []
    for s, e, k in found:               # drop overlaps, keep the first/longest
        if merged and s < merged[-1][1]:
            if e > merged[-1][1] and (e - s) > (merged[-1][1] - merged[-1][0]):
                merged[-1] = (s, e, k)
            continue
        merged.append((s, e, k))
    return merged[:limit]


def mask_secrets(text):
    out, last = [], 0
    for s, e, kind in find_secrets(text, 10_000):
        out.append(text[last:s])
        keep = text[s:s + 2] if (e - s) > 8 and kind != "Private key" else ""
        out.append(f"{keep}•••• [{kind} hidden]")
        last = e
    out.append(text[last:])
    return "".join(out)


# --------------------------------------------------------------------------
# Placeholders
# --------------------------------------------------------------------------
PLACEHOLDER_RX = re.compile(
    r"<([A-Za-z_][\w .-]{0,40})>"            # <NODE_IP>
    r"|\$\{([A-Za-z_]\w*)(?::-[^}]*)?\}"     # ${VAR}
    r"|\{\{\s*([A-Za-z_][\w.-]*)\s*\}\}"     # {{ name }}
    r"|\$([A-Z][A-Z0-9_]{2,})\b")            # $UPPER_VAR


def find_placeholders(text):
    seen, order = set(), []
    for m in PLACEHOLDER_RX.finditer(text):
        name = next(g for g in m.groups() if g)
        if name.lower() in ("html", "body", "div", "br", "span", "p", "a",
                            "script", "style", "head", "title"):
            continue
        if name not in seen:
            seen.add(name)
            order.append(name)
    return order


def fill_placeholders(text, values):
    def sub(m):
        name = next(g for g in m.groups() if g)
        v = values.get(name)
        return m.group(0) if v in (None, "") else v
    return PLACEHOLDER_RX.sub(sub, text)


# --------------------------------------------------------------------------
# Clean paste
# --------------------------------------------------------------------------
def clean_paste(text):
    """Return (cleaned_text, [human readable changes])."""
    changes, t = [], text
    n = sum(t.count(ch) for ch in "‘’“”")
    if n:
        t = (t.replace("‘", "'").replace("’", "'")
              .replace("“", '"').replace("”", '"'))
        changes.append(f"{n} smart quote{'s' if n > 1 else ''}")
    inv = sum(t.count(ch) for ch in "​‌‍﻿ ⁠")
    if inv:
        t = (t.replace(" ", " ").replace("​", "").replace("‌", "")
              .replace("‍", "").replace("﻿", "").replace("⁠", ""))
        changes.append(f"{inv} invisible character{'s' if inv > 1 else ''}")
    dashes = t.count("–") + t.count("—")
    if dashes and re.search(r"[–—][a-zA-Z]", t):
        t = re.sub(r"—(?=[a-zA-Z])", "--", t)
        t = re.sub(r"–(?=[a-zA-Z])", "-", t)
        changes.append("fancy dashes in flags")
    lines = t.split("\n")
    nonblank = [l for l in lines if l.strip()]
    if nonblank and len(nonblank) >= 1 and all(
            re.match(r"^\s*[$%]\s+\S", l) for l in nonblank):
        t = "\n".join(re.sub(r"^(\s*)[$%]\s+", r"\1", l) for l in lines)
        changes.append("shell prompt ($)")
    trail = sum(1 for l in t.split("\n") if l != l.rstrip())
    if trail > 1:
        t = "\n".join(l.rstrip() for l in t.split("\n"))
        changes.append(f"trailing spaces on {trail} lines")
    if "\r" in t:
        t = t.replace("\r\n", "\n").replace("\r", "\n")
        changes.append("Windows line endings")
    return t, changes


# --------------------------------------------------------------------------
# Topic words (for "Find related notes")
# --------------------------------------------------------------------------
_STOP = set("""the a an and or of to in on at by for with from is are was were be
this that these those it its as if then else not no do does did have has had
you your we our i me my they them their can will should would could just also
use used using into out up down over under again one two get set run""".split())


def topic_words(text, n=6):
    words = re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,}", text.lower())
    cnt = Counter(w for w in words if w not in _STOP)
    return [w for w, _ in cnt.most_common(n)]

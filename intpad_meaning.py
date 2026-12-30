"""Meaning search: compares what texts are about, not only their words.

Uses the small static embedding model potion-base-8M (MIT licence, by
MinishLab), shrunk to assets/meaning.bin. A text's vector is the average of
its word pieces' vectors. Plain Python, no network, nothing to install.
"""
import array
import math
import operator
import re
import struct
import sys
import unicodedata
from pathlib import Path

PIECES = re.compile(r"\w+|[^\w\s]")


def _dot(a, b):
    return sum(map(operator.mul, a, b))


dot = getattr(math, "sumprod", _dot)        # Python 3.12+ is much faster


class Model:
    def __init__(self, path):
        data = Path(path).read_bytes()
        if data[:4] != b"IPM1":
            raise ValueError("not a meaning model")
        rows, self.dim, length = struct.unpack_from("<III", data, 4)
        at = 16 + length
        words = data[16:at].decode("utf-8").split("\n")
        self.ids = {w: i for i, w in enumerate(words)}
        self.scales = array.array("f", data[at:at + 4 * rows])
        self.rows = memoryview(data)[at + 4 * rows:].cast("b")
        self._cache = {}

    def pieces(self, word):
        """WordPiece: the longest known pieces, left to right."""
        found = self._cache.get(word)
        if found is None:
            found, start = [], 0
            while start < len(word) <= 100:
                for end in range(len(word), start, -1):
                    piece = ("##" if start else "") + word[start:end]
                    if piece in self.ids:
                        found.append(self.ids[piece])
                        start = end
                        break
                else:
                    found = []
                    break
            self._cache[word] = found
        return found

    def tokens(self, text):
        text = unicodedata.normalize("NFD", text.lower())
        text = "".join(c for c in text if unicodedata.category(c) != "Mn")
        for word in PIECES.findall(text.replace("_", " ")):
            yield from self.pieces(word)

    def vector(self, text):
        """A unit-length list of floats, or None if nothing was understood."""
        total, dim = [0.0] * self.dim, self.dim
        for i in self.tokens(text[:6000]):
            row = self.rows[i * dim:(i + 1) * dim]
            total = list(map(operator.add, total,
                             map(self.scales[i].__mul__, row)))
        length = math.sqrt(sum(v * v for v in total))
        return [v / length for v in total] if length else None

    def pack(self, text):
        """The vector as bytes for the index (empty if not understood)."""
        v = self.vector(text)
        return array.array("b", [round(x * 127) for x in v]).tobytes() if v else b""


def similarity(query, blob):
    """Cosine of a query vector and a packed one."""
    return dot(query, memoryview(blob).cast("b")) / 127 if blob else 0.0


_model = False


def load():
    """The bundled model, or None if it is missing."""
    global _model
    if _model is False:
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
        try:
            _model = Model(base / "assets" / "meaning.bin")
        except (OSError, ValueError):
            _model = None
    return _model

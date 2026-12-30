"""Shrink potion-base-8M (MIT, MinishLab) into assets/meaning.bin.

Run once:  python -I make_meaning_model.py <folder with model.safetensors
and tokenizer.json from https://huggingface.co/minishlab/potion-base-8M>
"""
import array
import json
import struct
import sys
from pathlib import Path


def main(folder):
    folder = Path(folder)
    raw = (folder / "model.safetensors").read_bytes()
    size = struct.unpack("<Q", raw[:8])[0]
    info = json.loads(raw[8:8 + size])["embeddings"]
    rows, dim = info["shape"]
    values = array.array("f", raw[8 + size:])
    vocab = json.loads((folder / "tokenizer.json").read_text("utf-8"))["model"]["vocab"]
    words = sorted(vocab, key=vocab.get)
    assert len(words) == rows and sys.byteorder == "little"
    scales, small = array.array("f"), array.array("b")
    for r in range(rows):
        row = values[r * dim:(r + 1) * dim]
        scale = max(map(abs, row)) / 127 or 1.0
        scales.append(scale)
        small.extend(round(v / scale) for v in row)
    text = "\n".join(words).encode("utf-8")
    out = Path(__file__).parent / "assets" / "meaning.bin"
    out.write_bytes(b"IPM1" + struct.pack("<III", rows, dim, len(text)) + text
                    + scales.tobytes() + small.tobytes())
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main(sys.argv[1])

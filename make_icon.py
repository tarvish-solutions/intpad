"""Generate app icons for IntPad (PNG, ICO, and ICNS on macOS)."""

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ACCENT = (91, 91, 214, 255)
ACCENT_TOP = (110, 110, 232, 255)
WHITE = (255, 255, 255, 255)


def _font(size: int):
    for name in ("arialbd.ttf", "segoeuib.ttf", "Arial Bold.ttf",
                 "HelveticaNeue-Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def draw_icon(size: int) -> Image.Image:
    scale = 4
    s = size * scale
    radius = int(s * 0.22)

    # rounded square with a soft top-to-bottom gradient, cut by one mask
    ramp = Image.new("RGBA", (1, 2))
    ramp.putpixel((0, 0), ACCENT_TOP)
    ramp.putpixel((0, 1), ACCENT)
    fill = ramp.resize((s, s), Image.BILINEAR)
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, s - 1, s - 1],
                                           radius=radius, fill=255)
    base = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    base.paste(fill, (0, 0), mask)
    d = ImageDraw.Draw(base)

    # letter I
    font = _font(int(s * 0.60))
    text = "I"
    bbox = d.textbbox((0, 0), text, font=font)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = (s - w) // 2 - bbox[0]
    y = (s - h) // 2 - bbox[1] - int(s * 0.02)
    d.text((x, y), text, font=font, fill=WHITE)

    # small search dot (hinting at search)
    r = int(s * 0.085)
    cx, cy = int(s * 0.76), int(s * 0.76)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=WHITE)

    return base.resize((size, size), Image.LANCZOS)


def mac_icon(size: int) -> Image.Image:
    """macOS icons keep a clear margin: the art fills 824 of 1024 points."""
    art = round(size * 824 / 1024)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.paste(draw_icon(art), ((size - art) // 2,) * 2)
    return canvas


def main():
    out = Path(__file__).resolve().parent / "assets"
    out.mkdir(exist_ok=True)

    draw_icon(512).save(out / "icon.png")

    sizes = [16, 24, 32, 48, 64, 128, 256]
    draw_icon(256).save(out / "icon.ico", format="ICO",
                        sizes=[(sz, sz) for sz in sizes])
    print(f"Wrote {out / 'icon.png'} and {out / 'icon.ico'}")

    if sys.platform == "darwin":
        iconset = out / "icon.iconset"
        iconset.mkdir(exist_ok=True)
        mapping = {
            "icon_16x16.png": 16, "icon_16x16@2x.png": 32,
            "icon_32x32.png": 32, "icon_32x32@2x.png": 64,
            "icon_128x128.png": 128, "icon_128x128@2x.png": 256,
            "icon_256x256.png": 256, "icon_256x256@2x.png": 512,
            "icon_512x512.png": 512, "icon_512x512@2x.png": 1024,
        }
        for name, sz in mapping.items():
            mac_icon(sz).save(iconset / name)
        subprocess.run(["iconutil", "-c", "icns", str(iconset),
                        "-o", str(out / "icon.icns")], check=True)
        print(f"Wrote {out / 'icon.icns'}")


if __name__ == "__main__":
    main()

"""Generate app icons for IntPad (PNG, ICO, and ICNS on macOS)."""

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ACCENT = (91, 91, 214, 255)
ACCENT_TOP = (110, 110, 232, 255)
WHITE = (255, 255, 255, 255)


DARK = (70, 70, 160, 255)
RULE = (201, 201, 242, 255)


def draw_icon(size: int) -> Image.Image:
    """A ruled notepad with the letter I."""
    scale = 4
    s = size * scale
    u = s / 1024                        # the art is laid out on a 1024 grid
    small = size <= 24                  # tiny icons drop the rings and lines

    ramp = Image.new("RGBA", (1, 2))
    ramp.putpixel((0, 0), ACCENT_TOP)
    ramp.putpixel((0, 1), ACCENT)
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, s - 1, s - 1],
                                           radius=int(s * 0.22), fill=255)
    base = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    base.paste(ramp.resize((s, s), Image.BILINEAR), (0, 0), mask)
    d = ImageDraw.Draw(base)

    def bar(x1, y1, x2, y2, r, fill):
        d.rounded_rectangle([x1 * u, y1 * u, x2 * u, y2 * u], radius=r * u,
                            fill=fill)

    bar(192, 190, 832, 880, 52, WHITE)                      # the paper
    if not small:
        for i in range(5):                                  # binding rings
            x = 192 + 640 * (i + 1) / 6
            bar(x - 15, 152, x + 15, 232, 15, DARK)
        for y in (340, 440, 540, 640, 740):                 # ruled lines
            bar(252, y, 772, y + 20, 10, RULE)
        # a white margin keeps the letter clear of the lines
        for box in ((430, 305, 594, 775), (345, 305, 679, 425),
                    (345, 655, 679, 775)):
            bar(*box, 40, WHITE)
    for box in ((462, 325, 562, 755), (365, 325, 659, 405),
                (365, 675, 659, 755)):                      # the letter I
        bar(*box, 26, ACCENT)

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
    draw_icon(512).save(out.parent / "site" / "icon.png")
    draw_icon(104).save(out / "logo.png")     # welcome tour and About

    sizes = [16, 24, 32, 48, 64, 128, 256]
    # each size is drawn on its own, so the small ones get the simpler face
    images = [draw_icon(sz) for sz in sizes]
    images[-1].save(out / "icon.ico", format="ICO",
                    sizes=[(sz, sz) for sz in sizes],
                    append_images=images[:-1])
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

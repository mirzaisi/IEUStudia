"""Makes packaging/IEUStudia.icns, the Mac app's icon, from the shapes of src/studia/assets/logo.svg (a black rounded
square, a white bookmark, a black play button). Drawn on Apple's icon grid: the square is 824 of 1024 pixels, centred,
so it sits beside other Mac apps at the same size. Needs Pillow, which the app itself doesn't:

    uv run --with pillow python packaging/make_icns.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).parent
SIZE, SCALE = 1024, 4                     # drawn 4 times larger, then made smaller: smooth edges
BOX = 824                                 # Apple's grid: the shape's size in a 1024 icon


def _cubic(p0, p1, p2, p3, n=24):
    out = []
    for i in range(1, n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


def _bookmark():
    """logo.svg's second path (M85 59h86c8 0 14 6 14 14v120c0 4-4 7-9 4l-48-29-48 29c-5 3-9 0-9-4V73c0-8 6-14 14-14Z)."""
    pts = [(85, 59), (171, 59)]
    pts += _cubic((171, 59), (179, 59), (185, 65), (185, 73))
    pts.append((185, 193))
    pts += _cubic((185, 193), (185, 197), (181, 200), (176, 197))
    pts += [(128, 168), (80, 197)]
    pts += _cubic((80, 197), (75, 200), (71, 197), (71, 193))
    pts.append((71, 73))
    pts += _cubic((71, 73), (71, 65), (77, 59), (85, 59))
    return pts


def draw() -> Image.Image:
    big = SIZE * SCALE
    unit = BOX * SCALE / 256              # one unit of the SVG's 256 box
    off = (big - BOX * SCALE) / 2
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((off, off, off + 256 * unit, off + 256 * unit), radius=56 * unit, fill=(0, 0, 0, 255))

    def at(pts):
        return [(off + x * unit, off + y * unit) for x, y in pts]

    d.polygon(at(_bookmark()), fill=(255, 255, 255, 255))
    d.polygon(at([(110, 93), (158, 124), (110, 155)]), fill=(0, 0, 0, 255))
    return im.resize((SIZE, SIZE), Image.LANCZOS)


if __name__ == "__main__":
    icon = draw()
    icon.save(HERE / "IEUStudia.icns", sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512),
                                               (1024, 1024)])
    print("wrote", HERE / "IEUStudia.icns")

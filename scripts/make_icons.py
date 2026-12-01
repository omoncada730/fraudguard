"""Genera los íconos raster de FraudGuard (favicon.ico, PNG) a partir del mismo diseño que frontend/static/icon.svg.

Uso:  python scripts/make_icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "frontend" / "static"
BLUE, ORANGE, WHITE = (42, 120, 214, 255), (235, 104, 52, 255), (255, 255, 255, 255)


def _bezier(p0, p1, p2, p3, n=40):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        pts.append((u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
                    u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]))
    return pts


def draw(size: int) -> Image.Image:
    S = 1024                     # se dibuja en grande y se reduce (antialiasing)
    k = S / 64
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    shield = [(32, 3), (55, 11), (55, 29)]
    shield += _bezier((55, 29), (55, 44.5), (45.5, 55), (32, 61))[1:]
    shield += _bezier((32, 61), (18.5, 55), (9, 44.5), (9, 29))[1:]
    shield += [(9, 11)]
    d.polygon([(x * k, y * k) for x, y in shield], fill=BLUE)
    check = [(20 * k, 32.5 * k), (28.5 * k, 41 * k), (44 * k, 24.5 * k)]
    w = int(6 * k)
    d.line(check, fill=WHITE, width=w, joint="curve")
    for x, y in (check[0], check[-1]):
        d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=WHITE)
    cx, cy, r = 50 * k, 13 * k, 9.5 * k
    ring = 1.5 * k
    d.ellipse([cx - r - ring, cy - r - ring, cx + r + ring, cy + r + ring], fill=WHITE)
    d.ellipse([cx - r + ring, cy - r + ring, cx + r - ring, cy + r - ring], fill=ORANGE)
    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    big = draw(256)
    big.save(OUT / "favicon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    draw(180).save(OUT / "apple-touch-icon.png")
    draw(512).save(OUT / "icon-512.png")
    draw(192).save(OUT / "icon-192.png")
    print("Íconos generados en", OUT)

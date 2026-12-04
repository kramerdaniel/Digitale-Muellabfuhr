"""Erzeugt das Programmsymbol (SVG, PNG, ICO) ohne Fremdbibliotheken."""
import math
import os
import struct
import zlib

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "symbol")
C1, C2 = (0xFF, 0x3D, 0xF2), (0x22, 0xE4, 0xFF)
INK = (0x07, 0x06, 0x0F)

SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff3df2"/><stop offset="1" stop-color="#22e4ff"/></linearGradient></defs>
<rect x="8" y="8" width="240" height="240" rx="60" fill="url(#g)"/>
<rect x="52" y="78" width="152" height="104" rx="16" fill="#fff"/>
<path d="M60 90 L128 140 L196 90" fill="none" stroke="#07060f" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>
<circle cx="196" cy="74" r="26" fill="#c6ff3d" stroke="#07060f" stroke-width="8"/>
</svg>
"""


def in_rrect(x, y, x0, y0, x1, y1, r):
    if x < x0 or x > x1 or y < y0 or y > y1:
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def sample(x, y):
    """Farbe (r,g,b,a) im 256er-Koordinatensystem."""
    col = None
    if in_rrect(x, y, 8, 8, 248, 248, 60):
        t = (x + y) / 512
        col = tuple(round(a + (b - a) * t) for a, b in zip(C1, C2))
    if in_rrect(x, y, 52, 78, 204, 182, 16):
        col = (255, 255, 255)
        if min(seg_dist(x, y, 60, 90, 128, 140), seg_dist(x, y, 128, 140, 196, 90)) <= 7:
            col = INK
    d = math.hypot(x - 196, y - 74)
    if d <= 30:
        col = INK if d > 22 else (0xC6, 0xFF, 0x3D)
    return (*col, 255) if col else (0, 0, 0, 0)


def render(size, ss=4):
    rows = []
    k = 256 / size
    for j in range(size):
        row = bytearray()
        for i in range(size):
            acc = [0, 0, 0, 0]
            for sj in range(ss):
                for si in range(ss):
                    r, g, b, a = sample((i + (si + .5) / ss) * k, (j + (sj + .5) / ss) * k)
                    acc[0] += r * a; acc[1] += g * a; acc[2] += b * a; acc[3] += a
            n = ss * ss
            a = acc[3] / n
            row += bytes((round(acc[0] / acc[3]) if acc[3] else 0, round(acc[1] / acc[3]) if acc[3] else 0,
                          round(acc[2] / acc[3]) if acc[3] else 0, round(a)))
        rows.append(bytes(row))
    return rows


def png(size, rows):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\0" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main():
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "mailsammler.svg"), "w", encoding="utf-8") as f:
        f.write(SVG)
    pngs = {s: png(s, render(s, 4 if s <= 64 else 2)) for s in (16, 32, 48, 256)}
    with open(os.path.join(OUT, "mailsammler.png"), "wb") as f:
        f.write(pngs[256])
    entries, data, off = b"", b"", 6 + 16 * len(pngs)
    for s, p in pngs.items():
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(p), off)
        data += p
        off += len(p)
    with open(os.path.join(OUT, "mailsammler.ico"), "wb") as f:
        f.write(struct.pack("<HHH", 0, 1, len(pngs)) + entries + data)
    print("Symbol erzeugt in", OUT)


if __name__ == "__main__":
    main()

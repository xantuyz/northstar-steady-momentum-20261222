"""Draw the agent's profile picture with nothing but the standard library.

A gold north star over three rising bars on deep navy: steady direction,
measured steps. Written as a plain RGB PNG via zlib + struct so the repo
needs no imaging dependency to reproduce it.
"""

import math
import struct
import zlib

SIZE = 512
NAVY = (13, 27, 48)
NAVY_LIGHT = (22, 44, 74)
GOLD = (232, 184, 75)
GOLD_SOFT = (201, 152, 58)
TEAL = (45, 160, 150)
CREAM = (244, 238, 220)


def _chunk(tag, data):
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def render():
    cx = cy = SIZE / 2
    rows = []
    for y in range(SIZE):
        row = bytearray()
        for x in range(SIZE):
            dx, dy = x - cx, y - cy
            dist = math.hypot(dx, dy)
            # Vertical navy gradient as the base.
            t = y / SIZE
            r = int(NAVY[0] + (NAVY_LIGHT[0] - NAVY[0]) * t)
            g = int(NAVY[1] + (NAVY_LIGHT[1] - NAVY[1]) * t)
            b = int(NAVY[2] + (NAVY_LIGHT[2] - NAVY[2]) * t)
            # Three rising bars along the bottom third.
            for i, (bx, bh) in enumerate(((120, 70), (216, 118), (312, 172))):
                if bx <= x < bx + 64 and SIZE - 84 - bh <= y < SIZE - 84:
                    r, g, b = TEAL if i < 2 else GOLD_SOFT
            # Thin cream ring framing the star.
            if 196 <= dist <= 204 and y < SIZE - 150:
                r, g, b = CREAM
            # Four-pointed star: |dx|^p + |dy|^p inside a radius, p<1 gives
            # the concave sparkle silhouette.
            sx, sy = x - cx, y - (cy - 58)
            if (abs(sx) / 118) ** 0.62 + (abs(sy) / 150) ** 0.62 <= 1.0:
                r, g, b = GOLD
            if math.hypot(sx, sy) <= 20:
                r, g, b = CREAM
            row += bytes((r, g, b))
        rows.append(b"\x00" + bytes(row))
    raw = b"".join(rows)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(raw, 9))
        + _chunk(b"IEND", b"")
    )
    return png


if __name__ == "__main__":
    with open("avatar.png", "wb") as fh:
        fh.write(render())
    print("wrote avatar.png")

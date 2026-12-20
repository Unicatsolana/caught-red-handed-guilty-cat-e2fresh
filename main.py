#!/usr/bin/env python3
"""Guilty cat sitting on the spill it pretends does not exist.

Pure-stdlib rasterizer: shapes are scanline-filled on a 2048x2048 canvas
with alpha blending, then box-downscaled to 1024x1024 for anti-aliasing
and written as a PNG with a hand-rolled encoder.
"""
import math
import os
import struct
import zlib

S = 2                 # supersample factor
W = 1024 * S
buf = bytearray(W * W * 3)


def blend(x, y, rgb, a):
    if a >= 255:
        i = (y * W + x) * 3
        buf[i], buf[i + 1], buf[i + 2] = rgb
    elif a > 0:
        i = (y * W + x) * 3
        ia = 255 - a
        buf[i] = (rgb[0] * a + buf[i] * ia) // 255
        buf[i + 1] = (rgb[1] * a + buf[i + 1] * ia) // 255
        buf[i + 2] = (rgb[2] * a + buf[i + 2] * ia) // 255


def span(y, x0, x1, rgb, a=255):
    if y < 0 or y >= W:
        return
    x0 = max(0, int(x0)); x1 = min(W - 1, int(x1))
    if x1 < x0:
        return
    if a >= 255:
        i = (y * W + x0) * 3
        row = bytes(rgb) * (x1 - x0 + 1)
        buf[i:i + len(row)] = row
    else:
        for x in range(x0, x1 + 1):
            blend(x, y, rgb, a)


def ellipse(cx, cy, rx, ry, rgb, a=255):
    cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
    for y in range(int(cy - ry), int(cy + ry) + 1):
        t = (y - cy) / ry
        if abs(t) > 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        span(y, cx - dx, cx + dx, rgb, a)


def poly(pts, rgb, a=255):
    p = [(x * S, y * S) for x, y in pts]
    ys = [q[1] for q in p]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        for i in range(len(p)):
            x1, y1 = p[i]; x2, y2 = p[(i + 1) % len(p)]
            if (y1 <= y < y2) or (y2 <= y < y1):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            span(y, xs[i], xs[i + 1], rgb, a)


def line(x1, y1, x2, y2, w, rgb, a=255):
    steps = max(2, int(math.hypot(x2 - x1, y2 - y1) * S))
    for i in range(steps + 1):
        t = i / steps
        ellipse(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, w / 2, w / 2, rgb, a)


def curve(pts, w, rgb, a=255):
    # Catmull-Rom through pts
    p = [pts[0]] + list(pts) + [pts[-1]]
    for i in range(len(p) - 3):
        p0, p1, p2, p3 = p[i], p[i + 1], p[i + 2], p[i + 3]
        for j in range(70):
            t = j / 70
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t * t +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t ** 3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                       (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t * t +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t ** 3)
            ellipse(x, y, w / 2, w / 2, rgb, a)


def rrect(x, y, w, h, r, rgb, a=255):
    poly([(x + r, y), (x + w - r, y), (x + w, y + r), (x + w, y + h - r),
          (x + w - r, y + h), (x + r, y + h), (x, y + h - r), (x, y + r)], rgb, a)
    for cx, cy in [(x + r, y + r), (x + w - r, y + r), (x + r, y + h - r), (x + w - r, y + h - r)]:
        ellipse(cx, cy, r, r, rgb, a)
    poly([(x + r, y), (x + w - r, y), (x + w - r, y + h), (x + r, y + h)], rgb, a)
    poly([(x, y + r), (x + w, y + r), (x + w, y + h - r), (x, y + h - r)], rgb, a)


def blob(cx, cy, rx, ry, wob, rgb, a=255, seed=0.0):
    pts = []
    for i in range(72):
        t = i / 72 * 2 * math.pi
        k = 1 + wob * math.sin(3 * t + seed) + wob * 0.6 * math.sin(5 * t + seed * 2)
        pts.append((cx + rx * k * math.cos(t), cy + ry * k * math.sin(t)))
    poly(pts, rgb, a)


# 5x7 block font for the caption letters we need
FONT = {
    'N': ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    'O': ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    'T': ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    'H': ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    'I': ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    'G': ["01110", "10001", "10000", "10111", "10001", "10001", "01111"],
    'S': ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    'E': ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    'R': ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    '.': ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    ' ': ["00000"] * 7,
}


def text(cx, cy, s, scale, rgb):
    w = len(s) * 6 * scale - scale
    x = cx - w / 2
    for ch in s:
        glyph = FONT[ch]
        for r, row in enumerate(glyph):
            for c, bit in enumerate(row):
                if bit == '1':
                    px, py = x + c * scale, cy + r * scale
                    poly([(px, py), (px + scale, py), (px + scale, py + scale),
                          (px, py + scale)], rgb)
        x += 6 * scale


def mix(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


def draw():
    # ---- room: warm wall gradient, table, window light ----
    for y in range(1024):
        if y < 700:
            rgb = mix((252, 231, 199), (243, 201, 158), y / 700)
        else:
            rgb = mix((176, 116, 72), (128, 78, 45), (y - 700) / 324)
        for yy in range(y * S, (y + 1) * S):
            span(yy, 0, W - 1, rgb)
    # window light shaft
    poly([(60, 0), (430, 0), (760, 700), (300, 700)], (255, 246, 214), 46)
    poly([(430, 0), (560, 0), (880, 700), (760, 700)], (255, 246, 214), 30)
    # table edge + grain
    poly([(0, 700), (1024, 700), (1024, 716), (0, 716)], (96, 58, 34))
    for gy in range(748, 1010, 44):
        line(0, gy, 1024, gy + 3, 2, (110, 66, 38), 60)
    # soft shadow pool under the scene
    ellipse(500, 905, 430, 78, (70, 40, 22), 110)
    ellipse(500, 900, 360, 60, (70, 40, 22), 90)

    coffee = (74, 42, 24)
    coffee_hi = (122, 76, 42)

    # ---- the spill the cat is sitting on: leaks out both sides ----
    blob(470, 884, 400, 86, 0.10, coffee, seed=1.3)
    blob(300, 858, 210, 58, 0.12, coffee, seed=4.0)
    blob(660, 862, 220, 60, 0.12, coffee, seed=2.2)
    blob(470, 878, 330, 62, 0.08, coffee_hi, 160, seed=0.6)
    # glossy streaks + drips toward viewer
    curve([(150, 872), (300, 896), (470, 900)], 9, (196, 140, 92), 150)
    curve([(560, 906), (720, 892), (850, 868)], 8, (196, 140, 92), 130)
    blob(240, 952, 46, 16, 0.15, coffee, seed=3.1)
    blob(760, 958, 58, 18, 0.15, coffee, seed=5.0)
    blob(505, 972, 34, 12, 0.15, coffee, seed=1.9)
    # coffee paw prints walking away from the mug, ending under the cat
    for px, py, ps in [(120, 962, 16), (196, 928, 16), (268, 960, 15),
                       (905, 790, 14), (852, 824, 15)]:
        ellipse(px, py, ps, ps * 0.8, coffee, 210)
        for dx, dy in [(-ps, -ps * 0.9), (-ps * 0.35, -ps * 1.25),
                       (ps * 0.35, -ps * 1.25), (ps, -ps * 0.9)]:
            ellipse(px + dx, py + dy, ps * 0.34, ps * 0.42, coffee, 210)

    orange = (244, 150, 62)
    orange_d = (214, 112, 38)
    orange_l = (252, 182, 96)
    cream = (255, 238, 210)
    ink = (58, 36, 26)

    # ---- tail wrapping around, wet dark tip dragging in the spill ----
    curve([(300, 780), (168, 838), (150, 912), (268, 946), (372, 934)],
          50, orange_d)
    curve([(300, 780), (168, 838), (150, 912), (268, 946), (372, 934)],
          36, orange)
    for tx, ty in [(196, 852), (172, 906), (248, 938)]:
        ellipse(tx, ty, 24, 14, orange_d, 200)
    ellipse(372, 934, 42, 22, coffee)          # soaked tip
    ellipse(360, 926, 24, 11, coffee_hi, 180)

    # ---- body: wide pear planted over the puddle ----
    ellipse(455, 720, 215, 205, orange_d)
    ellipse(448, 706, 205, 198, orange)
    ellipse(415, 660, 150, 150, orange_l, 130)
    ellipse(455, 768, 128, 132, cream)        # belly
    ellipse(455, 752, 104, 112, (255, 246, 226))
    # haunches
    ellipse(268, 820, 88, 78, orange)
    ellipse(645, 820, 88, 78, orange)
    curve([(215, 790), (255, 845), (320, 862)], 10, orange_d, 170)
    curve([(700, 790), (660, 845), (595, 862)], 10, orange_d, 170)
    # body stripes
    for sx, sy, ex, ey in [(300, 620, 352, 648), (292, 676, 348, 700),
                           (612, 620, 560, 648), (620, 676, 564, 700)]:
        curve([(sx, sy), ((sx + ex) / 2, (sy + ey) / 2 - 8), (ex, ey)],
              15, orange_d, 190)
    # front legs straight down into the leak, paws in the coffee
    for lx in (382, 528):
        rrect(lx - 34, 742, 68, 140, 30, orange)
        rrect(lx - 34, 742, 30, 140, 15, orange_l, 120)
        ellipse(lx, 892, 52, 30, orange)
        ellipse(lx, 900, 52, 24, coffee, 120)  # coffee creeping up the paw
        for tx in (-26, 0, 26):
            line(lx + tx, 884, lx + tx, 904, 5, orange_d, 200)
    # coffee squeezed out between the front paws
    blob(455, 918, 74, 26, 0.14, coffee, seed=2.8)
    curve([(410, 912), (455, 924), (505, 912)], 7, (196, 140, 92), 160)

    # ---- head: huge, flattened ears, stiff grin ----
    # ears pinned sideways (guilt semaphore)
    poly([(330, 330), (150, 268), (196, 408), (318, 430)], orange_d)
    poly([(330, 330), (172, 288), (208, 396), (318, 424)], orange)
    poly([(300, 348), (205, 308), (226, 388), (302, 402)], (248, 168, 158))
    poly([(582, 330), (762, 268), (716, 408), (594, 430)], orange_d)
    poly([(582, 330), (740, 288), (704, 396), (594, 424)], orange)
    poly([(612, 348), (707, 308), (686, 388), (610, 402)], (248, 168, 158))
    # skull + cheeks
    ellipse(456, 428, 212, 192, orange_d)
    ellipse(456, 416, 204, 186, orange)
    ellipse(410, 362, 140, 118, orange_l, 120)
    ellipse(300, 512, 86, 66, orange)          # cheek fluff
    ellipse(612, 512, 86, 66, orange)
    for fx, fy, dx, dy in [(252, 540, -34, 26), (272, 572, -26, 34),
                           (660, 540, 34, 26), (640, 572, 26, 34)]:
        poly([(fx, fy), (fx + dx, fy + dy), (fx + 26, fy + 8)], orange)
    # forehead stripes
    for sx in (396, 456, 516):
        curve([(sx, 252), (sx - 4, 292), (sx, 326)], 17, orange_d, 200)
    curve([(300, 330), (340, 352), (372, 356)], 14, orange_d, 180)
    curve([(612, 330), (572, 352), (540, 356)], 14, orange_d, 180)
    # muzzle
    ellipse(456, 536, 128, 82, cream)
    ellipse(456, 524, 108, 68, (255, 246, 226))
    # nose
    poly([(430, 492), (482, 492), (456, 522)], (226, 96, 110))
    ellipse(444, 498, 12, 6, (248, 160, 168), 200)
    # stiff wide grin with clenched teeth
    blob(456, 566, 96, 40, 0.03, (120, 52, 44), seed=0.4)
    rrect(372, 538, 168, 44, 20, (255, 252, 244))
    for tx in range(396, 530, 24):
        line(tx, 542, tx, 578, 4, (206, 188, 168))
    line(374, 560, 538, 560, 4, (206, 188, 168))
    curve([(366, 548), (456, 596), (546, 548)], 9, ink)
    # eyes: enormous, locked on the viewer, tiny pupils
    for ex in (356, 556):
        ellipse(ex, 416, 66, 78, (255, 252, 246))
        ellipse(ex, 424, 44, 58, (86, 168, 92))
        ellipse(ex, 424, 44, 58, (58, 138, 72), 90)
        ellipse(ex, 428, 17, 34, (26, 30, 26))
        ellipse(ex - 16, 396, 15, 20, (255, 255, 255))
        ellipse(ex + 18, 452, 8, 11, (255, 255, 255), 220)
        curve([(ex - 66, 400), (ex - 30, 344), (ex + 34, 342), (ex + 66, 398)],
              11, ink)
    # guilty brows raised in the middle
    curve([(300, 330), (356, 300), (414, 322)], 13, ink)
    curve([(612, 330), (556, 300), (498, 322)], 13, ink)
    # whiskers drooping
    for sx, sy, ex, ey in [(340, 520, 196, 500), (338, 548, 200, 556),
                           (344, 574, 224, 606), (572, 520, 716, 500),
                           (574, 548, 712, 556), (568, 574, 688, 606)]:
        curve([(sx, sy), ((sx + ex) / 2, (sy + ey) / 2 + 14), (ex, ey)],
              5, (255, 250, 238), 230)
    # sweat flying off
    for sx, sy, ss in [(196, 360, 20), (150, 452, 15), (716, 360, 20),
                       (764, 452, 15), (238, 272, 14), (676, 272, 14)]:
        poly([(sx, sy - ss * 1.7), (sx - ss * 0.72, sy + ss * 0.5),
              (sx + ss * 0.72, sy + ss * 0.5)], (110, 190, 235))
        ellipse(sx, sy + ss * 0.42, ss * 0.72, ss * 0.62, (110, 190, 235))
        ellipse(sx - ss * 0.25, sy + ss * 0.2, ss * 0.2, ss * 0.3,
                (220, 244, 255))

    # ---- the mug: tipped on its side, still pouring ----
    # handle behind
    curve([(838, 700), (918, 688), (946, 756), (884, 812)], 30, (38, 92, 140))
    curve([(838, 700), (918, 688), (946, 756), (884, 812)], 18, (64, 132, 188))
    # body lying sideways, mouth facing lower-left toward the spill
    poly([(700, 668), (852, 640), (886, 806), (724, 846)], (38, 92, 140))
    poly([(706, 676), (846, 650), (876, 796), (730, 834)], (64, 132, 188))
    poly([(730, 700), (852, 676), (866, 726), (742, 754)], (96, 164, 216), 160)
    poly([(742, 782), (872, 752), (878, 788), (752, 820)], (245, 197, 66))
    # mouth ellipse with coffee inside
    ellipse(714, 756, 46, 92, (245, 250, 252))
    ellipse(714, 756, 36, 80, coffee)
    ellipse(706, 724, 22, 44, coffee_hi, 170)
    curve([(692, 700), (684, 756), (694, 812)], 8, (255, 255, 255), 200)
    # last of the coffee pouring out onto the puddle
    curve([(688, 812), (660, 856), (636, 884)], 20, coffee)
    curve([(688, 812), (660, 856), (636, 884)], 9, coffee_hi)
    blob(628, 892, 44, 18, 0.16, coffee, seed=4.4)
    # steam curls: it just happened
    for sx, sy in [(726, 626), (800, 606)]:
        curve([(sx, sy), (sx - 20, sy - 42), (sx + 18, sy - 84),
               (sx - 10, sy - 124)], 11, (255, 252, 246), 170)

    # ---- caption bubble ----
    rrect(252, 36, 520, 150, 52, ink)
    rrect(262, 44, 500, 134, 46, (255, 253, 247))
    poly([(420, 182), (492, 182), (446, 248)], ink)
    poly([(430, 180), (484, 180), (448, 234)], (255, 253, 247))
    text(512, 62, "NOTHING TO", 7.4, ink)
    text(512, 122, "SEE HERE.", 7.4, ink)

    # vignette
    for i in range(26):
        a = int(70 * (1 - i / 26))
        rrect(i * 2, i * 2, 1024 - i * 4, 1024 - i * 4, 60, (60, 34, 20), 0)
        # draw frame ring via four thin rects
        poly([(i * 2, i * 2), (1024 - i * 2, i * 2), (1024 - i * 2, i * 2 + 3),
              (i * 2, i * 2 + 3)], (60, 34, 20), a // 3)
        poly([(i * 2, 1021 - i * 2), (1024 - i * 2, 1021 - i * 2),
              (1024 - i * 2, 1024 - i * 2), (i * 2, 1024 - i * 2)],
             (60, 34, 20), a // 3)


def write_png(path):
    out = bytearray()
    for y in range(1024):
        out.append(0)
        for x in range(1024):
            r = g = b = 0
            for dy in range(S):
                base = ((y * S + dy) * W + x * S) * 3
                for dx in range(S):
                    i = base + dx * 3
                    r += buf[i]; g += buf[i + 1]; b += buf[i + 2]
            n = S * S
            out += bytes((r // n, g // n, b // n))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(out), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    draw()
    path = os.environ.get("ENTRY_OUT", "/output/entry.png")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    size = write_png(path)
    print(f"wrote {path} {size} bytes")


if __name__ == "__main__":
    main()

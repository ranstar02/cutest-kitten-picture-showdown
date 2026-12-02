#!/usr/bin/env python3
"""Cutest Kitten Picture Showdown — "Pagi di keranjang".

A program that draws one endearing kitten picture and writes it to
/output/entry.png (fallback ./output/entry.png).

Concept: close-up of a ginger-cream kitten sitting in a woven basket in
warm morning light, looking straight at the viewer — big amber eyes,
pink nose, tiny paw on the basket rim, a small red ball of yarn.

Python standard library only. No network, no randomness (fully
deterministic: the same run always writes the same bytes).
"""

import math
import os
import struct
import sys
import zlib

W = H = 1024
MAX_BYTES = 1048576


# ---------------------------------------------------------------- colors
def C(hexstr):
    """'#RRGGBB' -> (r, g, b)."""
    h = hexstr.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


CREAM_TOP = C("#F8E9D2")
PEACH_BOTTOM = C("#F4D2B1")
FUR = C("#F6E3C2")
GINGER = C("#E8A56B")
GINGER_DEEP = C("#D98E4A")
EAR_INNER = C("#F2A9A0")
IRIS = C("#C97A2B")
IRIS_RING = C("#7A4A1F")
PUPIL = C("#1F130B")
NOSE = C("#E87A7A")
BLUSH = C("#F2B8A8")
BASKET = C("#C89B6A")
BASKET_DARK = C("#B98A56")
BASKET_RIM = C("#A87B4E")
YARN = C("#D94F3D")
YARN_DARK = C("#B03A2C")
WHISKER = C("#A9805A")
WHITE = (255, 255, 255)
GLOW = (255, 246, 225)


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    return (round(lerp(c1[0], c2[0], t)),
            round(lerp(c1[1], c2[1], t)),
            round(lerp(c1[2], c2[2], t)))


# ---------------------------------------------------------------- canvas
class Canvas:
    """RGB canvas as one bytearray per row; shapes drawn as row spans."""

    def __init__(self):
        self.rows = [bytearray(W * 3) for _ in range(H)]

    def span(self, y, x0, x1, color):
        """Solid horizontal span on row y (clipped)."""
        if y < 0 or y >= H:
            return
        x0 = max(0, int(x0))
        x1 = min(W, int(x1))
        if x1 <= x0:
            return
        row = self.rows[y]
        row[x0 * 3:x1 * 3] = bytes(color) * (x1 - x0)

    def span_alpha(self, y, x0, x1, color, alpha):
        """Horizontal span blended over row y with constant alpha."""
        if y < 0 or y >= H or alpha <= 0:
            return
        if alpha >= 1:
            self.span(y, x0, x1, color)
            return
        x0 = max(0, int(x0))
        x1 = min(W, int(x1))
        if x1 <= x0:
            return
        row = self.rows[y]
        r, g, b = color
        ia = 1.0 - alpha
        for x in range(x0, x1):
            i = x * 3
            row[i] = round(r * alpha + row[i] * ia)
            row[i + 1] = round(g * alpha + row[i + 1] * ia)
            row[i + 2] = round(b * alpha + row[i + 2] * ia)

    def pixel_alpha(self, x, y, color, alpha):
        if 0 <= x < W and 0 <= y < H and alpha > 0:
            row = self.rows[y]
            i = x * 3
            ia = 1.0 - alpha
            row[i] = round(color[0] * alpha + row[i] * ia)
            row[i + 1] = round(color[1] * alpha + row[i + 1] * ia)
            row[i + 2] = round(color[2] * alpha + row[i + 2] * ia)

    def ellipse(self, cx, cy, rx, ry, color, wobble=0.0, wobble_freq=0.05):
        """Solid filled ellipse; optional wavy edge (fluffy fur)."""
        for y in range(max(0, int(cy - ry)), min(H, int(cy + ry) + 1)):
            dy = (y - cy) / ry
            if abs(dy) >= 1:
                continue
            half = rx * math.sqrt(1 - dy * dy)
            if wobble:
                half += wobble * math.sin(y * wobble_freq)
            self.span(y, cx - half, cx + half, color)

    def ellipse_alpha(self, cx, cy, rx, ry, color, alpha):
        """Soft filled ellipse blended with constant alpha."""
        for y in range(max(0, int(cy - ry)), min(H, int(cy + ry) + 1)):
            dy = (y - cy) / ry
            if abs(dy) >= 1:
                continue
            half = rx * math.sqrt(1 - dy * dy)
            self.span_alpha(y, cx - half, cx + half, color, alpha)

    def disc(self, cx, cy, r, color, alpha=1.0):
        self.ellipse_alpha(cx, cy, r, r, color, alpha) if alpha < 1 else \
            self.ellipse(cx, cy, r, r, color)

    def ring(self, cx, cy, r, thickness, color, alpha=1.0):
        """Filled ring (annulus) blended with constant alpha."""
        for y in range(max(0, int(cy - r)), min(H, int(cy + r) + 1)):
            dy = (y - cy) / r
            if abs(dy) >= 1:
                continue
            outer = r * math.sqrt(1 - dy * dy)
            inner = max(0.0, (r - thickness) *
                        math.sqrt(max(0.0, 1 - dy * dy)))
            self.span_alpha(y, cx - outer, cx - inner, color, alpha)
            self.span_alpha(y, cx + inner, cx + outer, color, alpha)

    def triangle(self, p0, p1, p2, color):
        """Solid filled triangle, vertices (x, y)."""
        pts = sorted([p0, p1, p2], key=lambda p: p[1])
        (x0, y0), (x1, y1), (x2, y2) = pts
        if y2 == y0:
            return
        for y in range(max(0, int(y0)), min(H, int(y2) + 1)):
            if y < y1:
                t = (y - y0) / max(1, (y1 - y0))
                xa = x0 + (x1 - x0) * t
            else:
                t = (y - y1) / max(1, (y2 - y1))
                xa = x1 + (x2 - x1) * t
            t2 = (y - y0) / (y2 - y0)
            xb = x0 + (x2 - x0) * t2
            self.span(y, min(xa, xb), max(xa, xb), color)

    def bezier_stamp(self, p0, p1, p2, color, thickness, alpha=1.0,
                     steps=48):
        """Quadratic bezier curve drawn as stamped discs (whiskers, thread)."""
        for i in range(steps + 1):
            t = i / steps
            u = 1 - t
            x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
            y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
            self.disc(x, y, thickness / 2.0, color, alpha)


# ---------------------------------------------------------------- picture
def draw_background(cv):
    # Vertical gradient, warm cream at the top to soft peach at the bottom.
    for y in range(H):
        col = mix(CREAM_TOP, PEACH_BOTTOM, y / (H - 1))
        cv.rows[y][:] = bytes(col) * W
    # Soft morning glow from the upper left (concentric faint discs).
    for i, (r, a) in enumerate([(430, 0.10), (340, 0.10), (250, 0.10),
                                (160, 0.12)]):
        cv.disc(170, 110, r, GLOW, a)
    # A few very faint bokeh circles.
    for (x, y, r) in [(880, 180, 70), (930, 330, 46), (120, 700, 58),
                      (880, 640, 40)]:
        cv.disc(x, y, r, WHITE, 0.10)
        cv.disc(x, y, r * 0.55, WHITE, 0.08)


def draw_ears(cv):
    # Outer ears: wide ginger triangles with a softly rounded apex;
    # inner ears: soft pink.
    for apex_x in (300, 724):
        cv.triangle((apex_x, 212), (apex_x - 140, 400),
                    (apex_x + 140, 400), GINGER)
        # Small disc centred just below the apex rounds the ear tip
        # without poking above it.
        cv.disc(apex_x, 238, 26, GINGER)
        cv.triangle((apex_x, 256), (apex_x - 62, 378),
                    (apex_x + 62, 378), EAR_INNER)


def draw_face_and_chest(cv):
    # Chest first (behind the basket), then the big round face.
    cv.ellipse(512, 930, 310, 210, FUR)
    cv.ellipse(512, 520, 330, 300, FUR, wobble=7.0, wobble_freq=0.045)
    # Ginger patches on the cheeks (soft).
    cv.ellipse_alpha(258, 560, 50, 84, GINGER, 0.22)
    cv.ellipse_alpha(766, 560, 50, 84, GINGER, 0.22)
    # Three short forehead stripes.
    for sx in (468, 512, 556):
        cv.bezier_stamp((sx - 8, 300), (sx, 336), (sx + 8, 372),
                        GINGER_DEEP, 13, alpha=0.75, steps=20)


def draw_eye(cv, cx, cy):
    r = 80
    # Iris with a darker outer ring.
    cv.ellipse(cx, cy, r, r, IRIS)
    cv.ring(cx, cy, r, 9, IRIS_RING, alpha=0.9)
    # A few darker radial streaks for fur-like iris texture.
    for ang in range(0, 360, 30):
        a = math.radians(ang)
        x1 = cx + 30 * math.cos(a)
        y1 = cy + 30 * math.sin(a)
        x2 = cx + 70 * math.cos(a)
        y2 = cy + 70 * math.sin(a)
        cv.bezier_stamp((x1, y1), ((x1 + x2) / 2, (y1 + y2) / 2),
                        (x2, y2), IRIS_RING, 4, alpha=0.35, steps=8)
    # Vertical oval pupil.
    cv.ellipse(cx, cy, 24, 50, PUPIL)
    # Catchlights: one big, one small.
    cv.disc(cx - 28, cy - 30, 20, WHITE, 0.95)
    cv.disc(cx + 24, cy + 26, 9, WHITE, 0.8)


def draw_nose_and_mouth(cv):
    # Rounded triangle nose, point down.
    cv.triangle((472, 628), (552, 628), (512, 670), NOSE)
    cv.disc(472, 630, 12, NOSE)
    cv.disc(552, 630, 12, NOSE)
    cv.disc(512, 668, 12, NOSE)
    # Philtrum line + little "omega" mouth: two lower-half arcs.
    cv.bezier_stamp((512, 670), (512, 682), (512, 690), C("#B25A5A"),
                    4, alpha=0.85, steps=10)
    for mx in (482, 542):
        cv.ring(mx, 686, 22, 4, C("#B25A5A"), alpha=0.8)
    # Hide the upper halves of the mouth rings with fur-coloured discs.
    cv.disc(482, 676, 20, FUR)
    cv.disc(542, 676, 20, FUR)


def draw_blush_and_whiskers(cv):
    for bx in (330, 694):
        cv.disc(bx, 640, 56, BLUSH, 0.20)
        cv.disc(bx, 640, 34, BLUSH, 0.16)
    # Three whiskers per side, thin and gently curved.
    for (x0, y0, x1, y1, bend) in [
            (268, 610, 118, 584, -26), (268, 648, 112, 650, 6),
            (268, 686, 128, 722, 24)]:
        cv.bezier_stamp((x0, y0), ((x0 + x1) / 2, (y0 + y1) / 2 + bend),
                        (x1, y1), WHISKER, 3, alpha=0.55, steps=36)
    for (x0, y0, x1, y1, bend) in [
            (756, 610, 906, 584, -26), (756, 648, 912, 650, 6),
            (756, 686, 896, 722, 24)]:
        cv.bezier_stamp((x0, y0), ((x0 + x1) / 2, (y0 + y1) / 2 + bend),
                        (x1, y1), WHISKER, 3, alpha=0.55, steps=36)


def draw_basket(cv):
    # Woven band across the bottom; top rim slightly darker.
    for y in range(872, H):
        wave = 4 * math.sin(y * 0.11)
        band = int((y + wave) // 26) % 2
        col = BASKET if band == 0 else BASKET_DARK
        cv.span(y, 0, W, col)
    # Vertical weave strands.
    for x in range(0, W, 46):
        for y in range(872, H):
            cv.span_alpha(y, x, x + 12, BASKET_DARK, 0.32)
    # Rim: a soft horizontal band with a highlight on its top edge.
    cv.ellipse(512, 872, 520, 26, BASKET_RIM)
    cv.ellipse(512, 866, 520, 20, BASKET)
    cv.span(844, 0, W, BASKET_DARK)


def draw_paw_and_yarn(cv):
    # One tiny paw resting on the basket rim.
    cv.ellipse(640, 862, 56, 40, FUR)
    for tx in (620, 640, 660):
        cv.disc(tx, 876, 9, EAR_INNER, 0.95)
    # Small red ball of yarn, bottom-right, with wound thread lines.
    cv.disc(882, 936, 56, YARN)
    for (dy, arc) in [(-28, 0.5), (0, 0.35), (28, 0.5)]:
        cv.bezier_stamp((832, 936 + dy - 14), (882, 936 + dy + arc * 30),
                        (932, 936 + dy - 14), YARN_DARK, 5, alpha=0.7,
                        steps=24)
    # A loose thread curling away from the ball.
    cv.bezier_stamp((838, 962), (770, 990), (716, 962), YARN_DARK, 4,
                    alpha=0.8, steps=30)


def draw_kitten(cv):
    draw_background(cv)
    draw_ears(cv)
    draw_face_and_chest(cv)
    draw_eye(cv, 392, 505)
    draw_eye(cv, 632, 505)
    draw_nose_and_mouth(cv)
    draw_blush_and_whiskers(cv)
    draw_basket(cv)
    draw_paw_and_yarn(cv)


# ---------------------------------------------------------------- png
def png_bytes(rows):
    def chunk(tag, data):
        out = struct.pack(">I", len(data)) + tag + data
        return out + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 6))
            + chunk(b"IEND", b""))


def write_entry():
    cv = Canvas()
    draw_kitten(cv)
    data = png_bytes(cv.rows)
    for path in ("/output/entry.png", "./output/entry.png"):
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
            return path, len(data)
        except OSError:
            continue
    raise OSError("cannot write /output/entry.png nor ./output/entry.png")


def self_check(path, size):
    with open(path, "rb") as f:
        head = f.read(33)
    assert head[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    w, h = struct.unpack(">II", head[16:24])
    assert (w, h) == (W, H), f"bad dimensions {w}x{h}"
    assert size <= MAX_BYTES, f"file too big: {size} bytes"
    print(f"WROTE {path} {w}x{h} {size} bytes")
    return w, h


def main():
    path, size = write_entry()
    self_check(path, size)


if __name__ == "__main__":
    main()

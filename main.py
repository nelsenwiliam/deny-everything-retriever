#!/usr/bin/env python3
"""Deny Everything: a golden retriever, an exploded sofa cushion, total innocence.

Pure-stdlib editorial cartoon. Draws at 2x and box-downsamples to 1024x1024,
then writes a PNG by hand (zlib + struct) to /output/entry.png.
"""
import math
import os
import random
import struct
import zlib

SS = 2            # supersampling factor
W = H = 1024      # final image size

INK = (43, 38, 52)
WALL = (250, 231, 199)
WALL_BAND = (243, 216, 174)
FLOOR = (178, 118, 74)
FLOOR_DARK = (148, 92, 54)
RUG = (197, 75, 65)
RUG_IN = (224, 122, 94)
SOFA = (35, 140, 145)
SOFA_DARK = (22, 102, 108)
SOFA_DEEP = (16, 72, 80)
SOFA_LIGHT = (66, 172, 170)
GOLD = (233, 166, 74)
GOLD_DARK = (193, 117, 42)
GOLD_LIGHT = (250, 207, 122)
CREAM = (255, 239, 202)
FLUFF = (255, 253, 247)
FLUFF_SHADE = (219, 227, 240)
RED = (205, 52, 58)
PINK = (248, 178, 158)
WHITE = (255, 255, 255)


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w * SS, h * SS
        self.px = bytearray(self.w * self.h * 3)

    def _span(self, y, x0, x1, color):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(round(x0)))
        x1 = min(self.w - 1, int(round(x1)))
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        self.px[i:i + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)

    def fill(self, color):
        self.px[:] = bytes(color) * (self.w * self.h)

    def rect(self, x, y, w, h, color):
        for yy in range(int(y * SS), int((y + h) * SS)):
            self._span(yy, x * SS, (x + w) * SS - 1, color)

    def ellipse(self, cx, cy, rx, ry, color):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._span(yy, cx - dx, cx + dx, color)

    def rrect(self, x, y, w, h, r, color):
        # rounded rectangle, scanline by scanline
        for yy in range(int(y * SS), int((y + h) * SS)):
            ly = yy / SS - y
            if ly < r:
                inset = r - math.sqrt(max(0.0, r * r - (r - ly) ** 2))
            elif ly > h - r:
                d = ly - (h - r)
                inset = r - math.sqrt(max(0.0, r * r - d * d))
            else:
                inset = 0.0
            self._span(yy, (x + inset) * SS, (x + w - inset) * SS - 1, color)

    def poly(self, pts, color):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if (y1 <= yy < y2) or (y2 <= yy < y1):
                    nodes.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(yy, nodes[i], nodes[i + 1], color)

    def line(self, x1, y1, x2, y2, width, color):
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * width / 2, dx / length * width / 2
        self.poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                   (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], color)
        self.ellipse(x1, y1, width / 2, width / 2, color)
        self.ellipse(x2, y2, width / 2, width / 2, color)

    def polyline(self, pts, width, color):
        for a, b in zip(pts, pts[1:]):
            self.line(a[0], a[1], b[0], b[1], width, color)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color):
        steps = max(8, int(abs(a1 - a0) / 6))
        pts = []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.polyline(pts, width, color)

    # -- outlined shapes: ink silhouette first, fill inset on top -----------
    def o_ellipse(self, cx, cy, rx, ry, color, ow=6):
        self.ellipse(cx, cy, rx + ow / 2, ry + ow / 2, INK)
        self.ellipse(cx, cy, rx - ow / 2, ry - ow / 2, color)

    def o_rrect(self, x, y, w, h, r, color, ow=6):
        self.rrect(x - ow / 2, y - ow / 2, w + ow, h + ow, r + ow / 2, INK)
        self.rrect(x + ow / 2, y + ow / 2, w - ow, h - ow, max(2, r - ow / 2), color)

    def o_poly(self, pts, color, ow=6):
        # cheap outline: stamp ink discs along every edge, then fill
        for a, b in zip(pts, pts[1:] + pts[:1]):
            self.line(a[0], a[1], b[0], b[1], ow, INK)
        self.poly(pts, color)

    def downsample(self):
        """Box-average SS x SS blocks down to W x H RGB bytes."""
        out = bytearray(W * H * 3)
        src, sw = self.px, self.w
        for y in range(H):
            r0 = (2 * y) * sw * 3
            r1 = (2 * y + 1) * sw * 3
            o = y * W * 3
            for x in range(W):
                i0 = r0 + 6 * x
                i1 = r1 + 6 * x
                out[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
                out[o + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4]) >> 2
                out[o + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5]) >> 2
                o += 3
        return bytes(out)


# --------------------------------------------------------------------- fluff
def fluff(cv, cx, cy, r, rng, outline=True):
    """One puff of cushion stuffing: shaded rim, white lobes, soft underside."""
    lobes = []
    n = rng.randint(5, 7)
    for i in range(n):
        a = 2 * math.pi * i / n + rng.uniform(-0.3, 0.3)
        d = r * rng.uniform(0.35, 0.62)
        lobes.append((cx + d * math.cos(a), cy + d * math.sin(a) * 0.78,
                      r * rng.uniform(0.42, 0.6)))
    if outline:
        for x, y, rr in lobes:
            cv.ellipse(x, y + r * 0.10, rr + 3, rr * 0.82 + 3, FLUFF_SHADE)
    for x, y, rr in lobes:
        cv.ellipse(x, y, rr, rr * 0.82, FLUFF)
    cv.ellipse(cx, cy - r * 0.08, r * 0.55, r * 0.42, FLUFF)


def fluff_pile(cv, cx, cy, spread, r, rng, count):
    for _ in range(count):
        x = cx + rng.uniform(-spread, spread)
        y = cy + rng.uniform(-r * 0.5, r * 0.7) - abs(x - cx) * 0.10
        fluff(cv, x, y, r * rng.uniform(0.6, 1.15), rng)


# ---------------------------------------------------------------------- text
FONT = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "C": [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "G": [".####", "#....", "#....", "#.###", "#...#", "#...#", ".###."],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": [".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "N": ["#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "W": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"],
    ".": [".....", ".....", ".....", ".....", ".....", ".##..", ".##.."],
    " ": ["....."] * 7,
}


def draw_text(cv, text, cx, y, scale, color):
    width = len(text) * 6 * scale - scale
    x = cx - width / 2
    for ch in text:
        glyph = FONT[ch]
        for row, line in enumerate(glyph):
            for col, bit in enumerate(line):
                if bit == "#":
                    cv.rrect(x + col * scale - scale * 0.14, y + row * scale,
                             scale * 1.28, scale, scale * 0.4, color)
        x += 6 * scale


# --------------------------------------------------------------------- scene
def draw_room(cv, rng):
    cv.fill(WALL)
    for x in range(0, W, 128):                      # wallpaper bands
        cv.rect(x, 0, 64, 716, WALL_BAND)
    cv.rect(0, 700, W, 26, CREAM)                   # skirting board
    cv.line(0, 700, W, 700, 5, INK)
    cv.rect(0, 726, W, H - 726, FLOOR)              # floor
    for y in range(766, H, 58):
        cv.line(0, y, W, y, 4, FLOOR_DARK)
    for x, y in [(180, 726), (520, 784), (830, 726), (330, 842), (700, 900)]:
        cv.line(x, y, x, y + 58, 4, FLOOR_DARK)
    cv.o_ellipse(512, 918, 430, 92, RUG, ow=6)      # rug
    cv.ellipse(512, 918, 352, 68, RUG_IN)
    cv.ellipse(512, 918, 262, 46, RUG)

    # crooked picture frame, knocked askew by the blast
    cx, cy, ang = 152, 196, math.radians(-11)
    def rot(x, y):
        return (cx + x * math.cos(ang) - y * math.sin(ang),
                cy + x * math.sin(ang) + y * math.cos(ang))
    frame = [rot(-96, -72), rot(96, -72), rot(96, 72), rot(-96, 72)]
    cv.o_poly(frame, (146, 96, 56), ow=7)
    inner = [rot(-78, -54), rot(78, -54), rot(78, 54), rot(-78, 54)]
    cv.poly(inner, (168, 216, 232))
    hill = [rot(-78, 54), rot(-30, 6), rot(14, 34), rot(48, 2), rot(78, 30),
            rot(78, 54)]
    cv.poly(hill, (110, 178, 110))
    sx, sy = rot(46, -30)
    cv.ellipse(sx, sy, 17, 17, (250, 200, 70))
    cv.ellipse(cx, cy - 96, 7, 7, INK)              # nail it hangs from


def draw_sofa(cv, rng):
    cv.ellipse(512, 838, 452, 44, (120, 70, 44))    # ground shadow
    for x in (168, 812):                            # legs
        cv.o_rrect(x, 786, 34, 58, 8, (110, 68, 40), ow=5)
    cv.o_rrect(104, 338, 816, 372, 58, SOFA, ow=8)  # backrest
    cv.o_rrect(150, 382, 300, 218, 42, SOFA_LIGHT, ow=5)   # back cushions
    cv.o_rrect(574, 382, 300, 218, 42, SOFA_LIGHT, ow=5)
    for cx in (300, 724):                           # tufting buttons
        for cy in (452, 528):
            cv.ellipse(cx, cy, 9, 9, SOFA_DARK)
    cv.o_rrect(140, 648, 744, 152, 34, SOFA_DARK, ow=8)    # seat base
    cv.o_rrect(234, 566, 196, 104, 30, SOFA_LIGHT, ow=6)   # intact cushions
    cv.o_rrect(594, 566, 196, 104, 30, SOFA_LIGHT, ow=6)
    cv.line(250, 644, 414, 644, 5, SOFA_DARK)
    cv.line(610, 644, 774, 644, 5, SOFA_DARK)
    for x in (36, 778):                             # arms
        cv.o_rrect(x, 506, 210, 302, 68, SOFA, ow=8)
        cv.o_rrect(x + 14, 494, 182, 62, 30, SOFA_LIGHT, ow=6)  # armrest pad
        cv.line(x + 34, 528, x + 176, 528, 5, SOFA_DARK)
        cv.arc(x + 105, 672, 72, 122, -64, 244, 5, SOFA_DARK)


def draw_explosion(cv, rng):
    """The centre cushion, well and truly burst, behind the dog."""
    # radiating shock lines
    for a_deg, r0, r1 in [(-155, 210, 268), (-118, 230, 292), (-72, 238, 300),
                          (-28, 224, 282), (18, 206, 258), (152, 196, 246)]:
        a = math.radians(a_deg)
        cv.line(512 + r0 * math.cos(a), 618 + r0 * 0.62 * math.sin(a),
                512 + r1 * math.cos(a), 618 + r1 * 0.62 * math.sin(a), 7, INK)
    # dark torn cavity
    cavity = [(408, 566), (452, 596), (430, 634), (472, 656), (448, 700),
              (512, 716), (578, 700), (552, 654), (596, 632), (572, 594),
              (618, 564), (560, 540), (512, 562), (462, 540)]
    cv.o_poly(cavity, SOFA_DEEP, ow=6)
    # fabric flaps peeled outward, jagged torn edges
    left_flap = [(424, 560), (352, 528), (386, 584), (330, 600), (392, 636),
                 (348, 684), (430, 692), (452, 620)]
    right_flap = [(600, 560), (674, 526), (640, 584), (698, 602), (636, 638),
                  (680, 686), (596, 694), (574, 620)]
    cv.o_poly(left_flap, SOFA, ow=6)
    cv.o_poly(right_flap, SOFA, ow=6)
    # cream stitching along the torn seams
    for pts in ([(386, 584), (392, 636)], [(640, 584), (636, 638)]):
        (x1, y1), (x2, y2) = pts
        for t in [i / 6 for i in range(7)]:
            x, y = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
            cv.line(x - 7, y, x + 7, y, 4, CREAM)
    # a coil spring escaping stage left
    spring = [(262, 484), (238, 452), (270, 428), (242, 400), (272, 374)]
    cv.polyline(spring, 7, (120, 128, 142))
    cv.polyline(spring, 3, (196, 204, 218))
    # the burst itself: a ring of fluff around where the dog will sit,
    # piled high enough to erupt past his shoulders on both sides
    fluff_pile(cv, 512, 640, 210, 62, rng, 16)
    fluff(cv, 330, 552, 56, rng)
    fluff(cv, 698, 548, 58, rng)
    fluff(cv, 322, 462, 44, rng)
    fluff(cv, 706, 458, 46, rng)
    fluff(cv, 356, 486, 52, rng)
    fluff(cv, 672, 482, 54, rng)
    fluff(cv, 300, 610, 48, rng)
    fluff(cv, 728, 606, 50, rng)


def draw_dog(cv, rng):
    # tail, curled up behind, fluff stuck to the tip
    cv.polyline([(600, 706), (688, 718), (750, 690), (762, 644)], 60, INK)
    cv.polyline([(600, 706), (688, 718), (750, 690), (762, 644)], 46, GOLD)
    cv.polyline([(688, 710), (746, 682), (758, 648)], 26, GOLD_LIGHT)
    for fx, fy in [(676, 730), (712, 722), (742, 706)]:
        cv.line(fx, fy, fx + 6, fy + 20, 6, GOLD_DARK)
    fluff(cv, 764, 632, 30, rng)

    # haunches and body, sitting bolt upright and proud
    cv.o_ellipse(416, 664, 98, 92, GOLD, ow=7)
    cv.o_ellipse(608, 664, 98, 92, GOLD, ow=7)
    cv.o_ellipse(512, 566, 130, 168, GOLD, ow=7)
    cv.ellipse(512, 604, 84, 128, CREAM)            # chest / belly
    chest = [(452, 452), (478, 496), (500, 462), (524, 500), (548, 462),
             (572, 496), (580, 448), (512, 424)]
    cv.poly(chest, CREAM)                           # chest ruff zigzag
    # front legs planted straight, paws together like a statue
    cv.o_rrect(444, 596, 54, 158, 24, GOLD, ow=6)
    cv.o_rrect(526, 596, 54, 158, 24, GOLD, ow=6)
    cv.line(486, 620, 486, 736, 6, GOLD_DARK)       # leg shading
    cv.line(568, 620, 568, 736, 6, GOLD_DARK)
    cv.o_ellipse(471, 758, 50, 27, CREAM, ow=6)
    cv.o_ellipse(553, 758, 50, 27, CREAM, ow=6)
    # hind paws splayed either side
    cv.o_ellipse(372, 750, 64, 29, GOLD_LIGHT, ow=6)
    cv.o_ellipse(652, 750, 64, 29, GOLD_LIGHT, ow=6)
    for px in (448, 471, 494, 530, 553, 576):       # toe lines
        cv.line(px, 742, px, 762, 4, GOLD_DARK)
    for px in (344, 372, 400, 624, 652, 680):
        cv.line(px, 736, px, 756, 4, GOLD_DARK)

    # ears: long, floppy, darker gold
    cv.o_ellipse(382, 368, 60, 122, GOLD_DARK, ow=7)
    cv.o_ellipse(642, 368, 60, 122, GOLD_DARK, ow=7)
    cv.ellipse(388, 392, 32, 84, GOLD)
    cv.ellipse(636, 392, 32, 84, GOLD)

    # head
    cv.o_ellipse(512, 336, 150, 134, GOLD, ow=8)
    cv.ellipse(512, 286, 104, 66, GOLD_LIGHT)       # forehead sheen
    for side in (-1, 1):                            # cheek fluff spikes
        base_x = 512 + side * 128
        spikes = [(base_x, 364), (base_x + side * 24, 396),
                  (base_x - side * 6, 402), (base_x + side * 18, 436),
                  (base_x - side * 14, 428), (512 + side * 94, 448),
                  (512 + side * 98, 384)]
        cv.poly(spikes, GOLD_LIGHT)

    # collar with a tag, because he is a good boy, obviously
    cv.arc(512, 430, 104, 62, 18, 162, 26, RED)
    cv.o_ellipse(512, 502, 17, 17, (250, 200, 70), ow=4)
    cv.ellipse(512, 502, 6, 6, GOLD_DARK)

    # muzzle, nose, and the flattest innocent mouth in the world
    cv.o_ellipse(512, 410, 84, 60, CREAM, ow=6)
    cv.o_ellipse(512, 380, 36, 25, INK, ow=4)
    cv.ellipse(500, 371, 11, 7, (120, 116, 140))
    cv.line(512, 402, 512, 428, 6, INK)
    cv.polyline([(512, 428), (486, 442), (458, 438)], 6, INK)   # smirk left
    cv.polyline([(512, 428), (540, 444), (566, 436)], 6, INK)   # smirk right
    cv.ellipse(416, 408, 26, 15, PINK)              # blush
    cv.ellipse(608, 408, 26, 15, PINK)

    # eyes: heavy-lidded side-eye, pupils slid hard to the left
    for ex in (454, 570):
        cv.o_ellipse(ex, 330, 31, 24, WHITE, ow=5)
        cv.ellipse(ex - 14, 336, 11, 12, INK)       # pupil, looking away
        cv.ellipse(ex - 18, 331, 4, 4, WHITE)
        cv.ellipse(ex, 310, 34, 20, GOLD)           # heavy upper lid
        cv.arc(ex, 318, 33, 24, 195, 345, 6, INK)   # lid line
    # raised, butter-wouldn't-melt eyebrows; the left one protests harder
    cv.arc(452, 274, 36, 22, 195, 335, 9, GOLD_DARK)
    cv.arc(572, 286, 34, 19, 212, 338, 8, GOLD_DARK)

    # evidence worn as accessories
    fluff(cv, 424, 224, 30, rng)                    # fluff hat
    fluff(cv, 650, 452, 26, rng)                    # on the ear
    fluff(cv, 560, 392, 15, rng)                    # on the cheek
    # and a tuft of stuffing still hanging from the corner of his mouth
    fluff(cv, 572, 452, 17, rng)
    cv.polyline([(560, 440), (574, 458), (566, 478)], 5, FLUFF_SHADE)


def draw_torn_front(cv, rng):
    """The crater rim of the burst cushion, in front of the dog's base:
    jagged torn fabric he is sitting inside, paws planted over the edge."""
    rim = [(292, 726), (330, 696), (368, 724), (406, 694), (444, 722),
           (482, 696), (520, 724), (558, 694), (596, 722), (634, 696),
           (672, 724), (710, 698), (734, 726), (726, 774), (640, 790),
           (512, 796), (384, 790), (300, 774)]
    cv.o_poly(rim, SOFA, ow=7)
    cv.arc(512, 716, 196, 62, 24, 156, 6, SOFA_DEEP)   # inner shadow
    for x in range(330, 712, 38):                       # snapped stitches
        cv.line(x - 8, 748, x + 8, 748, 5, CREAM)
    # paws planted proudly over the torn edge
    cv.o_ellipse(372, 758, 62, 28, GOLD_LIGHT, ow=6)
    cv.o_ellipse(652, 758, 62, 28, GOLD_LIGHT, ow=6)
    cv.o_ellipse(471, 766, 50, 27, CREAM, ow=6)
    cv.o_ellipse(553, 766, 50, 27, CREAM, ow=6)
    for px in (344, 372, 400, 624, 652, 680):
        cv.line(px, 744, px, 764, 4, GOLD_DARK)
    for px in (448, 471, 494, 530, 553, 576):
        cv.line(px, 752, px, 772, 4, GOLD_DARK)
    fluff(cv, 330, 724, 40, rng)                        # stuffing spilling out
    fluff(cv, 694, 720, 42, rng)
    fluff(cv, 512, 800, 36, rng)


def draw_scatter(cv, rng):
    """Fluff absolutely everywhere else, plus one flying fabric scrap."""
    airborne = [(120, 356, 30), (206, 300, 22), (884, 330, 34), (936, 452, 26),
                (96, 560, 28), (928, 640, 30), (268, 168, 20), (788, 216, 22),
                (168, 700, 24), (858, 756, 26)]
    for x, y, r in airborne:
        fluff(cv, x, y, r, rng)
    for _ in range(46):                             # drifting motes
        x = rng.uniform(40, 984)
        y = rng.uniform(120, 900)
        if 360 < x < 664 and 190 < y < 780:
            continue                                # keep the dog readable
        r = rng.uniform(4, 10)
        cv.ellipse(x, y, r, r * 0.8, FLUFF)
    fluff_pile(cv, 250, 824, 150, 40, rng, 7)       # floor drifts
    fluff_pile(cv, 790, 830, 150, 40, rng, 7)
    fluff_pile(cv, 512, 884, 240, 34, rng, 6)
    # paw prints pressed into the drift, leading away from the scene
    for px, py, flip in [(356, 906, 1), (452, 934, -1), (556, 908, 1),
                         (656, 936, -1)]:
        cv.ellipse(px, py, 17, 12, FLUFF_SHADE)
        for tx in (-16, 0, 16):
            cv.ellipse(px + tx, py - 17, 7, 9, FLUFF_SHADE)
    fluff(cv, 146, 462, 34, rng)                    # on the sofa arms
    fluff(cv, 878, 458, 36, rng)
    scrap = [(842, 262), (892, 238), (884, 282), (916, 300), (862, 316),
             (848, 292)]
    cv.o_poly(scrap, SOFA, ow=5)                    # torn fabric, mid-flight
    cv.line(862, 276, 888, 268, 4, CREAM)


def draw_bubble(cv):
    # tail lands beside the muzzle, not through the cheek
    tail = [(668, 176), (724, 176), (614, 424)]
    cv.o_poly(tail, WHITE, ow=6)
    cv.o_rrect(322, 34, 648, 156, 62, WHITE, ow=7)
    draw_text(cv, "IT WAS LIKE THAT", 646, 60, 6.15, INK)
    draw_text(cv, "WHEN I GOT HERE.", 646, 120, 6.15, INK)


def render():
    rng = random.Random(20261215)
    cv = Canvas(W, H)
    draw_room(cv, rng)
    draw_sofa(cv, rng)
    draw_explosion(cv, rng)
    draw_dog(cv, rng)
    draw_torn_front(cv, rng)
    # foreground drift spilling over the seat edge, in front of the paws
    fluff_pile(cv, 512, 818, 180, 30, rng, 6)
    draw_scatter(cv, rng)
    draw_bubble(cv)
    return cv.downsample()


def write_png(path, rgb):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))
    raw = b"".join(b"\x00" + rgb[y * W * 3:(y + 1) * W * 3] for y in range(H))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    out = os.environ.get("ENTRY_OUTPUT")
    if not out:
        folder = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
        out = os.path.join(folder, "entry.png")
    try:
        size = write_png(out, render())
    except OSError:
        os.makedirs("out", exist_ok=True)
        out = os.path.join("out", "entry.png")
        size = write_png(out, render())
    print(f"wrote {out} ({size} bytes)")


if __name__ == "__main__":
    main()

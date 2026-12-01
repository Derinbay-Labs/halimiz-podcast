#!/usr/bin/env python3
"""Draws the 12 original reel icons (ADR 0002) as 128 px white alpha-mask PNGs.

Run `python assets/reel/icons/make_icons.py` to regenerate. The renderer tints the masks at
render time; CI never runs this script. Pure strokes on a 24-unit grid, no third-party art.
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent
SIZE, SS, STROKE = 128, 4, 1.8          # output px, supersampling, stroke width in grid units
K = SIZE * SS / 24.0


def arc(cx, cy, rx, ry, a0, a1, n=24):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def bez(p0, p1, p2, n=12):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]) for t in (i / n for i in range(n + 1))]


def rrect(x0, y0, x1, y1, r):
    return (arc(x1 - r, y0 + r, r, r, -90, 0, 6) + arc(x1 - r, y1 - r, r, r, 0, 90, 6)
            + arc(x0 + r, y1 - r, r, r, 90, 180, 6) + arc(x0 + r, y0 + r, r, r, 180, 270, 6))


class Pen:
    def __init__(self):
        self.im = Image.new("L", (SIZE * SS, SIZE * SS), 0)
        self.d = ImageDraw.Draw(self.im)
        self.w = STROKE * K

    def line(self, pts, closed=False):
        pts = [(x * K, y * K) for x, y in pts] + ([(pts[0][0] * K, pts[0][1] * K)] if closed else [])
        self.d.line(pts, fill=255, width=round(self.w), joint="curve")
        for x, y in (pts[0], pts[-1]) if not closed else pts:
            r = self.w / 2
            self.d.ellipse([x - r, y - r, x + r, y + r], fill=255)

    def dot(self, x, y, r):
        self.d.ellipse([(x - r) * K, (y - r) * K, (x + r) * K, (y + r) * K], fill=255)

    def save(self, name):
        mask = self.im.resize((SIZE, SIZE), Image.LANCZOS)
        icon = Image.new("RGBA", (SIZE, SIZE), (255, 255, 255, 0))
        icon.putalpha(mask)
        icon.save(OUT / f"{name}.png", "PNG")


def circle(p, cx, cy, r):
    p.line(arc(cx, cy, r, r, 0, 360, 48), closed=True)


def pause(p):
    circle(p, 12, 12, 9.5)
    p.line([(9.5, 8), (9.5, 16)])
    p.line([(14.5, 8), (14.5, 16)])


def shield(p):
    p.line([(12, 2.5), (19.5, 5.5), (19.5, 11)] + bez((19.5, 11), (19.5, 17), (12, 21.5))[1:]
           + bez((12, 21.5), (4.5, 17), (4.5, 11))[1:] + [(4.5, 5.5)], closed=True)
    p.line([(8.8, 12), (11, 14.2), (15.4, 9.8)])


def scales(p):
    p.line([(12, 3.5), (12, 20.5)])
    p.line([(7, 20.5), (17, 20.5)])
    p.line([(4.5, 7), (19.5, 7)])
    p.line([(4.5, 7), (2, 13), (7, 13)], closed=True)
    p.line([(19.5, 7), (17, 13), (22, 13)], closed=True)


def users(p):
    circle(p, 9, 8, 3.2)
    p.line([(3, 19.5)] + bez((3, 19.5), (3, 14), (9, 14), 6)[1:] + bez((9, 14), (15, 14), (15, 19.5), 6)[1:])
    circle(p, 17, 9, 2.4)
    p.line(bez((16.5, 14.2), (21, 14.4), (21, 19), 8))


def chip(p):
    p.line(rrect(6.5, 6.5, 17.5, 17.5, 2), closed=True)
    p.line(rrect(9.5, 9.5, 14.5, 14.5, 1), closed=True)
    for v in (9.5, 14.5):
        p.line([(v, 2.5), (v, 6.5)])
        p.line([(v, 17.5), (v, 21.5)])
        p.line([(2.5, v), (6.5, v)])
        p.line([(17.5, v), (21.5, v)])


def clock(p):
    circle(p, 12, 12, 9.5)
    p.line([(12, 6.5), (12, 12), (15.8, 14.2)])


def chart_up(p):
    p.line([(3, 3.5), (3, 20.5), (21, 20.5)])
    p.line([(6.5, 16), (11, 11), (14, 14), (20, 6.5)])
    p.line([(15, 6.5), (20, 6.5), (20, 11.5)])


def chart_down(p):
    p.line([(3, 3.5), (3, 20.5), (21, 20.5)])
    p.line([(6.5, 7), (11, 12), (14, 9), (20, 16.5)])
    p.line([(15, 16.5), (20, 16.5), (20, 11.5)])


def money(p):
    p.line(rrect(2.5, 6, 21.5, 18, 2.2), closed=True)
    circle(p, 12, 12, 3)
    p.dot(6, 12, 0.7)
    p.dot(18, 12, 0.7)


def lock(p):
    p.line(rrect(5.5, 10.5, 18.5, 21, 2.2), closed=True)
    p.line([(8, 10.5), (8, 8)] + arc(12, 8, 4, 4, 180, 360, 14)[1:] + [(16, 10.5)])
    p.dot(12, 15, 1.1)
    p.line([(12, 15), (12, 17.5)])


def globe(p):
    circle(p, 12, 12, 9.5)
    p.line(arc(12, 12, 4.2, 9.5, 0, 360, 36), closed=True)
    p.line([(2.5, 12), (21.5, 12)])
    p.line([(4, 7.5), (20, 7.5)])
    p.line([(4, 16.5), (20, 16.5)])


def rocket(p):
    p.line([(12, 2.5)] + bez((12, 2.5), (17, 6), (16, 12), 8)[1:] + [(16, 16.5), (8, 16.5), (8, 12)]
           + bez((8, 12), (7, 6), (12, 2.5), 8)[1:], closed=True)
    circle(p, 12, 9.5, 1.7)
    p.line([(8, 13), (4.5, 17), (8, 16.5)])
    p.line([(16, 13), (19.5, 17), (16, 16.5)])
    p.line([(12, 19), (12, 22)])


ICONS = [pause, shield, scales, users, chip, clock, chart_up, chart_down, money, lock, globe, rocket]
NAMES = ["pause", "shield", "scales", "users", "chip", "clock", "chart-up", "chart-down", "money", "lock",
         "globe", "rocket"]

if __name__ == "__main__":
    for name, fn in zip(NAMES, ICONS):
        pen = Pen()
        fn(pen)
        pen.save(name)
        print("wrote", name)

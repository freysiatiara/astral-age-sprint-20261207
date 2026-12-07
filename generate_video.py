#!/usr/bin/env python3
"""Astral Age Sprint — pilot for an 80s New Age space magic fantasy series.

Renders 8 original scenes (1080x1920) with PIL/numpy, animates each with a
slow ffmpeg zoompan drift, crossfades them into a 60s vertical video, and
mixes an original synthesized synth-pad soundtrack (layered detuned sines,
slow chord changes, echo). Fully deterministic: fixed seeds throughout.

Usage: python3 generate_video.py   (run from the repo root; writes video.mp4)
"""
import math
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 1080, 1920
FPS = 30
SCENE_DUR = 8.2          # seconds per scene before crossfade
XFADE = 0.8              # crossfade seconds between scenes
N_SCENES = 8
TOTAL = N_SCENES * SCENE_DUR - (N_SCENES - 1) * XFADE   # 60.0 s
HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, ".build")
os.makedirs(BUILD, exist_ok=True)


# ---------------------------------------------------------------- helpers
def vgrad(top, mid, bottom, h=H, w=W):
    """Vertical three-stop gradient as an RGB image."""
    t = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    top_a = np.array(top, dtype=np.float32)
    mid_a = np.array(mid, dtype=np.float32)
    bot_a = np.array(bottom, dtype=np.float32)
    upper = top_a + (mid_a - top_a) * np.clip(t * 2.0, 0, 1)
    lower = mid_a + (bot_a - mid_a) * np.clip(t * 2.0 - 1.0, 0, 1)
    arr = np.where(t < 0.5, upper, lower)
    arr = np.repeat(arr, w, axis=1)
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def glow_spot(img, cx, cy, r, color, alpha=160, blur=None):
    """Soft radial glow: a blurred coloured disc composited additively."""
    layer = Image.new("RGB", img.size, (0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
    layer = layer.filter(ImageFilter.GaussianBlur(blur or r * 0.55))
    return Image.blend(img, Image.fromarray(
        np.clip(np.asarray(img, dtype=np.int16) +
                np.asarray(layer, dtype=np.int16) * (alpha / 255.0),
                0, 255).astype(np.uint8)), 1.0)


def nebula(img, rng, blobs, palette, blur=180):
    """Soft drifting nebula clouds: blurred coloured ellipses on a layer."""
    layer = Image.new("RGB", img.size, (0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(blobs):
        cx = rng.integers(-100, W + 100)
        cy = rng.integers(0, H)
        rx = rng.integers(180, 520)
        ry = rng.integers(120, 380)
        col = palette[rng.integers(0, len(palette))]
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=tuple(int(c) for c in col))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    arr = np.clip(np.asarray(img, dtype=np.float32) +
                  np.asarray(layer, dtype=np.float32) * 0.55, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def stars(img, rng, n=420, ymin=0, ymax=None, bright=1.0):
    """Twinkling starfield: points of varied size/brightness, some glowing."""
    ymax = ymax or H
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(n):
        x = rng.integers(0, W)
        y = rng.integers(ymin, ymax)
        b = float(rng.uniform(0.35, 1.0)) * bright
        r = float(rng.choice([1, 1, 1, 2, 2, 3]))
        col = (255, 255, 255, int(255 * b))
        if rng.random() < 0.12:  # a few coloured stars
            col = tuple(int(c) for c in rng.choice(
                [(255, 200, 160, int(255 * b)), (170, 220, 255, int(255 * b)),
                 (255, 170, 230, int(255 * b))]))
        d.ellipse([x - r, y - r, x + r, y + r], fill=col)
        if r >= 2 and rng.random() < 0.5:  # cross sparkle
            d.line([x - r * 3, y, x + r * 3, y], fill=col, width=1)
            d.line([x, y - r * 3, x, y + r * 3], fill=col, width=1)
    layer = layer.filter(ImageFilter.GaussianBlur(0.6))
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    return out.convert("RGB")


def synthwave_sun(img, cx, cy, r, top_col, bot_col, stripes=7):
    """Classic striped synthwave sun with glow."""
    img = glow_spot(img, cx, cy, int(r * 1.35), top_col, alpha=110)
    sun = Image.new("RGB", img.size, (0, 0, 0))
    d = ImageDraw.Draw(sun)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255))
    arr = np.asarray(sun, dtype=np.float32)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    grad = np.zeros((H, W, 3), dtype=np.float32)
    for c in range(3):
        grad[:, :, c] = top_col[c] + (bot_col[c] - top_col[c]) * yy
    mask = (arr[:, :, 0] > 0).astype(np.float32)
    sun_arr = grad * mask[:, :, None]
    # horizontal stripe gaps, widening toward the bottom half
    y0 = cy
    gap = 2.0
    for s in range(stripes):
        gy = int(y0 + s * (r / stripes) * 1.15)
        gh = int(gap)
        if 0 <= gy < H:
            sun_arr[max(0, gy):gy + gh, :, :] = 0
        gap *= 1.45
    sun = Image.fromarray(np.clip(sun_arr, 0, 255).astype(np.uint8), "RGB")
    out = Image.fromarray(np.clip(np.asarray(img, dtype=np.float32) +
                                  np.asarray(sun, dtype=np.float32), 0, 255)
                          .astype(np.uint8), "RGB")
    return out


def chrome_pyramid(img, apex, base_y, half_w, top_col, bot_col, edge_col):
    """A faceted chrome pyramid: vertical gradient clipped to a triangle."""
    x0, y0 = apex
    tri = [(x0, y0), (x0 - half_w, base_y), (x0 + half_w, base_y)]
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).polygon(tri, fill=255)
    grad = np.zeros((H, W, 3), dtype=np.float32)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    for c in range(3):
        grad[:, :, c] = top_col[c] + (bot_col[c] - top_col[c]) * yy
    # facet: left face darker, right face brighter, centre ridge highlight
    xx = np.linspace(-1, 1, W, dtype=np.float32)[None, :]
    facet = 1.0 + 0.35 * xx
    grad = grad * facet[:, :, None]
    m = (np.asarray(mask, dtype=np.float32) / 255.0)[:, :, None]
    out = np.asarray(img, dtype=np.float32) * (1 - m) + grad * m
    out = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(out)
    d.line(tri + [tri[0]], fill=edge_col, width=3)
    d.line([(x0, y0), (x0, base_y)], fill=edge_col, width=2)
    return out


def sigil(img, cx, cy, r, color, rng, spokes=12, glow=90):
    """Glowing magic sigil: concentric rings, radial spokes, rune ticks."""
    img = glow_spot(img, cx, cy, int(r * 1.25), color, alpha=glow)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    col = color + (235,)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=4)
    d.ellipse([cx - r * 0.72, cy - r * 0.72, cx + r * 0.72, cy + r * 0.72],
              outline=col, width=3)
    d.ellipse([cx - r * 0.18, cy - r * 0.18, cx + r * 0.18, cy + r * 0.18],
              outline=col, width=3)
    for k in range(spokes):
        a = 2 * math.pi * k / spokes
        x1 = cx + r * 0.72 * math.cos(a)
        y1 = cy + r * 0.72 * math.sin(a)
        x2 = cx + r * math.cos(a)
        y2 = cy + r * math.sin(a)
        d.line([x1, y1, x2, y2], fill=col, width=3)
    for k in range(spokes):  # rune ticks on the outer ring
        a = 2 * math.pi * (k + 0.5) / spokes
        x = cx + r * 0.86 * math.cos(a)
        y = cy + r * 0.86 * math.sin(a)
        s = 10
        d.line([x - s, y, x + s, y], fill=col, width=3)
        d.line([x, y - s, x, y + s], fill=col, width=3)
    layer = layer.filter(ImageFilter.GaussianBlur(0.8))
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    return out.convert("RGB")


def aurora(img, rng, y_base, amp, colors, n_bands=3):
    """Translucent wavy aurora bands across the sky."""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for b in range(n_bands):
        col = colors[b % len(colors)]
        pts = []
        phase = rng.uniform(0, 6.28)
        for x in range(-20, W + 21, 20):
            y = y_base + b * 130 + amp * math.sin(x / 260.0 + phase) \
                + 40 * math.sin(x / 90.0 + phase * 2)
            pts.append((x, y))
        d.line(pts, fill=col + (70,), width=90, joint="curve")
        d.line(pts, fill=col + (110,), width=34, joint="curve")
    layer = layer.filter(ImageFilter.GaussianBlur(26))
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    return out.convert("RGB")


def ground(img, y_top, top_col, bot_col):
    """Reflective ground plane from y_top down, with a horizon glow line."""
    grad = vgrad(top_col, top_col, bot_col)
    mask = Image.new("L", img.size, 0)
    d = ImageDraw.Draw(mask)
    d.rectangle([0, y_top, W, H], fill=255)
    m = np.asarray(mask, dtype=np.float32) / 255.0
    out = (np.asarray(img, dtype=np.float32) * (1 - m[:, :, None]) +
           np.asarray(grad, dtype=np.float32) * m[:, :, None])
    out = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(out)
    d.line([0, y_top, W, y_top], fill=(255, 220, 255), width=3)
    return out


def traveller(img, x, y, scale=1.0, rim=(140, 220, 255), orb=(120, 240, 255)):
    """Original hooded traveller silhouette: cloak, hood, glowing sigil orb.

    (x, y) is the figure's centre at ground level; scale scales the figure.
    """
    s = scale
    body = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(body)
    # rim light: same silhouette shifted a few px, in rim colour
    ox, oy = int(5 * s), int(-3 * s)
    cloak = [(x - 95 * s + ox, y + oy), (x - 62 * s + ox, y - 330 * s + oy),
             (x - 30 * s + ox, y - 430 * s + oy), (x + 30 * s + ox, y - 430 * s + oy),
             (x + 62 * s + ox, y - 330 * s + oy), (x + 95 * s + ox, y + oy)]
    d.polygon(cloak, fill=rim + (255,))
    d.ellipse([x - 52 * s + ox, y - 500 * s + oy, x + 52 * s + ox,
               y - 396 * s + oy], fill=rim + (255,))
    # dark silhouette on top
    cloak = [(x - 95 * s, y), (x - 62 * s, y - 330 * s),
             (x - 30 * s, y - 430 * s), (x + 30 * s, y - 430 * s),
             (x + 62 * s, y - 330 * s), (x + 95 * s, y)]
    d.polygon(cloak, fill=(8, 6, 18, 255))
    d.ellipse([x - 52 * s, y - 500 * s, x + 52 * s, y - 396 * s],
              fill=(8, 6, 18, 255))
    # hood shadow opening
    d.ellipse([x - 26 * s, y - 478 * s, x + 26 * s, y - 420 * s],
              fill=(2, 2, 8, 255))
    # raised arm holding the orb (to the right of the figure)
    d.line([x + 30 * s, y - 380 * s, x + 118 * s, y - 470 * s],
           fill=(8, 6, 18, 255), width=int(26 * s))
    d.line([x + 30 * s, y - 380 * s, x + 118 * s, y - 470 * s],
           fill=rim + (160,), width=3)
    body = body.filter(ImageFilter.GaussianBlur(0.7))
    out = img.convert("RGBA")
    out.alpha_composite(body)
    out = out.convert("RGB")
    # glowing sigil orb in the raised hand
    oxp, oyp = x + 128 * s, y - 482 * s
    out = glow_spot(out, int(oxp), int(oyp), int(64 * s), orb, alpha=200)
    out = sigil(out, int(oxp), int(oyp), int(30 * s), orb,
                np.random.default_rng(7), spokes=8, glow=60)
    return out


# ------------------------------------------------------------------- scenes
def scene_0(rng):
    """Opening: the hooded traveller on a chrome dune under a violet
    nebula sky, striped synthwave sun low on the horizon, orb glowing."""
    img = vgrad((10, 4, 40), (58, 16, 96), (140, 40, 110))
    img = nebula(img, rng, 9, [(90, 30, 160), (160, 50, 140), (40, 20, 110)])
    img = stars(img, rng, 520, ymax=1250)
    img = synthwave_sun(img, 540, 1180, 300, (255, 214, 120), (255, 80, 170))
    img = ground(img, 1330, (46, 18, 74), (12, 4, 26))
    img = chrome_pyramid(img, (180, 1290), 1560, 150, (200, 180, 255), (60, 30, 90), (230, 200, 255))
    img = chrome_pyramid(img, (920, 1300), 1600, 190, (210, 190, 255), (70, 34, 96), (235, 205, 255))
    img = traveller(img, 540, 1560, scale=1.05, rim=(150, 225, 255), orb=(120, 240, 255))
    img = sigil(img, 150, 300, 90, (170, 140, 255), rng, spokes=12, glow=70)
    return img


def scene_1(rng):
    """Teal aurora sky: floating chrome rings and a glowing sigil above a
    mirror lake, stars reflected."""
    img = vgrad((2, 24, 34), (6, 60, 70), (16, 90, 96))
    img = nebula(img, rng, 7, [(20, 90, 110), (10, 60, 90), (40, 120, 110)])
    img = stars(img, rng, 480, ymax=1100)
    img = aurora(img, rng, 420, 90, [(60, 255, 210), (40, 200, 255), (120, 255, 190)])
    # floating chrome rings
    for (cx, cy, r) in [(300, 700, 150), (760, 520, 110), (880, 900, 70)]:
        img = glow_spot(img, cx, cy, r + 40, (90, 240, 220), alpha=80)
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        d.ellipse([cx - r, cy - int(r * 0.32), cx + r, cy + int(r * 0.32)],
                  outline=(200, 250, 255, 235), width=10)
        d.ellipse([cx - r, cy - int(r * 0.32), cx + r, cy + int(r * 0.32)],
                  outline=(120, 200, 235, 160), width=3)
        out = img.convert("RGBA")
        out.alpha_composite(layer)
        img = out.convert("RGB")
    img = ground(img, 1330, (10, 70, 84), (2, 20, 30))
    img = sigil(img, 540, 620, 150, (90, 255, 220), rng, spokes=12, glow=90)
    # lake reflections of the sigil
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for k in range(9):
        y = 1420 + k * 42
        wdt = 260 - k * 22
        d.line([540 - wdt // 2, y, 540 + wdt // 2, y],
               fill=(90, 255, 220, 120 - k * 10), width=5)
    out = img.convert("RGBA")
    out.alpha_composite(layer.filter(ImageFilter.GaussianBlur(3)))
    return out.convert("RGB")


def scene_2(rng):
    """Magenta chrome desert: twin pyramids, a huge pale moon, drifting
    star dust over rose dunes."""
    img = vgrad((40, 6, 60), (120, 20, 90), (210, 60, 110))
    img = nebula(img, rng, 8, [(180, 40, 130), (120, 30, 110), (220, 80, 120)])
    img = stars(img, rng, 560, ymax=1150)
    img = glow_spot(img, 830, 420, 260, (255, 220, 230), alpha=120)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.ellipse([830 - 170, 420 - 170, 830 + 170, 420 + 170],
              fill=(255, 235, 240, 255))
    d.ellipse([830 - 120, 420 - 120, 830 + 120, 420 + 120],
              fill=(255, 250, 252, 255))
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    img = out.convert("RGB")
    img = ground(img, 1300, (110, 30, 80), (40, 8, 34))
    img = chrome_pyramid(img, (330, 1240), 1620, 300, (255, 170, 220), (90, 30, 80), (255, 210, 235))
    img = chrome_pyramid(img, (820, 1280), 1700, 220, (255, 190, 230), (100, 36, 86), (255, 220, 240))
    img = chrome_pyramid(img, (120, 1300), 1560, 130, (240, 150, 210), (80, 26, 70), (245, 200, 230))
    img = sigil(img, 540, 420, 60, (255, 150, 220), rng, spokes=8, glow=50)
    return img


def scene_3(rng):
    """Gold sigil temple: a dark hall of glowing golden runes, a tall
    obelisk and a portal arch of light."""
    img = vgrad((16, 10, 4), (52, 32, 10), (96, 58, 16))
    img = nebula(img, rng, 6, [(120, 80, 20), (90, 60, 14), (150, 100, 30)])
    img = stars(img, rng, 300, ymax=900)
    # portal arch of golden light
    img = glow_spot(img, 540, 900, 420, (255, 190, 80), alpha=130)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.arc([540 - 300, 500, 540 + 300, 1500], start=180, end=360,
          fill=(255, 210, 120, 255), width=26)
    d.arc([540 - 240, 560, 540 + 240, 1440], start=180, end=360,
          fill=(255, 170, 60, 200), width=12)
    d.arc([540 - 300, 500, 540 + 300, 1500], start=180, end=360,
          fill=(255, 240, 180, 160), width=6)
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    img = out.convert("RGB")
    # obelisk
    img = chrome_pyramid(img, (540, 700), 1500, 130, (255, 220, 140), (120, 80, 30), (255, 230, 150))
    img = ground(img, 1500, (70, 44, 14), (20, 12, 4))
    # rune floor: glowing concentric sigils and tick marks
    img = sigil(img, 540, 1180, 210, (255, 200, 90), rng, spokes=16, glow=110)
    img = sigil(img, 200, 700, 80, (255, 180, 70), rng, spokes=8, glow=60)
    img = sigil(img, 880, 700, 80, (255, 180, 70), rng, spokes=8, glow=60)
    return img


def scene_4(rng):
    """Deep indigo nebula: crystalline floating islands and a comet
    streaking past a ringed planet."""
    img = vgrad((4, 6, 34), (22, 14, 72), (60, 26, 110))
    img = nebula(img, rng, 10, [(60, 40, 170), (30, 30, 130), (110, 60, 170)])
    img = stars(img, rng, 620, ymax=1400)
    # ringed planet
    img = glow_spot(img, 780, 480, 260, (150, 120, 255), alpha=100)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.ellipse([780 - 130, 480 - 130, 780 + 130, 480 + 130],
              fill=(190, 160, 255, 255))
    d.ellipse([780 - 90, 480 - 90, 780 + 90, 480 + 90],
              fill=(220, 200, 255, 255))
    d.ellipse([780 - 230, 480 - 34, 780 + 230, 480 + 34],
              outline=(230, 210, 255, 220), width=12)
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    img = out.convert("RGB")
    # comet streak
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.line([180, 900, 620, 620], fill=(255, 255, 255, 230), width=6)
    d.line([180, 900, 620, 620], fill=(170, 200, 255, 140), width=16)
    d.ellipse([600 - 26, 600 - 26, 600 + 26, 600 + 26],
              fill=(255, 255, 255, 255))
    out = img.convert("RGBA")
    out.alpha_composite(layer.filter(ImageFilter.GaussianBlur(2)))
    img = out.convert("RGB")
    # crystalline floating islands (faceted shards)
    for (cx, cy, s) in [(260, 1350, 1.0), (540, 1500, 1.3), (860, 1400, 0.85)]:
        pts = [(cx, cy - 190 * s), (cx + 120 * s, cy - 20 * s),
               (cx + 60 * s, cy + 170 * s), (cx - 60 * s, cy + 170 * s),
               (cx - 120 * s, cy - 20 * s)]
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        d.polygon(pts, fill=(120, 90, 220, 235))
        d.polygon(pts, outline=(200, 180, 255, 255), width=4)
        d.line([pts[0], pts[2]], fill=(220, 200, 255, 200), width=3)
        d.line([pts[0], pts[3]], fill=(220, 200, 255, 200), width=3)
        out = img.convert("RGBA")
        out.alpha_composite(layer)
        img = out.convert("RGB")
        img = glow_spot(img, cx, cy, int(150 * s), (140, 110, 255), alpha=70)
    img = sigil(img, 540, 300, 70, (180, 160, 255), rng, spokes=10, glow=60)
    return img


def scene_5(rng):
    """Rose aurora over a chrome sea: two moons, a glowing sigil rising
    from the water, pink starlight."""
    img = vgrad((30, 6, 50), (110, 30, 90), (190, 70, 120))
    img = nebula(img, rng, 8, [(200, 60, 140), (150, 50, 120), (230, 90, 130)])
    img = stars(img, rng, 500, ymax=1150)
    img = aurora(img, rng, 380, 80, [(255, 120, 190), (255, 80, 160), (255, 160, 210)])
    # two moons
    for (cx, cy, r) in [(240, 380, 90), (860, 300, 60)]:
        img = glow_spot(img, cx, cy, r + 60, (255, 200, 220), alpha=90)
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).ellipse([cx - r, cy - r, cx + r, cy + r],
                                       fill=(255, 235, 240, 255))
        out = img.convert("RGBA")
        out.alpha_composite(layer)
        img = out.convert("RGB")
    img = ground(img, 1330, (120, 40, 90), (30, 8, 30))
    # sigil rising from the sea, half submerged
    img = sigil(img, 540, 1380, 190, (255, 140, 200), rng, spokes=12, glow=100)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for k in range(7):
        y = 1520 + k * 44
        wdt = 300 - k * 30
        d.line([540 - wdt // 2, y, 540 + wdt // 2, y],
               fill=(255, 140, 200, 110 - k * 12), width=5)
    out = img.convert("RGBA")
    out.alpha_composite(layer.filter(ImageFilter.GaussianBlur(3)))
    return out.convert("RGB")


def scene_6(rng):
    """Emerald crystal forest: glowing cyan crystals, rune stones on the
    ground, a comet and fireflies of light."""
    img = vgrad((2, 30, 26), (6, 70, 60), (20, 110, 90))
    img = nebula(img, rng, 7, [(20, 120, 100), (10, 90, 80), (40, 140, 110)])
    img = stars(img, rng, 420, ymax=1000)
    img = aurora(img, rng, 300, 70, [(40, 255, 190), (30, 220, 200)])
    # crystal spires
    for (cx, base, hw, ht, col) in [
            (200, 1560, 90, 560, (60, 255, 210)),
            (420, 1620, 130, 760, (40, 230, 200)),
            (700, 1580, 100, 640, (80, 255, 190)),
            (920, 1640, 150, 840, (50, 240, 205))]:
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        pts = [(cx, base - ht), (cx + hw, base - ht * 0.35),
               (cx + hw * 0.6, base), (cx - hw * 0.6, base),
               (cx - hw, base - ht * 0.35)]
        d.polygon(pts, fill=col + (225,))
        d.polygon(pts, outline=(220, 255, 240, 255), width=4)
        d.line([pts[0], (cx, base)], fill=(220, 255, 240, 200), width=3)
        out = img.convert("RGBA")
        out.alpha_composite(layer)
        img = out.convert("RGB")
        img = glow_spot(img, cx, base - ht // 2, 200, col, alpha=60)
    img = ground(img, 1640, (10, 80, 66), (2, 24, 20))
    img = sigil(img, 540, 700, 80, (70, 255, 200), rng, spokes=10, glow=70)
    # fireflies
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(60):
        x = rng.integers(60, W - 60)
        y = rng.integers(900, 1600)
        r = float(rng.uniform(2, 6))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(140, 255, 210, 220))
    out = img.convert("RGBA")
    out.alpha_composite(layer.filter(ImageFilter.GaussianBlur(1.5)))
    return out.convert("RGB")


def scene_7(rng):
    """Finale: the traveller returns, orb raised high, facing a giant
    striped sun and a golden portal — the same character as the opening."""
    img = vgrad((14, 6, 48), (70, 20, 110), (150, 60, 120))
    img = nebula(img, rng, 9, [(110, 40, 170), (170, 60, 150), (60, 30, 120)])
    img = stars(img, rng, 560, ymax=1200)
    img = synthwave_sun(img, 540, 1000, 420, (255, 220, 130), (255, 90, 180))
    img = sigil(img, 540, 1000, 470, (255, 190, 120), rng, spokes=16, glow=80)
    img = ground(img, 1380, (56, 22, 84), (14, 5, 30))
    img = chrome_pyramid(img, (160, 1340), 1600, 140, (210, 190, 255), (64, 32, 92), (235, 205, 255))
    img = chrome_pyramid(img, (930, 1350), 1640, 170, (220, 200, 255), (70, 36, 96), (240, 210, 255))
    img = traveller(img, 540, 1620, scale=1.25, rim=(255, 210, 140), orb=(140, 250, 255))
    return img


SCENES = [scene_0, scene_1, scene_2, scene_3,
          scene_4, scene_5, scene_6, scene_7]


# -------------------------------------------------------------------- audio
# Eight slow synth-pad chords, one per scene (Hz). Am9 - Fmaj7 - Cmaj7 -
# G6 - Em9 - Dm9 - Fmaj7 - Am(add9): a dreamy 80s New Age progression.
CHORDS = [
    [110.00, 164.81, 196.00, 246.94, 329.63],
    [87.31, 130.81, 174.61, 220.00, 261.63],
    [130.81, 164.81, 196.00, 246.94, 329.63],
    [98.00, 146.83, 196.00, 246.94, 293.66],
    [82.41, 123.47, 164.81, 196.00, 246.94],
    [73.42, 110.00, 146.83, 174.61, 220.00],
    [87.31, 130.81, 174.61, 220.00, 261.63],
    [110.00, 164.81, 196.00, 246.94, 329.63],
]


def make_audio(path, sr=44100):
    """Original synthesized pad: layered detuned sines per chord, slow
    tremolo, gentle echo, soft shimmer. Deterministic."""
    rng = np.random.default_rng(20261207)
    n = int(TOTAL * sr)
    t = np.arange(n, dtype=np.float64) / sr
    sig = np.zeros(n, dtype=np.float64)
    chord_len = TOTAL / N_SCENES
    for ci, chord in enumerate(CHORDS):
        start = int(ci * chord_len * sr)
        end = int(min((ci + 1) * chord_len, TOTAL) * sr)
        seg_t = t[start:end] - ci * chord_len
        env = np.minimum(1.0, seg_t / 1.2) * np.minimum(
            1.0, (chord_len - seg_t) / 1.5 + 0.15)
        env = np.clip(env, 0.0, 1.0)
        trem = 0.82 + 0.18 * np.sin(2 * np.pi * 0.11 * seg_t + ci)
        for f in chord:
            for det in (-1.5, 0.0, 1.5):
                sig[start:end] += 0.055 * np.sin(
                    2 * np.pi * (f + det * 0.35) * seg_t + ci) * env * trem
            sig[start:end] += 0.022 * np.sin(
                2 * np.pi * f * 2.0 * seg_t) * env * trem
    # soft shimmer: filtered noise, very quiet
    noise = rng.standard_normal(n)
    kernel = np.ones(401) / 401.0
    noise = np.convolve(noise, kernel, mode="same")
    sig += 0.012 * noise * (0.6 + 0.4 * np.sin(2 * np.pi * 0.05 * t))
    # simple echo: two delayed copies
    for delay, decay in ((0.35, 0.32), (0.70, 0.16)):
        d = int(delay * sr)
        sig[d:] += decay * sig[:-d]
    # fade in/out and normalize
    sig *= np.minimum(1.0, t / 1.5) * np.minimum(1.0, (TOTAL - t) / 2.0)
    peak = np.max(np.abs(sig))
    sig = (sig / peak * 0.55).astype(np.float32)
    pcm = (sig * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


# --------------------------------------------------------------------- main
def run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def main():
    scene_files = []
    for i, fn in enumerate(SCENES):
        rng = np.random.default_rng(1000 + i)
        img = fn(rng)
        path = os.path.join(BUILD, f"scene-{i}.png")
        img.save(path)
        scene_files.append(path)
        print(f"scene {i} rendered", flush=True)

    audio_path = os.path.join(BUILD, "pad.wav")
    make_audio(audio_path)
    print("audio rendered", flush=True)

    frames = int(SCENE_DUR * FPS)
    inputs = []
    filters = []
    for i, path in enumerate(scene_files):
        inputs += ["-loop", "1", "-t", f"{SCENE_DUR}", "-i", path]
        filters.append(
            f"[{i}:v]zoompan=z='min(1+0.00041*on,1.10)':d={frames}:"
            f"s={W}x{H}:fps={FPS},format=yuv420p[v{i}]")
    # xfade chain: scene k starts at (k * (SCENE_DUR - XFADE)) seconds
    parts = list(filters)
    prev = "v0"
    for k in range(1, N_SCENES):
        off = k * (SCENE_DUR - XFADE)
        parts.append(f"[{prev}][v{k}]xfade=transition=fade:duration={XFADE}:"
                     f"offset={off:.1f}[x{k}]")
        prev = f"x{k}"
    fc = ";".join(parts)
    out = os.path.join(HERE, "video.mp4")
    run(["ffmpeg", "-v", "error", "-y", *inputs,
         "-i", audio_path,
         "-filter_complex", fc,
         "-map", f"[{prev}]", "-map", f"{N_SCENES}:a",
         "-c:v", "libx264", "-preset", "medium", "-crf", "20",
         "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "128k",
         "-t", f"{TOTAL}", out])
    print("wrote", out, flush=True)


if __name__ == "__main__":
    main()

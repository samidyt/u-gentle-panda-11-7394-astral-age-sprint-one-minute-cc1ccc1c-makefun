#!/usr/bin/env python3
"""Astral Age — pilot generator for "Astral Age Sprint: One Minute of Star Magic".

Generates a 60-second vertical (1080x1920) MP4, end to end, from code alone:
every visual is drawn procedurally with numpy + Pillow (nebula skies, chrome
geometry, glowing sigils, a hooded traveller) and every sound is synthesized
with numpy (synth pads, drone, sparkle arpeggio). No downloaded media, no
borrowed art, music or footage anywhere.

Pipeline:
  1. Render 8 scene stills (one per shot, ~7.5 s each).
  2. Assemble with ffmpeg: slow Ken Burns zoom/pan per shot, crossfades,
     synthesized audio bed, H.264 + AAC.
  3. Build keyframes.jpg with the exact commands from the bounty RULES.txt.
  4. Print the video path.

Run:  python3 generate_video.py
Output: video.mp4  (and keyframes.jpg) in this directory.
"""

import math
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1080, 1920
FPS = 30
SEG = 8.0          # seconds per shot (before crossfade overlap)
XF = 0.5           # crossfade seconds between shots
DUR = 8 * SEG - 7 * XF   # 60.5 s total
N_SCENES = 8
FRAMES_DIR = os.path.join(HERE, "frames")
VIDEO_PATH = os.path.join(HERE, "video.mp4")
AUDIO_PATH = os.path.join(HERE, "audio.wav")
KEYFRAMES_PATH = os.path.join(HERE, "keyframes.jpg")

FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"


# ---------------------------------------------------------------- helpers

def rng(seed):
    return np.random.default_rng(seed)


def lerp(a, b, t):
    return a + (b - a) * t


def nebula_base(palette, seed, blobs=16, grain=6.0):
    """Deep-space sky: layered soft colour blobs over a near-black base."""
    r = rng(seed)
    base = np.zeros((H, W, 3), dtype=np.float64)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    for _ in range(blobs):
        cx, cy = r.uniform(0, W), r.uniform(0, H * 0.85)
        rad = r.uniform(180, 620)
        col = np.array(palette[r.integers(len(palette))], dtype=np.float64)
        strength = r.uniform(0.35, 1.0)
        d2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / (rad ** 2)
        fall = np.exp(-d2 * 2.2) * strength
        base += fall[:, :, None] * col[None, None, :]
    base += r.normal(0, grain, (H, W, 3))
    # vignette: darken edges so the frame reads as a shot, not a wallpaper
    vx = (xx / W - 0.5) ** 2 + (yy / H - 0.5) ** 2
    base *= (1.0 - 0.55 * np.clip(vx * 2.2, 0, 1))[:, :, None]
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB")


def add_stars(img, n, seed, bright=1.0, ymax=None):
    """Pinprick stars, a few with a soft cross flare."""
    r = rng(seed)
    d = ImageDraw.Draw(img, "RGBA")
    ymax = ymax or H
    for _ in range(n):
        x, y = r.uniform(0, W), r.uniform(0, ymax)
        b = r.uniform(0.35, 1.0) * bright
        rad = r.uniform(0.7, 2.2)
        c = int(255 * b)
        warm = r.random()
        col = (c, c, min(255, int(c * (0.85 + 0.3 * warm))))
        d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=col + (255,))
        if b > 0.85 and r.random() < 0.4:
            L = rad * 7
            d.line([x - L, y, x + L, y], fill=col + (90,), width=1)
            d.line([x, y - L, x, y + L], fill=col + (90,), width=1)
    return img


def glow_canvas():
    """A transparent layer to draw bright shapes on, then blur + screen in."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    return layer, ImageDraw.Draw(layer)


def apply_glow(img, layer, blur=18, strength=1.0):
    soft = layer.filter(ImageFilter.GaussianBlur(blur))
    img.paste(ImageChops.screen(img.convert("RGB"), soft.convert("RGB")),
              (0, 0))
    if strength > 1.0:
        img.paste(ImageChops.screen(img.convert("RGB"), soft.convert("RGB")),
                  (0, 0))
    return img


def draw_glow_shape(img, draw_fn, blur=16, passes=1):
    layer, d = glow_canvas()
    draw_fn(d)
    for _ in range(passes):
        apply_glow(img, layer, blur=blur)
    # crisp core on top
    img.paste(Image.alpha_composite(img.convert("RGBA"), layer), (0, 0))
    return img


def chrome_poly(img, pts, top, bottom, edge=None, edge_w=3):
    """A polygon filled with a vertical chrome gradient."""
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    x0, x1, y0, y1 = int(min(xs)), int(max(xs)), int(min(ys)), int(max(ys))
    grad = np.zeros((max(1, y1 - y0), max(1, x1 - x0), 3), dtype=np.uint8)
    t = np.linspace(0, 1, max(1, y1 - y0))[:, None, None]
    top = np.array(top, dtype=np.float64); bottom = np.array(bottom, dtype=np.float64)
    grad[:] = (top[None, None, :] * (1 - t) + bottom[None, None, :] * t)
    gimg = Image.fromarray(grad, "RGB")
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    img.paste(gimg, (x0, y0), mask.crop((x0, y0, x1, y1)))
    if edge:
        ImageDraw.Draw(img).line(pts + [pts[0]], fill=edge, width=edge_w,
                                 joint="curve")
    return img


def sigil(img, cx, cy, rad, color, seed=0, ticks=12, glow=14):
    """A glowing ritual circle: rings, radial ticks, small rune glyphs."""
    r = rng(seed)
    layer, d = glow_canvas()
    c = color + (255,)
    d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=c, width=5)
    d.ellipse([cx - rad * 0.72, cy - rad * 0.72, cx + rad * 0.72,
               cy + rad * 0.72], outline=c, width=3)
    for i in range(ticks):
        a = 2 * math.pi * i / ticks + 0.13
        x1 = cx + math.cos(a) * rad * 0.72
        y1 = cy + math.sin(a) * rad * 0.72
        x2 = cx + math.cos(a) * rad * 0.98
        y2 = cy + math.sin(a) * rad * 0.98
        d.line([x1, y1, x2, y2], fill=c, width=3)
    for i in range(6):  # rune glyphs: short broken strokes on the inner ring
        a = 2 * math.pi * i / 6 + 0.5
        gx = cx + math.cos(a) * rad * 0.5
        gy = cy + math.sin(a) * rad * 0.5
        L = rad * 0.16
        d.line([gx - L, gy, gx, gy - L * 0.7, gx + L, gy], fill=c, width=3)
    d.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=c)
    apply_glow(img, layer, blur=glow)
    img.paste(Image.alpha_composite(img.convert("RGBA"), layer), (0, 0))
    return img


def planet(img, cx, cy, rad, col_a, col_b, ring=True, seed=1):
    """A chrome-shaded planet, optionally with a tilted ring."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    mask = (dist <= rad).astype(np.float64)
    # light from upper left: brightness falls across the disc
    light = np.clip(1.15 - ((xx - cx) + (yy - cy)) / (rad * 2.4), 0.05, 1.2)
    t = np.clip(dist / rad, 0, 1)[:, :, None]
    a = np.array(col_a, dtype=np.float64)
    b = np.array(col_b, dtype=np.float64)
    disc = (a[None, None, :] * (1 - t) + b[None, None, :] * t) * light[:, :, None]
    arr = np.asarray(img).astype(np.float64)
    arr = arr * (1 - mask[:, :, None]) + disc * mask[:, :, None]
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    if ring:
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        rw, rh = rad * 2.1, rad * 0.62
        d.ellipse([cx - rw, cy - rh, cx + rw, cy + rh],
                  outline=(235, 220, 255, 230), width=7)
        d.ellipse([cx - rw * 0.92, cy - rh * 0.92, cx + rw * 0.92,
                   cy + rh * 0.92], outline=(255, 170, 220, 170), width=3)
        ring_img = layer.rotate(-18, center=(cx, cy), resample=Image.BICUBIC)
        # back half of the ring sits behind the planet: paste ring, then
        # redraw the disc over its top half, then the ring's front (bottom) arc
        out.paste(Image.alpha_composite(out.convert("RGBA"), ring_img), (0, 0))
        arr2 = np.asarray(out).astype(np.float64)
        top_mask = ((yy < cy) & (dist <= rad)).astype(np.float64)
        arr2 = arr2 * (1 - top_mask[:, :, None]) + disc * top_mask[:, :, None]
        out = Image.fromarray(np.clip(arr2, 0, 255).astype(np.uint8), "RGB")
        front = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fd = ImageDraw.Draw(front)
        fd.arc([cx - rw, cy - rh, cx + rw, cy + rh], start=8, end=172,
               fill=(235, 220, 255, 230), width=7)
        front = front.rotate(-18, center=(cx, cy), resample=Image.BICUBIC)
        out.paste(Image.alpha_composite(out.convert("RGBA"), front), (0, 0))
    return out


def crystal(img, x, y, w, hgt, colors, seed=0):
    """A faceted glowing crystal shard standing on (x, y) base."""
    r = rng(seed)
    tip = (x, y - hgt)
    left = (x - w / 2, y)
    right = (x + w / 2, y)
    mid = (x + w * 0.12, y - hgt * 0.55)
    for pts, col in [([tip, mid, right], colors[0]),
                     ([tip, left, mid], colors[1]),
                     ([left, mid, right], colors[2])]:
        ImageDraw.Draw(img).polygon(pts, fill=col)
    ImageDraw.Draw(img).line([tip, left, right, tip], fill=(255, 255, 255),
                             width=2)
    layer, d = glow_canvas()
    d.ellipse([tip[0] - 14, tip[1] - 14, tip[0] + 14, tip[1] + 14],
              fill=colors[0] + (255,))
    apply_glow(img, layer, blur=22)
    return img


def traveller(img, x, y, s, rim=(140, 240, 255), eye=(120, 255, 240),
              cloak=(8, 6, 18), arms_up=False, staff=False):
    """The hooded traveller: a dark cloak silhouette with a luminous rim.

    (x, y) is the ground point under the figure; s is the figure height in px.
    Drawn as a stylised silhouette — no face, only two glowing eyes in the
    hood's shadow, so the character stays original and unreadable as any
    real person.
    """
    d = ImageDraw.Draw(img, "RGBA")
    w_sh = 0.20 * s          # half-width at shoulders
    w_hem = 0.34 * s         # half-width at hem
    shoulder_y = y - 0.86 * s
    hood_cy = y - 0.94 * s
    hood_r = 0.155 * s
    # cloak outline, gently curved sides
    pts = []
    for i in range(13):
        t = i / 12
        yy = shoulder_y + t * (y - shoulder_y)
        half = lerp(w_sh, w_hem, t ** 1.25) * (1 + 0.05 * math.sin(t * 9))
        pts.append((x + half, yy))
    for i in range(12, -1, -1):
        t = i / 12
        yy = shoulder_y + t * (y - shoulder_y)
        half = lerp(w_sh, w_hem, t ** 1.25) * (1 + 0.05 * math.sin(t * 9))
        pts.append((x - half, yy))
    # luminous rim: a stronger outline + halo so the silhouette never reads
    # as a flat black blob, even at thumbnail size
    rim_w = max(5, int(s * 0.02))
    layer, ld = glow_canvas()
    ld.polygon(pts, outline=rim + (255,), width=rim_w)
    ld.ellipse([x - hood_r, hood_cy - hood_r, x + hood_r, hood_cy + hood_r],
               outline=rim + (255,), width=rim_w)
    apply_glow(img, layer, blur=max(10, int(s * 0.045)), strength=2.0)
    # cloak: a subtle violet gradient instead of flat black, so the shape
    # keeps depth in the stills
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    grad = np.zeros((H, W, 3), dtype=np.uint8)
    tt = np.linspace(0, 1, H)[:, None, None]
    top_c = np.array([26, 18, 52], dtype=np.float64)
    bot_c = np.array([5, 4, 12], dtype=np.float64)
    grad[:] = (top_c[None, None, :] * (1 - tt) + bot_c[None, None, :] * tt)
    gimg = Image.fromarray(grad, "RGB")
    img.paste(gimg, (0, 0), mask)
    # hood: a cowl with a small peak, not a plain ball
    d.polygon([(x - hood_r * 0.55, hood_cy - hood_r * 0.55),
               (x, hood_cy - hood_r * 1.45),
               (x + hood_r * 0.55, hood_cy - hood_r * 0.55)],
              fill=(16, 11, 32, 255))
    d.ellipse([x - hood_r, hood_cy - hood_r, x + hood_r, hood_cy + hood_r],
              fill=(16, 11, 32, 255))
    d.ellipse([x - hood_r * 0.62, hood_cy - hood_r * 0.35,
               x + hood_r * 0.62, hood_cy + hood_r * 0.72],
              fill=(2, 1, 6, 255))
    # glowing eyes
    for ex in (-0.24, 0.24):
        exx = x + ex * hood_r
        eyy = hood_cy + hood_r * 0.18
        er = max(2.5, hood_r * 0.075)
        d.ellipse([exx - er, eyy - er, exx + er, eyy + er], fill=eye + (255,))
    elayer, ed = glow_canvas()
    for ex in (-0.24, 0.24):
        exx = x + ex * hood_r
        eyy = hood_cy + hood_r * 0.18
        er = max(3, hood_r * 0.16)
        ed.ellipse([exx - er, eyy - er, exx + er, eyy + er],
                   fill=eye + (255,))
    apply_glow(img, elayer, blur=10)
    if arms_up:
        # two raised forearms reaching toward the sky
        for sgn in (-1, 1):
            ax = x + sgn * w_sh * 0.9
            ay = shoulder_y + 0.05 * s
            bx = x + sgn * w_sh * 1.7
            by = shoulder_y - 0.22 * s
            d.line([ax, ay, bx, by], fill=cloak + (255,),
                   width=max(6, int(s * 0.035)))
    if staff:
        sx = x + w_hem * 0.95
        d.line([sx, y - 1.05 * s, sx, y], fill=(170, 150, 200, 255),
               width=max(7, int(s * 0.028)))
        orb = (sx, y - 1.08 * s)
        olayer, od = glow_canvas()
        od.ellipse([orb[0] - 26, orb[1] - 26, orb[0] + 26, orb[1] + 26],
                   fill=(255, 190, 120, 255))
        apply_glow(img, olayer, blur=26)
        d.ellipse([orb[0] - 15, orb[1] - 15, orb[0] + 15, orb[1] + 15],
                  fill=(255, 220, 160, 255))
    return img


def cliff(img, y, color, seed=0, jag=26):
    """A dark rocky ledge across the lower frame."""
    r = rng(seed)
    pts = [(0, H), (0, y + r.uniform(-18, 18))]
    x = 0
    while x < W:
        x += r.uniform(60, 170)
        pts.append((min(x, W), y + r.uniform(-jag, jag)))
    pts += [(W, H)]
    ImageDraw.Draw(img).polygon(pts, fill=color)
    return img


def title_text(img, text, y, size, color, glow_color, tracking=18):
    """Letterspaced title with a soft glow, centred."""
    try:
        font = ImageFont.truetype(FONT_BOLD, size)
    except OSError:
        font = ImageFont.load_default()
    d = ImageDraw.Draw(img, "RGBA")
    widths = [d.textlength(ch, font=font) for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    x = (W - total) / 2
    layer, ld = glow_canvas()
    xx = x
    for ch, wd in zip(text, widths):
        ld.text((xx, y), ch, font=font, fill=glow_color + (255,))
        xx += wd + tracking
    apply_glow(img, layer, blur=16)
    xx = x
    for ch, wd in zip(text, widths):
        d.text((xx, y), ch, font=font, fill=color + (255,))
        xx += wd + tracking
    return img


# ---------------------------------------------------------------- scenes

def scene_1():
    """OPENING — the traveller stands on a chrome cliff under a huge nebula,
    a glowing sigil ring burning in the sky above. The first shot must grab."""
    img = nebula_base([(150, 40, 140), (90, 30, 160), (220, 80, 120),
                       (60, 20, 110)], seed=11, blobs=18)
    img = add_stars(img, 420, seed=12)
    img = planet(img, 830, 430, 210, (200, 210, 235), (70, 60, 120),
                 ring=True, seed=13)
    img = sigil(img, 300, 560, 150, (255, 120, 200), seed=14)
    img = cliff(img, 1560, (12, 8, 26), seed=15)
    # chrome boulders on the cliff
    chrome_poly(img, [(120, 1560), (300, 1420), (470, 1560)],
                (220, 225, 240), (90, 80, 130), edge=(255, 200, 230))
    chrome_poly(img, [(700, 1560), (880, 1440), (1020, 1560)],
                (210, 215, 235), (80, 70, 120), edge=(180, 240, 255))
    img = traveller(img, 540, 1560, 560, rim=(255, 150, 220),
                    eye=(140, 255, 240), staff=True)
    return img


def scene_2():
    """CRYSTAL FIELD — the traveller walks between chrome monoliths and
    glowing crystals under a comet-torn teal sky."""
    img = nebula_base([(20, 120, 130), (40, 60, 140), (200, 60, 150)],
                      seed=21, blobs=14)
    img = add_stars(img, 380, seed=22)
    # comet
    layer, d = glow_canvas()
    d.line([180, 260, 560, 470], fill=(255, 240, 210, 255), width=5)
    d.ellipse([540, 450, 580, 490], fill=(255, 250, 230, 255))
    apply_glow(img, layer, blur=20)
    # chrome monoliths: darker chrome so they read as metal, not white slabs
    chrome_poly(img, [(90, 1500), (150, 900), (330, 880), (400, 1500)],
                (200, 205, 225), (38, 38, 78), edge=(200, 240, 255))
    chrome_poly(img, [(700, 1500), (780, 1020), (920, 1000), (990, 1500)],
                (195, 200, 220), (32, 32, 70), edge=(255, 180, 220))
    img = crystal(img, 180, 1560, 210, 560, [(255, 120, 200), (190, 60, 160),
                                             (120, 30, 110)], seed=23)
    img = crystal(img, 920, 1560, 230, 660, [(120, 240, 255), (60, 160, 220),
                                             (30, 80, 150)], seed=24)
    img = crystal(img, 560, 1600, 150, 400, [(255, 210, 140), (220, 140, 80),
                                             (140, 70, 40)], seed=25)
    img = cliff(img, 1560, (10, 14, 30), seed=26)
    img = traveller(img, 540, 1560, 430, rim=(140, 240, 255),
                    eye=(140, 255, 240))
    return img


def scene_3():
    """CLOSE-UP — the hooded face, half-lit: a cyan sigil burns on the brow
    above two starfield eyes. The character, met up close."""
    img = nebula_base([(30, 10, 60), (120, 30, 130), (40, 20, 90)],
                      seed=31, blobs=10)
    img = add_stars(img, 260, seed=32)
    # soft halo behind the hood — thicker rings so they survive the still
    layer, d = glow_canvas()
    d.ellipse([240, 420, 840, 1140], outline=(200, 120, 255, 255), width=16)
    d.ellipse([300, 480, 780, 1080], outline=(120, 220, 255, 200), width=9)
    apply_glow(img, layer, blur=30)
    # pulled back from the pass-1 extreme close-up: the cloak no longer
    # swallows the frame, and the nebula stays visible around the figure
    img = traveller(img, 540, 1560, 820, rim=(190, 140, 255),
                    eye=(120, 255, 240))
    # brow sigil: bigger, so it reads at still size
    layer, d = glow_canvas()
    fx, fy = 540, 1560 - 820 * 0.94 - 30
    d.polygon([(fx, fy - 52), (fx - 46, fy + 28), (fx + 46, fy + 28)],
              outline=(120, 255, 240, 255), width=6)
    d.ellipse([fx - 18, fy - 12, fx + 18, fy + 24],
              outline=(120, 255, 240, 255), width=5)
    apply_glow(img, layer, blur=14)
    d2 = ImageDraw.Draw(img, "RGBA")
    d2.polygon([(fx, fy - 52), (fx - 46, fy + 28), (fx + 46, fy + 28)],
               outline=(160, 255, 245, 255), width=4)
    return img


def scene_4():
    """SIGIL RITUAL — arms raised, concentric rune rings spinning around the
    traveller, a chrome pyramid floating above, light bursting outward."""
    img = nebula_base([(90, 20, 130), (160, 40, 110), (30, 10, 70)],
                      seed=41, blobs=12)
    img = add_stars(img, 340, seed=42)
    # floating chrome pyramid
    chrome_poly(img, [(540, 330), (330, 640), (750, 640)],
                (235, 235, 245), (110, 90, 150), edge=(255, 200, 230))
    chrome_poly(img, [(540, 330), (750, 640), (540, 700), (330, 640)],
                (200, 205, 225), (70, 60, 110), edge=(180, 240, 255))
    img = sigil(img, 540, 1080, 330, (255, 170, 90), seed=43, ticks=16)
    img = sigil(img, 540, 1080, 210, (120, 240, 255), seed=44, ticks=10)
    img = cliff(img, 1620, (14, 8, 28), seed=45)
    img = traveller(img, 540, 1620, 520, rim=(255, 190, 110),
                    eye=(255, 220, 140), arms_up=True)
    # light burst at the hands
    layer, d = glow_canvas()
    d.ellipse([440, 900, 640, 1100], fill=(255, 230, 170, 255))
    apply_glow(img, layer, blur=42)
    return img


def scene_5():
    """CHROME TEMPLE — a floating geometric temple of chrome and neon hangs
    in a magenta sky; the traveller stands small beneath it, looking up."""
    img = nebula_base([(170, 40, 130), (70, 30, 150), (220, 90, 110)],
                      seed=51, blobs=16)
    img = add_stars(img, 400, seed=52)
    # temple: stacked chrome slabs + a ring, floating — darker chrome and
    # thicker neon rings so the temple reads as metal + light, not white card
    chrome_poly(img, [(300, 700), (780, 700), (700, 800), (380, 800)],
                (225, 225, 240), (70, 60, 110), edge=(255, 210, 235))
    chrome_poly(img, [(380, 560), (700, 560), (640, 700), (440, 700)],
                (215, 215, 235), (58, 50, 100), edge=(190, 240, 255))
    chrome_poly(img, [(470, 400), (610, 400), (540, 560)],
                (230, 230, 242), (75, 65, 115), edge=(255, 190, 220))
    layer, d = glow_canvas()
    d.ellipse([330, 620, 750, 900], outline=(255, 120, 210, 255), width=10)
    d.ellipse([390, 480, 690, 700], outline=(120, 240, 255, 255), width=8)
    apply_glow(img, layer, blur=18)
    img = cliff(img, 1660, (12, 10, 28), seed=53)
    img = traveller(img, 540, 1660, 380, rim=(255, 150, 220),
                    eye=(140, 255, 240))
    return img


def scene_6():
    """NEBULA SEA — aurora ribbons over a cliff edge; a ringed chrome planet
    rises while the traveller watches the sky open."""
    img = nebula_base([(20, 90, 110), (140, 40, 140), (30, 40, 110)],
                      seed=61, blobs=14)
    img = add_stars(img, 460, seed=62)
    # aurora ribbons
    r = rng(63)
    for k, col in enumerate([(80, 255, 190), (255, 120, 220), (120, 200, 255)]):
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        y0 = 420 + k * 150
        pts = [(x, y0 + 70 * math.sin(x / 190 + k * 2.1) + r.uniform(-14, 14))
               for x in range(-20, W + 21, 20)]
        d.line(pts, fill=col + (150,), width=46)
        layer = layer.filter(ImageFilter.GaussianBlur(26))
        img.paste(ImageChops.screen(img.convert("RGB"), layer.convert("RGB")),
                  (0, 0))
    img = planet(img, 800, 380, 150, (215, 220, 240), (90, 80, 130),
                 ring=True, seed=64)
    img = cliff(img, 1580, (10, 12, 28), seed=65)
    img = traveller(img, 380, 1580, 470, rim=(120, 255, 190),
                    eye=(140, 255, 240), staff=True)
    return img


def scene_7():
    """TRANSFORMATION — the cloak's hem dissolves into stars; a crown of
    sigils ignites above the hood. The traveller is becoming the sky."""
    img = nebula_base([(120, 30, 150), (200, 70, 120), (40, 20, 100)],
                      seed=71, blobs=16)
    img = add_stars(img, 500, seed=72)
    img = sigil(img, 540, 620, 190, (255, 200, 110), seed=73, ticks=14)
    img = cliff(img, 1640, (12, 8, 26), seed=74)
    img = traveller(img, 540, 1640, 620, rim=(255, 200, 120),
                    eye=(255, 230, 150))
    # hem dissolving into rising star motes — bigger, brighter, more of them
    # so the transformation reads at still size, plus a glow wash at the hem
    layer, d = glow_canvas()
    d.ellipse([300, 1380, 780, 1700], fill=(255, 190, 120, 90))
    apply_glow(img, layer, blur=40)
    r = rng(75)
    layer, d = glow_canvas()
    for _ in range(150):
        x = 540 + r.uniform(-280, 280)
        y = 1640 - r.uniform(0, 260) ** 0.5 * 16
        rad = r.uniform(2.5, 8)
        col = [(255, 210, 140), (255, 150, 220), (140, 240, 255)][
            r.integers(3)]
        d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=col + (255,))
    apply_glow(img, layer, blur=8)
    return img


def scene_8():
    """CLOSING — the traveller remembered: the same cliff and pose as the
    opening, now radiant, holding a small star. Title card for the pilot."""
    img = nebula_base([(160, 50, 140), (90, 30, 160), (230, 140, 90)],
                      seed=81, blobs=18)
    img = add_stars(img, 480, seed=82)
    # layout fix (pass 2): the title now owns the top of the frame, so the
    # planet drops lower-right and the sigil lower-left — nothing collides
    # with the lettering any more
    img = planet(img, 860, 640, 175, (210, 215, 240), (80, 70, 130),
                 ring=True, seed=83)
    img = sigil(img, 250, 760, 120, (255, 190, 110), seed=84)
    img = cliff(img, 1560, (12, 8, 26), seed=85)
    chrome_poly(img, [(120, 1560), (300, 1420), (470, 1560)],
                (225, 228, 242), (95, 85, 135), edge=(255, 210, 140))
    chrome_poly(img, [(700, 1560), (880, 1440), (1020, 1560)],
                (215, 218, 238), (85, 75, 125), edge=(255, 220, 150))
    img = traveller(img, 540, 1560, 560, rim=(255, 210, 130),
                    eye=(255, 240, 170), staff=True)
    # the held star: bigger, clearly in front of the staff orb
    layer, d = glow_canvas()
    sx, sy = 540 + 0.34 * 560 * 0.95, 1560 - 1.08 * 560
    d.ellipse([sx - 42, sy - 42, sx + 42, sy + 42], fill=(255, 240, 200, 255))
    d.polygon([(sx, sy - 96), (sx + 13, sy - 13), (sx + 96, sy),
               (sx + 13, sy + 13), (sx, sy + 96), (sx - 13, sy + 13),
               (sx - 96, sy), (sx - 13, sy - 13)], fill=(255, 250, 230, 255))
    apply_glow(img, layer, blur=30, strength=2.0)
    img = title_text(img, "ASTRAL AGE", 170, 92, (255, 245, 225),
                     (255, 170, 90))
    try:
        font = ImageFont.truetype(FONT_SERIF, 34)
    except OSError:
        font = ImageFont.load_default()
    d2 = ImageDraw.Draw(img, "RGBA")
    sub = "A PILOT IN EIGHT VISIONS"
    tw = d2.textlength(sub, font=font)
    d2.text(((W - tw) / 2, 300), sub, font=font, fill=(230, 220, 255, 255))
    return img


SCENES = [scene_1, scene_2, scene_3, scene_4,
          scene_5, scene_6, scene_7, scene_8]


# ---------------------------------------------------------------- audio

def make_audio(path, dur=DUR + 0.5, sr=44100):
    """Original synth bed: detuned pad chords, a low drone, sparkle plucks.

    Chords (one per 15 s): Am9 — Fmaj7 — Cmaj7 — G6. All sine-based, slow
    attack/release, plus a quiet shimmer. Written as 16-bit PCM WAV.
    """
    t = np.arange(int(dur * sr)) / sr
    chords = [
        [110.00, 130.81, 164.81, 196.00, 246.94],   # A2 C3 E3 G3 B3 (Am9)
        [87.31, 130.81, 174.61, 220.00, 261.63],   # F2 C3 F3 A3 C4 (Fmaj7)
        [130.81, 164.81, 196.00, 246.94, 329.63],  # C3 E3 G3 B3 E4 (Cmaj7)
        [98.00, 146.83, 196.00, 246.94, 329.63],   # G2 D3 G3 B3 E4 (G6)
    ]
    sig = np.zeros_like(t)
    seg = dur / 4
    for ci, freqs in enumerate(chords):
        start = ci * seg
        env = np.zeros_like(t)
        m = (t >= start) & (t < start + seg)
        tt = np.clip((t[m] - start) / seg, 0, 1)
        # slow swell in, gentle fall out
        env[m] = np.minimum(tt / 0.25, 1.0) * (0.75 + 0.25 * np.cos(tt * math.pi))
        for f in freqs:
            for det in (-1.0, 0.0, 1.0):  # chorus: slightly detuned voices
                ff = f * (1 + det * 0.0012)
                sig += 0.055 * env * np.sin(2 * math.pi * ff * t)
                sig += 0.02 * env * np.sin(2 * math.pi * ff * 2 * t)  # octave air
    # low drone under everything
    sig += 0.05 * np.sin(2 * math.pi * 55.0 * t) * (0.7 + 0.3 * np.sin(2 * math.pi * t / 23))
    # sparkle: pentatonic plucks at scattered times
    r = rng(99)
    penta = [440.0, 523.25, 587.33, 659.25, 783.99, 880.0, 1046.5]
    for _ in range(46):
        t0 = r.uniform(1.0, dur - 2.0)
        f = penta[r.integers(len(penta))]
        idx = t >= t0
        decay = np.exp(-(t - t0) * 2.2) * idx
        sig += 0.05 * decay * np.sin(2 * math.pi * f * (t - t0)) * idx
        sig += 0.02 * decay * np.sin(2 * math.pi * f * 2 * (t - t0)) * idx
    # fade the whole bed out over the last 2 seconds
    fade = np.minimum(1.0, np.clip((dur - t) / 2.0, 0, 1))
    sig *= fade
    sig = np.clip(sig, -0.95, 0.95)
    pcm = (sig * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


# ---------------------------------------------------------------- assembly

def run(cmd, **kw):
    print("+ " + " ".join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def build_video():
    os.makedirs(FRAMES_DIR, exist_ok=True)
    scene_files = []
    for i, fn in enumerate(SCENES):
        p = os.path.join(FRAMES_DIR, f"scene-{i + 1}.png")
        print(f"rendering scene {i + 1}/8 ...", flush=True)
        fn().save(p)
        scene_files.append(p)
    make_audio(AUDIO_PATH)

    # Per-shot slow zoom/pan segments, then a crossfade chain.
    seg_files = []
    for i, p in enumerate(scene_files):
        out = os.path.join(FRAMES_DIR, f"seg-{i + 1}.mp4")
        zin = (i % 2 == 0)
        z0, z1 = (1.00, 1.14) if zin else (1.14, 1.00)
        drift = "x='(iw-iw/zoom)*on/239'" if i % 3 == 0 else \
                "x='iw/2-(iw/zoom/2)'"
        run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate",
             str(FPS), "-t", str(SEG), "-i", p, "-vf",
             f"zoompan=z='{z0}+({z1}-{z0})*on/239':{drift}:"
             f"y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS}",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS), out])
        seg_files.append(out)

    inputs = []
    for f in seg_files:
        inputs += ["-i", f]
    filt = ""
    last = "0:v"
    for i in range(1, N_SCENES):
        out_lbl = f"x{i}"
        off = i * SEG - i * XF
        filt += (f"[{last}][{i}:v]xfade=transition=fade:duration={XF}:"
                 f"offset={off:.3f}[{out_lbl}];")
        last = out_lbl
    filt = filt.rstrip(";")
    run(["ffmpeg", "-v", "error", "-y"] + inputs +
        ["-i", AUDIO_PATH, "-filter_complex", filt,
         "-map", f"[{last}]", "-map", f"{N_SCENES}:a",
         "-t", str(DUR), "-c:v", "libx264", "-preset", "medium",
         "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
         VIDEO_PATH])
    return VIDEO_PATH


def build_keyframes():
    """The exact sheet commands from the bounty's RULES.txt."""
    d = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration", "-of", "csv=p=0", VIDEO_PATH],
                       capture_output=True, text=True, check=True)
    dur = float(d.stdout.strip())
    for i in range(8):
        t = (i + 0.5) * dur / 8
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i",
             VIDEO_PATH, "-frames:v", "1", "-vf",
             "scale=248:441:force_original_aspect_ratio=decrease,"
             "pad=248:441:(ow-iw)/2:(oh-ih)/2:black",
             os.path.join(FRAMES_DIR, f"still-{i}.png")])
    run(["ffmpeg", "-v", "error", "-y", "-i",
         os.path.join(FRAMES_DIR, "still-%d.png"), "-vf",
         "tile=4x2:padding=4:color=black", "-frames:v", "1", "-q:v", "3",
         KEYFRAMES_PATH])
    return KEYFRAMES_PATH


def main():
    video = build_video()
    sheet = build_keyframes()
    info = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                           "format=duration,size", "-show_entries",
                           "stream=codec_name,width,height",
                           "-of", "default=noprint_wrappers=1", video],
                          capture_output=True, text=True, check=True)
    print(info.stdout)
    print(f"video: {video} ({os.path.getsize(video)} bytes)")
    print(f"keyframes: {sheet} ({os.path.getsize(sheet)} bytes)")
    print(video)


if __name__ == "__main__":
    main()

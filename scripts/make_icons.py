"""Draw the Noel Lab icon (a chain of four trapped ions glowing between two trap electrodes,
on a Duke-navy tile) as PNGs and an ICO that match images/site/favicon.svg.

    python scripts/make_icons.py      # needs Pillow
"""
import sys
from PIL import Image, ImageDraw, ImageFilter

from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
out_dir = ROOT / "images" / "site"
NAVY = (1, 33, 105, 255)
RAIL = (64, 104, 190, 255)
GLOW = (80, 190, 255)
CORE = (235, 250, 255, 255)
IONS = [8.5, 13.5, 18.5, 23.5]          # x positions in a 32-unit box, y = 16

def render(px, tile_radius=7.0, full_bleed=False):
    s = px / 32.0
    big = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    if full_bleed:
        d.rectangle((0, 0, px, px), fill=NAVY)
    else:
        d.rounded_rectangle((0, 0, px - 1, px - 1), radius=tile_radius * s, fill=NAVY)
    # trap electrodes above and below the chain
    w = max(1, round(1.5 * s))
    for y in (9.5, 22.5):
        d.rounded_rectangle((5 * s, (y - 0.75) * s, 27 * s, (y + 0.75) * s), radius=0.75 * s, fill=RAIL)
    # fluorescence glow
    glow = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    for x in IONS:
        r = 4.3 * s
        g.ellipse(((x * s) - r, 16 * s - r, (x * s) + r, 16 * s + r), fill=GLOW + (205,))
    glow = glow.filter(ImageFilter.GaussianBlur(1.7 * s))
    big.alpha_composite(glow)
    # ion cores
    for x in IONS:
        r = 1.55 * s
        d2 = ImageDraw.Draw(big)
        d2.ellipse(((x * s) - r, 16 * s - r, (x * s) + r, 16 * s + r), fill=CORE)
    return big

def at(size, **kw):
    hi = render(size * 8, **kw)                     # supersample, then downscale
    return hi.resize((size, size), Image.LANCZOS)

at(32).save(f"{out_dir}/favicon-32x32.png")
at(192).save(f"{out_dir}/favicon-192x192.png")
at(512).save(f"{out_dir}/favicon-512x512.png")
at(180, full_bleed=True).convert("RGB").save(ROOT / "apple-touch-icon.png")  # iOS rounds corners itself
ico = [at(n) for n in (16, 32, 48)]
ico[2].save(ROOT / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)], append_images=ico[:2])

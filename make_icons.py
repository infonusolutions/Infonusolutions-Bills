"""Generate the PWA icons (192 / 512 / maskable) with Pillow.

If media/logos/<company logo> exists (Company Settings → logo) it is used as the
app icon; otherwise the branded invoice tile is drawn from scratch.

Run once:  python make_icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).parent
OUT = ROOT / "static" / "icons"
OUT.mkdir(parents=True, exist_ok=True)

SLATE = (51, 66, 91, 255)      # #33425B
RED = (243, 53, 53, 255)       # #F33535
WHITE = (255, 255, 255, 255)
ICE = (216, 233, 240, 255)     # #D8E9F0

# The uploaded company logo wins over the drawn tile when it exists.
LOGO_CANDIDATES = [
    ROOT / "media" / "logos" / "infonu-logo.jpg",
    ROOT / "media" / "logos" / "logo.png",
]


def find_logo() -> Path | None:
    for path in LOGO_CANDIDATES:
        if path.exists():
            return path
    matches = sorted((ROOT / "media" / "logos").glob("*")) if (ROOT / "media" / "logos").exists() else []
    return matches[0] if matches else None


def logo_icon(size: int, padding_ratio: float = 0.05) -> Image.Image:
    """White tile with the company logo centred (quiet zone for maskable icons)."""
    base = Image.new("RGBA", (size, size), WHITE)
    src = Image.open(find_logo()).convert("RGBA")
    inner = int(size * (1 - 2 * padding_ratio))
    src = src.resize((inner, inner), Image.LANCZOS)
    base.paste(src, ((size - inner) // 2, (size - inner) // 2), src)
    return base


def draw_icon(size: int, padding_ratio: float = 0.14) -> Image.Image:
    """Slate tile + white invoice card with a red header strip."""
    img = Image.new("RGBA", (size, size), SLATE)
    draw = ImageDraw.Draw(img)

    pad = int(size * padding_ratio)
    card = [pad, pad, size - pad, size - pad]
    radius = int(size * 0.06)
    draw.rounded_rectangle(card, radius=radius, fill=WHITE)

    # red header strip
    strip_h = int((card[3] - card[1]) * 0.22)
    draw.rounded_rectangle(
        [card[0], card[1], card[2], card[1] + strip_h + radius],
        radius=radius,
        fill=RED,
    )
    draw.rectangle(
        [card[0], card[1] + strip_h, card[2], card[1] + strip_h + radius],
        fill=RED,
    )

    # content lines
    inner_left = card[0] + int(size * 0.06)
    inner_right = card[2] - int(size * 0.06)
    line_h = max(3, int(size * 0.035))
    gap = int(size * 0.055)
    y = card[1] + strip_h + gap
    widths = [1.0, 0.8, 0.62]
    for i, w in enumerate(widths):
        right = int(inner_left + (inner_right - inner_left) * w)
        color = SLATE if i == 0 else ICE
        draw.rounded_rectangle([inner_left, y, right, y + line_h], radius=line_h // 2, fill=color)
        y += line_h + gap
        if y > card[3] - size * 0.05:
            break

    # small red total bar at the bottom-right of the card
    bar_w = int((inner_right - inner_left) * 0.45)
    bar_h = max(4, int(size * 0.045))
    bar_top = card[3] - int(size * 0.10) - bar_h
    if bar_top > y:
        draw.rounded_rectangle(
            [inner_right - bar_w, bar_top, inner_right, bar_top + bar_h],
            radius=bar_h // 2,
            fill=RED,
        )

    return img


def main():
    if find_logo():
        logo_icon(192).save(OUT / "icon-192.png")
        logo_icon(512).save(OUT / "icon-512.png")
        # maskable: extra quiet zone so the adaptive icon is never cropped
        logo_icon(512, padding_ratio=0.14).save(OUT / "icon-maskable-512.png")
        logo_icon(180).save(OUT / "apple-touch-icon.png")
        print("Logo icons written to", OUT, "from", find_logo())
        return
    draw_icon(192).save(OUT / "icon-192.png")
    draw_icon(512).save(OUT / "icon-512.png")
    # maskable: extra quiet zone so the adaptive icon is never cropped
    draw_icon(512, padding_ratio=0.22).save(OUT / "icon-maskable-512.png")
    draw_icon(180).save(OUT / "apple-touch-icon.png")
    print("Icons written to", OUT)


if __name__ == "__main__":
    main()

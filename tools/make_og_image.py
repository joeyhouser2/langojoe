"""Draw the link-preview image (reader/icons/og-image.png, 1200x630) from the bundled font and icon.

    python tools/make_og_image.py
"""
import io
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "reader" / "fonts"
W, H = 1200, 630
GROUND, PAGE, INK, MARGIN, VERDIGRIS, MADDER = "#10181f", "#17212a", "#e6ecea", "#a5b3bc", "#5cc0b6", "#e58a82"


def font(woff2: str, size: int, weight: int | None = None) -> ImageFont.FreeTypeFont:
    tt = TTFont(FONTS / woff2)
    tt.flavor = None
    buf = io.BytesIO()
    tt.save(buf)
    buf.seek(0)
    f = ImageFont.truetype(buf, size)
    if weight is not None:
        try:
            f.set_variation_by_axes([weight])
        except OSError:
            pass  # static font
    return f


def main() -> None:
    img = Image.new("RGB", (W, H), GROUND)
    d = ImageDraw.Draw(img)
    d.rectangle([0, H - 14, W, H], fill=VERDIGRIS)

    icon = Image.open(ROOT / "reader" / "icons" / "langojoe-256.png").convert("RGBA").resize((120, 120), Image.LANCZOS)
    img.paste(icon, (80, 78), icon)
    d.text((228, 70), "LangoJoe", font=font("eb-garamond-latin.woff2", 112, 500), fill=INK)

    body = font("eb-garamond-latin.woff2", 46)
    d.text((80, 250), "French, German and Polish classics,", font=body, fill=INK)
    d.text((80, 306), "with every word explained beside the text.", font=body, fill=INK)

    # The library's specimen: older spellings marked with a red dot.
    d.rounded_rectangle([80, 412, W - 80, 540], radius=6, fill=PAGE)
    d.rectangle([80, 412, 86, 540], fill=VERDIGRIS)
    spec = font("eb-garamond-latin.woff2", 50)
    x, y = 120, 440
    for word, hist in [("C’est ", False), ("icy", True), (" un livre de bonne ", False), ("foy", True), (".", False)]:
        d.text((x, y), word, font=spec, fill=INK)
        w = d.textlength(word, font=spec)
        if hist:
            d.ellipse([x + w + 1, y + 10, x + w + 12, y + 21], fill=MADDER)
            x += 9
        x += w
    note = font("eb-garamond-italic-latin.woff2", 34)
    d.text((x + 30, y + 12), "1580 spelling, explained", font=note, fill=MARGIN)

    out = ROOT / "reader" / "icons" / "og-image.png"
    img.save(out, optimize=True)
    print(f"Wrote {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()

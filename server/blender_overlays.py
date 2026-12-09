"""Render the 360 transparent typography overlays for the Blender seamount dive."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "blender_overlay"
ARIAL = "/System/Library/Fonts/Supplemental/Arial.ttf"
GEORGIA = "/System/Library/Fonts/Supplemental/Georgia.ttf"

W, H, FPS, N = 1920, 1080, 24, 360

FEATURE = "sm-00f7478069cd"


def alpha(t: float, start: float, end: float, fade: float = 0.5) -> float:
    if t < start or t > end:
        return 0.0
    return min(1.0, (t - start) / fade, (end - t) / fade)


def write(draw, text, xy, font, fill, a: float) -> None:
    if a <= 0:
        return
    draw.text(
        xy,
        text,
        font=font,
        fill=fill + (int(255 * a),),
        stroke_width=2,
        stroke_fill=(0, 0, 0, int(140 * a)),
    )


def main() -> None:
    big = ImageFont.truetype(GEORGIA, 68)
    mid = ImageFont.truetype(GEORGIA, 46)
    small = ImageFont.truetype(ARIAL, 18)
    tiny = ImageFont.truetype(ARIAL, 14)
    mark = ImageFont.truetype(ARIAL, 26)

    OUT.mkdir(parents=True, exist_ok=True)
    for i in range(N):
        t = i / FPS
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)

        # Top fade: softens the water/sky seam and frames the mark.
        for y in range(170):
            a = int(150 * (1 - y / 170) ** 2)
            d.line([(0, y), (W, y)], fill=(0, 6, 8, a))

        write(d, "ABYSS", (70, 54), mark, (230, 250, 255), 0.72)
        write(d, "SONAR SURFACE · NCEI MULTIBEAM", (70, 88), tiny, (140, 170, 180), 0.6)
        write(d, "VERTICAL EXAGGERATION 8×", (W - 360, 54), tiny, (140, 170, 180), 0.55)

        a = alpha(t, 0.2, 3.4)
        write(d, "1,313 m", (90, H - 230), big, (242, 251, 253), a)
        write(d, f"DIRECT MULTIBEAM · {FEATURE}", (96, H - 150), small, (0, 240, 255), a)

        a = alpha(t, 3.6, 7.6)
        write(d, "A seamount with no name.", (90, H - 150), mid, (242, 251, 253), a)

        a = alpha(t, 8.0, 11.6)
        write(d, "No catalog match within 20 km.", (90, H - 150), mid, (242, 251, 253), a)

        a = alpha(t, 12.0, 15.0, 0.6)
        write(d, "35 review candidates. 0 confirmed.", (90, H - 195), mid, (242, 251, 253), a)
        write(d, "Next: a ship.", (96, H - 125), small, (255, 184, 0), a)

        im.save(OUT / f"overlay_{i:04d}.png")

    print(f"overlays: {N}")


if __name__ == "__main__":
    main()

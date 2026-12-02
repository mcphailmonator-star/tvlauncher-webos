#!/usr/bin/env python3
"""Generate crisp webOS app and Homebrew Channel PNG icons for tvlauncher Manager."""
from pathlib import Path
from PIL import Image, ImageDraw


def render_icon(size: int) -> Image.Image:
    # Render at 4x supersampling for clean anti-aliased edges.
    scale = 4
    w = size * scale
    img = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Background vertical gradient (#0f172a -> #1e1b4b) inside rounded square.
    bg = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    bg_px = bg.load()
    for y in range(w):
        t = y / max(1, w - 1)
        r = int(15 + (28 - 15) * t)
        g = int(23 + (25 - 23) * t)
        b = int(42 + (70 - 42) * t)
        for x in range(w):
            bg_px[x, y] = (r, g, b, 255)

    mask = Image.new("L", (w, w), 0)
    mdraw = ImageDraw.Draw(mask)
    pad = int(w * 0.04)
    radius = int(w * 0.20)
    mdraw.rounded_rectangle([pad, pad, w - pad, w - pad], radius=radius, fill=255)
    img.paste(bg, (0, 0), mask)

    # Subtle top-left accent glow border.
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        [pad, pad, w - pad, w - pad],
        radius=radius,
        outline=(56, 189, 248, 120),
        width=max(2, int(w * 0.018)),
    )

    # Minimal TV frame silhouette (Android TV / modern launcher motif).
    tv_l = int(w * 0.16)
    tv_t = int(w * 0.18)
    tv_r = int(w * 0.84)
    tv_b = int(w * 0.68)
    tv_rad = int(w * 0.06)
    draw.rounded_rectangle(
        [tv_l, tv_t, tv_r, tv_b],
        radius=tv_rad,
        fill=(15, 23, 42, 230),
        outline=(226, 232, 240, 235),
        width=max(3, int(w * 0.032)),
    )

    # Inside screen: hero banner + 3 launcher app tiles.
    in_pad = int(w * 0.055)
    sx1, sy1, sx2, sy2 = tv_l + in_pad, tv_t + in_pad, tv_r - in_pad, tv_b - in_pad
    hero_b = sy1 + int((sy2 - sy1) * 0.48)
    draw.rounded_rectangle(
        [sx1, sy1, sx2, hero_b],
        radius=int(w * 0.025),
        fill=(14, 165, 233, 255),
    )

    # Play triangle accent inside hero banner.
    cx = (sx1 + sx2) // 2
    cy = (sy1 + hero_b) // 2
    tri_r = max(4, int(w * 0.055))
    draw.polygon(
        [
            (cx - int(tri_r * 0.65), cy - tri_r),
            (cx - int(tri_r * 0.65), cy + tri_r),
            (cx + int(tri_r * 1.05), cy),
        ],
        fill=(255, 255, 255, 245),
    )

    # Three app cards along bottom of TV screen.
    row_t = hero_b + int(w * 0.032)
    row_b = sy2
    gap = int(w * 0.028)
    card_w = (sx2 - sx1 - gap * 2) // 3
    card_colors = [
        (99, 102, 241, 255),   # Indigo
        (244, 63, 94, 255),    # Rose (webOS accent)
        (16, 185, 129, 255),   # Emerald
    ]
    for i, col in enumerate(card_colors):
        cx1 = sx1 + i * (card_w + gap)
        cx2 = cx1 + card_w
        draw.rounded_rectangle(
            [cx1, row_t, cx2, row_b],
            radius=int(w * 0.02),
            fill=col,
        )

    # Clean TV stand bar below screen.
    stand_y = int(w * 0.76)
    stand_h = max(3, int(w * 0.042))
    draw.rounded_rectangle(
        [int(w * 0.34), stand_y, int(w * 0.66), stand_y + stand_h],
        radius=stand_h // 2,
        fill=(148, 163, 184, 235),
    )

    return img.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    out_dir = Path(__file__).resolve().parent.parent / "app" / "assets"
    out_dir.mkdir(parents=True, exist_ok=True)
    for size in (80, 130, 160):
        out = out_dir / f"icon{size}.png"
        render_icon(size).save(out, format="PNG", optimize=True)
        print(f"wrote {out} ({size}x{size})")


if __name__ == "__main__":
    main()

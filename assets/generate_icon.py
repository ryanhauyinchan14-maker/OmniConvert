"""Generate the OmniConvert multi-resolution Windows icon and PNG logo."""
from pathlib import Path
from PIL import Image, ImageDraw

ASSETS_DIR = Path(__file__).resolve().parent


def create_icon_image(size: int = 512) -> Image.Image:
    """Render a crisp indigo-to-violet squircle with a dual-arrow conversion emblem."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    px = img.load()

    margin = int(size * 0.04)
    radius = int(size * 0.22)
    inner_min = margin
    inner_max = size - margin - 1

    # Draw gradient squircle mask
    mask = Image.new("L", (size, size), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle([inner_min, inner_min, inner_max, inner_max], radius=radius, fill=255)

    # Diagonal indigo -> violet -> cyan-accent gradient
    grad = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gpx = grad.load()
    span = max(1, (inner_max - inner_min) * 2)
    for y in range(inner_min, inner_max + 1):
        for x in range(inner_min, inner_max + 1):
            t = ((x - inner_min) + (y - inner_min)) / span
            # Deep indigo (#3730a3) -> vibrant violet (#7c3aed) -> sky (#0ea5e9)
            if t < 0.65:
                u = t / 0.65
                r = int(55 + (124 - 55) * u)
                g = int(48 + (58 - 48) * u)
                b = int(163 + (237 - 163) * u)
            else:
                u = (t - 0.65) / 0.35
                r = int(124 + (14 - 124) * u)
                g = int(58 + (165 - 58) * u)
                b = int(237 + (233 - 237) * u)
            gpx[x, y] = (r, g, b, 255)

    img = Image.composite(grad, img, mask)
    draw = ImageDraw.Draw(img)

    # Subtle inner border highlight
    stroke_w = max(2, int(size * 0.015))
    draw.rounded_rectangle(
        [inner_min + stroke_w, inner_min + stroke_w, inner_max - stroke_w, inner_max - stroke_w],
        radius=max(4, radius - stroke_w),
        outline=(255, 255, 255, 55),
        width=stroke_w,
    )

    # Central crisp white dual-arrow conversion emblem
    cx = size / 2
    cy = size / 2
    s = size * 0.30
    lw = max(4, int(size * 0.068))

    # Top arrow: left to right
    y1 = cy - s * 0.36
    x_left = cx - s * 0.92
    x_right = cx + s * 0.82
    draw.line([(x_left, y1), (x_right - s * 0.15, y1)], fill=(255, 255, 255, 250), width=lw)
    # Round left cap
    r_cap = lw / 2
    draw.ellipse([x_left - r_cap, y1 - r_cap, x_left + r_cap, y1 + r_cap], fill=(255, 255, 255, 250))
    # Top arrowhead
    ah = s * 0.44
    draw.polygon(
        [
            (x_right + s * 0.15, y1),
            (x_right - ah * 0.72, y1 - ah * 0.65),
            (x_right - ah * 0.72, y1 + ah * 0.65),
        ],
        fill=(255, 255, 255, 250),
    )

    # Bottom arrow: right to left
    y2 = cy + s * 0.36
    xb_left = cx - s * 0.82
    xb_right = cx + s * 0.92
    draw.line([(xb_left + s * 0.15, y2), (xb_right, y2)], fill=(224, 242, 254, 245), width=lw)
    draw.ellipse([xb_right - r_cap, y2 - r_cap, xb_right + r_cap, y2 + r_cap], fill=(224, 242, 254, 245))
    draw.polygon(
        [
            (xb_left - s * 0.15, y2),
            (xb_left + ah * 0.72, y2 - ah * 0.65),
            (xb_left + ah * 0.72, y2 + ah * 0.65),
        ],
        fill=(224, 242, 254, 245),
    )

    return img


def main() -> None:
    png_path = ASSETS_DIR / "omniconvert.png"
    ico_path = ASSETS_DIR / "omniconvert.ico"
    base = create_icon_image(512)
    base.save(png_path, format="PNG")
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    base.save(ico_path, format="ICO", sizes=sizes)
    print(f"Generated {png_path} and {ico_path}")


if __name__ == "__main__":
    main()

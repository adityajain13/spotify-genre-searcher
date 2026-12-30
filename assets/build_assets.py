"""Regenerates the icon and installer images from the SVGs. Needs rsvg-convert and Pillow."""
import io
import os
import subprocess

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
BLACK = (18, 18, 18)


def render(svg, size):
    png = subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size), os.path.join(HERE, svg)],
                         check=True, capture_output=True).stdout
    return Image.open(io.BytesIO(png)).convert("RGBA")


def main():
    # The beamed note blurs below 32 px, so small sizes use a simpler drawing.
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    frames = [render("icon-small.svg" if s <= 24 else "icon.svg", s) for s in sizes]
    frames[-1].save(os.path.join(HERE, "icon.ico"), sizes=[(s, s) for s in sizes], append_images=frames[:-1])
    render("icon.svg", 256).save(os.path.join(HERE, "icon.png"))
    render("icon-small.svg", 64).save(os.path.join(HERE, "tray.png"))
    for scale in (1, 2):
        # Welcome and Finished pages: 164x314 at 100% DPI.
        side = Image.new("RGB", (164 * scale, 314 * scale), BLACK)
        glyph = render("icon.svg", 190 * scale)
        side.paste(glyph, (-13 * scale, 56 * scale), glyph)
        side.save(os.path.join(HERE, f"wizard-side-{scale}x.png"))
        glyph = render("icon.svg", 58 * scale)
        small = Image.new("RGB", glyph.size, BLACK)
        small.paste(glyph, (0, 0), glyph)
        small.save(os.path.join(HERE, f"wizard-small-{scale}x.png"))


if __name__ == "__main__":
    main()

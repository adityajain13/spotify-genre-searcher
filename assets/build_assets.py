"""Regenerates the icon images from the SVGs. Needs rsvg-convert and Pillow.

The installer keeps its own copies: setup/icons/icon.png, setup/icons/icon.ico and setup/ui/icon.png.
Copy them again after this runs.
"""
import io
import os
import subprocess

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))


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


if __name__ == "__main__":
    main()

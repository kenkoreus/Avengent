"""Explicit local capture of a user-selected rectangle. No Discord entry point."""

import argparse

from PIL import ImageGrab

from infrastructure.projects import prepare_project
from infrastructure.storage import project_root


def main():
    p = argparse.ArgumentParser()
    p.add_argument("task")
    p.add_argument("scene", type=int)
    p.add_argument("--box", nargs=4, type=int, required=True, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    args = p.parse_args()
    x, y, r, b = args.box
    if args.scene < 0 or min(x, y) < 0 or not (0 < r - x <= 3840 and 0 < b - y <= 2160):
        p.error("Invalid scene or capture rectangle")
    folder = prepare_project(project_root(), args.task) / "visuals" / "assets"
    folder.mkdir(exist_ok=True)
    target = folder / f"capture_{args.scene:03}.png"
    if input(f"Capture rectangle {args.box} locally? Type CAPTURE to continue: ") != "CAPTURE":
        return
    with ImageGrab.grab(bbox=tuple(args.box)) as image, target.open("xb") as out:
        image.save(out, "PNG")
    print(f"Saved {target.name}. Review the image and add its license before using /visual.")


if __name__ == "__main__":
    main()

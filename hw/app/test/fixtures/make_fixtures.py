#!/usr/bin/env python3
"""Generate StormEye test uploads documented in TEST-DATA.md."""
from __future__ import annotations

import argparse
import io
import shutil
import sys
from pathlib import Path

from PIL import Image

OUT = Path(__file__).resolve().parent / "out"
SIZES = {"p10_size_lt.png": 5_242_879, "p10_size_eq.png": 5_242_880,
         "p10_size_gt.png": 5_242_881}


def png_data(size: tuple[int, int], color=(128, 128, 128)) -> bytes:
    stream = io.BytesIO()
    Image.new("RGB", size, color).save(stream, format="PNG", optimize=False)
    return stream.getvalue()


def write_png(name: str, size=(128, 128), color=(128, 128, 128), target=None) -> None:
    data = png_data(size, color)
    if target is not None:
        if len(data) > target:
            raise ValueError(f"PNG larger than target size: {name}")
        data += bytes(target - len(data))  # PNG readers ignore bytes after IEND.
    (OUT / name).write_bytes(data)


def create() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    for p in (34, 35, 36, 39, 40, 41, 45, 65, 66, 69, 70, 71, 72, 90):
        write_png(f"p{p}.png")
    for name in ("p10.png", "p72_a.png", "p72_b.png", "house.png", "p10_fail2.png", "p10_poison.png"):
        write_png(name)
    for n in range(1, 32):
        write_png(f"p10_{n:02d}.png")

    for rows in (59, 60, 61):
        image = Image.new("RGB", (100, 100), (128, 128, 128))
        for y in range(rows):
            for x in range(100):
                image.putpixel((x, y), (255, 255, 255))
        image.save(OUT / f"p10_cloud{rows}.png", format="PNG")
        if rows == 61:
            image.save(OUT / "p90_cloud61.png", format="PNG")
    for width in (99, 100, 101):
        write_png(f"p10_w{width}.png", (width, 128))
    write_png("p90_w99.png", (99, 128))
    for name, target in SIZES.items():
        write_png(name, target=target)
    (OUT / "notes.txt").write_text("StormEye fixture notes\n", encoding="utf-8", newline="\n")
    jpg = io.BytesIO()
    Image.new("RGB", (128, 128), (128, 128, 128)).save(jpg, format="JPEG", quality=90)
    (OUT / "p10.jpg").write_bytes(jpg.getvalue())


def verify() -> list[str]:
    expected = {f"p{p}.png" for p in (34, 35, 36, 39, 40, 41, 45, 65, 66, 69, 70, 71, 72, 90)}
    expected.update(("p10.png", "p72_a.png", "p72_b.png", "house.png", "p10_fail2.png", "p10_poison.png",
                     "p90_w99.png", "notes.txt", "p10.jpg"))
    expected.update(f"p10_{n:02d}.png" for n in range(1, 32))
    expected.update(("p10_cloud59.png", "p10_cloud60.png", "p10_cloud61.png", "p90_cloud61.png"))
    expected.update(f"p10_w{w}.png" for w in (99, 100, 101))
    expected.update(SIZES)
    errors = []
    if not OUT.is_dir():
        return [f"missing output directory {OUT}"]
    actual = {p.name for p in OUT.iterdir() if p.is_file()}
    errors.extend(f"missing {name}" for name in sorted(expected - actual))
    errors.extend(f"unexpected {name}" for name in sorted(actual - expected))
    for name, size in SIZES.items():
        path = OUT / name
        if path.exists() and path.stat().st_size != size:
            errors.append(f"{name}: expected {size} bytes, got {path.stat().st_size}")
    for rows in (59, 60, 61):
        path = OUT / f"p10_cloud{rows}.png"
        if path.exists():
            with Image.open(path) as image:
                image.load()
                whites = sum(px == (255, 255, 255) for px in image.convert("RGB").getdata())
                if image.size != (100, 100) or whites != rows * 100:
                    errors.append(f"{path.name}: expected {rows * 100} white pixels, got {whites}")
    for width in (99, 100, 101):
        path = OUT / f"p10_w{width}.png"
        if path.exists():
            with Image.open(path) as image:
                image.load()
                if image.size != (width, 128):
                    errors.append(f"{path.name}: expected {(width, 128)}, got {image.size}")
    for name in sorted(n for n in expected if n.endswith(".png") and "cloud" not in n and "_w" not in n and "_size" not in n):
        path = OUT / name
        if path.exists():
            try:
                with Image.open(path) as image:
                    image.load()
                    if image.size != (128, 128) or image.convert("RGB").getpixel((0, 0)) != (128, 128, 128):
                        errors.append(f"{name}: expected gray 128x128 PNG")
            except Exception as exc:
                errors.append(f"{name}: invalid PNG ({exc})")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="check generated files")
    args = parser.parse_args()
    if not args.check:
        create()
    errors = verify()
    if errors:
        print("Fixture check failed:\n" + "\n".join(f"- {error}" for error in errors), file=sys.stderr)
        return 1
    print(f"Fixture check passed: {len(list(OUT.iterdir()))} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

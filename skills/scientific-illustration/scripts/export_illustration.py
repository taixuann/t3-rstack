#!/usr/bin/env python3
"""
export_illustration.py — Deterministic SVG -> PDF + PNG exporter & QA checker.

Checks:
- Valid XML/SVG with physical mm width/height and viewBox
- Minimum printed font-size floor (default 5.5 pt)
- Exports vector PDF and 300/600 DPI PNG via `rsvg-convert`
- Optional `--grayscale` monochrome QA proof (via Pillow) for silhouette & luminance verification
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

PT_TO_MM = 0.352777778


def check_svg(svg_path: Path, min_font_pt: float = 5.5) -> list[str]:
    warnings: list[str] = []
    tree = ET.parse(svg_path)
    root = tree.getroot()
    if not root.attrib.get("viewBox"):
        warnings.append("Missing viewBox attribute on <svg>.")
    for dim in ("width", "height"):
        val = root.attrib.get(dim, "")
        if not val.endswith("mm"):
            warnings.append(f"Canvas {dim}='{val}' is not in physical millimeters (mm).")
    for elem in root.iter():
        tag = elem.tag.split("}")[-1]
        if tag == "text":
            fs = elem.attrib.get("font-size")
            if fs:
                try:
                    val_mm = float(fs.replace("mm", "").replace("px", ""))
                    val_pt = val_mm / PT_TO_MM
                    if val_pt < min_font_pt - 0.05:
                        txt = "".join(elem.itertext()).strip()[:30]
                        warnings.append(f"Text below {min_font_pt} pt floor ({val_pt:.1f} pt): '{txt}'")
                except ValueError:
                    pass
    return warnings


def export(svg_path: Path, dpi: int = 300, grayscale: bool = False) -> tuple[Path, Path, Path | None]:
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        raise RuntimeError("rsvg-convert not found on PATH. Install librsvg (e.g. `brew install librsvg`).")
    pdf_path = svg_path.with_suffix(".pdf")
    png_path = svg_path.with_suffix(".png")

    subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf_path), str(svg_path)], check=True)
    subprocess.run(
        [rsvg, "-f", "png", "-d", str(dpi), "-p", str(dpi), "-o", str(png_path), str(svg_path)],
        check=True,
    )

    gray_path: Path | None = None
    if grayscale:
        try:
            from PIL import Image
            gray_path = svg_path.with_name(f"{svg_path.stem}_gray.png")
            Image.open(png_path).convert("L").save(gray_path)
        except ImportError:
            print("Warning: Pillow not installed; skipping grayscale QA proof.", file=sys.stderr)
    return pdf_path, png_path, gray_path


def main() -> int:
    ap = argparse.ArgumentParser(description="Export SVG scientific illustration to vector PDF and high-DPI PNG.")
    ap.add_argument("svg", type=Path, help="Input .svg file")
    ap.add_argument("--dpi", type=int, default=300, help="PNG resolution (default: 300)")
    ap.add_argument("--min-font-pt", type=float, default=5.5, help="Minimum printed font floor in pt (default: 5.5)")
    ap.add_argument("--grayscale", action="store_true", help="Also write <stem>_gray.png monochrome QA proof")
    args = ap.parse_args()

    warns = check_svg(args.svg, min_font_pt=args.min_font_pt)
    pdf_path, png_path, gray_path = export(args.svg, dpi=args.dpi, grayscale=args.grayscale)
    print(f"Exported:\n  SVG: {args.svg}\n  PDF: {pdf_path}\n  PNG: {png_path} ({args.dpi} DPI)")
    if gray_path:
        print(f"  GRAY QA: {gray_path}")
    if warns:
        print("QA Warnings:")
        for w in warns:
            print(f"  - {w}")
    else:
        print("QA Check: PASS (valid mm SVG, all text >= floor)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

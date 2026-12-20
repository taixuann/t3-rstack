#!/usr/bin/env python3
"""
Example 2 (Track A - Composite): Live vector annotation overlay for 02_milano_qpc_blender.py.
Demonstrates zero-blend contrast halos (`halo=True`) for in-figure labels over busy 3D atomic clusters
and strict horizontal panel alignment.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
from sci_illus import Canvas, PALETTE, pt  # noqa: E402
import export_illustration as exp  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("/tmp/sci_illus_out"))
    args = ap.parse_args()

    w, h = 178.0, 64.0  # Wiley / Adv. Mater. double-column width
    c = Canvas(w, h, bg="#FFFFFF")

    c.layer("main")
    img_w = 174.0
    img_h = img_w * (760.0 / 2400.0)
    c.embed_png(args.out / "02_milano_qpc_raw.png", 2.0, 6.0, img_w, img_h)

    c.layer("annotations")
    # Shared top baseline for all panel letters
    c.panel_label("a", 2.5, 2.0, size_pt=10.5)
    c.panel_label("b", 61.0, 2.0, size_pt=10.5)
    c.panel_label("c", 119.5, 2.0, size_pt=10.5)

    # Panel a: external labels with crisp leaders (zero blending)
    c.rich_text(38.0, 7.5, [("O", {}), ("2", {"sub": True}), ("/H", {}), ("2", {"sub": True}), ("O", {})], size_pt=8.2, fill=PALETTE["ink_dark"], anchor="middle")
    c.rich_text(16.5, 11.5, [("MeO", {}), ("x", {"sub": True})], size_pt=8.0, fill=PALETTE["ink_dark"], anchor="middle")
    c.line(17.5, 13.0, 26.5, 28.5, stroke=PALETTE["ink_dark"], stroke_width=pt(0.7))

    c.text(31.5, 49.0, "Me", size_pt=8.0, fill=PALETTE["ink_dark"], anchor="middle", halo=True, halo_pt=2.0)
    c.line(31.5, 45.8, 35.0, 35.0, stroke=PALETTE["ink_dark"], stroke_width=pt(0.7))

    c.rich_text(
        31.0, 60.5,
        [("Me + ", {}), ("y", {"italic": True}), ("O", {}), ("2", {"sub": True}), (" → MeO", {}), ("x", {"sub": True})],
        size_pt=8.0, fill=PALETTE["ink_dark"], anchor="middle",
    )

    # Panel b: haloed in-figure labels so T↑ and e⁻ NEVER blend into 3D spheres
    c.text(90.5, 24.5, "T↑", size_pt=8.5, weight="bold", fill=PALETTE["ink_dark"], anchor="middle", halo=True, halo_pt=2.2)
    c.arrow(110.5, 36.2, 95.5, 36.2, color="ink_dark", stroke_pt=1.15, small=True)
    c.rich_text(104.5, 34.0, [("e", {"bold": True}), ("−", {"sup": True, "bold": True})], size_pt=8.5, fill=PALETTE["ink_dark"], anchor="middle", halo=True, halo_pt=2.2)

    # Panel c: haloed E⃗ and e⁰
    c.text(148.5, 25.2, "E⃗", size_pt=8.8, weight="bold", fill=PALETTE["ink_dark"], anchor="middle", halo=True, halo_pt=2.2)
    c.arrow(155.5, 25.0, 149.2, 30.8, color="ink_dark", stroke_pt=1.15, small=True)
    c.arrow(168.5, 36.5, 153.5, 36.5, color="ink_dark", stroke_pt=1.15, small=True)
    c.rich_text(162.5, 34.3, [("e", {"bold": True}), ("0", {"sup": True, "bold": True})], size_pt=8.5, fill=PALETTE["ink_dark"], anchor="middle", halo=True, halo_pt=2.2)

    svg_path = c.save(args.out / "02_milano_qpc.svg")
    warns = exp.check_svg(svg_path)
    exp.export(svg_path, dpi=300, grayscale=True)
    print(f"Composited {svg_path} (warnings={len(warns)})")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Example 2 (Track A - Render): 3-Panel 3D Atomic-Cluster QPC Filaments (Milano et al., Adv. Mater. 2022, Fig. 6a-c).
Uses 2D Orthographic (`ortho-front`) camera mode with multi-depth organic 3D sphere packing
and soft Cycles ambient occlusion (zero cartoon outlines).

Usage:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python 02_milano_qpc_blender.py -- --out /tmp/sci_illus_out
"""
from __future__ import annotations

import argparse
import math
import random
import sys
from pathlib import Path
import bpy

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
import blender_kit as bk  # noqa: E402


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("/tmp/sci_illus_out"))
    ap.add_argument("--samples", type=int, default=40)
    return ap.parse_args(argv)


def main():
    args = parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    scene = bk.setup_studio(res_x=2400, res_y=760, samples=args.samples, exposure=-0.45, world_strength=0.45)

    m_red = bk.create_sphere_mesh("RedMesh", 0.165, "atom_red")
    m_grey = bk.create_sphere_mesh("GreyMesh", 0.165, "atom_grey")
    m_yellow = bk.create_sphere_mesh("YellowMesh", 0.162, "atom_yellow")
    m_green = bk.create_sphere_mesh("GreenMesh", 0.145, "atom_green")
    m_brown = bk.create_sphere_mesh("BrownMesh", 0.155, "atom_brown")

    def place(mesh, x, y, z, idx):
        o = bpy.data.objects.new(f"{mesh.name}_{idx}", mesh)
        o.location = (x, y, z)
        bpy.context.collection.objects.link(o)

    def build_panel(x_center: float, panel_idx: int, with_shell: bool, pinched: bool):
        rng = random.Random(100 + panel_idx * 17)
        spacing = 0.16 * 1.92
        w_half, h_half = 2.65, 1.65
        idx = 0

        for layer_z in (-0.36, -0.14, 0.08):
            rows = int((2 * h_half) / (spacing * 0.86)) + 1
            cols = int((2 * w_half) / spacing) + 1
            for ri in range(rows):
                for ci in range(cols):
                    lx = -w_half + ci * spacing + (spacing * 0.5 if ri % 2 else 0.0)
                    ly = -h_half + ri * spacing * 0.86
                    if abs(lx) > w_half or abs(ly) > h_half:
                        continue
                    if lx < -w_half + 0.80:
                        place(m_red, x_center + lx + rng.uniform(-0.025, 0.025), layer_z + rng.uniform(-0.03, 0.03), ly + rng.uniform(-0.025, 0.025), idx)
                        idx += 1
                        continue
                    if lx > w_half - 0.72:
                        place(m_grey, x_center + lx + rng.uniform(-0.025, 0.025), layer_z + rng.uniform(-0.03, 0.03), ly + rng.uniform(-0.025, 0.025), idx)
                        idx += 1
                        continue
                    if abs(ly) < 0.44:
                        continue
                    pore = (abs(lx - 0.35) < 0.32 and ly > 1.05) or (abs(lx + 0.55) < 0.25 and abs(ly - 0.95) < 0.25)
                    if (pore and rng.random() < 0.85) or rng.random() < 0.14:
                        continue
                    jx, jy, jz = rng.uniform(-0.065, 0.065), rng.uniform(-0.065, 0.065), layer_z + rng.uniform(-0.05, 0.05)
                    if layer_z < -0.10 and rng.random() < 0.095:
                        place(m_green, x_center + lx + jx, jz - 0.12, ly + jy, idx)
                    else:
                        place(m_yellow, x_center + lx + jx, jz, ly + jy, idx)
                    idx += 1

        n_x = 20
        for xi in range(n_x):
            lx = -w_half + 0.68 + xi * ((2 * w_half - 1.38) / (n_x - 1))
            half_t = (0.11 + 0.24 * (1.0 - math.exp(-((abs(lx - 0.10) / 0.55) ** 2)))) if pinched else (0.31 + 0.03 * math.sin(lx * 2.2))
            for fz in (0.10, -0.14, -0.34):
                n_y = max(1, int(round((2 * half_t) / 0.21)))
                for yi in range(n_y):
                    frac = 0.0 if n_y == 1 else (yi / (n_y - 1) - 0.5) * 2.0
                    place(m_red, x_center + lx + rng.uniform(-0.03, 0.03), fz + rng.uniform(-0.035, 0.035), frac * half_t + rng.uniform(-0.035, 0.035), idx)
                    idx += 1
            if with_shell:
                for side in (-1, 1):
                    place(m_brown, x_center + lx + rng.uniform(-0.035, 0.035), -0.38 + rng.uniform(-0.035, 0.035), side * (half_t + 0.16) + rng.uniform(-0.035, 0.035), idx)
                    idx += 1

    # Panels a (left), b (middle), c (right)
    build_panel(-6.3, 0, with_shell=True, pinched=False)
    build_panel(0.0, 1, with_shell=False, pinched=True)
    build_panel(6.3, 2, with_shell=False, pinched=True)

    bk.add_area_light("KeyFrontTop", (-4.5, -9.5, 7.5), (0.0, 0.0, 0.0), energy=1200, size=10.0)
    bk.add_area_light("FillRight", (8.0, -9.0, 3.5), (0.0, 0.0, 0.0), energy=650, size=12.0)

    cam = bk.setup_camera(scene, mode="ortho-front", target=(0.0, 0.0, 0.0), distance=10.0, ortho_scale=18.8)
    bk.export_landmarks(
        scene,
        cam,
        {
            "panel_a_shell": (-6.6, -0.4, 0.48),
            "panel_a_core": (-6.0, -0.4, 0.0),
            "panel_b_pinch": (0.10, -0.4, 0.0),
            "panel_c_pinch": (6.40, -0.4, 0.0),
        },
        args.out / "02_milano_qpc_landmarks.json",
    )

    out_png = args.out / "02_milano_qpc_raw.png"
    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)
    print(f"Rendered {out_png}")


if __name__ == "__main__":
    main()

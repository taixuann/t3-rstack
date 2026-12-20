#!/usr/bin/env python3
"""
render_blender.py — Constraint-snapped Blender 5.0 renderer for `hong-1t1r/illustration.yaml`.
Called automatically by `build_hong_1t1r.py` for `clay` and `cad-line` styles.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path
import bpy

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
import blender_kit as bk  # noqa: E402


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", type=Path, required=True)
    ap.add_argument("--style", choices=["clay", "cad-line"], required=True)
    ap.add_argument("--out-png", type=Path, required=True)
    ap.add_argument("--out-landmarks", type=Path, required=True)
    ap.add_argument("--samples", type=int, default=40)
    return ap.parse_args(argv)


def main():
    args = parse_args()
    data = json.loads(args.layout.read_text(encoding="utf-8"))
    boxes = {k: bk.BoxBounds(**v) for k, v in data["boxes"].items()}
    mats = data["materials"]
    cam_cfg = data["camera"]
    geom = data["geometry"]

    scene = bk.setup_studio(style=args.style, res_x=1800, res_y=1170, samples=args.samples)

    # 1. Structural slabs (constraint-snapped BoxBounds from shared layout)
    bk.add_box_bounds("Substrate", boxes["substrate"], mats["substrate"], bevel_width=0.022)
    bk.add_box_bounds("GateElectrode", boxes["gate"], mats["gate_electrode"], bevel_width=0.028)
    bk.add_box_bounds("GateDielectric", boxes["gate_oxide"], mats["gate_oxide"], bevel_width=0.022)
    bk.add_box_bounds("DrainElectrode", boxes["drain"], mats["drain_electrode"], bevel_width=0.032)
    bk.add_box_bounds("SourceElectrode", boxes["source"], mats["source_electrode"], bevel_width=0.032)

    # 2. 2D Hexagonal MoS2 monolayer spanning exact channel gap with real Mo-S bonds
    mos2_b = boxes["mos2"]
    a = 0.24
    z_mo = mos2_b.cz
    dz_s = 0.062
    mo_pts, s_pts, bond_pairs = [], [], []
    # Exact symmetric grid centered in the channel
    ny = int((mos2_b.sy - 0.14) / (a * math.sqrt(3) * 0.5))
    y_start = mos2_b.cy - (ny * a * math.sqrt(3) * 0.5) * 0.5
    nx = int((mos2_b.sx - 0.06) / a)
    x_start = mos2_b.cx - (nx * a) * 0.5

    for r in range(ny + 1):
        y = y_start + r * a * math.sqrt(3) * 0.5
        shift = 0.5 * a if r % 2 else 0.0
        for c in range(nx + 1):
            x = x_start + c * a + shift
            # Strict inset: zero Mo sphere intrusion onto drain or source pads
            if not (mos2_b.x0 <= x <= mos2_b.x1):
                continue
            p_mo = (x, y, z_mo)
            mo_pts.append(p_mo)
            # Trigonal prismatic S atoms strictly inside mos2_b
            sx = x + a * 0.30
            sy = y + a * 0.17
            if mos2_b.x0 <= sx <= mos2_b.x1 and mos2_b.y0 <= sy <= mos2_b.y1:
                p_st = (sx, sy, z_mo + dz_s)
                p_sb = (sx, sy, z_mo - dz_s)
                s_pts.extend([p_st, p_sb])
                if geom.get("mos2_bonds", True):
                    bond_pairs.append((p_mo, p_st))
                    bond_pairs.append((p_mo, p_sb))

    if bond_pairs:
        bk.add_bond_cylinders("MoSBond", bond_pairs, radius=0.015, mat_name=mats["bond"])
    bk.add_sphere_batch("Mo", mo_pts, 0.050, mats["mos2_mo"])
    bk.add_sphere_batch("S", s_pts, 0.040, mats["mos2_s"])

    # 3. RRAM dielectric (noise-free alpha glass) + Top electrode + seated filament
    rram = boxes["rram_oxide"]
    top_e = boxes["top_electrode"]
    drain = boxes["drain"]

    # Draw solid/atomic filament BEFORE transparent glass block
    if geom.get("show_filament", True):
        rng = random.Random(42)
        fx, fy = rram.cx, rram.cy
        r_sil, r_blu = 0.105, 0.112
        # Upper silver funnel anchored right at top_e.z0
        z_hi = top_e.z0 - r_sil * 0.65
        z_mid = drain.z1 + rram.sz * 0.42
        silver_pts = []
        levels = 6
        for i in range(levels):
            t = i / (levels - 1)
            z = z_hi * (1 - t) + z_mid * t
            rad = 0.88 * (1 - t) ** 1.25 + 0.11
            cnt = max(2, int(round(16 * (1 - t) ** 1.15 + 2)))
            for k in range(cnt):
                ang = 2 * math.pi * k / cnt + rng.uniform(-0.18, 0.18)
                rr = rad * rng.uniform(0.82, 1.0) if cnt > 3 else rad * rng.uniform(0.15, 0.75)
                silver_pts.append((fx + rr * math.cos(ang), fy + rr * math.sin(ang) * 0.85, z))
        bk.add_sphere_batch("FilSilver", silver_pts, r_sil, mats["filament_upper"])

        # Lower blue atomic bridge seated FLUSH onto drain.z1 (zero floating gap!)
        z_base = drain.z1 + r_blu * 0.55
        n_blu = 5
        blue_pts = []
        for i in range(n_blu):
            t = i / (n_blu - 1)
            z = z_base * (1 - t) + (z_mid - r_blu * 0.75) * t
            jx = 0.06 * math.sin(i * 1.9)
            jy = 0.04 * math.cos(i * 1.5)
            blue_pts.append((fx + jx, fy + jy, z))
        # Base contact pair resting firmly on drain.z1
        blue_pts.append((fx - 0.12, fy - 0.05, z_base))
        blue_pts.append((fx + 0.12, fy + 0.03, z_base))
        bk.add_sphere_batch("FilBlue", blue_pts, r_blu, mats["filament_lower"])

    bk.add_box_bounds("RRAM_Dielectric", rram, mats["rram_oxide"], bevel_width=0.022)
    bk.add_box_bounds("TopElectrode", top_e, mats["top_electrode"], bevel_width=0.032)

    bk.setup_three_point_lighting(target=tuple(cam_cfg["target"]))
    cam = bk.setup_camera(
        scene,
        mode=cam_cfg["mode"],
        target=tuple(cam_cfg["target"]),
        distance=float(cam_cfg["distance"]),
        ortho_scale=float(cam_cfg["ortho_scale"]),
        lens=float(cam_cfg.get("lens", 64.0)),
        azim_deg=float(cam_cfg.get("azim_deg", 18.0)),
        elev_deg=float(cam_cfg.get("elev_deg", 29.0)),
    )

    bk.export_landmarks(scene, cam, data["landmarks_3d"], args.out_landmarks)

    args.out_png.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(args.out_png)
    bpy.ops.render.render(write_still=True)
    print(f"Rendered {args.out_png} (style={args.style}, camera={cam_cfg['mode']})")


if __name__ == "__main__":
    main()

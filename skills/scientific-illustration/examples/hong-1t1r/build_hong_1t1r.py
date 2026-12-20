#!/usr/bin/env python3
"""
build_hong_1t1r.py — Single config-driven builder for ALL 3 styles (`clay`, `cad-line`, `flat-vector`).

Computes exact constraint-snapped `BoxBounds` ONCE from `illustration.yaml`:
- `gate` spans the exact `drain.x1 .. source.x0` channel gap (zero alignment drift!)
- `mos2` touches both `drain` and `source` cleanly, with real Mo-S covalent bonds
- `filament` seats flush onto `drain.z1` (zero floating gap!)
- Annotations use ONE consistent orthogonal H/V margin-aligned grammar + native `baseline-shift="sub"` spacing!

Usage:
  python3 build_hong_1t1r.py --out /path/to/docs/illustrations/hong-1t1r
"""
from __future__ import annotations

import argparse
import json
import math
import random
import shutil
import subprocess
import sys
from pathlib import Path
import yaml

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
from sci_illus import Canvas, PALETTE, pt  # noqa: E402
import export_illustration as exp  # noqa: E402
import build_viewer as bv  # noqa: E402
import check_geometry as cg  # noqa: E402


def compute_layout(cfg: dict) -> dict:
    """Derive every 3D component BoxBounds strictly from shared parent edges."""
    g = cfg["geometry"]
    sx0, sx1 = g["substrate_x"]
    sy0, sy1 = g["substrate_y"]
    sh = g["substrate_h"]
    gox_h = g["gate_ox_h"]
    dx0, dx1 = g["drain_x"]
    sc0, sc1 = g["source_x"]
    eh = g["electrode_h"]
    inset = g.get("gate_inset_x", 0.0)
    ry0, ry1 = g["rram_y"]
    rh = g["rram_h"]
    th = g["top_elec_h"]

    # Exact channel gap shared by Gate AND MoS2 sheet!
    chan_x0, chan_x1 = dx1, sc0
    atom_clearance = 0.09  # ensures NO Mo/S sphere spills onto drain or source!

    z_sub0 = 0.0
    z_sub1 = z_sub0 + sh
    z_gox1 = z_sub1 + gox_h
    z_elec0 = z_gox1 - 0.14
    z_elec1 = z_elec0 + eh
    z_rram1 = z_elec1 + rh
    z_top1 = z_rram1 + th

    boxes = {
        "substrate": dict(x0=sx0, x1=sx1, y0=sy0, y1=sy1, z0=z_sub0, z1=z_sub1),
        # Cutaway flush front face: gate.y0 slightly proud of gate_oxide.y0 so V_G block is unmistakably visible!
        "gate": dict(x0=chan_x0 + inset, x1=chan_x1 - inset, y0=sy0 - 0.02, y1=sy1 - 0.25, z0=z_sub1, z1=z_gox1 - 0.15),
        "gate_oxide": dict(x0=sx0, x1=sx1, y0=sy0, y1=sy1, z0=z_sub1, z1=z_gox1),
        "drain": dict(x0=dx0, x1=dx1, y0=sy0 + 0.06, y1=sy1 - 0.06, z0=z_elec0, z1=z_elec1),
        "source": dict(x0=sc0, x1=sc1, y0=sy0 + 0.06, y1=sy1 - 0.06, z0=z_elec0, z1=z_elec1),
        # MoS2 strictly INSIDE the channel gap (zero overlap onto gold drain/source pads!)
        "mos2": dict(x0=chan_x0 + atom_clearance, x1=chan_x1 - atom_clearance, y0=sy0 + 0.42, y1=sy1 - 0.42, z0=z_gox1 + 0.02, z1=z_gox1 + 0.14),
        # RRAM centered squarely on drain electrode X-bounds
        "rram_oxide": dict(x0=dx0 + 0.06, x1=dx1 - 0.06, y0=ry0, y1=ry1, z0=z_elec1, z1=z_rram1),
        "top_electrode": dict(x0=dx0, x1=dx1, y0=ry0 - 0.04, y1=ry1 + 0.04, z0=z_rram1, z1=z_top1),
    }

    chan_cx = 0.5 * (chan_x0 + chan_x1)
    drain_cx = 0.5 * (dx0 + dx1)
    src_cx = 0.5 * (sc0 + sc1)
    rram_cy = 0.5 * (ry0 + ry1)

    landmarks_3d = {
        "top_electrode": [drain_cx, rram_cy, z_top1],
        "rram_left": [dx0 + 0.06, rram_cy, z_elec1 + rh * 0.52],
        "drain_pad": [drain_cx, sy0 + 0.72, z_elec1],
        "mos2_channel": [chan_cx, sy0 + 1.35, z_gox1 + 0.08],
        "gate_front": [chan_cx, sy0 - 0.02, z_sub1 + (gox_h - 0.15) * 0.5],
        "source_pad": [src_cx, 0.0, z_elec1],
    }

    return {
        "boxes": boxes,
        "landmarks_3d": landmarks_3d,
        "materials": cfg["materials"],
        "camera": cfg["camera"],
        "geometry": cfg["geometry"],
        "filament_z_min": z_elec1,
    }


def add_annotations(c: Canvas, w: float, h: float, pt_of, panel_label: str = "c") -> None:
    """Strict single-grammar annotations: neutral dark ink, orthogonal margin-aligned leaders."""
    c.layer("annotations")
    c.panel_label(panel_label, 3.5, 3.2, size_pt=10.5)

    # Consistent margin columns (aligned horizontally/vertically!)
    col_left_x = 18.0
    col_right_x = w - 18.5

    # Electrical terminals (all have anchor dot + clean stroke)
    tx, ty = pt_of("top_electrode")
    c.ortho_callout_rich(
        tx, ty, tx, ty - 7.0,
        [("V", {"italic": True}), ("TiN", {"sub": True})],
        align="start", size_pt=7.8, dot=True, elbow_first="v",
    )

    gx, gy = pt_of("gate_front")
    c.ortho_callout_rich(
        gx, gy, gx, gy + 14.0,
        [("V", {"italic": True}), ("G", {"sub": True})],
        align="start", size_pt=7.8, dot=True, elbow_first="v",
    )

    # Ground symbol with contact dot on Source electrode
    sx, sy = pt_of("source_pad")
    c.polyline([(sx, sy), (sx + 6.0, sy)], stroke=PALETTE["ink_dark"], stroke_width=pt(0.65))
    c.circle(sx, sy, 0.58, fill=PALETTE["ink_dark"], stroke="#FFFFFF", stroke_width=pt(0.28))
    c.ground(sx + 6.0, sy, stroke=PALETTE["ink_dark"], stroke_pt=0.65)

    # Structural labels — ALL orthogonal, ALL aligned on clean left/right columns!
    rx, ry = pt_of("rram_left")
    c.ortho_callout_rich(
        rx, ry, col_left_x, ry,
        [("HfO", {"bold": True}), ("2", {"sub": True, "bold": True}), (" RRAM", {"bold": True})],
        align="end", size_pt=7.2, dot=True, elbow_first="h",
    )

    mx, my = pt_of("mos2_channel")
    # Route cleanly up-right to the right margin column (never crosses V_G or substrate corner!)
    c.ortho_callout_rich(
        mx, my, col_right_x, my - 19.0,
        [("2D MoS", {"bold": True}), ("2", {"sub": True, "bold": True}), (" FET", {"bold": True})],
        align="start", size_pt=7.2, dot=True, elbow_first="v",
    )


def render_flat_vector(layout: dict, cfg: dict, mat_db: dict, out_dir: Path) -> Path:
    """Render the exact same constraint-snapped BoxBounds as crisp pure-vector axonometric SVG."""
    slug = cfg["slug"]
    w = float(cfg["canvas"]["width_mm"])
    h = float(cfg["canvas"]["height_mm"])
    cam = cfg["camera"]
    az = float(cam.get("azim_deg", 18.0))
    el = float(cam.get("elev_deg", 29.0))
    ortho_scale = float(cam.get("ortho_scale", 13.0))
    scale = w / ortho_scale
    tx, ty, tz = cam.get("target", [-0.05, 0.05, 1.05])
    origin = (w * 0.5, h * 0.54)

    def proj(pt3):
        return c.iso_project(origin, pt3[0] - tx, pt3[1] - ty, pt3[2] - tz, azim_deg=az, elev_deg=el, scale=scale)

    c = Canvas(w, h, bg="#FFFFFF")
    c.layer("main")
    boxes = layout["boxes"]
    mats = layout["materials"]

    def draw_box(key: str, mat_key: str | None = None, stroke_pt: float = 0.42):
        b = boxes[key]
        mk = mat_key or key
        bounds = (b["x0"] - tx, b["x1"] - tx, b["y0"] - ty, b["y1"] - ty, b["z0"] - tz, b["z1"] - tz)
        c.iso_box_styled(origin, bounds, mat_db["materials"][mats[mk]]["svg"], azim_deg=az, elev_deg=el, scale=scale, stroke_pt=stroke_pt)

    # Painter's order back-to-front (gate drawn cleanly flush/proud of gate_oxide front face)
    draw_box("substrate")
    draw_box("gate_oxide")
    draw_box("gate", "gate_electrode")
    draw_box("drain", "drain_electrode")
    draw_box("source", "source_electrode")

    # Vector hexagonal MoS2 lattice spanning exact channel gap
    mb = boxes["mos2"]
    a = 0.34
    ny = int((mb["y1"] - mb["y0"]) / (a * math.sqrt(3) * 0.5))
    y_start = 0.5 * (mb["y0"] + mb["y1"]) - (ny * a * math.sqrt(3) * 0.5) * 0.5
    nx = int((mb["x1"] - mb["x0"]) / a)
    x_start = 0.5 * (mb["x0"] + mb["x1"]) - (nx * a) * 0.5
    mo_fill = mat_db["materials"][mats["mos2_mo"]]["svg"]["left"]
    s_fill = mat_db["materials"][mats["mos2_s"]]["svg"]["left"]
    z_m = 0.5 * (mb["z0"] + mb["z1"])
    # Inset flat-vector atom centers by drawn sphere radius so zero circle kisses Drain/Source edge
    vec_pad = 0.08
    for r in range(ny + 1):
        y = y_start + r * a * math.sqrt(3) * 0.5
        sh = 0.5 * a if r % 2 else 0.0
        for col in range(nx + 1):
            x = x_start + col * a + sh
            if not (mb["x0"] + vec_pad <= x <= mb["x1"] - vec_pad):
                continue
            p_mo = proj((x, y, z_m))
            sx, sy = x + a * 0.30, y + a * 0.17
            if mb["x0"] + vec_pad <= sx <= mb["x1"] - vec_pad and mb["y0"] <= sy <= mb["y1"]:
                p_s = proj((sx, sy, z_m + 0.04))
                c.line(p_mo[0], p_mo[1], p_s[0], p_s[1], stroke="#64748B", stroke_width=pt(0.28))
                c.circle(p_s[0], p_s[1], 0.55, fill=s_fill, stroke="#785D0E", stroke_width=pt(0.18))
            c.circle(p_mo[0], p_mo[1], 0.68, fill=mo_fill, stroke="#1E293B", stroke_width=pt(0.18))

    # Draw filament before translucent RRAM dielectric
    rb = boxes["rram_oxide"]
    tb = boxes["top_electrode"]
    db = boxes["drain"]
    fx, fy = 0.5 * (rb["x0"] + rb["x1"]), 0.5 * (rb["y0"] + rb["y1"])
    rng = random.Random(42)
    z_hi = tb["z0"] - 0.10
    z_mid = db["z1"] + (rb["z1"] - rb["z0"]) * 0.42
    # Lower blue bridge seated flush at db["z1"]
    for i in range(5):
        t = i / 4.0
        z = (db["z1"] + 0.08) * (1 - t) + (z_mid - 0.08) * t
        px, py = proj((fx + 0.05 * math.sin(i * 1.9), fy, z))
        c.sphere(px, py, 0.92, style="sphere-ag-ion", stroke="#172554", stroke_pt=0.2)
    # Upper silver funnel
    for i in range(5):
        t = i / 4.0
        z = z_hi * (1 - t) + z_mid * t
        rad = 0.78 * (1 - t) ** 1.2 + 0.12
        cnt = max(2, int(round(10 * (1 - t) + 2)))
        for k in range(cnt):
            ang = 2 * math.pi * k / cnt
            px, py = proj((fx + rad * math.cos(ang), fy + rad * math.sin(ang) * 0.7, z))
            c.sphere(px, py, 0.85, style="sphere-ag", stroke="#475569", stroke_pt=0.18)

    draw_box("rram_oxide", stroke_pt=0.45)
    draw_box("top_electrode", stroke_pt=0.45)

    # Exact projected landmark callback
    add_annotations(c, w, h, lambda k: proj(layout["landmarks_3d"][k]))

    rdir = out_dir / "renders" / "flat-vector"
    rdir.mkdir(parents=True, exist_ok=True)
    svg_path = c.save(rdir / f"{slug}.svg")
    warns = exp.check_svg(svg_path)
    exp.export(svg_path, dpi=300, grayscale=True)
    print(f"Built flat-vector: {svg_path} (warnings={len(warns)})")
    return svg_path


def render_blender_style(style: str, layout: dict, layout_json: Path, cfg: dict, out_dir: Path, samples: int) -> Path:
    slug = cfg["slug"]
    w = float(cfg["canvas"]["width_mm"])
    h = float(cfg["canvas"]["height_mm"])
    rdir = out_dir / "renders" / style
    rdir.mkdir(parents=True, exist_ok=True)
    raw_png = rdir / f"{slug}_raw.png"
    lm_json = rdir / f"{slug}_landmarks.json"

    blender = shutil.which("blender") or "/Applications/Blender.app/Contents/MacOS/Blender"
    script = Path(__file__).resolve().parent / "render_blender.py"
    subprocess.run(
        [
            blender, "--background", "--python-exit-code", "1", "--python", str(script), "--",
            "--layout", str(layout_json),
            "--style", style,
            "--out-png", str(raw_png),
            "--out-landmarks", str(lm_json),
            "--samples", str(samples),
        ],
        check=True,
    )

    lm = json.loads(lm_json.read_text(encoding="utf-8"))
    c = Canvas(w, h, bg="#FFFFFF")
    c.layer("main")
    c.embed_png(raw_png, 0, 0, w, h)
    add_annotations(c, w, h, lambda k: (lm[k]["u"] * w, lm[k]["v"] * h))

    svg_path = c.save(rdir / f"{slug}.svg")
    warns = exp.check_svg(svg_path)
    exp.export(svg_path, dpi=300, grayscale=True)
    print(f"Built {style}: {svg_path} (warnings={len(warns)})")
    return svg_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path, default=Path(__file__).resolve().parent / "illustration.yaml")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--styles", nargs="+", default=None, help="Subset of: clay cad-line flat-vector")
    ap.add_argument("--samples", type=int, default=40)
    args = ap.parse_args()

    cfg_text = args.config.read_text(encoding="utf-8")
    cfg = yaml.safe_load(cfg_text)
    mat_db = yaml.safe_load((SCRIPTS_DIR / "materials.yaml").read_text(encoding="utf-8"))

    args.out.mkdir(parents=True, exist_ok=True)
    # Save illustration.yaml inside output dir for viewer + dashboard discovery
    out_cfg = args.out / "illustration.yaml"
    if out_cfg.resolve() != args.config.resolve():
        out_cfg.write_text(cfg_text, encoding="utf-8")

    layout = compute_layout(cfg)
    # Fail fast if ANY geometry overlap, drift, occlusion, or floating gap exists!
    geom_errs = cg.check_layout(layout)
    if geom_errs:
        raise RuntimeError("Geometry QA failed:\n  - " + "\n  - ".join(geom_errs))
    layout_json = args.out / "layout_resolved.json"
    layout_json.write_text(json.dumps(layout, indent=2), encoding="utf-8")

    styles = args.styles or cfg.get("styles", ["clay", "cad-line", "flat-vector"])
    for st in styles:
        if st == "flat-vector":
            render_flat_vector(layout, cfg, mat_db, args.out)
        else:
            render_blender_style(st, layout, layout_json, cfg, args.out, samples=args.samples)

    viewer = bv.build_viewer(args.out)
    print(f"Interactive viewer: {viewer}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Example 3 (Track B - Pure Parametric Vector): Tri-Modal Vertically Aligned Artificial Neuron Strip.
Inspired by Fu et al. (2025), Nature Communications, Fig. 2a-b.
Synchronizes 4 physical filament states, active color-coded equivalent circuits,
and an action-potential waveform across translucent pastel phase bands.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
from sci_illus import Canvas, PALETTE, pt, _fmt  # noqa: E402
import export_illustration as exp  # noqa: E402


def draw_memristor_cell(c: Canvas, cx: float, y_top: float, state: str) -> None:
    w, h_elec, h_mat = 24.0, 3.2, 13.0
    x0 = cx - w / 2

    c.rect(x0, y_top, w, h_elec, rx=0.4, fill="url(#grad-ag)", stroke=PALETTE["ag_stroke"], stroke_width=pt(0.45))
    c.text(cx, y_top + h_elec / 2, "Ag", size_pt=5.6, weight="bold", fill=PALETTE["ink_dark"], anchor="middle", baseline="central")

    y_mat = y_top + h_elec
    c.rect(x0, y_mat, w, h_mat, fill="url(#grad-protein)", stroke=PALETTE["protein_stroke"], stroke_width=pt(0.4))
    for offset in (3.0, 7.0, 11.0, 15.0, 19.0):
        px = x0 + offset
        c.path(
            f"M {_fmt(px)} {_fmt(y_mat + 0.5)} Q {_fmt(px + 1.4)} {_fmt(y_mat + h_mat * 0.35)}, "
            f"{_fmt(px - 0.8)} {_fmt(y_mat + h_mat * 0.65)} T {_fmt(px + 0.6)} {_fmt(y_mat + h_mat - 0.5)}",
            fill="none", stroke="#F59E0B", stroke_width=pt(0.28), stroke_opacity=0.35,
        )

    y_bot = y_mat + h_mat
    c.rect(x0, y_bot, w, h_elec, rx=0.4, fill="url(#grad-pt)", stroke=PALETTE["pt_stroke"], stroke_width=pt(0.45))
    c.text(cx, y_bot + h_elec / 2, "Pt", size_pt=5.6, weight="bold", fill="#FFFFFF", anchor="middle", baseline="central")

    r_atom = 1.05
    if state == "rest":
        for dx, dy in [(-6.0, 2.5), (-1.5, 4.2), (4.5, 2.8), (7.0, 5.5), (-4.0, 8.2), (2.0, 9.4)]:
            c.sphere(cx + dx, y_mat + dy, 0.82, style="sphere-ag-ion", stroke="#1D4ED8", stroke_pt=0.2)
        c.text(cx, y_bot + h_elec + 2.8, "HRS (filament off)", size_pt=5.6, fill=PALETTE["ink_muted"], anchor="middle")
    elif state == "depol":
        c.rect(cx - 2.4, y_mat + 0.4, 4.8, h_mat - 0.8, rx=1.8, fill="#FEE2E2", fill_opacity=0.65, stroke="none")
        bridge = [(-1.2, 1.3), (0.8, 1.3), (-0.6, 3.1), (1.1, 3.2), (0.0, 4.9), (-0.9, 6.7), (0.7, 6.7),
                  (0.0, 8.5), (-0.6, 10.3), (0.9, 10.3), (-1.3, 11.9), (0.2, 11.9), (1.6, 11.9)]
        for dx, dy in bridge:
            c.sphere(cx + dx, y_mat + dy, r_atom, style="sphere-ag", stroke="#334155", stroke_pt=0.22)
        c.arrow(cx + 5.8, y_mat + 2.0, cx + 5.8, y_mat + 11.0, color="red", stroke_pt=0.85, small=True)
        c.text(cx + 7.2, y_mat + 6.5, "SET", size_pt=5.6, weight="bold", fill=PALETTE["red"], anchor="start", baseline="central")
        c.text(cx, y_bot + h_elec + 2.8, "LRS (Ag filament bridged)", size_pt=5.6, weight="bold", fill=PALETTE["red"], anchor="middle")
    elif state == "repol":
        for dx, dy in [(-1.0, 1.3), (0.8, 1.3), (-0.2, 3.1), (-0.4, 9.8), (0.9, 9.9), (-1.2, 11.7), (0.3, 11.7), (1.6, 11.7)]:
            c.sphere(cx + dx, y_mat + dy, r_atom, style="sphere-ag", stroke="#334155", stroke_pt=0.22)
        for dx, dy in [(-3.8, 5.5), (3.8, 6.0), (-2.2, 7.6), (2.6, 7.4)]:
            c.sphere(cx + dx, y_mat + dy, 0.78, style="sphere-ag-ion", stroke="#1D4ED8", stroke_pt=0.2)
        c.arrow(cx - 1.2, y_mat + 6.4, cx - 6.0, y_mat + 6.4, color="amber", stroke_pt=0.65, small=True)
        c.arrow(cx + 1.2, y_mat + 6.4, cx + 6.0, y_mat + 6.4, color="amber", stroke_pt=0.65, small=True)
        c.text(cx, y_bot + h_elec + 2.8, "Spontaneous rupture", size_pt=5.6, weight="bold", fill=PALETTE["amber"], anchor="middle")
    elif state == "hyper":
        for dx, dy in [(-1.0, 11.7), (0.5, 11.7), (-0.2, 10.1)]:
            c.sphere(cx + dx, y_mat + dy, r_atom * 0.92, style="sphere-ag", stroke="#475569", stroke_pt=0.2, opacity=0.85)
        for dx, dy in [(-5.5, 3.5), (4.5, 3.8), (-2.8, 6.5), (3.2, 6.8)]:
            c.sphere(cx + dx, y_mat + dy, 0.75, style="sphere-ag-ion", stroke="#1D4ED8", stroke_pt=0.18, opacity=0.8)
        c.text(cx, y_bot + h_elec + 2.8, "Recovery to HRS", size_pt=5.6, weight="bold", fill=PALETTE["emerald"], anchor="middle")


def draw_circuit(c: Canvas, cx: float, y_mid: float, state: str) -> None:
    inactive = PALETTE["line_inactive"]
    sw_in, sw_act = pt(0.55), pt(0.95)
    x_in, x_node, x_cap = cx - 13.5, cx - 2.0, cx + 9.5
    y_top, y_bot = y_mid - 7.5, y_mid + 6.5

    col_in = PALETTE["blue"] if state == "rest" else (PALETTE["red"] if state == "depol" else inactive)
    col_mem = PALETTE["red"] if state == "depol" else (PALETTE["amber"] if state == "repol" else inactive)
    col_cap = PALETTE["red"] if state == "depol" else (PALETTE["amber"] if state == "repol" else (PALETTE["emerald"] if state == "hyper" else inactive))

    w_in = sw_act if col_in != inactive else sw_in
    w_mem = sw_act if col_mem != inactive else sw_in
    w_cap = sw_act if col_cap != inactive else sw_in

    c.circle(x_in, y_top, 0.75, fill="#FFFFFF", stroke=col_in, stroke_width=w_in)
    c.rich_text(x_in, y_top - 2.2, [("V", {"italic": True}), ("in", {"sub": True})], size_pt=5.6, fill=col_in if col_in != inactive else PALETTE["ink_muted"], anchor="middle")
    c.resistor(x_in + 0.75, y_top, x_node, y_top, stroke=col_in, stroke_pt=0.9 if col_in != inactive else 0.55, amp=1.0, teeth=4)
    c.rich_text((x_in + x_node) / 2, y_top - 2.4, [("R", {"italic": True}), ("s", {"sub": True})], size_pt=5.6, fill=PALETTE["ink_muted"], anchor="middle")

    c.line(x_node, y_top, x_cap, y_top, stroke=col_cap, stroke_width=w_cap)
    c.line(x_node, y_top, x_node, y_mid - 2.6, stroke=col_mem, stroke_width=w_mem)
    c.memristor(x_node, y_mid, w=5.2, h=2.5, vertical=True, stroke=col_mem, stroke_pt=0.85 if col_mem != inactive else 0.55)
    c.line(x_node, y_mid + 2.6, x_node, y_bot, stroke=col_mem, stroke_width=w_mem)
    c.rich_text(x_node - 2.4, y_mid + 0.4, [("R", {"italic": True}), ("m", {"sub": True})], size_pt=5.6, fill=col_mem if col_mem != inactive else PALETTE["ink_muted"], anchor="end")

    c.line(x_cap, y_top, x_cap, y_mid - 2.6, stroke=col_cap, stroke_width=w_cap)
    c.capacitor(x_cap, y_mid, vertical=True, plate_len=4.2, gap=1.2, lead=2.0, stroke=col_cap, stroke_pt=0.85 if col_cap != inactive else 0.55)
    c.line(x_cap, y_mid + 2.6, x_cap, y_bot, stroke=col_cap, stroke_width=w_cap)
    c.rich_text(x_cap + 2.8, y_mid + 0.4, [("C", {"italic": True}), ("m", {"sub": True})], size_pt=5.6, fill=col_cap if col_cap != inactive else PALETTE["ink_muted"], anchor="start")

    col_gnd = col_cap if col_cap != inactive else (col_mem if col_mem != inactive else inactive)
    c.line(x_node, y_bot, x_cap, y_bot, stroke=col_gnd, stroke_width=sw_act if col_gnd != inactive else sw_in)
    c.ground((x_node + x_cap) / 2, y_bot, stroke=col_gnd, stroke_pt=0.75 if col_gnd != inactive else 0.55)
    c.circle(x_node, y_top, 0.6, fill=col_mem if col_mem != inactive else col_cap, stroke="none")

    if state == "depol":
        c.arrow(x_node + 1.8, y_top - 1.5, x_cap - 1.5, y_top - 1.5, color="red", stroke_pt=0.7, small=True)
        c.rich_text((x_node + x_cap) / 2, y_top - 2.8, [("I", {"italic": True, "bold": True, "fill": PALETTE["red"]}), ("ch", {"sub": True, "fill": PALETTE["red"]})], size_pt=5.6, anchor="middle")
    elif state == "repol":
        c.arrow(x_cap - 1.5, y_top - 1.5, x_node + 1.8, y_top - 1.5, color="amber", stroke_pt=0.7, small=True)
        c.rich_text((x_node + x_cap) / 2, y_top - 2.8, [("I", {"italic": True, "bold": True, "fill": PALETTE["amber"]}), ("dis", {"sub": True, "fill": PALETTE["amber"]})], size_pt=5.6, anchor="middle")
    elif state == "hyper":
        c.arrow(x_cap - 4.0, y_mid + 4.2, x_cap - 4.0, y_mid - 3.8, color="emerald", stroke_pt=0.68, small=True)
        c.rich_text(x_cap - 5.2, y_mid + 0.4, [("I", {"italic": True, "bold": True, "fill": PALETTE["emerald"]}), ("rec", {"sub": True, "fill": PALETTE["emerald"]})], size_pt=5.6, anchor="end")


def build() -> Canvas:
    c = Canvas.from_preset("nature-double", height_mm=98.0)
    x_grid, grid_w = 25.0, 154.0
    col_w = grid_w / 4.0
    phases = [
        ("rest", "1. Resting", PALETTE["band_rest"], PALETTE["blue"]),
        ("depol", "2. Depolarization", PALETTE["band_depol"], PALETTE["red"]),
        ("repol", "3. Repolarization", PALETTE["band_repol"], PALETTE["amber"]),
        ("hyper", "4. Hyperpolarization", PALETTE["band_hyper"], PALETTE["emerald"]),
    ]

    c.layer("background")
    for i, (key, title, bg, accent) in enumerate(phases):
        x0 = x_grid + i * col_w
        c.rect(x0, 9.5, col_w, 84.5, fill=bg, stroke="none")
        if i > 0:
            c.line(x0, 9.5, x0, 94.0, stroke="#CBD5E1", stroke_width=pt(0.45), stroke_dasharray="1.5,1.2")
        c.rect(x0 + 2.0, 2.2, col_w - 4.0, 5.8, rx=1.4, fill=accent, fill_opacity=0.14, stroke=accent, stroke_width=pt(0.55))
        c.text(x0 + col_w / 2, 5.1, title, size_pt=6.8, weight="bold", fill=accent, anchor="middle", baseline="central")

    c.layer("annotations")
    c.panel_label("a", 2.0, 10.0, size_pt=9.5)
    c.text(4.5, 19.5, "Physical", size_pt=6.8, weight="bold")
    c.text(4.5, 22.8, "mechanism", size_pt=6.8, weight="bold")
    c.text(4.5, 26.2, "(Ag / NW / Pt)", size_pt=5.6, fill=PALETTE["ink_muted"])

    c.panel_label("b", 2.0, 39.5, size_pt=9.5)
    c.text(4.5, 49.0, "Active", size_pt=6.8, weight="bold")
    c.text(4.5, 52.3, "circuit", size_pt=6.8, weight="bold")
    c.text(4.5, 55.7, "(RC + memristor)", size_pt=5.6, fill=PALETTE["ink_muted"])

    c.panel_label("c", 2.0, 67.5, size_pt=9.5)
    c.text(4.5, 76.5, "Action", size_pt=6.8, weight="bold")
    c.text(4.5, 79.8, "potential", size_pt=6.8, weight="bold")
    c.rich_text(4.5, 83.2, [("V", {"italic": True, "fill": PALETTE["ink_muted"]}), ("mem", {"sub": True, "fill": PALETTE["ink_muted"]}), (" (mV)", {"fill": PALETTE["ink_muted"]})], size_pt=5.6)

    c.line(x_grid, 38.0, x_grid + grid_w, 38.0, stroke="#E2E8F0", stroke_width=pt(0.5))
    c.line(x_grid, 66.0, x_grid + grid_w, 66.0, stroke="#E2E8F0", stroke_width=pt(0.5))

    c.layer("main")
    for i, (key, _, _, _) in enumerate(phases):
        cx = x_grid + (i + 0.5) * col_w
        draw_memristor_cell(c, cx, 12.2, key)
        draw_circuit(c, cx, 52.5, key)

    y_axis_top, y_axis_bot = 69.0, 90.5
    y_rest, y_th, y_peak, y_under = 84.5, 81.2, 71.2, 88.2
    c.line(x_grid, y_axis_top, x_grid, y_axis_bot, stroke=PALETTE["ink_dark"], stroke_width=pt(0.75))
    c.line(x_grid, y_axis_bot, x_grid + grid_w - 2.0, y_axis_bot, stroke=PALETTE["ink_dark"], stroke_width=pt(0.75), marker_end="url(#arrow-sm-dark)")
    c.text(x_grid + grid_w - 2.0, y_axis_bot + 3.2, "Time (ms)", size_pt=6.0, weight="bold", anchor="end")

    for val_y, lbl in [(y_peak, "+40"), (y_th, "−55"), (y_rest, "−70")]:
        c.line(x_grid - 1.2, val_y, x_grid, val_y, stroke=PALETTE["ink_dark"], stroke_width=pt(0.6))
        c.text(x_grid - 1.8, val_y, lbl, size_pt=5.6, fill=PALETTE["ink_muted"], anchor="end", baseline="central")

    c.line(x_grid, y_th, x_grid + grid_w - 4.0, y_th, stroke=PALETTE["red"], stroke_width=pt(0.42), stroke_dasharray="1.8,1.2", stroke_opacity=0.65)
    c.line(x_grid, y_rest, x_grid + grid_w - 4.0, y_rest, stroke=PALETTE["ink_light"], stroke_width=pt(0.42), stroke_dasharray="1.4,1.2")

    x0, x1, x2, x3, x4 = x_grid + 1.0, x_grid + col_w, x_grid + 2 * col_w, x_grid + 3 * col_w, x_grid + 4 * col_w - 3.0
    wave_d = (
        f"M {_fmt(x0)} {_fmt(y_rest)} L {_fmt(x1 - 5.5)} {_fmt(y_rest)} "
        f"C {_fmt(x1 - 1.5)} {_fmt(y_rest)}, {_fmt(x1 + 1.5)} {_fmt(y_th + 1.2)}, {_fmt(x1 + 5.0)} {_fmt(y_th)} "
        f"C {_fmt(x1 + 11.0)} {_fmt(y_th - 2.0)}, {_fmt(x2 - 8.0)} {_fmt(y_peak)}, {_fmt(x2 - 1.5)} {_fmt(y_peak)} "
        f"C {_fmt(x2 + 5.5)} {_fmt(y_peak)}, {_fmt(x2 + 13.0)} {_fmt(y_rest - 2.5)}, {_fmt(x3 + 0.5)} {_fmt(y_rest + 1.8)} "
        f"C {_fmt(x3 + 5.5)} {_fmt(y_under + 0.2)}, {_fmt(x3 + 10.5)} {_fmt(y_under)}, {_fmt(x3 + 15.0)} {_fmt(y_under)} "
        f"C {_fmt(x3 + 22.0)} {_fmt(y_under)}, {_fmt(x4 - 8.0)} {_fmt(y_rest)}, {_fmt(x4)} {_fmt(y_rest)}"
    )
    c.path(wave_d, fill="none", stroke=PALETTE["ink_dark"], stroke_width=pt(1.35), stroke_linecap="round")

    c.layer("annotations")
    c.circle(x2 - 1.5, y_peak, 0.9, fill=PALETTE["red"], stroke="#FFFFFF", stroke_width=pt(0.4))
    c.text(x2 + 1.5, y_peak - 0.3, "Spike peak (+40 mV)", size_pt=5.8, weight="bold", fill=PALETTE["red"], baseline="central")
    c.rich_text(x1 - 2.0, y_th - 1.4, [("V", {"italic": True, "fill": PALETTE["red"]}), ("th", {"sub": True, "fill": PALETTE["red"]})], size_pt=5.6, anchor="end")
    c.rich_text(x4 - 1.0, y_rest - 1.6, [("V", {"italic": True, "fill": PALETTE["ink_muted"]}), ("rest", {"sub": True, "fill": PALETTE["ink_muted"]})], size_pt=5.6, anchor="end")
    c.circle(x3 + 13.0, y_under, 0.85, fill=PALETTE["emerald"], stroke="#FFFFFF", stroke_width=pt(0.4))
    c.text(x3 + 15.2, y_under + 0.4, "Refractory undershoot", size_pt=5.6, weight="bold", fill=PALETTE["emerald"], baseline="central")
    return c


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("/tmp/sci_illus_out"))
    args = ap.parse_args()
    svg_path = build().save(args.out / "03_fu_trimodal_neuron.svg")
    warns = exp.check_svg(svg_path)
    exp.export(svg_path, dpi=300, grayscale=True)
    print(f"Built {svg_path} (warnings={len(warns)})")

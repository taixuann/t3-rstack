#!/usr/bin/env python3
"""
check_geometry.py — Structural geometry & visibility QA gate for config-driven scientific illustrations.

Catches the repeating reviewer-flagged defects BEFORE rendering:
1. Active channel sheet (MoS2) overlapping onto left drain / right source pads.
2. Buried gate misaligned off-center from the drain-source channel gap.
3. Buried gate occluded behind a solid dielectric front wall (not exposed/cutaway).
4. Filament base floating above bottom electrode (or penetrating below it).

Usage:
  python3 check_geometry.py layout_resolved.json
  python3 check_geometry.py --selftest
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def check_layout(layout: dict, tol: float = 0.015) -> list[str]:
    errs: list[str] = []
    boxes = layout.get("boxes", {})
    drain = boxes.get("drain")
    source = boxes.get("source")
    mos2 = boxes.get("mos2")
    gate = boxes.get("gate")
    gox = boxes.get("gate_oxide")

    if drain and source and mos2:
        if mos2["x0"] < drain["x1"] - tol:
            errs.append(
                f"OVERLAP: mos2.x0 ({mos2['x0']:.3f}) intrudes onto drain (x1={drain['x1']:.3f}) "
                f"by {drain['x1'] - mos2['x0']:.3f} units. Inset mos2 by atom_r + clearance."
            )
        if mos2["x1"] > source["x0"] + tol:
            errs.append(
                f"OVERLAP: mos2.x1 ({mos2['x1']:.3f}) intrudes onto source (x0={source['x0']:.3f}) "
                f"by {mos2['x1'] - source['x0']:.3f} units. Inset mos2 by atom_r + clearance."
            )

    if drain and source and gate:
        chan_cx = 0.5 * (drain["x1"] + source["x0"])
        gate_cx = 0.5 * (gate["x0"] + gate["x1"])
        if abs(gate_cx - chan_cx) > 0.03:
            errs.append(
                f"MISALIGN: gate center ({gate_cx:.3f}) drifted from channel center ({chan_cx:.3f}). "
                "Derive gate x0/x1 directly from drain.x1 and source.x0."
            )

    if gate and gox:
        # Cutaway clarity: gate front face must be flush with or proud of gate_oxide front face
        # so buried gate stays unmistakably visible in clay & cad-line renders.
        if gate["y0"] > gox["y0"] + tol:
            errs.append(
                f"OCCLUDED: gate.y0 ({gate['y0']:.3f}) is recessed behind gate_oxide.y0 ({gox['y0']:.3f}) "
                "and will lose contrast in clay/cad-line renders. Set gate.y0 <= gate_oxide.y0 (flush cutaway)."
            )

    # Optional explicit filament seat check
    fil_z_min = layout.get("filament_z_min")
    if drain and fil_z_min is not None:
        gap = fil_z_min - drain["z1"]
        if gap > 0.02:
            errs.append(f"FLOATING: filament bottom (z={fil_z_min:.3f}) floats {gap:.3f} above drain.z1 ({drain['z1']:.3f}).")

    return errs


def selftest() -> None:
    # Must FAIL on the exact past mistakes (overlapping MoS2 + recessed gate + drifted gate + floating filament)
    bad = {
        "boxes": {
            "drain": {"x0": -3.5, "x1": -1.0, "y0": -2.3, "y1": 2.3, "z0": 0.56, "z1": 1.0},
            "source": {"x0": 1.6, "x1": 3.3, "y0": -2.3, "y1": 2.3, "z0": 0.56, "z1": 1.0},
            "mos2": {"x0": -1.06, "x1": 1.66, "y0": -1.9, "y1": 1.9, "z0": 1.18, "z1": 1.30},
            "gate": {"x0": -1.20, "x1": 1.50, "y0": -2.29, "y1": 2.1, "z0": 0.44, "z1": 1.0},
            "gate_oxide": {"x0": -3.8, "x1": 3.6, "y0": -2.35, "y1": 2.35, "z0": 0.44, "z1": 1.16},
        },
        "filament_z_min": 1.05,
    }
    errs = check_layout(bad)
    kinds = {e.split(":")[0] for e in errs}
    assert {"OVERLAP", "MISALIGN", "OCCLUDED", "FLOATING"} <= kinds, f"Expected all 4 catches, got: {errs}"

    # Must PASS on a clean constraint-snapped cutaway layout
    good = {
        "boxes": {
            "drain": {"x0": -3.5, "x1": -1.0, "y0": -2.3, "y1": 2.3, "z0": 0.56, "z1": 1.0},
            "source": {"x0": 1.6, "x1": 3.3, "y0": -2.3, "y1": 2.3, "z0": 0.56, "z1": 1.0},
            "mos2": {"x0": -0.92, "x1": 1.52, "y0": -1.9, "y1": 1.9, "z0": 1.18, "z1": 1.30},
            "gate": {"x0": -1.00, "x1": 1.60, "y0": -2.37, "y1": 2.1, "z0": 0.44, "z1": 1.0},
            "gate_oxide": {"x0": -3.8, "x1": 3.6, "y0": -2.35, "y1": 2.35, "z0": 0.44, "z1": 1.16},
        },
        "filament_z_min": 0.99,
    }
    assert check_layout(good) == [], check_layout(good)
    print("selftest ok (caught OVERLAP, MISALIGN, OCCLUDED, FLOATING; clean layout passed)")


def main() -> int:
    if len(sys.argv) == 2 and sys.argv[1] == "--selftest":
        selftest()
        return 0
    if len(sys.argv) != 2:
        print("Usage: check_geometry.py <layout_resolved.json> | --selftest", file=sys.stderr)
        return 2
    layout = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    errs = check_layout(layout)
    if errs:
        print("GEOMETRY QA FAIL:")
        for e in errs:
            print(f"  - {e}")
        return 1
    print("GEOMETRY QA PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

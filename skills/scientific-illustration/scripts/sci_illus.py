#!/usr/bin/env python3
"""
sci_illus.py — Pure-Python Parametric SVG Engine for Publication-Grade Scientific Illustrations.

Supports both:
- Track A: Compositing high-DPI transparent Blender PBR renders with landmark-pinned live vector annotations.
- Track B: Pure parametric 2D vector schematics (energy bands, active circuits, aligned waveforms, process flows).

Zero external Python dependencies (stdlib only). Exports layered SVG 1.1 in physical millimeters.
"""

from __future__ import annotations

import base64
import math
from html import escape
from pathlib import Path
from typing import Sequence, Tuple

JOURNAL_PRESETS = {
    "nature-single": 89.0,
    "nature-1.5": 120.0,
    "nature-double": 183.0,
    "science-single": 55.0,
    "science-1.5": 120.0,
    "science-double": 175.0,
    "wiley-single": 86.0,
    "wiley-double": 178.0,
    "acs-single": 84.7,
    "acs-double": 177.8,
}

PT_TO_MM = 0.352777778


def pt(points: float) -> float:
    """Convert typographic points to physical millimeters."""
    return points * PT_TO_MM


PALETTE = {
    # Ink & neutrals
    "ink": "#1E293B",
    "ink_dark": "#0F172A",
    "dark": "#0F172A",
    "black": "#000000",
    "ink_muted": "#475569",
    "muted": "#475569",
    "ink_light": "#94A3B8",
    "line_inactive": "#CBD5E1",
    "bg_white": "#FFFFFF",
    "bg_panel": "#F8FAFC",
    # Metals
    "au_top": "#FDE68A",
    "au_left": "#F59E0B",
    "au_right": "#D97706",
    "au_stroke": "#92400E",
    "ag_top": "#F1F5F9",
    "ag_left": "#CBD5E1",
    "ag_right": "#94A3B8",
    "ag_stroke": "#475569",
    "pt_top": "#E2E8F0",
    "pt_left": "#94A3B8",
    "pt_right": "#64748B",
    "pt_stroke": "#334155",
    "cu_top": "#FDBA74",
    "cu_left": "#EA580C",
    "cu_right": "#C2410C",
    "cu_stroke": "#7C2D12",
    # Functional materials & oxides
    "pzt_top": "#C4B5FD",
    "pzt_left": "#8B5CF6",
    "pzt_right": "#6D28D9",
    "pzt_stroke": "#4C1D95",
    "su8_top": "#BAE6FD",
    "su8_left": "#7DD3FC",
    "su8_right": "#38BDF8",
    "su8_stroke": "#0369A1",
    "oxide_top": "#E0F2FE",
    "oxide_left": "#BAE6FD",
    "oxide_right": "#7DD3FC",
    "oxide_stroke": "#0284C7",
    "protein_bg": "#FEF3C7",
    "protein_stroke": "#D97706",
    # Bio-tissue
    "tissue_top": "#FECDD3",
    "tissue_mid": "#FDA4AF",
    "tissue_deep": "#FB7185",
    "tissue_stroke": "#BE123C",
    # Semantic accents
    "red": "#DC2626",
    "red_soft": "#FEE2E2",
    "blue": "#2563EB",
    "blue_soft": "#DBEAFE",
    "teal": "#0D9488",
    "teal_soft": "#CCFBF1",
    "amber": "#D97706",
    "amber_soft": "#FEF3C7",
    "purple": "#7C3AED",
    "purple_soft": "#EDE9FE",
    "emerald": "#059669",
    "emerald_soft": "#D1FAE5",
    # Translucent phase bands
    "band_rest": "#EFF6FF",
    "band_depol": "#FEF2F2",
    "band_repol": "#FFFBEB",
    "band_hyper": "#ECFDF5",
}


def _fmt(v: float) -> str:
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def _attrs(kwargs: dict) -> str:
    parts = []
    for k, v in kwargs.items():
        if v is None:
            continue
        key = k.rstrip("_").replace("_", "-")
        val = _fmt(v) if isinstance(v, float) else escape(str(v), quote=True)
        parts.append(f'{key}="{val}"')
    return (" " + " ".join(parts)) if parts else ""


class Canvas:
    """Physical-millimeter SVG canvas with semantic <g> layers and reusable <defs>."""

    def __init__(
        self,
        width_mm: float,
        height_mm: float,
        font_family: str = "Arial, Helvetica, sans-serif",
        bg: str = "#FFFFFF",
    ):
        self.width_mm = float(width_mm)
        self.height_mm = float(height_mm)
        self.font_family = font_family
        self.bg = bg
        self._defs: list[str] = []
        self._def_ids: set[str] = set()
        self._layers: dict[str, list[str]] = {}
        self._layer_order: list[str] = []
        self._active_layer = "main"
        self.layer("background")
        self.layer("main")
        self.layer("annotations")
        self._active_layer = "main"
        self._register_standard_defs()

    @classmethod
    def from_preset(cls, preset: str, height_mm: float, **kwargs) -> "Canvas":
        if preset not in JOURNAL_PRESETS:
            raise ValueError(f"Unknown preset '{preset}'. Choose from {sorted(JOURNAL_PRESETS)}")
        return cls(JOURNAL_PRESETS[preset], height_mm, **kwargs)

    def layer(self, name: str) -> "Canvas":
        if name not in self._layers:
            self._layers[name] = []
            self._layer_order.append(name)
        self._active_layer = name
        return self

    def add_def(self, def_id: str, xml: str) -> str:
        if def_id not in self._def_ids:
            self._def_ids.add(def_id)
            self._defs.append(xml)
        return f"url(#{def_id})"

    def raw(self, xml: str, layer: str | None = None) -> None:
        target = layer or self._active_layer
        if target not in self._layers:
            self.layer(target)
        self._layers[target].append(xml)

    def _register_standard_defs(self) -> None:
        marker_colors = {
            "ink": PALETTE["ink"],
            "dark": PALETTE["ink_dark"],
            "ink_dark": PALETTE["ink_dark"],
            "black": PALETTE["black"],
            "red": PALETTE["red"],
            "blue": PALETTE["blue"],
            "teal": PALETTE["teal"],
            "amber": PALETTE["amber"],
            "purple": PALETTE["purple"],
            "emerald": PALETTE["emerald"],
            "muted": PALETTE["ink_muted"],
        }
        for name, color in marker_colors.items():
            self.add_def(
                f"arrow-{name}",
                f'<marker id="arrow-{name}" viewBox="0 0 10 10" refX="8.2" refY="5" '
                f'markerWidth="4.2" markerHeight="4.2" orient="auto-start-reverse">'
                f'<path d="M 1 1.8 L 8.8 5 L 1 8.2 L 2.8 5 z" fill="{color}"/></marker>',
            )
            self.add_def(
                f"arrow-sm-{name}",
                f'<marker id="arrow-sm-{name}" viewBox="0 0 10 10" refX="8.2" refY="5" '
                f'markerWidth="3.2" markerHeight="3.2" orient="auto-start-reverse">'
                f'<path d="M 1 1.8 L 8.8 5 L 1 8.2 L 2.8 5 z" fill="{color}"/></marker>',
            )

        spheres = {
            "sphere-ag": ("#FFFFFF", "#E2E8F0", "#94A3B8", "#475569"),
            "sphere-ag-ion": ("#FFFFFF", "#DBEAFE", "#60A5FA", "#1D4ED8"),
            "sphere-au": ("#FEF9C3", "#FDE047", "#F59E0B", "#92400E"),
            "sphere-cu": ("#FFEDD5", "#FDBA74", "#EA580C", "#9A3412"),
            "sphere-electron": ("#FFFFFF", "#93C5FD", "#2563EB", "#1E3A8A"),
        }
        for sid, (c0, c1, c2, c3) in spheres.items():
            self.add_def(
                sid,
                f'<radialGradient id="{sid}" cx="33%" cy="30%" r="68%" fx="30%" fy="28%">'
                f'<stop offset="0%" stop-color="{c0}"/>'
                f'<stop offset="28%" stop-color="{c1}"/>'
                f'<stop offset="72%" stop-color="{c2}"/>'
                f'<stop offset="100%" stop-color="{c3}"/>'
                f"</radialGradient>",
            )

        linear_grads = {
            "grad-au": (0, 0, 1, 1, [("#FEF3C7", "0%"), ("#FCD34D", "45%"), ("#D97706", "100%")]),
            "grad-ag": (0, 0, 0, 1, [("#F8FAFC", "0%"), ("#CBD5E1", "55%"), ("#94A3B8", "100%")]),
            "grad-pt": (0, 0, 0, 1, [("#E2E8F0", "0%"), ("#94A3B8", "55%"), ("#64748B", "100%")]),
            "grad-protein": (0, 0, 0, 1, [("#FFFBEB", "0%"), ("#FEF3C7", "50%"), ("#FDE68A", "100%")]),
            "grad-barrier": (0, 0, 0, 1, [("#E0F2FE", "0%"), ("#BAE6FD", "60%"), ("#7DD3FC", "100%")]),
            "grad-metal-band": (0, 0, 1, 0, [("#CBD5E1", "0%"), ("#94A3B8", "100%")]),
            "grad-metal-gold": (0, 0, 1, 0, [("#FDE68A", "0%"), ("#F59E0B", "100%")]),
        }
        for gid, (x1, y1, x2, y2, stops) in linear_grads.items():
            sxml = "".join(f'<stop offset="{off}" stop-color="{col}"/>' for col, off in stops)
            self.add_def(
                gid,
                f'<linearGradient id="{gid}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}">{sxml}</linearGradient>',
            )

    # -- Track A Compositing ------------------------------------------------
    def embed_png(self, png_path: str | Path, x: float, y: float, w: float, h: float) -> None:
        """Embed a high-DPI transparent Blender PNG render inline as base64."""
        b64 = base64.b64encode(Path(png_path).read_bytes()).decode("ascii")
        self.raw(
            f'<image x="{_fmt(x)}" y="{_fmt(y)}" width="{_fmt(w)}" height="{_fmt(h)}" '
            f'preserveAspectRatio="xMidYMid meet" href="data:image/png;base64,{b64}"/>'
        )

    # -- Primitive Shapes ---------------------------------------------------
    def rect(self, x: float, y: float, w: float, h: float, rx: float = 0, **kw) -> None:
        if rx > 0:
            kw["rx"] = rx
            kw["ry"] = rx
        self.raw(f'<rect x="{_fmt(x)}" y="{_fmt(y)}" width="{_fmt(w)}" height="{_fmt(h)}"{_attrs(kw)}/>')

    def circle(self, cx: float, cy: float, r: float, **kw) -> None:
        self.raw(f'<circle cx="{_fmt(cx)}" cy="{_fmt(cy)}" r="{_fmt(r)}"{_attrs(kw)}/>')

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, **kw) -> None:
        self.raw(f'<ellipse cx="{_fmt(cx)}" cy="{_fmt(cy)}" rx="{_fmt(rx)}" ry="{_fmt(ry)}"{_attrs(kw)}/>')

    def line(self, x1: float, y1: float, x2: float, y2: float, **kw) -> None:
        self.raw(f'<line x1="{_fmt(x1)}" y1="{_fmt(y1)}" x2="{_fmt(x2)}" y2="{_fmt(y2)}"{_attrs(kw)}/>')

    def polyline(self, pts: Sequence[Tuple[float, float]], **kw) -> None:
        pstr = " ".join(f"{_fmt(x)},{_fmt(y)}" for x, y in pts)
        kw.setdefault("fill", "none")
        self.raw(f'<polyline points="{pstr}"{_attrs(kw)}/>')

    def polygon(self, pts: Sequence[Tuple[float, float]], **kw) -> None:
        pstr = " ".join(f"{_fmt(x)},{_fmt(y)}" for x, y in pts)
        self.raw(f'<polygon points="{pstr}"{_attrs(kw)}/>')

    def path(self, d: str, **kw) -> None:
        self.raw(f'<path d="{d}"{_attrs(kw)}/>')

    def sphere(self, cx: float, cy: float, r: float, style: str = "sphere-ag", stroke: str | None = None, stroke_pt: float = 0.22, opacity: float = 1.0) -> None:
        kw = {"fill": f"url(#{style})", "fill_opacity": opacity}
        if stroke:
            kw["stroke"] = stroke
            kw["stroke_width"] = pt(stroke_pt)
            kw["stroke_opacity"] = opacity
        self.circle(cx, cy, r, **kw)

    # -- Typography & Zero-Blend Contrast Halo ------------------------------
    def text(
        self,
        x: float,
        y: float,
        content: str,
        size_pt: float = 7.0,
        weight: str = "normal",
        style: str = "normal",
        fill: str = PALETTE["ink_dark"],
        anchor: str = "start",
        baseline: str = "auto",
        halo: bool = False,
        halo_color: str = "#FFFFFF",
        halo_pt: float = 1.8,
        rotate: float | None = None,
        **kw,
    ) -> None:
        t_attr = f' transform="rotate({_fmt(rotate)},{_fmt(x)},{_fmt(y)})"' if rotate is not None else ""
        kw.update(
            {
                "font_family": kw.pop("font_family", self.font_family),
                "font_size": pt(size_pt),
                "font_weight": weight,
                "font_style": style,
                "fill": fill,
                "text_anchor": anchor,
                "dominant_baseline": baseline,
            }
        )
        if halo:
            kw["stroke"] = halo_color
            kw["stroke_width"] = pt(halo_pt)
            kw["stroke_linejoin"] = "round"
            kw["paint_order"] = "stroke fill"
        self.raw(f'<text x="{_fmt(x)}" y="{_fmt(y)}"{t_attr}{_attrs(kw)}>{escape(content)}</text>')

    def rich_text(
        self,
        x: float,
        y: float,
        spans: Sequence[Tuple[str, dict]],
        size_pt: float = 7.0,
        fill: str = PALETTE["ink_dark"],
        anchor: str = "start",
        baseline: str = "auto",
        halo: bool = False,
        halo_color: str = "#FFFFFF",
        halo_pt: float = 1.8,
        **kw,
    ) -> None:
        """Rich scientific text with proper sub/sup baseline reset that preserves spaces in Pango/rsvg-convert."""
        base_mm = pt(size_pt)
        kw.update(
            {
                "font_family": kw.pop("font_family", self.font_family),
                "font_size": base_mm,
                "fill": fill,
                "text_anchor": anchor,
                "dominant_baseline": baseline,
            }
        )
        if halo:
            kw["stroke"] = halo_color
            kw["stroke_width"] = pt(halo_pt)
            kw["stroke_linejoin"] = "round"
            kw["paint_order"] = "stroke fill"

        inner: list[str] = []
        for txt, opts in spans:
            t_kw: dict = {}
            if opts.get("italic"):
                t_kw["font_style"] = "italic"
            if opts.get("bold"):
                t_kw["font_weight"] = "bold"
            if "fill" in opts:
                t_kw["fill"] = opts["fill"]
            if opts.get("sub"):
                # Native SVG baseline-shift="sub" preserves clean spaces in rsvg-convert/Pango/Illustrator
                t_kw["font_size"] = base_mm * 0.72
                t_kw["baseline_shift"] = "sub"
            elif opts.get("sup"):
                t_kw["font_size"] = base_mm * 0.72
                t_kw["baseline_shift"] = "super"
            inner.append(f"<tspan{_attrs(t_kw)}>{escape(txt)}</tspan>")
        self.raw(f'<text x="{_fmt(x)}" y="{_fmt(y)}" xml:space="preserve"{_attrs(kw)}>{"".join(inner)}</text>')

    def panel_label(self, label: str, x: float, y: float, size_pt: float = 10.0) -> None:
        self.text(x, y, label, size_pt=size_pt, weight="bold", fill=PALETTE["ink_dark"], anchor="start", baseline="hanging")

    # -- Arrows, Callouts, Containers ---------------------------------------
    def arrow(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        color: str = "ink_dark",
        stroke_pt: float = 0.85,
        double: bool = False,
        small: bool = False,
        dashed: str | None = None,
    ) -> None:
        hex_col = PALETTE.get(color, color)
        m_prefix = "arrow-sm-" if small else "arrow-"
        m_name = color if color in ("ink", "dark", "ink_dark", "black", "red", "blue", "teal", "amber", "purple", "emerald", "muted") else "ink_dark"
        kw = {
            "stroke": hex_col,
            "stroke_width": pt(stroke_pt),
            "stroke_linecap": "round",
            "marker_end": f"url(#{m_prefix}{m_name})",
        }
        if double:
            kw["marker_start"] = f"url(#{m_prefix}{m_name})"
        if dashed:
            kw["stroke_dasharray"] = dashed
        self.line(x1, y1, x2, y2, **kw)

    def callout(
        self,
        ax: float,
        ay: float,
        lx: float,
        ly: float,
        label: str,
        sublabel: str | None = None,
        align: str = "start",
        size_pt: float = 6.5,
        dot: bool = True,
        elbow_x: float | None = None,
    ) -> None:
        pts = [(ax, ay)]
        if elbow_x is not None:
            pts.append((elbow_x, ay))
            pts.append((elbow_x, ly))
        pts.append((lx, ly))
        self.polyline(pts, stroke=PALETTE["ink_dark"], stroke_width=pt(0.55), stroke_linejoin="round")
        if dot:
            self.circle(ax, ay, 0.55, fill=PALETTE["ink_dark"], stroke="#FFFFFF", stroke_width=pt(0.3))
        dx = 1.4 if align == "start" else (-1.4 if align == "end" else 0.0)
        if sublabel:
            self.text(lx + dx, ly - 0.5, label, size_pt=size_pt, weight="bold", fill=PALETTE["ink_dark"], anchor=align)
            self.text(lx + dx, ly + 2.1, sublabel, size_pt=max(size_pt - 0.8, 5.5), fill=PALETTE["ink_muted"], anchor=align)
        else:
            self.text(lx + dx, ly, label, size_pt=size_pt, fill=PALETTE["ink_dark"], anchor=align, baseline="central")

    def ortho_callout_rich(
        self,
        ax: float,
        ay: float,
        lx: float,
        ly: float,
        spans: Sequence[Tuple[str, dict]],
        align: str = "start",
        size_pt: float = 6.8,
        dot: bool = True,
        elbow_first: str = "h",
        stroke_pt: float = 0.55,
    ) -> None:
        """Strict orthogonal (H->V or V->H) leader line ending on a margin-aligned rich text label."""
        if abs(ax - lx) < 0.1 or abs(ay - ly) < 0.1:
            pts = [(ax, ay), (lx, ly)]
        elif elbow_first == "v":
            pts = [(ax, ay), (ax, ly), (lx, ly)]
        else:
            pts = [(ax, ay), (lx, ay), (lx, ly)]
        self.polyline(pts, stroke=PALETTE["ink_dark"], stroke_width=pt(stroke_pt), stroke_linejoin="round")
        if dot:
            self.circle(ax, ay, 0.58, fill=PALETTE["ink_dark"], stroke="#FFFFFF", stroke_width=pt(0.28))
        dx = 1.6 if align == "start" else (-1.6 if align == "end" else 0.0)
        self.rich_text(lx + dx, ly, spans, size_pt=size_pt, fill=PALETTE["ink_dark"], anchor=align, baseline="central")

    def iso_project(self, origin: Tuple[float, float], x: float, y: float, z: float, azim_deg: float = 20.0, elev_deg: float = 28.0, scale: float = 1.0) -> Tuple[float, float]:
        """Exact orthographic 3D projection matching Blender `ortho-iso` camera math."""
        az = math.radians(azim_deg)
        el = math.radians(elev_deg)
        # Camera at (cos(el)*sin(az), -cos(el)*cos(az), sin(el)) looking at origin
        rx, ry = math.cos(az), math.sin(az)
        ux, uy, uz = -math.sin(el) * math.sin(az), math.sin(el) * math.cos(az), math.cos(el)
        sx = (x * rx + y * ry) * scale
        sy = -(x * ux + y * uy + z * uz) * scale
        return (origin[0] + sx, origin[1] + sy)

    def iso_box_styled(
        self,
        origin: Tuple[float, float],
        bounds: Tuple[float, float, float, float, float, float],
        mat_svg: dict,
        azim_deg: float = 20.0,
        elev_deg: float = 28.0,
        scale: float = 1.0,
        stroke_pt: float = 0.42,
    ) -> None:
        """Pure-vector orthographic 3D box from (x0,x1,y0,y1,z0,z1) using materials.yaml svg tokens."""
        x0, x1, y0, y1, z0, z1 = bounds
        p = lambda ix, iy, iz: self.iso_project(origin, ix, iy, iz, azim_deg, elev_deg, scale)
        op = mat_svg.get("opacity", 1.0)
        sw = pt(stroke_pt)
        st = mat_svg["stroke"]
        # Painter's order for camera in +X/-Y/+Z quadrant (azim > 0) or -X/-Y/+Z (azim < 0):
        # Always visible: front face (y0), top face (z1), and side face facing camera (x1 if azim>=0 else x0)
        side_x = x1 if azim_deg >= 0 else x0
        back_x = x0 if azim_deg >= 0 else x1
        # If translucent, draw faint back/bottom edges first for true CAD clarity
        if op < 0.99:
            self.polygon([p(x0, y1, z0), p(x1, y1, z0), p(x1, y1, z1), p(x0, y1, z1)], fill=mat_svg["left"], fill_opacity=op * 0.45, stroke=st, stroke_width=sw * 0.6, stroke_opacity=0.4)
            self.polygon([p(back_x, y0, z0), p(back_x, y1, z0), p(back_x, y1, z1), p(back_x, y0, z1)], fill=mat_svg["right"], fill_opacity=op * 0.45, stroke=st, stroke_width=sw * 0.6, stroke_opacity=0.4)
        # Front face (y0)
        self.polygon([p(x0, y0, z0), p(x1, y0, z0), p(x1, y0, z1), p(x0, y0, z1)], fill=mat_svg["left"], fill_opacity=op, stroke=st, stroke_width=sw, stroke_linejoin="round")
        # Side face facing camera
        self.polygon([p(side_x, y0, z0), p(side_x, y1, z0), p(side_x, y1, z1), p(side_x, y0, z1)], fill=mat_svg["right"], fill_opacity=op, stroke=st, stroke_width=sw, stroke_linejoin="round")
        # Top face (z1)
        self.polygon([p(x0, y0, z1), p(x1, y0, z1), p(x1, y1, z1), p(x0, y1, z1)], fill=mat_svg["top"], fill_opacity=op, stroke=st, stroke_width=sw, stroke_linejoin="round")

    # -- Electrical Circuit Symbols -----------------------------------------
    def resistor(self, x1: float, y1: float, x2: float, y2: float, stroke: str = PALETTE["ink"], stroke_pt: float = 0.7, amp: float = 1.1, teeth: int = 5) -> None:
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        if L < 1e-6:
            return
        ux, uy = dx / L, dy / L
        nx, ny = -uy, ux
        lead = L * 0.2
        body = L - 2 * lead
        pts = [(x1, y1), (x1 + ux * lead, y1 + uy * lead)]
        for i in range(teeth):
            frac = (i + 0.5) / teeth
            sign = 1 if i % 2 == 0 else -1
            pts.append((x1 + ux * (lead + frac * body) + nx * amp * sign, y1 + uy * (lead + frac * body) + ny * amp * sign))
        pts.extend([(x2 - ux * lead, y2 - uy * lead), (x2, y2)])
        self.polyline(pts, stroke=stroke, stroke_width=pt(stroke_pt), stroke_linejoin="round", stroke_linecap="round")

    def capacitor(self, cx: float, cy: float, vertical: bool = True, plate_len: float = 3.8, gap: float = 1.1, lead: float = 2.0, stroke: str = PALETTE["ink"], stroke_pt: float = 0.75) -> None:
        sw = pt(stroke_pt)
        if vertical:
            self.line(cx, cy - gap / 2 - lead, cx, cy - gap / 2, stroke=stroke, stroke_width=sw)
            self.line(cx - plate_len / 2, cy - gap / 2, cx + plate_len / 2, cy - gap / 2, stroke=stroke, stroke_width=sw * 1.2)
            self.line(cx - plate_len / 2, cy + gap / 2, cx + plate_len / 2, cy + gap / 2, stroke=stroke, stroke_width=sw * 1.2)
            self.line(cx, cy + gap / 2, cx, cy + gap / 2 + lead, stroke=stroke, stroke_width=sw)
        else:
            self.line(cx - gap / 2 - lead, cy, cx - gap / 2, cy, stroke=stroke, stroke_width=sw)
            self.line(cx - gap / 2, cy - plate_len / 2, cx - gap / 2, cy + plate_len / 2, stroke=stroke, stroke_width=sw * 1.2)
            self.line(cx + gap / 2, cy - plate_len / 2, cx + gap / 2, cy + plate_len / 2, stroke=stroke, stroke_width=sw * 1.2)
            self.line(cx + gap / 2, cy, cx + gap / 2 + lead, cy, stroke=stroke, stroke_width=sw)

    def memristor(self, cx: float, cy: float, w: float = 4.8, h: float = 2.3, vertical: bool = False, stroke: str = PALETTE["ink"], fill: str = "#FFFFFF", stroke_pt: float = 0.7) -> None:
        sw = pt(stroke_pt)
        if not vertical:
            x0, y0 = cx - w / 2, cy - h / 2
            self.rect(x0, y0, w, h, fill=fill, stroke=stroke, stroke_width=sw)
            self.rect(x0, y0, w * 0.16, h, fill=stroke, stroke="none")
            pts = [
                (x0 + w * 0.16, cy), (x0 + w * 0.34, cy), (x0 + w * 0.34, cy - h * 0.3),
                (x0 + w * 0.56, cy - h * 0.3), (x0 + w * 0.56, cy + h * 0.3),
                (x0 + w * 0.78, cy + h * 0.3), (x0 + w * 0.78, cy), (x0 + w, cy),
            ]
            self.polyline(pts, stroke=stroke, stroke_width=sw * 0.85, stroke_linejoin="miter")
        else:
            x0, y0 = cx - h / 2, cy - w / 2
            self.rect(x0, y0, h, w, fill=fill, stroke=stroke, stroke_width=sw)
            self.rect(x0, y0, h, w * 0.16, fill=stroke, stroke="none")
            pts = [
                (cx, y0 + w * 0.16), (cx, y0 + w * 0.34), (cx + h * 0.3, y0 + w * 0.34),
                (cx + h * 0.3, y0 + w * 0.56), (cx - h * 0.3, y0 + w * 0.56),
                (cx - h * 0.3, y0 + w * 0.78), (cx, y0 + w * 0.78), (cx, y0 + w),
            ]
            self.polyline(pts, stroke=stroke, stroke_width=sw * 0.85, stroke_linejoin="miter")

    def ground(self, cx: float, cy: float, stroke: str = PALETTE["ink_dark"], stroke_pt: float = 0.75) -> None:
        sw = pt(stroke_pt)
        self.line(cx, cy, cx, cy + 1.5, stroke=stroke, stroke_width=sw)
        self.line(cx - 1.8, cy + 1.5, cx + 1.8, cy + 1.5, stroke=stroke, stroke_width=sw)
        self.line(cx - 1.2, cy + 2.3, cx + 1.2, cy + 2.3, stroke=stroke, stroke_width=sw)
        self.line(cx - 0.6, cy + 3.1, cx + 0.6, cy + 3.1, stroke=stroke, stroke_width=sw)

    # -- Serialization ------------------------------------------------------
    def to_svg(self) -> str:
        lines = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{_fmt(self.width_mm)}mm" height="{_fmt(self.height_mm)}mm" '
            f'viewBox="0 0 {_fmt(self.width_mm)} {_fmt(self.height_mm)}">',
            "  <defs>",
        ]
        for d in self._defs:
            lines.append(f"    {d}")
        lines.append("  </defs>")
        if self.bg:
            lines.append(
                f'  <rect id="canvas-bg" x="0" y="0" width="{_fmt(self.width_mm)}" '
                f'height="{_fmt(self.height_mm)}" fill="{self.bg}"/>'
            )
        for lname in self._layer_order:
            items = self._layers[lname]
            if not items:
                continue
            lines.append(f'  <g id="layer-{escape(lname)}">')
            for item in items:
                lines.append(f"    {item}")
            lines.append("  </g>")
        lines.append("</svg>")
        return "\n".join(lines) + "\n"

    def save(self, path: str | Path) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.to_svg(), encoding="utf-8")
        return out

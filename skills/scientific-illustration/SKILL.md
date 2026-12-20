---
name: scientific-illustration
description: "Creates publication-grade conceptual scientific illustrations and schematics (NOT data plots) using a config-driven, 3-style pipeline (`clay` Soft Matte 3D, `cad-line` Hybrid 3D + Freestyle Edge Lines, `flat-vector` Axonometric SVG) backed by a single `materials.yaml` library, constraint-snapped `BoxBounds` components, flexible 2D/2.5D/3D camera modes, landmark-pinned orthogonal annotations, and an interactive `docs/illustrations/<slug>/` viewer wired conditionally into the rstack dashboard. Exports SVG, vector PDF, and 300/600 DPI PNG + grayscale QA proof."
summary: "Config-driven multi-style scientific illustrations: clay 3D, cad-line 3D+edges, and flat-vector SVG with interactive viewer."
category: core
role: workflow
allowed-tools: Read, Write, Edit, Bash, python
license: MIT
version: 2.0.0
author: taixuann
metadata:
  adapted-from: "Inspired by JLSteenwyk/iris (illustrate-science, MIT) landmark-coordinate and monochrome-QA principles"
---

# Scientific Illustration

Conceptual figures and mechanism schematics explain **how a system is built or works** — never measured data plots (use `figures` for measured data). Every illustration lives in its own config-driven folder (`docs/illustrations/<slug>/`), builds from **constraint-snapped reusable components**, reads materials from one catalog (`scripts/materials.yaml`), and exports **`.svg`**, **vector `.pdf`**, **300/600 DPI `.png`**, and a **grayscale QA proof** across up to **3 switchable styles**.

## 3 Switchable Styles (Set in `illustration.yaml`)

| Style ID | Visual Signature | Engine | Typical Venue Fit |
|---|---|---|---|
| **`clay`** | Soft Matte / Clay 3D: high-roughness satin/matte shading, crevice AO, **noise-free alpha-tinted glass** (zero Cycles grain, zero mirror glare) | `blender_kit.py` → `sci_illus.py` | *Nature*, *Nat. Nanotechnol.*, *Nat. Commun.* |
| **`cad-line`** *(recommended default)* | Hybrid Matte 3D + **per-material darker hue-matched Freestyle borderlines** (`svg.stroke` from `materials.yaml`: blue→dark blue, gold→bronze, violet→deep purple, rose→crimson; auto-skipped on `atomic_cluster` & `bond_stick`) | `blender_kit.py` (Freestyle) → `sci_illus.py` | *Science*, *Sci. Adv.*, *Adv. Mater.*, *Nat. Biomed. Eng.* |
| **`flat-vector`** | Pure axonometric/2D vector geometry with flat shaded faces and uniform strokes (zero raster noise, 100% Illustrator-editable) | `sci_illus.py` | *Nature Electronics*, *IEEE*, Typst/Illustrator |

## Camera & Projection Modes

Pick explicitly in `illustration.yaml` (`camera.mode`):
- **`ortho-front` / `ortho-top` (2D Orthographic):** Zero foreshortening — atomic cross-sections, planar slabs, aligned strips (e.g., Milano Fig. 6a–c).
- **`ortho-iso` (2.5D Isometric Orthographic, default):** Parallel edges with crisp depth and zero distortion — 1T1R cells, exploded stacks, 2D FETs.
- **`persp-34` (3D Telephoto Perspective, `lens >= 45 mm`):** Natural depth for hero bio-tissue/curved-mesh scenes.

## Standard Project Folder (`docs/illustrations/<slug>/`)

```text
docs/illustrations/<slug>/
├── illustration.yaml                # Declarative config: styles, camera, canvas (mm), geometry, materials
├── build_<slug>.py                  # Constraint-snapped builder deriving shared BoxBounds once
├── renders/<style>/<slug>.{svg,pdf,png,_gray.png}
└── <slug>.html                      # Standalone interactive viewer (built by scripts/build_viewer.py)
```

The rstack project dashboard (`dashboard/rstack.html`) **automatically shows an `Illustrations` tab only when `docs/illustrations/` contains at least one folder with `illustration.yaml`**. Opening any card launches its interactive `<slug>.html` viewer to toggle **`clay` / `cad-line` / `flat-vector`**, **Color vs Grayscale QA**, **Single vs Compare All**, inspect materials & YAML, and open `.svg`/`.pdf`/`.png`.

## Standard Workflow

1. **Write `illustration.yaml`:** Choose journal width preset (`mm`), `styles`, `default_style`, `camera.mode`, `geometry` parameters, and `materials` keys from `scripts/materials.yaml`.
2. **Compute shared `BoxBounds` constraints once:** Derive child components from parent edges (`gate` & `mos2` from `drain.x1 .. source.x0`, `filament` base from `drain.z1`, real bond cylinders via `add_bond_cylinders`). Never hardcode independent overlapping offsets.
3. **Overlay consistent vector annotations:** Use `ortho_callout_rich()` (orthogonal H/V elbows only, margin-aligned columns, neutral dark ink `#0F172A`, contact dots on every electrical terminal including ground, native `baseline-shift="sub"`/`"super"` for formulas).
4. **Render, export & generate viewer:** Run your builder + `scripts/export_illustration.py --dpi 300 --grayscale` + `scripts/build_viewer.py docs/illustrations/<slug>`.
5. **Visually inspect ALL styles + grayscale proof** at print scale before accepting.

## Non-Negotiable Rules (see `references/anti-patterns.md`)

- **DO NOT** hardcode drifted offsets — derive every contacting component from shared `BoxBounds`.
- **DO NOT** use Cycles refractive glass (`transmission > 0, IOR > 1`) on conceptual boxes (creates grain); use `materials.yaml` noise-free alpha glass.
- **DO NOT** draw floating unconnected crystal atoms when representing covalent 2D lattices (MoS₂, graphene, h-BN) — add bond cylinders.
- **DO NOT** slash diagonal leader lines across active channels or let text blend into 3D/colored components (margin-align orthogonally, or enable `halo=True`).
- **DO NOT** use `dy`-hacked `<tspan>` subscripts/superscripts (`rsvg-convert`/Pango swallows adjacent spaces); `sci_illus.py` uses native `baseline-shift="sub"`/`"super"`.
- **DO NOT** fabricate micrographs or plot measured experimental data here (use `figures`).

## Reference Library

- `scripts/materials.yaml` — single machine-readable source of truth (3 styles + 27+ scientific materials with PBR + SVG tokens).
- `references/material-palettes.md` — full catalog of metals, oxides, dielectrics, 2D layers, polymers, bio-tissue, and atomic clusters.
- `references/design-tokens.md` — journal canvas presets (`mm`), camera presets, typography scale (`pt`), and orthogonal callout rules.
- `references/anti-patterns.md` — hard "What NOT to Do" checklist.
- `references/qa-rubric.md` — visual, monochrome, and export verification gates.

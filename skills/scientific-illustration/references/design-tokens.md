# Design Tokens & Layout Specifications

All dimensions are **physical millimeters (`mm`)** and **typographic points (`pt`, `1 pt = 0.3528 mm`)** so illustrations drop into LaTeX/Word/Quarto manuscripts at 1:1 scale without rescaling.

## 1. Journal Canvas Width Presets

| Preset | Width (mm) | Typical Use |
|---|---:|---|
| `nature-single` | 89.0 | Nature / Nat. Commun. single-column schematic |
| `nature-1.5` | 120.0 | Nature 1.5-column hero device cutaway |
| `nature-double` | 183.0 | Nature full-width multi-panel / tri-modal strip |
| `science-single` | 55.0 | Science / Sci. Adv. narrow inset |
| `science-1.5` | 120.0 | Science 1.5-column diagram |
| `science-double` | 175.0 | Science / Sci. Adv. full-width figure |
| `wiley-single` | 86.0 | Adv. Mater. / Small single column |
| `wiley-double` | 178.0 | Adv. Mater. full-width multi-panel grid |
| `acs-single` | 84.7 | ACS Nano / JACS single column |
| `acs-double` | 177.8 | ACS full-width figure |

Keep a **minimum 2.5–3.5 mm outer margin** on all four sides so no text or stroke clips at the page trim box.

## 2. Camera & Projection Presets (`blender_kit.py`)

| Mode | Projection | Parameters | Best For |
|---|---|---|---|
| `ortho-front` | Orthographic (`-Y` → `+Y`) | `ortho_scale` fitted to scene width | 2D atomic cross-sections, planar multilayers, horizontal process strips (Milano Fig. 6a–c) |
| `ortho-top` | Orthographic (`+Z` → `-Z`) | `ortho_scale` fitted to scene width | Planar layouts, top-down crossbar/electrode views |
| `ortho-iso` | Orthographic 2.5D isometric | Elevation `28°–35°`, azimuth `35°–45°` | **Default for 3D devices**: 1T1R cells, exploded stacks, 2D-material FETs (Hong Fig. 1c, Wang Fig. 1C) |
| `persp-34` | Perspective telephoto | `lens = 58–85 mm`, elevation `26°–34°` | Hero bio-tissue / curved mesh / volumetric CNN views |

## 3. Typography Scale (Consistent Across Entire Figure)

Default font stack: `Arial, Helvetica, sans-serif`. Never mix two sans-serif families in one figure.

| Element | Size (`pt`) | Weight / Style | Default Color |
|---|---:|---|---|
| Panel letter (`a`/`b` Nature, `A`/`B` Science/Wiley) | `9.5–10.5` | Bold | `#0F172A` |
| Panel subtitle / phase header | `7.0–7.5` | Bold | `#0F172A` (or phase accent) |
| Primary component / electrode label | `6.5–7.5` | Regular or Bold | `#0F172A` |
| Chemical formula / math variable (`V_G`, `E_F`, `MoS₂`) | `6.0–7.0` | Italic variables, upright units/chemical symbols | `#0F172A` |
| Secondary thickness / sublabel / tick | `5.5–6.0` | Regular | `#475569` |
| **Hard floor** | **`5.5 pt`** | Never smaller at printed size | — |

## 4. Stroke & Arrow Hierarchy

| Element | Stroke (`pt`) | Notes |
|---|---:|---|
| Primary waveform / active circuit path | `1.0–1.35` | Bold semantic color or `#0F172A` |
| Physics vector arrow ($\vec{E}$, $e^-$, $T\uparrow$, $I$) | `0.85–1.1` | Crisp tapered arrowhead (`arrow-sm-*`) |
| Axes / inactive circuit / container border | `0.55–0.75` | `#0F172A` or `#CBD5E1` (inactive) |
| Callout leader line / dashed guide | `0.45–0.55` | `#334155` or `#475569`, anchor dot `r = 0.55 mm` |
| 2D schematic subtle edge stroke | `0.35–0.45` | Never thick cartoon outlines (`> 0.8 pt`) on shapes |

## 5. Alignment Grid & Zero-Blend Annotation Rules

1. **Shared grid lines:** Align all panel letters on one top baseline `y`, all multi-panel bottoms on one `y`, and all side callout labels on one left-aligned or right-aligned column `x`.
2. **External margin first:** Route component labels outside the 3D silhouette into white space using straight or single-elbow leader lines. Never cross two leader lines.
3. **In-figure contrast halo:** When a label must sit over a 3D atomic cluster or colored region (e.g., `T↑`, `e⁻`, `E⃗`), enable `halo=True` (`paint-order="stroke fill"` with `#FFFFFF` stroke of `1.8–2.2 pt`) or place a soft translucent white pill (`fill="#FFFFFF"`, `fill-opacity="0.82"`) behind it.
4. **Landmark-pinned attachment:** In Track A, always attach leaders/probes (`V_TiN`, `V_G`, ground) to coordinates exported by `export_landmarks()` rather than hand-estimated offsets.

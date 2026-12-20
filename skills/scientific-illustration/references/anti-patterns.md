# Anti-Patterns — What NOT to Do

Every rule below records a real failure mode observed during scientific illustration benchmarking and visual review. Treat these as hard gates.

## 1. Camera & Projection Anti-Patterns

- **DO NOT use wide-angle perspective (`lens < 45 mm`).** It distorts device slabs into trapezoidal cartoons. Use `ortho-iso` (2.5D orthographic) as the default for devices, `ortho-front` for 2D atomic/planar cross-sections, or telephoto perspective (`lens = 58–85 mm`) when true perspective is desired.
- **DO NOT crop the 3D silhouette at the render frame edge.** Leave at least 8–12% clean white breathing room around the 3D subject so annotations and leaders have clean margins.
- **DO NOT mirror left/right orientation accidentally.** In Blender, an orthographic camera on `+Y` looking at `(0,0,0)` flips `-X` to the right; place front-view cameras on `-Y` looking toward `+Y` so `-X` is left and `+X` is right.
- **DO NOT project landmarks before calling `bpy.context.view_layer.update()`.** Without it, `world_to_camera_view()` reads stale identity camera matrices and places annotations off-canvas.

## 2. Annotation, Typography & Contrast Anti-Patterns

- **DO NOT let annotation text blend into 3D or colored components.** Dark text over dark/busy spheres or colored text over similarly colored materials fails immediately at print size. Either pull the label outside the silhouette into white margin via a leader line, or add a crisp white knockout halo (`halo=True`) / translucent white pill behind the text.
- **DO NOT use arbitrary clashing label colors.** Random bright teal/orange callout text fights soft studio PBR materials. Default to **neutral black / dark slate (`#0F172A`)** for labels, probes, and leaders; use colored text only when that color carries a consistent semantic meaning across the whole figure.
- **DO NOT drop text below `5.5 pt`** at printed journal width, and never mix multiple sans-serif font families.
- **DO NOT lose whitespace after `<sub>`/`<sup>` spans.** In Pango/`rsvg-convert`, `dy`-shifted `<tspan>` resets can collapse adjacent spaces (`HfO₂RRAM`, `2D MoS₂FET`). Always use native SVG `baseline-shift="sub"` / `baseline-shift="super"` (handled automatically by `sci_illus.py`'s `rich_text()`).
- **DO NOT slash diagonal leader lines across active channels or substrates.** Use `ortho_callout_rich()` with strict horizontal/vertical elbows terminating on aligned left/right margin columns.
- **DO NOT omit contact dots on terminals** (including ground symbols) or mix inconsistent leader styles on the same figure.
- **DO NOT hand-guess 2D coordinates for probes on a 3D render.** Export exact projected landmark coordinates from Blender and bind vector probes/arrows to them.

## 3. Component Alignment & Layout Anti-Patterns

- **DO NOT eyeball panel or component placement.** Every multi-panel figure must share an explicit horizontal baseline, equal inter-panel gutters, aligned panel letters (`a`, `b`, `c`), and aligned callout columns.
- **DO NOT let leader lines cross each other** or cut through unrelated labels (e.g., a QPC horizontal leader cutting across a `T↑` label).
- **DO NOT leave uneven whitespace gaps** between electrodes and atomic matrices (compute exact symmetric layer heights from sphere radius and row count).

## 4. Blender Material & Styling Anti-Patterns

- **DO NOT use flat 2D outlined SVG polygons to fake 3D devices or organic atomic clusters** when Blender is available. Hard dark outlines (`stroke-width > 0.6 pt`) around 3D prisms and regular circle grids read as amateur PowerPoint clipart.
- **DO NOT overexpose studio lighting (`exposure > 0` + high world strength `> 0.7`).** It washes out gold electrodes into flat yellow-white and kills 3D ambient occlusion between spheres. Use `exposure = -0.35` to `-0.45` and world strength `0.42–0.45`.
- **DO NOT use mirror-chrome metals (`roughness < 0.12`, `metallic = 1.0`).** On a white/transparent studio background, pure mirrors reflect empty space and look flat or dark. Use satin metals (`metallic 0.30–0.45`, `roughness 0.28–0.38`).
- **DO NOT use refractive Cycles glass (`transmission > 0, IOR > 1`) on conceptual dielectric boxes.** At typical sample counts it produces grainy noise and obscures internal filaments/gates. Use `materials.yaml`'s noise-free alpha glass (`Transparent BSDF` + `Principled BSDF` mix).
- **DO NOT render covalent 2D crystal monolayers (MoS₂, graphene, h-BN) as floating disconnected spheres.** Add real cylindrical bonds via `add_bond_cylinders()`.
- **DO NOT hardcode overlapping or gap-prone component offsets.** Derive every contacting box (`gate`, `mos2`, `rram_oxide`, `filament`) from shared `BoxBounds` edges so components cannot float or drift.
- **DO NOT use Metal GPU blindly in headless macOS Blender runs** if shader compilation stalls — default to `scene.cycles.device = "CPU"` with `use_denoising = True` (OpenImageDenoise) for fast, deterministic 20–40 s renders.

## 6. Enforcement Table (Structural Rules — `correct` Standard)

| Mistake Class | Evidence / Past Failure | Enforced By |
|---|---|---|
| Channel/atom overlap onto electrode pads | Mo/S atoms spilled onto gold drain/source pads | `atom_clearance` inset in `build_<slug>.py` + `scripts/check_geometry.py` (`OVERLAP`) |
| Buried gate drifted off-center | Gate shifted left of drain–source channel gap | Shared `chan_x0`/`chan_x1` bounds + `scripts/check_geometry.py` (`MISALIGN`) |
| Buried gate invisible behind dielectric in `clay`/`cad-line` | Recessed gate drowned in murky grey shadow | `obj.visible_shadow = False` + clear tinted-glass mix in `blender_kit.py` + `gate.y0 <= gate_oxide.y0` cutaway enforced by `scripts/check_geometry.py` (`OCCLUDED`) |
| Floating filament over bottom electrode | Lower blue spheres hovered above reflection | Seated flush at `drain.z1` + `scripts/check_geometry.py` (`FLOATING`) |
| Collapsed space after `<sub>`/`<sup>` | `HfO₂RRAM`, `2D MoS₂FET` | Native `baseline-shift="sub"`/`"super"` + `xml:space="preserve"` in `sci_illus.py` |
| Diagonal leader slashes across device | Leader crossed MoS₂ lattice & substrate corner | `ortho_callout_rich()` H/V margin-aligned columns in `sci_illus.py` |
| Superseded demo scripts copied by mistake | Old `01_hong_1t1r_*.py` beside `hong-1t1r/` | Legacy scripts deleted; one canonical config-driven folder per example |
| Flat borderless slabs melting together / harsh uniform black outlines / missing internal edges | Plain `clay` loses layer contrast; uniform `#1C293B` looks clinical on pastel materials; 3-segment bevels split 90° corners into ~150° strips that bypass Freestyle creases | Per-material darker hue-matched Freestyle `LineSet` (`svg.stroke`) + sharp 90° boxes with `freestyle_edge` attribute marked on all 12 edges (`select_edge_mark = True`) in `blender_kit.py` (`cad-line`), auto-skipped on `atomic_cluster` & `bond_stick` |

## 7. Scientific Integrity Anti-Patterns

- **DO NOT plot measured experimental data here.** Use `figures` (`figrecipe`) for real data with provenance.
- **DO NOT fabricate microscopy, SEM, TEM, or optical micrographs** inside a schematic. If an inset micrograph is shown, it must be an actual measured image file with a calibrated scale bar.
- **DO NOT place a physical scale bar on an uncalibrated conceptual drawing.**

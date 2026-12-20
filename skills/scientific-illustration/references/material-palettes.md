# Scientific Material Palettes (Single Source: `scripts/materials.yaml`)

All Blender PBR shaders (`clay`, `cad-line`) and SVG vector face fills (`flat-vector`, Track B) load from **`scripts/materials.yaml`**.

## 1. The 3 Switchable Styles

| Style | Rendering Model | Glass Handling | Line Art | Typical Fit |
|---|---|---|---|---|
| `clay` | Soft matte/satin Cycles PBR + Ambient Occlusion node | Noise-free alpha tint (`Transparent` + `Principled` mix) | None | *Nature*, *Nat. Nanotechnol.*, *Nat. Commun.* |
| `cad-line` | Same clean matte Cycles PBR + AO | Noise-free alpha tint | Per-material **darker hue-matched Freestyle borders** (`svg.stroke`, `1.55 px`, auto-skipped on `atomic_cluster`, `bond_stick`, and organic fibers) | *Science*, *Sci. Adv.*, *Adv. Mater.*, *Nat. Biomed. Eng.* |
| `flat-vector` | Pure vector orthographic axonometric SVG | Semi-transparent vector polygons + crisp back edges | Uniform `0.42–0.45 pt` strokes | *Nature Electronics*, *IEEE*, Typst/Illustrator |

## 2. Complete Material Families (`scripts/materials.yaml`)

| Family | Material Keys | Scientific Role |
|---|---|---|
| **Metals & Transparent Conductors** | `gold`, `gold_gate`, `silver`, `platinum`, `copper`, `tin`, `ito` | Electrodes, interconnects, contact pads, buried gates, ITO/FTO |
| **Substrates & Semiconductors** | `substrate`, `sio2_thermal`, `silicon_active`, `perovskite` | Si wafer bases, thermal SiO₂, doped Si, halide perovskites |
| **Oxides & Functional Dielectrics** | `glass_oxide`, `glass_gate`, `oxide_solid`, `pzt` | Translucent HfO₂/Al₂O₃/TaOₓ blocks, gate dielectrics, ceramics, PZT ferroelectrics |
| **2D Materials & Bonds** | `mos2_mo`, `mos2_s`, `bond_stick`, `graphene_c`, `hbn_b`, `hbn_n` | MoS₂ monolayers with covalent bond cylinders, graphene/CNTs, h-BN |
| **Polymers & Hydrogels** | `glass_polymer`, `hydrogel`, `protein_nw` | SU-8/PDMS/Parylene-C encapsulation, ionic hydrogels, protein nanowires |
| **Biological Tissues** | `tissue`, `lipid_membrane`, `neuron_body` | Myocardium/living tissue, lipid bilayers, biological neuron somas |
| **Atomic Clusters & Filaments** | `atom_red`, `atom_grey`, `atom_yellow`, `atom_green`, `atom_brown`, `atom_silver`, `atom_blue` | Active/inert electrodes, oxide matrix, dopants/vacancies, `MeOₓ` shells, QPC filament cones/ions |

## 3. Color & Grayscale Discipline

- Metals use restrained low-metallicity satin values (`0.15–0.28`) and higher roughness (`0.44–0.54`) so white studio backgrounds never cause black mirror voids or glare.
- Distinct adjacent materials are separated by **luminance** as well as hue so `<slug>_gray.png` remains unambiguous without labels.
- Add new materials to `scripts/materials.yaml` first — both Blender (`blender_kit.py`) and SVG (`sci_illus.py`, `build_viewer.py`) pick them up automatically.

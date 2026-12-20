#!/usr/bin/env python3
"""
blender_kit.py — Reusable Blender 5.0 Scientific PBR Studio Toolkit (Track A).

Single source of truth: loads all styles & materials from `scripts/materials.yaml`.
Supports:
- 2 switchable 3D styles: `clay` (Soft Matte / Clay 3D) and `cad-line` (Hybrid Matte 3D + Freestyle Edge Lines)
  (The 3rd style, `flat-vector`, runs directly in `sci_illus.py` using the same config & materials.yaml.)
- Flexible camera modes: `ortho-front` (2D), `ortho-top` (2D), `ortho-iso` (2.5D default), `persp-34` (3D telephoto)
- Noise-free alpha-tinted glass (`Transparent BSDF` + `Principled BSDF` mix — zero Cycles refraction grain!)
- `BoxBounds` constraint-snapping helpers so components never float or drift out of alignment
- Bond-cylinder builder for real 2D material lattices (MoS2, graphene, h-BN)
- Exact 3D -> 2D landmark projection (`export_landmarks`) with guaranteed `view_layer.update()`
"""

from __future__ import annotations

import ast
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence, Tuple

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

MATERIALS_YAML = Path(__file__).resolve().parent / "materials.yaml"


# ---------------------------------------------------------------------------
# Zero-Dependency Loader for materials.yaml (works in Blender bundled Python)
# ---------------------------------------------------------------------------
def _parse_scalar(raw: str):
    s = raw.strip()
    if s.startswith(("'", '"')) and s.endswith(("'", '"')) and len(s) >= 2:
        return s[1:-1]
    if s.lower() == "true":
        return True
    if s.lower() == "false":
        return False
    if s.startswith("[") and s.endswith("]"):
        return [_parse_scalar(p) for p in s[1:-1].split(",") if p.strip()]
    if s.startswith("{") and s.endswith("}"):
        out = {}
        # Split on commas outside brackets
        buf, depth = [], 0
        for ch in s[1:-1] + ",":
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
            if ch == "," and depth == 0:
                seg = "".join(buf).strip()
                if seg and ":" in seg:
                    k, v = seg.split(":", 1)
                    out[k.strip()] = _parse_scalar(v)
                buf = []
            else:
                buf.append(ch)
        return out
    try:
        return ast.literal_eval(s)
    except Exception:
        return s


def load_materials_catalog(yaml_path: Path = MATERIALS_YAML) -> dict:
    """Parse `scripts/materials.yaml` using stdlib only (no PyYAML required in Blender)."""
    styles: dict = {}
    materials: dict = {}
    section = None
    current_key = None
    for raw_line in yaml_path.read_text(encoding="utf-8").splitlines():
        # Strip inline comments outside quotes
        in_q = None
        clean = []
        for ch in raw_line:
            if ch in ("'", '"'):
                in_q = None if in_q == ch else (ch if in_q is None else in_q)
            if ch == "#" and in_q is None:
                break
            clean.append(ch)
        line = "".join(clean).rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if indent == 0:
            if stripped == "styles:":
                section, current_key = "styles", None
            elif stripped == "materials:":
                section, current_key = "materials", None
            continue
        if ":" not in stripped:
            continue
        k, v = stripped.split(":", 1)
        k, v = k.strip(), v.strip()
        target = styles if section == "styles" else materials
        if indent == 2:
            current_key = k
            target[current_key] = {} if v == "" else _parse_scalar(v)
        elif indent >= 4 and current_key is not None:
            target[current_key][k] = _parse_scalar(v)
    return {"styles": styles, "materials": materials}


CATALOG = load_materials_catalog()
STYLES = CATALOG["styles"]
MATERIAL_SPECS = CATALOG["materials"]


# ---------------------------------------------------------------------------
# Constraint-Snapped 3D Bounds Dataclass
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class BoxBounds:
    x0: float
    x1: float
    y0: float
    y1: float
    z0: float
    z1: float

    @property
    def cx(self) -> float:
        return 0.5 * (self.x0 + self.x1)

    @property
    def cy(self) -> float:
        return 0.5 * (self.y0 + self.y1)

    @property
    def cz(self) -> float:
        return 0.5 * (self.z0 + self.z1)

    @property
    def sx(self) -> float:
        return self.x1 - self.x0

    @property
    def sy(self) -> float:
        return self.y1 - self.y0

    @property
    def sz(self) -> float:
        return self.z1 - self.z0

    @property
    def center(self) -> Tuple[float, float, float]:
        return (self.cx, self.cy, self.cz)

    @property
    def size(self) -> Tuple[float, float, float]:
        return (self.sx, self.sy, self.sz)

    @property
    def top_center(self) -> Tuple[float, float, float]:
        return (self.cx, self.cy, self.z1)

    @property
    def front_center(self) -> Tuple[float, float, float]:
        return (self.cx, self.y0, self.cz)

    @property
    def left_center(self) -> Tuple[float, float, float]:
        return (self.x0, self.cy, self.cz)

    @property
    def right_center(self) -> Tuple[float, float, float]:
        return (self.x1, self.cy, self.cz)


# ---------------------------------------------------------------------------
# Studio, Style & Freestyle Edge Line-Art Setup
# ---------------------------------------------------------------------------
def setup_studio(
    style: str = "clay",
    res_x: int = 1800,
    res_y: int = 1200,
    samples: int = 48,
):
    """Reset scene and configure Cycles CPU + OIDN with style preset from materials.yaml."""
    if style not in STYLES:
        raise ValueError(f"Unknown style '{style}'. Choose from {sorted(STYLES)}")
    st = STYLES[style]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 3
    scene.cycles.transparent_max_bounces = 10

    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = float(st.get("exposure", -0.30))

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (1.0, 1.0, 1.0, 1.0)
    bg.inputs[1].default_value = float(st.get("world_strength", 0.48))

    # Optional Freestyle per-material color-matched edge pass for `cad-line` style.
    # Each material gets its own collection `CAD_Outline_<mat_name>` and darker hue-matched LineSet!
    if st.get("freestyle", False):
        scene.render.use_freestyle = True
        scene.render.line_thickness_mode = "ABSOLUTE"
        scene.render.line_thickness = float(st.get("freestyle_thickness_px", 1.55))
        vl = bpy.context.view_layer
        vl.use_freestyle = True
        fs = vl.freestyle_settings
        fs.crease_angle = math.radians(120.0)
        # Clear default empty lineset so only per-material collections render borders
        while fs.linesets:
            fs.linesets.remove(fs.linesets[0])
        scene["cad_freestyle_thickness"] = float(st.get("freestyle_thickness_px", 1.55))
        scene["cad_freestyle_fallback"] = list(st.get("freestyle_color", [0.11, 0.16, 0.23]))
        scene["cad_sharp_boxes"] = True

    return scene


def _hex_to_linear_rgb(hex_color: str) -> Tuple[float, float, float]:
    """Convert sRGB hex (e.g. '#0369A1') to Blender linear RGB."""
    h = hex_color.lstrip("#")
    vals = []
    for i in (0, 2, 4):
        s = int(h[i:i + 2], 16) / 255.0
        lin = s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4
        vals.append(lin)
    return (vals[0], vals[1], vals[2])


def _link_for_cad_outline(obj, mat_name: str) -> None:
    """Place object in a per-material Freestyle LineSet tinted to that material's darker border color."""
    scene = bpy.context.scene
    if not scene.render.use_freestyle:
        return
    # Skip borders automatically on families where outlines hurt realism (atomic clusters, covalent bonds)
    mat_spec = MATERIAL_SPECS.get(mat_name, {})
    if mat_spec.get("family") in ("atomic_cluster", "bond_stick") or mat_name == "bond_stick":
        return

    col_name = f"CAD_Outline_{mat_name}"
    cad_col = bpy.data.collections.get(col_name)
    if cad_col is None:
        cad_col = bpy.data.collections.new(col_name)
        scene.collection.children.link(cad_col)

        vl = bpy.context.view_layer
        fs = vl.freestyle_settings
        ls = fs.linesets.new(f"LS_{mat_name}")
        ls.select_silhouette = True
        ls.select_border = True
        ls.select_crease = True
        ls.select_contour = True
        ls.select_external_contour = True
        ls.select_edge_mark = True
        ls.select_material_boundary = False
        ls.select_by_collection = True
        ls.collection = cad_col
        ls.collection_negation = "INCLUSIVE"
        # Draw all edges clearly visible (front/top/side creases AND outer silhouette!)
        ls.visibility = "VISIBLE"
        ls.linestyle = bpy.data.linestyles.new(f"Style_{mat_name}")

        stroke_hex = mat_spec.get("svg", {}).get("stroke")
        if stroke_hex:
            ls.linestyle.color = _hex_to_linear_rgb(stroke_hex)
        else:
            fb = list(scene.get("cad_freestyle_fallback", [0.11, 0.16, 0.23]))
            ls.linestyle.color = tuple(fb[:3])
        # Slightly softer opacity on translucent glass borders, crisp on solids
        is_glass = float(mat_spec.get("pbr", {}).get("alpha", 1.0)) < 0.99
        ls.linestyle.alpha = 0.78 if is_glass else 0.92
        ls.linestyle.thickness = float(scene.get("cad_freestyle_thickness", 1.55))

    if obj.name not in cad_col.objects:
        cad_col.objects.link(obj)


def add_area_light(name: str, loc, target, energy: float, size: float, color=(1.0, 1.0, 1.0)):
    ldata = bpy.data.lights.new(name, type="AREA")
    ldata.energy = energy
    ldata.size = size
    ldata.color = color
    lobj = bpy.data.objects.new(name, ldata)
    lobj.location = loc
    lobj.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(lobj)
    return lobj


def setup_three_point_lighting(target=(0.0, 0.0, 0.8), scale: float = 1.0):
    """Balanced softbox studio lighting — gentle shading, zero harsh black shadows or glare."""
    add_area_light("KeyLight", (7.5 * scale, -9.5 * scale, 11.0 * scale), target, energy=950 * scale, size=9.0 * scale, color=(1.0, 0.99, 0.97))
    add_area_light("FillLight", (-9.5 * scale, -6.0 * scale, 7.5 * scale), target, energy=560 * scale, size=11.0 * scale, color=(0.96, 0.98, 1.0))
    add_area_light("RimLight", (-1.5 * scale, 9.5 * scale, 8.5 * scale), target, energy=380 * scale, size=10.0 * scale, color=(1.0, 1.0, 1.0))


def setup_camera(
    scene,
    mode: str = "ortho-iso",
    target=(0.0, 0.0, 0.8),
    distance: float = 19.5,
    ortho_scale: float = 11.6,
    lens: float = 64.0,
    azim_deg: float = 18.0,
    elev_deg: float = 29.0,
):
    """Deterministic camera in 2D (`ortho-front`/`ortho-top`), 2.5D (`ortho-iso`), or 3D (`persp-34`)."""
    cam_data = bpy.data.cameras.new("Camera")
    cam_obj = bpy.data.objects.new("Camera", cam_data)
    tgt = Vector(target)

    if mode == "ortho-front":
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = ortho_scale
        cam_obj.location = tgt + Vector((0.0, -distance, 0.0))
    elif mode == "ortho-top":
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = ortho_scale
        cam_obj.location = tgt + Vector((0.0, 0.0, distance))
    elif mode in ("ortho-iso", "persp-34"):
        if mode == "ortho-iso":
            cam_data.type = "ORTHO"
            cam_data.ortho_scale = ortho_scale
        else:
            cam_data.type = "PERSP"
            cam_data.lens = max(lens, 45.0)
        az = math.radians(azim_deg)
        el = math.radians(elev_deg)
        cam_obj.location = tgt + Vector((
            distance * math.cos(el) * math.sin(az),
            -distance * math.cos(el) * math.cos(az),
            distance * math.sin(el),
        ))
    else:
        raise ValueError(f"Unknown camera mode '{mode}'. Use ortho-front, ortho-top, ortho-iso, or persp-34.")

    cam_obj.rotation_euler = (tgt - cam_obj.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(cam_obj)
    scene.camera = cam_obj
    bpy.context.view_layer.update()
    return cam_obj


# ---------------------------------------------------------------------------
# Material Factory (Noise-Free Alpha Glass + Soft Matte Clay PBR)
# ---------------------------------------------------------------------------
def get_material(name: str):
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    if name not in MATERIAL_SPECS:
        raise ValueError(f"Unknown material '{name}' in materials.yaml. Available: {sorted(MATERIAL_SPECS)}")
    pbr = MATERIAL_SPECS[name]["pbr"]
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out_node = nt.nodes.new("ShaderNodeOutputMaterial")
    alpha = float(pbr.get("alpha", 1.0))

    if alpha < 0.99:
        # Crystal-clear architectural tinted glass (ZERO grey fog, ZERO Cycles grain!)
        transp = nt.nodes.new("ShaderNodeBsdfTransparent")
        r, g, b = pbr["col"]
        # Bright pale tint so buried metals keep full luminance & hue behind the dielectric
        transp.inputs["Color"].default_value = (min(1.0, 0.72 + 0.28 * r), min(1.0, 0.72 + 0.28 * g), min(1.0, 0.72 + 0.28 * b), 1.0)

        emit = nt.nodes.new("ShaderNodeEmission")
        emit.inputs["Color"].default_value = (*pbr["col"], 1.0)
        emit.inputs["Strength"].default_value = 0.85

        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs["Fac"].default_value = alpha
        nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
        nt.links.new(emit.outputs["Emission"], mix.inputs[2])
        nt.links.new(mix.outputs["Shader"], out_node.inputs["Surface"])
    else:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        # Blend subtle Cycles Ambient Occlusion directly into Base Color for crisp clay depth!
        ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao.samples = 8
        ao.inputs["Distance"].default_value = 0.55
        ao.inputs["Color"].default_value = (*pbr["col"], 1.0)
        nt.links.new(ao.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Metallic"].default_value = float(pbr.get("metallic", 0.0))
        bsdf.inputs["Roughness"].default_value = float(pbr.get("roughness", 0.50))
        if pbr.get("coat", 0.0) > 0 and "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = float(pbr["coat"])
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.32
        nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])

    return mat


# ---------------------------------------------------------------------------
# Constraint-Snapped Geometry Primitives
# ---------------------------------------------------------------------------
def add_box_bounds(name: str, b: BoxBounds, mat_name: str, bevel_width: float = 0.028, outline: bool = True) -> BoxBounds:
    """Create a beveled box directly from exact BoxBounds (x0, x1, y0, y1, z0, z1)."""
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=b.center)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = b.size
    bpy.ops.object.transform_apply(scale=True)
    sharp_mode = bool(bpy.context.scene.get("cad_sharp_boxes", False))
    if bevel_width > 0 and not sharp_mode:
        bev = obj.modifiers.new("Bevel", "BEVEL")
        bev.width = bevel_width
        bev.segments = 3
        bpy.ops.object.modifier_apply(modifier=bev.name)
        bpy.ops.object.shade_smooth()
    else:
        # Sharp flat-shaded box in `cad-line` so EVERY 90-degree edge gets one crisp borderline (no bevel skipping!)
        bpy.ops.object.shade_flat()
        if outline and bpy.context.scene.render.use_freestyle:
            mesh = obj.data
            if "freestyle_edge" not in mesh.attributes:
                mesh.attributes.new("freestyle_edge", "BOOLEAN", "EDGE")
            attr = mesh.attributes["freestyle_edge"]
            for i in range(len(mesh.edges)):
                attr.data[i].value = True
    obj.data.materials.append(get_material(mat_name))
    # Prevent translucent dielectric slabs from casting dark shadows onto buried gates/filaments!
    if float(MATERIAL_SPECS[mat_name]["pbr"].get("alpha", 1.0)) < 0.99:
        obj.visible_shadow = False
    if outline:
        _link_for_cad_outline(obj, mat_name)
    return b


def create_sphere_mesh(name: str, radius: float, mat_name: str, segments: int = 20, rings: int = 12):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=rings, radius=radius, location=(0, 0, 0))
    obj = bpy.context.active_object
    bpy.ops.object.shade_smooth()
    mesh = obj.data
    mesh.name = name
    mesh.materials.append(get_material(mat_name))
    bpy.data.objects.remove(obj, do_unlink=True)
    return mesh


def add_sphere_batch(name: str, coords: Sequence[Tuple[float, float, float]], radius: float, mat_name: str):
    mesh = create_sphere_mesh(f"{name}_mesh", radius, mat_name)
    objs = []
    for i, pos in enumerate(coords):
        o = bpy.data.objects.new(f"{name}_{i}", mesh)
        o.location = pos
        bpy.context.collection.objects.link(o)
        objs.append(o)
    return objs


def add_bond_cylinders(
    name: str,
    pairs: Sequence[Tuple[Tuple[float, float, float], Tuple[float, float, float]]],
    radius: float = 0.015,
    mat_name: str = "bond_stick",
):
    """Draw real covalent bond cylinders connecting pairs of 3D atomic coordinates."""
    mat = get_material(mat_name)
    bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=radius, depth=1.0, location=(0, 0, 0))
    proto = bpy.context.active_object
    bpy.ops.object.shade_smooth()
    mesh = proto.data
    mesh.materials.append(mat)
    bpy.data.objects.remove(proto, do_unlink=True)

    for i, (p1, p2) in enumerate(pairs):
        v1, v2 = Vector(p1), Vector(p2)
        diff = v2 - v1
        length = diff.length
        if length < 1e-6:
            continue
        o = bpy.data.objects.new(f"{name}_{i}", mesh)
        o.location = (v1 + v2) * 0.5
        o.scale = (1.0, 1.0, length)
        o.rotation_euler = diff.to_track_quat("Z", "Y").to_euler()
        bpy.context.collection.objects.link(o)


def export_landmarks(scene, cam_obj, landmarks_3d: dict, out_json: str | Path) -> dict:
    bpy.context.view_layer.update()
    out = {}
    for k, pt3 in landmarks_3d.items():
        co = world_to_camera_view(scene, cam_obj, Vector(pt3))
        out[k] = {"u": round(float(co.x), 5), "v": round(float(1.0 - co.y), 5)}
    p = Path(out_json)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out

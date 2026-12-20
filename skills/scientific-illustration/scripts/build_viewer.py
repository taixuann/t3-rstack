#!/usr/bin/env python3
"""
build_viewer.py — Generate a standalone interactive HTML viewer for one illustration folder.

Expected folder layout (`docs/illustrations/<slug>/`):
  illustration.yaml                  # declarative config (title, styles, camera, materials, notes)
  renders/<style>/<slug>.{svg,pdf,png,_gray.png}
Outputs:
  docs/illustrations/<slug>/<slug>.html
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
import yaml


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ — Scientific Illustration</title>
<style>
  :root {
    --bg: #f8fafc; --card: #ffffff; --ink: #0f172a; --ink2: #475569;
    --line: #e2e8f0; --accent: #0f172a; --pill: #f1f5f9;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif; background: var(--bg); color: var(--ink); line-height: 1.45; }
  .wrap { max-width: 1120px; margin: 0 auto; padding: 20px 24px 40px; }
  header { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 12px; margin-bottom: 16px; }
  h1 { font-size: 20px; margin: 0; font-weight: 650; letter-spacing: -0.01em; }
  .meta { font-size: 13px; color: var(--ink2); }
  .toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; margin-bottom: 14px; }
  .group { display: inline-flex; align-items: center; gap: 4px; background: var(--pill); padding: 3px; border-radius: 8px; }
  button.tbtn { border: 0; background: transparent; color: var(--ink2); font-size: 12.5px; font-weight: 550; padding: 6px 11px; border-radius: 6px; cursor: pointer; }
  button.tbtn:hover { color: var(--ink); }
  button.tbtn.on { background: var(--card); color: var(--ink); box-shadow: 0 1px 2px rgba(15,23,42,.08); }
  .spacer { flex: 1; }
  .dl { display: inline-flex; gap: 6px; }
  .dl a { text-decoration: none; font-size: 12px; font-weight: 600; color: var(--ink); background: var(--pill); border: 1px solid var(--line); border-radius: 6px; padding: 5px 10px; }
  .dl a:hover { background: #e2e8f0; }
  .stage { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 18px; display: grid; place-items: center; min-height: 360px; }
  .stage.compare { grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; align-items: start; }
  .card { width: 100%; text-align: center; }
  .card img { max-width: 100%; height: auto; display: block; margin: 0 auto; border-radius: 6px; border: 1px solid #f1f5f9; background: #fff; }
  .cap { font-size: 12px; color: var(--ink2); margin-top: 8px; font-weight: 600; }
  .panels { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; margin-top: 14px; }
  .panel { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; }
  .panel h2 { font-size: 13px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--ink2); margin: 0 0 10px; }
  .swatches { display: flex; flex-wrap: wrap; gap: 8px; }
  .sw { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; background: var(--pill); padding: 4px 8px; border-radius: 6px; }
  .dot { width: 12px; height: 12px; border-radius: 50%; border: 1px solid rgba(15,23,42,.18); }
  pre { margin: 0; font-size: 11.5px; background: #f8fafc; border: 1px solid var(--line); border-radius: 8px; padding: 10px; overflow: auto; max-height: 260px; color: #1e293b; }
  .cmd { display: flex; align-items: center; gap: 8px; margin-top: 8px; }
  .cmd code { flex: 1; font-size: 11.5px; background: #f1f5f9; padding: 6px 9px; border-radius: 6px; overflow-x: auto; white-space: nowrap; }
  .note { font-size: 12.5px; color: var(--ink2); margin: 0; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1 id="title"></h1>
      <div class="meta" id="meta"></div>
    </div>
    <div class="dl" id="downloads"></div>
  </header>

  <div class="toolbar">
    <div class="group" id="styleTabs" aria-label="Style"></div>
    <div class="group" aria-label="Proof mode">
      <button class="tbtn on" id="btnColor">Color</button>
      <button class="tbtn" id="btnGray">Grayscale QA</button>
    </div>
    <div class="group" aria-label="Layout">
      <button class="tbtn on" id="btnSingle">Single</button>
      <button class="tbtn" id="btnCompare">Compare All</button>
    </div>
    <div class="spacer"></div>
    <span class="meta" id="activeFit"></span>
  </div>

  <div class="stage" id="stage"></div>

  <div class="panels">
    <div class="panel">
      <h2>Geometry &amp; Camera Config</h2>
      <p class="note" id="summary"></p>
      <div class="cmd"><code id="rebuildCmd"></code><button class="tbtn on" id="copyBtn">Copy</button></div>
    </div>
    <div class="panel">
      <h2>Materials Used</h2>
      <div class="swatches" id="swatches"></div>
    </div>
  </div>

  <div class="panel" style="margin-top:14px">
    <h2>illustration.yaml</h2>
    <pre id="yamlBox"></pre>
  </div>
</div>

<script>
const D = __DATA__;
let curStyle = D.default_style;
let gray = false;
let compare = false;

const $ = id => document.getElementById(id);
$("title").textContent = D.title;
$("meta").textContent = `${D.preset} (${D.width_mm} × ${D.height_mm} mm) · camera: ${D.camera} · default: ${D.default_style}`;
$("summary").textContent = D.caption || "Declarative multi-style scientific illustration with constraint-snapped components.";
$("yamlBox").textContent = D.yaml_text;

for (const m of (D.materials || [])) {
  const el = document.createElement("span");
  el.className = "sw";
  el.innerHTML = `<span class="dot" style="background:${m.color}"></span>${m.name}`;
  $("swatches").appendChild(el);
}

function renderTabs() {
  const box = $("styleTabs");
  box.innerHTML = "";
  for (const s of D.styles) {
    const b = document.createElement("button");
    b.className = "tbtn" + (!compare && curStyle === s.id ? " on" : "");
    b.textContent = s.label;
    b.onclick = () => { curStyle = s.id; compare = false; render(); };
    box.appendChild(b);
  }
}

function imgSrc(s) {
  return gray && s.gray ? s.gray : s.png;
}

function render() {
  renderTabs();
  $("btnColor").classList.toggle("on", !gray);
  $("btnGray").classList.toggle("on", gray);
  $("btnSingle").classList.toggle("on", !compare);
  $("btnCompare").classList.toggle("on", compare);

  const stage = $("stage");
  stage.className = compare ? "stage compare" : "stage";
  stage.innerHTML = "";

  const activeObj = D.styles.find(x => x.id === curStyle) || D.styles[0];
  $("activeFit").textContent = activeObj.venue_fit ? `Typical fit: ${activeObj.venue_fit}` : "";
  $("rebuildCmd").textContent = (D.rebuild_cmd || "").replace("{style}", activeObj.id);

  $("downloads").innerHTML = ["svg", "pdf", "png"].filter(k => activeObj[k])
    .map(k => `<a href="${activeObj[k]}" target="_blank" rel="noopener">${k.toUpperCase()}</a>`).join("");

  const list = compare ? D.styles : [activeObj];
  for (const s of list) {
    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `<img src="${imgSrc(s)}" alt="${D.title} — ${s.label}"><div class="cap">${s.label}${gray ? " (grayscale QA)" : ""}</div>`;
    stage.appendChild(card);
  }
}

$("btnColor").onclick = () => { gray = false; render(); };
$("btnGray").onclick = () => { gray = true; render(); };
$("btnSingle").onclick = () => { compare = false; render(); };
$("btnCompare").onclick = () => { compare = true; render(); };
$("copyBtn").onclick = () => {
  navigator.clipboard?.writeText($("rebuildCmd").textContent);
  $("copyBtn").textContent = "Copied";
  setTimeout(() => $("copyBtn").textContent = "Copy", 1200);
};
render();
</script>
</body>
</html>
"""


def build_viewer(illus_dir: Path) -> Path:
    cfg_path = illus_dir / "illustration.yaml"
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Missing {cfg_path}")
    yaml_text = cfg_path.read_text(encoding="utf-8")
    cfg = yaml.safe_load(yaml_text) or {}
    slug = cfg.get("slug") or illus_dir.name

    # Load material swatches from materials.yaml
    mat_yaml = Path(__file__).resolve().parent / "materials.yaml"
    mat_db = (yaml.safe_load(mat_yaml.read_text(encoding="utf-8")) or {}) if mat_yaml.is_file() else {}
    style_meta = mat_db.get("styles", {})
    mat_meta = mat_db.get("materials", {})

    styles_out = []
    for sid in cfg.get("styles", ["clay", "cad-line", "flat-vector"]):
        rdir = illus_dir / "renders" / sid
        png = rdir / f"{slug}.png"
        if not png.is_file():
            continue
        gray = rdir / f"{slug}_gray.png"
        svg = rdir / f"{slug}.svg"
        pdf = rdir / f"{slug}.pdf"
        sm = style_meta.get(sid, {})
        styles_out.append({
            "id": sid,
            "label": sm.get("label", sid),
            "venue_fit": sm.get("venue_fit", ""),
            "png": png.relative_to(illus_dir).as_posix(),
            "gray": gray.relative_to(illus_dir).as_posix() if gray.is_file() else "",
            "svg": svg.relative_to(illus_dir).as_posix() if svg.is_file() else "",
            "pdf": pdf.relative_to(illus_dir).as_posix() if pdf.is_file() else "",
        })

    if not styles_out:
        raise RuntimeError(f"No rendered styles found under {illus_dir / 'renders'}")

    mats_used = []
    for mkey in sorted(set(cfg.get("materials", {}).values())):
        info = mat_meta.get(mkey, {})
        col = info.get("svg", {}).get("left", "#CBD5E1")
        mats_used.append({"name": mkey, "color": col})

    default_style = cfg.get("default_style", styles_out[0]["id"])
    if not any(s["id"] == default_style for s in styles_out):
        default_style = styles_out[0]["id"]

    payload = {
        "slug": slug,
        "title": cfg.get("title", slug),
        "caption": cfg.get("caption", ""),
        "preset": cfg.get("canvas", {}).get("preset", "nature-1.5"),
        "width_mm": cfg.get("canvas", {}).get("width_mm", 120),
        "height_mm": cfg.get("canvas", {}).get("height_mm", 80),
        "camera": cfg.get("camera", {}).get("mode", "ortho-iso"),
        "default_style": default_style,
        "styles": styles_out,
        "materials": mats_used,
        "rebuild_cmd": cfg.get("rebuild_cmd", f"python3 build.py --config illustration.yaml --style {{style}}"),
        "yaml_text": yaml_text,
    }
    html = (
        TEMPLATE
        .replace("__TITLE__", payload["title"])
        .replace("__DATA__", json.dumps(payload, ensure_ascii=False).replace("</", "<\\/"))
    )
    out = illus_dir / f"{slug}.html"
    out.write_text(html, encoding="utf-8")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Build standalone interactive HTML viewer for an illustration folder.")
    ap.add_argument("illus_dir", type=Path, help="Path to docs/illustrations/<slug>")
    args = ap.parse_args()
    out = build_viewer(args.illus_dir)
    print(f"Built viewer: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

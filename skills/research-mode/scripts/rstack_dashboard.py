#!/usr/bin/env python3
"""Generate (and optionally serve) a read-only rstack Project Dashboard.

Usage:
  rstack_dashboard.py PROJECT_DIR [--out PATH] [--serve] [--port 8785] [--idle MIN] [--open] [--demo [HOME_URL]]
  rstack_dashboard.py --selftest

Reads (never modifies data/raw/): README.md, docs/rstack/, .rstack/provenance/,
analysis/**/provenance.html, analysis/**/figures/, docs/figures/, and dashboard/views/.
With --serve, POST /api/flags saves figure flags & notes to docs/rstack/flags.yaml.
With --demo the page says it is a demo on example data and keeps changes in the browser, and the
project's absolute path is replaced by DEMO_ROOT, so the page can be published.
"""
import argparse
import csv
import http.server
import json
import os
import re
import shutil
import socketserver
import subprocess
import sys
import tempfile
import time
import webbrowser
from datetime import datetime
from html import escape as html_escape
from pathlib import Path
from urllib.parse import unquote

try:
    import yaml
except ImportError:
    yaml = None

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_layout  # noqa: E402
import inbox_collector  # noqa: E402

TPL = Path(__file__).resolve().parent.parent / "templates/dashboard.html"


def _rel_href(target: Path, base_dir: Path) -> str:
    return os.path.relpath(target, base_dir).replace(os.sep, "/")


ASSET_DIR = "rstack-assets"
DEMO_ROOT = "/path/to/example-project"


def _asset(project: Path, out_dir: Path, src: Path) -> str:
    """Copy a project file into <dashboard>/rstack-assets/ so the page works from any static root."""
    rel = src.relative_to(project).as_posix()
    if rel.startswith(".rstack/provenance/"):
        rel = "prov/" + rel[len(".rstack/provenance/"):]
    dest = out_dir / ASSET_DIR / rel
    if not dest.exists() or dest.stat().st_mtime < src.stat().st_mtime:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    return f"{ASSET_DIR}/{rel}"


def _load_yaml(path: Path) -> dict:
    if not path.is_file():
        return {}
    text = path.read_text(errors="ignore")
    if yaml is not None:
        return yaml.safe_load(text) or {}
    # Minimal stdlib fallback for flat key: value YAML
    data = {}
    for line in text.splitlines():
        if ":" in line and not line.lstrip().startswith("#") and not line.startswith(" "):
            k, v = line.split(":", 1)
            data[k.strip()] = v.strip().strip("'\"")
    return data


def _safe_yaml(path: Path) -> dict:
    """Load YAML safely, returning {} when missing, malformed, or non-mapping."""
    try:
        data = _load_yaml(path)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _dump_flags_yaml(flags: dict) -> str:
    if yaml is not None:
        return yaml.safe_dump({"figures": flags}, sort_keys=True, allow_unicode=True)
    lines = ["# Figure flags & review notes", "figures:"]
    for k in sorted(flags):
        v = flags[k] or {}
        lines.append(f"  {json.dumps(k)}:")
        for fk in ("status", "tag", "note", "updated"):
            if v.get(fk):
                lines.append(f"    {fk}: {json.dumps(v[fk])}")
    return "\n".join(lines) + "\n"


def _read_readme(project: Path) -> tuple[str, str]:
    return inbox_collector.read_readme(project)


def _read_runs(project: Path, out_dir: Path) -> list[dict]:
    prov = project / ".rstack/provenance"
    if not prov.is_dir():
        return []
    runs = []
    for ry in prov.glob("*/*/run.yaml"):
        d = _load_yaml(ry)
        if not isinstance(d, dict):
            continue
        rd = ry.parent
        files = [n for n in ("run.yaml", "command.txt", "checks.txt", "log.txt", "inputs.yaml") if (rd / n).is_file()]
        for n in files:
            run_dir = _asset(project, out_dir, rd / n).rsplit("/", 1)[0]
        ana_dir = project / "analysis" / str(d.get("analysis_rel") or d.get("analysis") or "")
        def _out(k):
            f = ana_dir / k
            return _asset(project, out_dir, f) if f.is_file() and f.suffix in (".png", ".svg", ".pdf", ".csv", ".yaml") else ""
        def _txt(name, n):
            f = rd / name
            return f.read_text(errors="ignore").strip().replace(str(project) + "/", "")[:n] if f.is_file() else ""
        runs.append({
            "dir": run_dir if files else "",
            "files": files,
            "command": re.sub(r"(?:(?<=\s)|^)/\S*/([^\s/]+)", r"\1", _txt("command.txt", 600)),
            "checks": _txt("checks.txt", 1500),
            "outputs": [[k, str(v)[:12], _out(k)] for k, v in (d.get("outputs") or {}).items() if "_data/" not in k],
            "run_id": str(d.get("run_id") or ry.parent.name),
            "analysis": str(d.get("analysis") or ""),
            "analysis_rel": str(d.get("analysis_rel") or d.get("analysis") or ""),
            "figure": str(d.get("figure") or ""),
            "stage": str(d.get("stage") or ""),
            "status": str(d.get("status") or "unknown"),
            "started": str(d.get("started") or ""),
            "selected_ids": d.get("selected_ids") if isinstance(d.get("selected_ids"), list) else [],
            "ended": str(d.get("ended") or ""),
            "approved": bool(d.get("approved_by_user")),
            "n_problems": len(d.get("problems") or []),
            "n_out": len(d.get("outputs") or {}),
            "inputs": [{"path": str(i.get("path", "")), "sha": str(i.get("sha256", ""))[:12], "use": str(i.get("use", ""))}
                       for i in (_load_yaml(ry.parent / "inputs.yaml").get("inputs") or []) if isinstance(i, dict)],
        })
    runs.sort(key=lambda r: (r["started"], r["run_id"]), reverse=True)
    return runs


def _read_provenance_pages(project: Path, out_dir: Path) -> tuple[list[dict], dict[str, str]]:
    pages = []
    by_analysis = {}
    ana_root = project / "analysis"
    if not ana_root.is_dir():
        return pages, by_analysis
    for p in sorted(ana_root.rglob("provenance.html")):
        rel_ana = p.parent.relative_to(ana_root).as_posix()
        href = _asset(project, out_dir, p)
        pages.append({"name": p.parent.name, "rel": f"analysis/{rel_ana}", "href": href})
        by_analysis[rel_ana] = href
        by_analysis[p.parent.name] = href
    return pages, by_analysis


def _read_figures(project: Path, out_dir: Path, prov_map: dict[str, str]) -> list[dict]:
    by_stem: dict[str, dict] = {}
    roots = [project / "analysis", project / "docs/figures"]
    for root in roots:
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in (".png", ".svg"):
                continue
            rel = p.relative_to(project).as_posix()
            if "/.rstack/" in f"/{rel}" or "/package/" in f"/{rel}":
                continue
            if root.name == "analysis" and "/figures/" not in f"/{rel}":
                continue
            stem_key = rel.rsplit(".", 1)[0]
            entry = by_stem.setdefault(stem_key, {
                "key": rel,
                "name": p.stem,
                "analysis": p.relative_to(root).parts[0] if root.name == "analysis" else "docs/figures",
                "href": "",
                "svg_href": "",
                "prov_href": "",
            })
            href = _asset(project, out_dir, p)
            entry.setdefault("files", {})[p.suffix.lower()[1:]] = {"rel": rel, "abs": str(p.resolve()), "href": href}
            if p.suffix.lower() == ".png":
                entry["key"] = rel
                entry["href"] = href
            else:
                entry["svg_href"] = href
                if not entry["href"]:
                    entry["key"] = rel
                    entry["href"] = href
            if root.name == "analysis":
                ana_rel = rel.split("/figures/", 1)[0].removeprefix("analysis/")
                entry["analysis"] = ana_rel.split("/figures/", 1)[0]
                entry["fig"] = p.parent.name
                if p.with_suffix(".pdf").is_file():
                    entry["pdf_href"] = _asset(project, out_dir, p.with_suffix(".pdf"))
                    pdf = p.with_suffix(".pdf")
                    entry["files"]["pdf"] = {"rel": pdf.relative_to(project).as_posix(), "abs": str(pdf.resolve()), "href": entry["pdf_href"]}
                entry["prov_href"] = prov_map.get(ana_rel) or prov_map.get(Path(ana_rel).name, "")
    return list(by_stem.values())


def _read_illustrations(project: Path, out_dir: Path) -> list[dict]:
    """Scan docs/illustrations/<slug>/ for multi-style scientific illustrations (returns [] when absent)."""
    idir = project / "docs/illustrations"
    if not idir.is_dir():
        return []
    items = []
    for d in sorted(p for p in idir.iterdir() if p.is_dir() and not p.name.startswith(".")):
        cfg_file = d / "illustration.yaml"
        if not cfg_file.is_file():
            continue
        try:
            cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
        except Exception:
            cfg = {}
        slug = cfg.get("slug") or d.name
        viewer = d / f"{slug}.html"
        styles = []
        rroot = d / "renders"
        if rroot.is_dir():
            for sid in (cfg.get("styles") or sorted(p.name for p in rroot.iterdir() if p.is_dir())):
                sdir = rroot / sid
                png = sdir / f"{slug}.png"
                if png.is_file():
                    styles.append({
                        "id": sid,
                        "png": _rel_href(png, out_dir),
                        "svg": _rel_href(sdir / f"{slug}.svg", out_dir) if (sdir / f"{slug}.svg").is_file() else "",
                        "pdf": _rel_href(sdir / f"{slug}.pdf", out_dir) if (sdir / f"{slug}.pdf").is_file() else "",
                    })
        default_style = cfg.get("default_style") or (styles[0]["id"] if styles else "")
        thumb = next((s["png"] for s in styles if s["id"] == default_style), styles[0]["png"] if styles else "")
        items.append({
            "slug": slug,
            "title": cfg.get("title") or slug.replace("-", " ").title(),
            "caption": cfg.get("caption", ""),
            "camera": (cfg.get("camera") or {}).get("mode", "ortho-iso"),
            "preset": (cfg.get("canvas") or {}).get("preset", ""),
            "default_style": default_style,
            "styles": styles,
            "thumb": thumb,
            "viewer": _rel_href(viewer, out_dir) if viewer.is_file() else "",
            "config_rel": cfg_file.relative_to(project).as_posix(),
        })
    return items


def _read_custom_views(project: Path, out_file: Path, out_dir: Path) -> list[dict]:
    views = []
    seen = set()
    legacy = project / "dashboard/index.html"
    if legacy.is_file() and legacy.resolve() != out_file.resolve():
        views.append({"name": "Device Dashboard", "rel": "dashboard/index.html", "href": _rel_href(legacy, out_dir)})
        seen.add(legacy.resolve())
    vdir = project / "dashboard/views"
    if vdir.is_dir():
        for p in sorted(vdir.iterdir()):
            target = p if (p.is_file() and p.suffix == ".html") else (p / "index.html" if (p.is_dir() and (p / "index.html").is_file()) else None)
            if target and target.resolve() not in seen and target.resolve() != out_file.resolve():
                seen.add(target.resolve())
                views.append({
                    "name": p.stem.replace("-", " ").replace("_", " ").title(),
                    "rel": target.relative_to(project).as_posix(),
                    "href": _rel_href(target, out_dir),
                })
    return views


JSTATUS = ("untested", "ok", "short", "open", "noisy", "other")


def _valid_junction_statuses(project: Path) -> tuple[str, ...]:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import device_browser
    samples_cfg = device_browser.load_samples_yaml(project)
    meta = device_browser.load_metadata(project)
    return tuple(device_browser._parse_junction_statuses(samples_cfg, meta))


def _read_devices(project: Path) -> tuple[list, list, dict, dict, list, list, dict]:
    """Devices, per-file junction records, per-junction metadata, condition/file curation, registry, matrices, and config."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import device_browser
        d = device_browser.scan_project(project, preview=True)
    except Exception:
        return [], [], {}, {}, [], [], {"junction_statuses": list(JSTATUS), "series_order": {}}
    keys = (
        "id", "name", "substrate", "pretreatment", "film", "fields", "used_in",
        "has_crossbar", "rows", "cols", "dates", "studies", "study_counts",
        "file_count", "device_wide_count", "junction_count", "cells", "cell_order", "stages", "sealed",
    )
    devs = [{k: x.get(k) for k in keys} for x in d.get("devices", [])]
    recs = []
    for r in d.get("records", []):
        p = r.get("preview") or {}
        recs.append([r["path"], r["device_key"], r["scope"], r.get("row"), r.get("col"), r["study"], r["date"],
                     r.get("remarks", ""), r.get("flags", ""), r.get("idx", ""), r["timestamp"][11:],
                     p.get("vRange", ""), p.get("step", ""), p.get("compliance", "")])
    raw_meta = d.get("metadata") or {}
    meta = {k: (v.get("junctions") or {}) for k, v in raw_meta.items()}
    dev_cur = {
        k: {"conditions": v.get("conditions") or {}, "files": v.get("files") or {}}
        for k, v in raw_meta.items()
        if (v.get("conditions") or v.get("files"))
    }
    registry = d.get("registry") or []
    batch_matrices = d.get("batch_matrices") or []
    dev_config = d.get("config") or {"junction_statuses": list(JSTATUS), "series_order": {}}
    return devs, recs, meta, dev_cur, registry, batch_matrices, dev_config


def _clean_curation_map(raw, valid_verdicts: set[str], label: str) -> tuple[dict | None, str]:
    if raw is None:
        return None, ""
    if not isinstance(raw, dict):
        return None, f"bad {label}"
    clean = {}
    for k, v in raw.items():
        ks = str(k).strip()
        if not ks or len(ks) > 260 or not isinstance(v, dict):
            return None, f"bad {label} key {k!r}"
        vd = str(v.get("verdict", "")).strip()
        fl = v.get("flags", [])
        if vd and vd not in valid_verdicts:
            return None, f"bad verdict {vd!r} for {ks}"
        if not isinstance(fl, list) or not all(isinstance(x, str) and len(x) < 60 for x in fl):
            return None, f"bad flags for {ks}"
        fl_clean = [x.strip() for x in fl if x.strip()]
        note = str(v.get("note", ""))[:2000]
        if vd or fl_clean or note:
            entry = {}
            if vd:
                entry["verdict"] = vd
            if fl_clean:
                entry["flags"] = fl_clean
            if note:
                entry["note"] = note
            clean[ks] = entry
    return clean, ""


def _save_metadata(project: Path, device: str, junctions=None, conditions=None, files=None) -> str:
    """Write data/metadata/<device>.yaml from the dashboard. Returns an error text, or '' on success."""
    import re as _re
    if not device or len(device) > 80:
        return "bad payload"
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import device_browser
    samples_cfg = device_browser.load_samples_yaml(project)
    meta_existing = device_browser.load_metadata(project)

    clean_j = None
    if junctions is not None:
        if not isinstance(junctions, dict):
            return "bad junctions"
        valid_statuses = set(device_browser._parse_junction_statuses(samples_cfg, meta_existing)) | set(JSTATUS)
        clean_j = {}
        for k, v in junctions.items():
            if not _re.fullmatch(r"r\d{1,2}-c\d{1,2}", str(k)) or not isinstance(v, dict):
                return f"bad junction {k!r}"
            st = v.get("status", "untested")
            fl = v.get("flags", [])
            if st not in valid_statuses or not isinstance(fl, list) or not all(isinstance(x, str) and len(x) < 60 for x in fl):
                return f"bad value for {k}"
            note = str(v.get("note", ""))[:2000]
            if st != "untested" or fl or note:
                clean_j[k] = {"status": st, "flags": fl, "note": note}

    curation_cfg = device_browser._parse_curation_config(samples_cfg, meta_existing)
    valid_verdicts = set(curation_cfg.get("verdicts") or ()) | set(device_browser.DEFAULT_CURATION_VERDICTS)
    clean_c, err_c = _clean_curation_map(conditions, valid_verdicts, "conditions")
    if err_c:
        return err_c
    clean_f, err_f = _clean_curation_map(files, valid_verdicts, "files")
    if err_f:
        return err_f

    if clean_j is None and clean_c is None and clean_f is None:
        return "empty payload"
    device_browser.save_device_metadata(project, device, clean_j, clean_c, clean_f)
    return ""


_BACKTICK_METHOD_RE = re.compile(r"`([a-z][a-z0-9-]{1,10}\.[a-z0-9-]+)`", re.I)
_FILE_EXT_RE = re.compile(r"\.(?:md|txt|csv|tsv|dat|yaml|yml|json|py|js|html|png|svg|pdf|qmd|tex|bib)$", re.I)
_STEP_CODE_RE = re.compile(r"^(?:\d+\.\s*)?(?:(Step\s+\d+)|(E\d+[a-z]?))\b", re.I)
_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")


def _extract_methods(text: str, known_studies: set[str]) -> list[str]:
    found = set()
    for m in _BACKTICK_METHOD_RE.finditer(text):
        tok = m.group(1).lower()
        if not _FILE_EXT_RE.search(tok):
            found.add(tok)
    for st in known_studies:
        if _token_in_text(st, text):
            found.add(st.lower())
    return sorted(found)


RES_LISTS = ("instruments", "materials", "chemicals", "substrates")
ALL_RES_SECTIONS = ("instruments", "materials", "chemicals", "substrates", "techniques", "safety")


def _json_safe(val):
    if val is None or isinstance(val, (bool, int, float, str)):
        return val
    if isinstance(val, list):
        return [_json_safe(x) for x in val]
    if isinstance(val, dict):
        return {str(k): _json_safe(v) for k, v in val.items()}
    return str(val)


def _front(path: Path) -> dict:
    """YAML front matter of a markdown file; {} when there is none or it does not parse."""
    try:
        m = re.match(r"---\r?\n(.*?)\r?\n---\r?\n?", path.read_text(errors="ignore"), re.S)
        d = yaml.safe_load(m.group(1)) if m and yaml else None
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def _read_resources(project: Path) -> dict:
    """{id: entry} from docs/reports/resources.yaml; {} when the file is absent."""
    data = _safe_yaml(project / "docs/reports/resources.yaml")
    return {str(i["id"]): i for sect in RES_LISTS for i in (data.get(sect) or []) if isinstance(i, dict) and i.get("id")}


def _read_resources_full(project: Path) -> dict:
    """Parse docs/reports/resources.yaml into JSON-safe lists for all resource sections."""
    data = _safe_yaml(project / "docs/reports/resources.yaml")
    out = {}
    for sect in ALL_RES_SECTIONS:
        raw_items = data.get(sect)
        if not isinstance(raw_items, list):
            out[sect] = []
            continue
        out[sect] = [_json_safe(item) for item in raw_items if item is not None]
    return out


def _extract_md_sections(text: str) -> list[dict]:
    body_text = re.sub(r"^---\r?\n[\s\S]*?\r?\n---\r?\n", "", text)
    parts = re.split(r"^##\s+", body_text, flags=re.M)
    sections = []
    for idx, chunk in enumerate(parts[1:]):
        nl = chunk.find("\n")
        raw_title = (chunk if nl < 0 else chunk[:nl]).strip()
        sec_body = ("" if nl < 0 else chunk[nl + 1:]).strip()
        clean_title = re.sub(r"[`*_]", "", raw_title).strip()
        m_code = _STEP_CODE_RE.match(clean_title)
        code = (m_code.group(1) or m_code.group(2)) if m_code else ""
        sections.append({
            "index": idx,
            "code": code.upper() if code.lower().startswith("e") else code,
            "title": clean_title,
            "body": sec_body[:6000],
        })
    return sections


def _resolve_analysis_refs(text: str, analysis_lookup: dict[str, str]) -> list[str]:
    found = []
    for m in re.finditer(r"analysis/([A-Za-z0-9_./-]+)", text):
        raw_path = m.group(1).strip("`.,);:\"'")
        parts = [p for p in raw_path.split("/") if p and not p.endswith(".md")]
        aid = ""
        for k in range(len(parts), 0, -1):
            cand = "/".join(parts[:k])
            if cand in analysis_lookup:
                aid = analysis_lookup[cand]
                break
        if not aid and parts:
            aid = analysis_lookup.get(parts[-1], "")
        if aid and aid not in found:
            found.append(aid)
    return found


def _extract_raw_dates(text: str, known_raw: set[str]) -> list[str]:
    found = []
    for m in re.finditer(r"data/raw/(\d{4}-\d{2}-\d{2})", text):
        if m.group(1) not in found:
            found.append(m.group(1))
    for m in _DATE_RE.finditer(text):
        dt = m.group(1)
        if dt in known_raw and dt not in found:
            found.append(dt)
    return found


def _extract_sample_refs(text: str, sample_ids: list[str]) -> list[str]:
    low = text.lower()
    found = []
    for sid in sample_ids:
        pat = r"(?<![a-z0-9_.-])" + re.escape(sid.lower()) + r"(?![a-z0-9_.-])"
        if re.search(pat, low):
            found.append(sid)
    return found


def _token_in_text(token: str, text: str) -> bool:
    if not token:
        return False
    pat = r"(?<![A-Za-z0-9-])" + re.escape(token) + r"(?![A-Za-z0-9-])"
    return bool(re.search(pat, text, re.I))


def _make_inst_badge(iid: str, resources: dict, src: str) -> dict:
    r = resources.get(iid)
    if r:
        return {
            "id": iid,
            "name": str(r.get("name") or iid),
            "status": str(r.get("status") or ""),
            "location": str(r.get("location") or ""),
            "src": src,
        }
    return {"id": iid, "name": iid, "status": "unknown", "location": "", "src": src}


def _make_chem_badge(cid: str, resources: dict, src: str) -> dict:
    r = resources.get(cid)
    if r:
        return {
            "id": cid,
            "name": str(r.get("name") or cid),
            "kind": str(r.get("kind") or ""),
            "status": str(r.get("status") or ""),
            "src": src,
        }
    return {"id": cid, "name": cid, "kind": "", "status": "unknown", "src": src}


def _summarize_lines(lines: list[str], limit: int = 280) -> str:
    cleaned = inbox_collector._clean_md(" ".join(lines))
    if not cleaned:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    if len(sentences) > 2:
        two = " ".join(sentences[:2])
        if len(two) <= limit:
            return two
    return inbox_collector._truncate(cleaned, limit)


def _extract_proc_objective(text: str) -> str:
    """Extract concise 1-2 sentence objective (<= 280 chars) from a procedure markdown doc."""
    body = re.sub(r"<!--[\s\S]*?-->", "", inbox_collector._strip_front_matter(text))
    sec = ""
    stop_at_blank = False
    m = re.search(r"^###\s+1\.\s*Objective(?:\s+and\s+scope)?\b[^\n]*\n([\s\S]*?)(?=^#{1,3}\s+|\Z)", body, re.M | re.I)
    if m:
        sec = m.group(1)
    else:
        m = re.search(r"^##\s+Objective\b[^\n]*\n([\s\S]*?)(?=^#{1,2}\s+|\Z)", body, re.M | re.I)
        if m:
            sec = m.group(1)
        else:
            m = re.search(r"^#\s+[^\n]+\n([\s\S]*?)(?=^#{1,6}\s+|\Z)", body, re.M)
            if m:
                sec = m.group(1)
                stop_at_blank = True
    if not sec:
        return ""
    in_code = False
    lines = []
    saw_obj_label = False
    for raw in sec.splitlines():
        s = raw.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if not s:
            if lines and (stop_at_blank or saw_obj_label):
                break
            continue
        if s.startswith("#") or s.startswith("|") or re.match(r"^[-*_]{3,}$", s):
            if lines:
                break
            continue
        if s.startswith(">"):
            continue
        if saw_obj_label and re.match(r"^(?:[-*+]|\d+\.)\s+\*\*[^*]+:\*\*", s):
            break
        if re.match(r"^(?:[-*+]\s+)?(?:\*\*|__)?Objective:(?:\*\*|__)?\s*", s, re.I):
            s = re.sub(r"^(?:[-*+]\s+)?(?:\*\*|__)?Objective:(?:\*\*|__)?\s*", "", s, flags=re.I)
            saw_obj_label = True
        else:
            s = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", s)
        if s:
            lines.append(s)
        if len(" ".join(lines)) >= 320:
            break
    return _summarize_lines(lines, 280)


def _build_report_graph(
    report_dir: Path,
    project: Path,
    report_name: str,
    report_title: str,
    docs: list[dict],
    texts: dict[str, str],
    analyses: list[dict],
    runs: list[dict],
    raw: list[dict],
    devices: list[dict],
    shared_samples: dict,
) -> dict:
    """Build normalized procedure/log/sample/raw/analysis links and flow graph for one report."""
    res_full = _read_resources_full(project)
    res_instruments = [i for i in (res_full.get("instruments") or []) if isinstance(i, dict) and i.get("id")]
    res_chemicals = [i for i in (res_full.get("chemicals") or []) if isinstance(i, dict) and i.get("id")]
    resources = {str(i["id"]): i for sect in RES_LISTS for i in (res_full.get(sect) or []) if isinstance(i, dict) and i.get("id")}

    analysis_lookup = {}
    analysis_by_id = {}
    for a in analyses:
        analysis_by_id[a["id"]] = a
        analysis_lookup[a["id"]] = a["id"]
        analysis_lookup.setdefault(a["name"], a["id"])
    raw_by_date = {r["date"]: r for r in raw}
    known_raw = set(raw_by_date)
    device_ids = {d["id"] for d in devices}

    latest_run_by_ana = {}
    run_count_by_ana = {}
    for r in runs:
        aid = r.get("analysis_rel") or ""
        if not aid:
            continue
        run_count_by_ana[aid] = run_count_by_ana.get(aid, 0) + 1
        latest_run_by_ana.setdefault(aid, r.get("status") or "")

    # Load report samples.yaml and merge with shared docs/reports/samples.yaml
    rep_samples_yaml = _load_yaml(report_dir / "samples.yaml")
    default_proc_rel = ""
    if isinstance(rep_samples_yaml, dict) and rep_samples_yaml.get("procedure_ref"):
        cand = (report_dir / str(rep_samples_yaml["procedure_ref"])).resolve()
        if project.resolve() in cand.parents and cand.is_file():
            default_proc_rel = cand.relative_to(project.resolve()).as_posix()

    remark_methods = set()
    remark_analyses = []
    remarks_list = []
    if isinstance(rep_samples_yaml, dict) and isinstance(rep_samples_yaml.get("remarks"), dict):
        for rk, rv in rep_samples_yaml["remarks"].items():
            if not isinstance(rv, dict):
                continue
            meth = rk.replace("_", ".")
            remark_methods.add(meth.lower())
            ana_refs = _resolve_analysis_refs(str(rv.get("analysis") or ""), analysis_lookup)
            for aid in ana_refs:
                if aid not in remark_analyses:
                    remark_analyses.append(aid)
            remarks_list.append({
                "key": rk,
                "method": meth,
                "pattern": str(rv.get("pattern") or ""),
                "analysis": ana_refs[0] if ana_refs else "",
            })

    samples_map = {}
    shared_devs = shared_samples.get("devices") if isinstance(shared_samples, dict) else {}
    if isinstance(shared_devs, dict):
        for sid, info in shared_devs.items():
            if not isinstance(info, dict):
                continue
            used = info.get("used_in") or []
            if report_name in used:
                samples_map[sid] = {
                    "id": sid,
                    "name": str(info.get("name") or sid),
                    "kind": str(info.get("kind") or "sample"),
                    "state": str(info.get("state") or ""),
                    "film": str(info.get("film") or ""),
                    "in_devices": sid in device_ids,
                }
    all_candidate_sids = sorted(set(samples_map) | device_ids, key=len, reverse=True)

    known_studies = set()
    if isinstance(shared_samples, dict) and isinstance(shared_samples.get("library_studies"), dict):
        known_studies.update(str(k).lower() for k in shared_samples["library_studies"].keys())
    for rf in raw:
        for f in rf.get("files") or []:
            if f.get("st"):
                known_studies.add(str(f["st"]).lower())
    for t in res_full.get("techniques") or []:
        if isinstance(t, dict) and t.get("id") and "." in str(t["id"]):
            known_studies.add(str(t["id"]).lower())
    known_studies.update(remark_methods)

    # Parse procedures (procedure/*.md and method/*.md)
    proc_docs = [d for d in docs if d["group"] in ("procedure", "method")]
    procedures = []
    proc_by_rel = {}
    proc_by_slug = {}
    proc_fm = {}
    for d in proc_docs:
        txt = texts.get(d["rel"], "")
        fm = _front(project / d["rel"])
        proc_fm[d["rel"]] = fm
        slug = Path(d["rel"]).stem
        secs = _extract_md_sections(txt)
        methods = _extract_methods(txt, known_studies)
        raw_dates = _extract_raw_dates(txt, known_raw)
        ana_refs = _resolve_analysis_refs(txt, analysis_lookup)
        s_refs = _extract_sample_refs(txt, all_candidate_sids)
        fm_devs = fm.get("device_ids") if isinstance(fm.get("device_ids"), list) else []
        for sid in fm_devs:
            s = str(sid).strip()
            if s and s not in s_refs:
                s_refs.append(s)

        fm_chems = fm.get("chemical_ids") if isinstance(fm.get("chemical_ids"), list) else []
        explicit_chems = [str(x).strip() for x in fm_chems if str(x).strip()]
        chems = []
        seen_chems = set()
        if explicit_chems:
            for cid in explicit_chems:
                if cid not in seen_chems:
                    seen_chems.add(cid)
                    chems.append(_make_chem_badge(cid, resources, "explicit"))
        else:
            for c in res_chemicals:
                cid = str(c["id"])
                if cid in seen_chems:
                    continue
                cname = re.sub(r"\s*\(.*?\)", "", str(c.get("name") or "")).strip()
                if _token_in_text(cid, txt) or (len(cname) >= 4 and _token_in_text(cname, txt)):
                    seen_chems.add(cid)
                    chems.append(_make_chem_badge(cid, resources, "inferred"))

        step_codes = [s["code"] for s in secs if s["code"]]
        proc = {
            "id": f"proc:{d['rel']}",
            "rel": d["rel"],
            "slug": slug,
            "procedure_id": str(fm.get("procedure_id") or slug),
            "status": str(fm.get("status") or ""),
            "objective": _extract_proc_objective(txt),
            "title": d["title"],
            "steps": [{"code": s["code"], "title": s["title"], "body": s["body"][:1600]} for s in secs],
            "step_codes": step_codes,
            "methods": methods,
            "raw_dates": raw_dates,
            "analyses": ana_refs,
            "samples": s_refs,
            "instruments": [],
            "chemicals": chems,
            "results": [],
            "log_ids": [],
        }
        procedures.append(proc)
        proc_by_rel[d["rel"]] = proc
        proc_by_slug[slug.lower()] = d["rel"]

    # Parse experimental log entries from log.md (or log-*.md in report root)
    log_docs = [d for d in docs if d["group"] == "index" and (Path(d["rel"]).name.lower() == "log.md" or Path(d["rel"]).name.lower().startswith("log-"))]
    log_entries = []
    for d in log_docs:
        txt = texts.get(d["rel"], "")
        h1_date_m = _DATE_RE.search(d["title"])
        h1_date = h1_date_m.group(1) if h1_date_m else ""
        secs = _extract_md_sections(txt)
        if not secs:
            body_clean = re.sub(r"^---\r?\n[\s\S]*?\r?\n---\r?\n", "", txt).strip()
            secs = [{"index": 0, "code": "", "title": d["title"], "body": body_clean[:6000]}]
        for sec in secs:
            combined = sec["title"] + "\n" + sec["body"]
            dt_m = _DATE_RE.search(sec["title"])
            raw_dates = _extract_raw_dates(combined, known_raw)
            date = dt_m.group(1) if dt_m else (raw_dates[0] if raw_dates else h1_date)
            methods = _extract_methods(combined, known_studies)
            ana_refs = _resolve_analysis_refs(combined, analysis_lookup)
            s_refs = _extract_sample_refs(combined, all_candidate_sids)
            has_dev = bool(re.search(r"\bdeviat", combined, re.I)) and not bool(re.search(r"deviations?\*?\*?:\s*none\b", combined, re.I))
            is_session = bool(re.match(r"^(?:session:|20\d{2}-\d{2}-\d{2})", sec["title"], re.I))

            # Connect this log entry to specific procedure(s)
            linked_procs = []
            seen_p = set()

            def _add_proc(prel: str, reason: str):
                if prel in proc_by_rel and prel not in seen_p:
                    seen_p.add(prel)
                    linked_procs.append({"rel": prel, "reason": reason})

            # 1. Explicit procedure filename or slug mention
            low_c = combined.lower()
            for slug, prel in proc_by_slug.items():
                if f"{slug}.md" in low_c or f"procedure/{slug}" in low_c:
                    _add_proc(prel, "mentions procedure")
            # 2. Shared raw data date
            for dt in raw_dates:
                for p in procedures:
                    if dt in p["raw_dates"]:
                        _add_proc(p["rel"], f"date {dt}")
            # 3. Default procedure_ref from samples.yaml when log uses remark methods or samples
            if not linked_procs and default_proc_rel:
                if (remark_methods & set(methods)) or (set(s_refs) & set(samples_map)) or sec["code"]:
                    _add_proc(default_proc_rel, "via samples.yaml")
            # 4. Step code or method overlap
            if not linked_procs:
                scored = []
                for p in procedures:
                    score = 0
                    reason = ""
                    if sec["code"] and sec["code"] in p["step_codes"]:
                        score += 3
                        reason = f"step {sec['code']}"
                    overlap = set(methods) & set(p["methods"])
                    if overlap:
                        score += len(overlap)
                        reason = reason or ", ".join(sorted(overlap)[:2])
                    if score:
                        scored.append((score, p["rel"], reason))
                if scored:
                    scored.sort(key=lambda x: x[0], reverse=True)
                    top = scored[0][0]
                    for sc, prel, rsn in scored:
                        if sc == top:
                            _add_proc(prel, rsn)
            # 5. Fallback: single procedure or default procedure_ref
            if not linked_procs:
                if len(procedures) == 1:
                    _add_proc(procedures[0]["rel"], "report procedure")
                elif default_proc_rel:
                    _add_proc(default_proc_rel, "procedure_ref")

            lid = f"log:{d['rel']}#{sec['index']}"
            for lp in linked_procs:
                proc_by_rel[lp["rel"]]["log_ids"].append(lid)

            log_entries.append({
                "id": lid,
                "rel": d["rel"],
                "index": sec["index"],
                "code": sec["code"],
                "title": sec["title"],
                "date": date,
                "kind": "session" if is_session else ("step" if sec["code"] else "record"),
                "has_deviation": has_dev,
                "methods": methods,
                "raw_dates": raw_dates,
                "analyses": ana_refs,
                "samples": s_refs,
                "procedures": linked_procs,
                "body": sec["body"],
            })

    # Merge linked log entries' raw_dates, samples, and analyses into procedures
    for e in log_entries:
        for lp in e["procedures"]:
            proc = proc_by_rel.get(lp["rel"])
            if not proc:
                continue
            for dt in e["raw_dates"]:
                if dt not in proc["raw_dates"]:
                    proc["raw_dates"].append(dt)
            for sid in e["samples"]:
                if sid not in proc["samples"]:
                    proc["samples"].append(sid)
            for aid in e["analyses"]:
                if aid not in proc["analyses"]:
                    proc["analyses"].append(aid)

    def _register_sample(sid: str):
        if sid not in samples_map:
            dev = next((x for x in devices if x["id"] == sid), {})
            samples_map[sid] = {
                "id": sid,
                "name": dev.get("name") or sid,
                "kind": "device",
                "state": "",
                "film": dev.get("film") or "",
                "in_devices": sid in device_ids,
            }

    # Include any project device explicitly referenced in procedures or logs
    for p in procedures:
        for sid in p["samples"]:
            _register_sample(sid)
    for e in log_entries:
        for sid in e["samples"]:
            _register_sample(sid)

    # Merge raw-file devices, inputs.yaml-derived analyses, and instruments into procedures
    for p in procedures:
        p["raw_dates"] = sorted(set(p["raw_dates"]))
        for dt in p["raw_dates"]:
            rf = raw_by_date.get(dt)
            if not rf:
                continue
            for f in rf.get("files") or []:
                sm = f.get("sm") or ""
                if sm and (sm in samples_map or sm in device_ids):
                    if sm not in p["samples"]:
                        p["samples"].append(sm)
                    _register_sample(sm)

        p_dates = set(p["raw_dates"])
        p_samps = set(p["samples"])
        if p_dates:
            for a in analyses:
                a_dates = set(a.get("raw_dates") or [])
                if not (a_dates & p_dates):
                    continue
                a_samps = set(a.get("samples") or [])
                if a_samps and p_samps and not (a_samps & p_samps):
                    continue
                if a["id"] not in p["analyses"]:
                    p["analyses"].append(a["id"])

        fm = proc_fm[p["rel"]]
        txt = texts.get(p["rel"], "")
        fm_insts = fm.get("instrument_ids") if isinstance(fm.get("instrument_ids"), list) else []
        explicit_insts = [str(x).strip() for x in fm_insts if str(x).strip()]
        insts = []
        seen_insts = set()
        if explicit_insts:
            for iid in explicit_insts:
                if iid not in seen_insts:
                    seen_insts.add(iid)
                    insts.append(_make_inst_badge(iid, resources, "explicit"))
        else:
            for inst_res in res_instruments:
                iid = str(inst_res["id"])
                if iid not in seen_insts and _token_in_text(iid, txt):
                    seen_insts.add(iid)
                    insts.append(_make_inst_badge(iid, resources, "inferred"))
            for dt in p["raw_dates"]:
                rf = raw_by_date.get(dt)
                if not rf:
                    continue
                for f in rf.get("files") or []:
                    iid = f.get("inst") or ""
                    if iid and iid not in seen_insts and iid in resources:
                        seen_insts.add(iid)
                        insts.append(_make_inst_badge(iid, resources, "inferred"))
        p["instruments"] = insts

    result_docs = [d for d in docs if d["group"] == "results" and not (d["rel"].endswith("/results/README.md") and sum(1 for x in docs if x["group"] == "results") > 1)]
    for d in result_docs:
        d_txt = texts.get(d["rel"], "")
        d_low = d_txt.lower()
        d_dates = _extract_raw_dates(d_txt, known_raw)
        d_anas = _resolve_analysis_refs(d_txt, analysis_lookup)
        for p in procedures:
            matched = (
                (p["slug"].lower() in d_low or p["rel"].lower() in d_low)
                or (bool(d_dates) and bool(set(d_dates) & set(p["raw_dates"])))
                or (not d_dates and bool(set(d_anas) & set(p["analyses"])))
                or (len(procedures) == 1 and not d_dates)
            )
            if matched and d["rel"] not in p["results"]:
                p["results"].append(d["rel"])

    # Build normalized graph {nodes, edges}
    readme_rel = next((d["rel"] for d in docs if d["rel"].endswith("/README.md") and d["group"] == "index"), "")
    readme_text = texts.get(readme_rel, "")
    readme_analyses = _resolve_analysis_refs(readme_text, analysis_lookup)
    lfm = _front(report_dir / "log.md")
    proc_inst_ids = {inst["id"] for p in procedures for inst in p["instruments"]}
    report_insts = [
        _make_inst_badge(iid, resources, "explicit")
        for iid in sorted({str(i) for i in (lfm.get("instrument_ids") or []) if i})
        if iid not in proc_inst_ids
    ]

    nodes = []
    edges = []
    node_ids = set()
    edge_keys = set()

    def _add_node(node: dict):
        if node["id"] not in node_ids:
            node_ids.add(node["id"])
            nodes.append(node)

    def _add_edge(frm: str, to: str, label: str, kind: str):
        if frm == to or frm not in node_ids or to not in node_ids:
            return
        ek = (frm, to, kind)
        if ek not in edge_keys:
            edge_keys.add(ek)
            edges.append({"id": f"e{len(edges)}", "from": frm, "to": to, "label": label, "kind": kind})

    # Lane 0: Report
    _add_node({
        "id": "report",
        "kind": "report",
        "lane": 0,
        "label": report_title,
        "sub": report_name,
        "status": "",
        "target_go": f"doc:{readme_rel}" if readme_rel else "",
        "meta": f"{len(procedures)} procedures, {len(log_entries)} log entries",
        "instruments": report_insts,
    })

    # Lane 1: Procedures
    for p in procedures:
        step_lbl = f"{len(p['steps'])} sections" if p["steps"] else "SOP"
        _add_node({
            "id": p["id"],
            "kind": "procedure",
            "lane": 1,
            "label": p["title"],
            "sub": f"{p['slug']}.md",
            "status": (f"{len(p['log_ids'])} log" + ("" if len(p["log_ids"]) == 1 else "s")) if p["log_ids"] else step_lbl,
            "target_go": f"doc:{p['rel']}",
            "ref_rel": p["rel"],
            "meta": step_lbl + (f" · {', '.join(p['methods'][:3])}" if p["methods"] else ""),
            "instruments": p["instruments"],
        })
        _add_edge("report", p["id"], "procedure", "defines")

    # Lane 2: Experimental Log entries
    for e in log_entries:
        _add_node({
            "id": e["id"],
            "kind": "log",
            "lane": 2,
            "label": e["title"],
            "sub": e["date"] or "log.md",
            "status": "deviation" if e["has_deviation"] else e["kind"],
            "target_go": f"doc:{e['rel']}",
            "ref_rel": e["rel"],
            "meta": ("Deviation logged" if e["has_deviation"] else "Bench log") + (f" · {e['date']}" if e["date"] else ""),
        })
        if e["procedures"]:
            for lp in e["procedures"]:
                lbl = "deviation" if e["has_deviation"] else lp["reason"]
                _add_edge(f"proc:{lp['rel']}", e["id"], lbl, "deviation" if e["has_deviation"] else "logs")
        else:
            _add_edge("report", e["id"], "bench log", "logs")

    # Lane 3: Samples & Raw Data dates
    for sid, sinfo in samples_map.items():
        nid = f"sample:{sid}"
        _add_node({
            "id": nid,
            "kind": "sample",
            "lane": 3,
            "label": sid,
            "sub": sinfo["name"],
            "status": sinfo["state"] or sinfo["kind"],
            "target_go": f"device:{sid}" if sinfo["in_devices"] else "",
            "meta": sinfo["film"] or sinfo["name"],
        })
        linked_any = False
        for e in log_entries:
            if sid in e["samples"]:
                _add_edge(e["id"], nid, "sample", "uses")
                linked_any = True
        for p in procedures:
            if sid in p["samples"]:
                _add_edge(p["id"], nid, "sample", "uses")
                linked_any = True
        if not linked_any:
            _add_edge(f"proc:{default_proc_rel}" if default_proc_rel in proc_by_rel else "report", nid, "samples.yaml", "uses")

    all_raw_dates = sorted({dt for p in procedures for dt in p["raw_dates"]} | {dt for e in log_entries for dt in e["raw_dates"]})
    for dt in all_raw_dates:
        nid = f"raw:{dt}"
        rf = raw_by_date.get(dt)
        _add_node({
            "id": nid,
            "kind": "raw",
            "lane": 3,
            "label": f"raw/{dt}",
            "sub": f"{len(rf['files'])} files" if rf else "planned",
            "status": ("sealed" if rf["sealed"] else "unsealed") if rf else "pending",
            "target_go": f"date:{dt}" if rf else "",
            "meta": f"data/raw/{dt}/",
        })
        for e in log_entries:
            if dt in e["raw_dates"]:
                _add_edge(e["id"], nid, "raw data", "produces")
        for p in procedures:
            if dt in p["raw_dates"]:
                _add_edge(p["id"], nid, "raw data", "produces")

    # Lane 4: Analyses
    all_ana_ids = []
    for aid in [a for p in procedures for a in p["analyses"]] + [a for e in log_entries for a in e["analyses"]] + remark_analyses + readme_analyses:
        if aid in analysis_by_id and aid not in all_ana_ids:
            all_ana_ids.append(aid)

    for aid in all_ana_ids:
        a = analysis_by_id[aid]
        nid = f"analysis:{aid}"
        rc = run_count_by_ana.get(aid, 0)
        st = latest_run_by_ana.get(aid, "")
        _add_node({
            "id": nid,
            "kind": "analysis",
            "lane": 4,
            "label": a["name"],
            "sub": f"{rc} runs" if rc else "analysis",
            "status": st or "planned",
            "target_go": f"analysis:{aid}",
            "meta": f"analysis/{aid}",
        })
        linked_src = False
        a_dates = [dt for dt in (a.get("raw_dates") or []) if f"raw:{dt}" in node_ids]
        if a_dates:
            for dt in a_dates:
                _add_edge(f"raw:{dt}", nid, "feeds", "analyzes")
                linked_src = True
        for p in procedures:
            if aid in p["analyses"] and not a_dates:
                if p["raw_dates"]:
                    for dt in p["raw_dates"]:
                        _add_edge(f"raw:{dt}", nid, "feeds", "analyzes")
                        linked_src = True
                else:
                    _add_edge(p["id"], nid, "analysis", "analyzes")
                    linked_src = True
        for e in log_entries:
            if aid in e["analyses"]:
                _add_edge(e["id"], nid, "analysis", "analyzes")
                linked_src = True
        if not linked_src:
            _add_edge("report", nid, "analysis", "analyzes")

    # Lane 5: Result docs
    for d in result_docs:
        nid = f"result:{d['rel']}"
        _add_node({
            "id": nid,
            "kind": "result",
            "lane": 5,
            "label": d["title"],
            "sub": Path(d["rel"]).name,
            "status": "result",
            "target_go": f"doc:{d['rel']}",
            "ref_rel": d["rel"],
            "meta": d["rel"],
        })
        res_anas = _resolve_analysis_refs(texts.get(d["rel"], ""), analysis_lookup)
        if res_anas:
            for aid in res_anas:
                _add_edge(f"analysis:{aid}", nid, "results", "summarizes")
        elif all_ana_ids:
            _add_edge(f"analysis:{all_ana_ids[0]}", nid, "results", "summarizes")
        else:
            _add_edge("report", nid, "results", "summarizes")

    # Links declared in front matter (procedure_id, instrument_ids, device_ids, procedure_ids) are explicit;
    # everything the text heuristics found stays "inferred". Declared links add edges, never remove inferred ones.
    for e in edges:
        e["src"] = "explicit" if e["kind"] == "defines" else "inferred"
    by_key = {(e["from"], e["to"], e["kind"]): e for e in edges}

    def _declare(frm: str, to: str, label: str, kind: str):
        if frm not in node_ids or to not in node_ids:
            return
        e = by_key.get((frm, to, kind))
        if e is None:
            _add_edge(frm, to, label, kind)
            e = edges[-1] if edges and (edges[-1]["from"], edges[-1]["to"], edges[-1]["kind"]) == (frm, to, kind) else None
            if e is not None:
                by_key[(frm, to, kind)] = e
        if e is not None:
            e["src"] = "explicit"

    def _ensure_sample(sid: str):
        if f"sample:{sid}" in node_ids:
            return
        dev = next((x for x in devices if x["id"] == sid), {})
        _add_node({"id": f"sample:{sid}", "kind": "sample", "lane": 3, "label": sid, "sub": dev.get("name") or sid, "status": "device",
                   "target_go": f"device:{sid}" if sid in device_ids else "", "meta": dev.get("film") or dev.get("name") or sid})

    def _ensure_instrument(iid: str) -> str:
        nid = f"inst:{iid}"
        if nid not in node_ids:
            r = resources.get(iid)
            _add_node({"id": nid, "kind": "instrument", "lane": 3, "label": iid, "sub": str((r or {}).get("name") or "not in resources.yaml"),
                       "status": str(r.get("status")) if r else "unknown", "target_go": "",
                       "meta": (f"{r.get('location') or 'location unknown'} · checked {r.get('checked') or 'never'}" if r else "id is not in docs/reports/resources.yaml")})
        return nid

    for p in procedures:
        fm = proc_fm[p["rel"]]
        if fm.get("kind") != "procedure":
            continue
        for iid in fm.get("instrument_ids") or []:
            nid = _ensure_instrument(str(iid))
            bad = (resources.get(str(iid)) or {}).get("status") == "unavailable" and fm.get("status") in ("planned", "frozen")
            _declare(p["id"], nid, "unavailable" if bad else "instrument", "conflict" if bad else "uses")
        for sid in fm.get("device_ids") or []:
            _ensure_sample(str(sid))
            _declare(p["id"], f"sample:{sid}", "device_ids", "uses")
    if lfm.get("kind") == "log":
        listed = [p for p in procedures if p["slug"] in [str(x) for x in lfm.get("procedure_ids") or []]]
        for e in log_entries:
            kind = "deviation" if e["has_deviation"] else "logs"
            for lp in listed:
                if len(listed) == 1 or (f"proc:{lp['rel']}", e["id"], kind) in by_key:
                    _declare(f"proc:{lp['rel']}", e["id"], "deviation" if e["has_deviation"] else "front matter", kind)
        for dt in lfm.get("raw_folders") or []:
            dt = str(dt).rsplit("/", 1)[-1]
            for e in log_entries:
                if (e["id"], f"raw:{dt}", "produces") in by_key:
                    by_key[(e["id"], f"raw:{dt}", "produces")]["src"] = "explicit"
    # Gear named only in the log's front matter hangs off the report, so it is never an orphan node.
    for iid in sorted({str(i) for i in lfm.get("instrument_ids") or []}):
        nid = _ensure_instrument(iid)
        if not any(e["to"] == nid for e in edges):
            _declare("report", nid, "log front matter", "uses")
    for sid in sorted({str(i) for i in lfm.get("device_ids") or []}):
        _ensure_sample(sid)
        if not any(e["to"] == f"sample:{sid}" for e in edges):
            _declare("report", f"sample:{sid}", "log front matter", "uses")
    n_explicit = sum(1 for e in edges if e["src"] == "explicit")

    return {
        "procedures": procedures,
        "log_entries": log_entries,
        "samples": list(samples_map.values()),
        "remarks": remarks_list,
        "analyses": all_ana_ids,
        "graph": {"nodes": nodes, "edges": edges, "explicit": n_explicit},
    }


def _extract_report_objective(readme: str) -> str:
    body = inbox_collector._strip_front_matter(readme)
    m = re.search(r"^##\s+Objective\b[^\n]*\n([\s\S]*?)(?=^##\s+|\Z)", body, re.M | re.I)
    if not m:
        return ""
    sec = re.sub(r"<!--[\s\S]*?-->", "", m.group(1))
    in_code = False
    lines = []
    for raw in sec.splitlines():
        s = raw.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not s:
            continue
        if s.startswith("#") or s.startswith("|"):
            if lines:
                break
            continue
        if s.startswith(">") or re.match(r"^[-*_]{3,}$", s):
            continue
        cleaned_line = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", s)
        if cleaned_line:
            lines.append(cleaned_line)
        if len(" ".join(lines)) >= 320:
            break
    return _summarize_lines(lines, 280)


def _extract_report_hypotheses(readme: str) -> list[dict]:
    body = inbox_collector._strip_front_matter(readme)
    m = re.search(r"^##\s+Hypotheses\b[^\n]*\n([\s\S]*?)(?=^##\s+|\Z)", body, re.M | re.I)
    if not m:
        return []
    rows = []
    header_cols = None
    for raw in m.group(1).splitlines():
        s = raw.strip()
        if not s.startswith("|"):
            if rows or header_cols is not None:
                break
            continue
        if re.match(r"^\|\s*[-:]+(?:\s*\|\s*[-:]+)*\s*\|?$", s):
            continue
        cells = [inbox_collector._clean_md(c) for c in s.strip("|").split("|")]
        if header_cols is None:
            low = [c.lower() for c in cells]
            if (low and any(k in low[0] for k in ("id", "hypothesis"))) or any("hypothesis" in c for c in low):
                header_cols = low
                continue
            header_cols = []
        if not any(cells):
            continue

        def _col(names, idx):
            if header_cols:
                for i, h in enumerate(header_cols):
                    if any(re.search(rf"\b{re.escape(nm)}", h) for nm in names) and i < len(cells):
                        return cells[i]
                return ""
            return cells[idx] if idx < len(cells) else ""

        hid = _col(("id",), 0)
        hyp = _col(("hypothes",), 1)
        ref = _col(("refut",), 2)
        st = _col(("status",), 3)
        if not (hid or hyp):
            continue
        rows.append({
            "id": hid,
            "hypothesis": hyp,
            "refutes": ref,
            "status": st,
        })
    return rows


def _read_reports(project: Path, out_dir: Path, analyses: list[dict] = None, runs: list[dict] = None, raw: list[dict] = None, devices: list[dict] = None) -> tuple[list, dict]:
    """docs/reports/<name>/: markdown docs (text embedded), presentations, result figures, procedure-log graph. Read only."""
    root = project / "docs/reports"
    reports, texts = [], {}
    shared_samples = _load_yaml(root / "samples.yaml")
    for d in sorted(x for x in root.iterdir() if x.is_dir() and not x.name.startswith(".")) if root.is_dir() else []:
        docs = []
        for f in sorted(d.rglob("*.md")):
            parts = f.relative_to(d).parts
            if "presentation" in parts or any(x.startswith(".") for x in parts):
                continue
            rel, text = f.relative_to(project).as_posix(), f.read_text(errors="ignore")[:150000]
            texts[rel] = text
            h1 = re.search(r"^#\s+(.+)$", text, re.M)
            docs.append({"rel": rel, "group": parts[0] if len(parts) > 1 else "index", "title": h1.group(1).replace("`", "").strip() if h1 else f.stem})
        readme = texts.get((d / "README.md").relative_to(project).as_posix(), "")
        st = re.search(r"^state:\s*(\S+)", readme, re.M)
        up = re.search(r"^updated:\s*(\S+)", readme, re.M)
        h1 = re.search(r"^#\s+(.+)$", readme, re.M)
        pres = []
        for f in sorted((d / "presentation").rglob("*")) if (d / "presentation").is_dir() else []:
            if f.is_file() and f.suffix in (".pptx", ".pdf", ".qmd") and not f.name.startswith("."):
                big = f.stat().st_size > 30_000_000
                pres.append({"name": f.name, "rel": f.relative_to(project).as_posix(), "abs": str(f.resolve()), "size": f.stat().st_size, "href": "" if big else _asset(project, out_dir, f)})
        figs = []
        for f in sorted((d / "results/figures").glob("*.png")) if (d / "results/figures").is_dir() else []:
            if f.is_file():
                tgt = f.resolve()
                figs.append({"name": f.stem, "key": tgt.relative_to(project.resolve()).as_posix() if project.resolve() in tgt.parents else "", "href": _asset(project, out_dir, f)})
        title = h1.group(1).replace("`", "").strip() if h1 else d.name
        graph_data = _build_report_graph(
            d, project, d.name, title, docs, texts,
            analyses or [], runs or [], raw or [], devices or [], shared_samples,
        )
        reports.append({
            "name": d.name,
            "title": title,
            "state": st.group(1) if st else "",
            "updated": up.group(1) if up else "",
            "objective": _extract_report_objective(readme),
            "hypotheses": _extract_report_hypotheses(readme),
            "docs": docs,
            "presentations": pres,
            "figures": figs,
            **graph_data,
        })
    return reports, texts


def _clean_writing_str(val, treat_todo: bool = True) -> str:
    if val is None or isinstance(val, bool):
        return ""
    s = str(_json_safe(val)).strip()
    if treat_todo and s.lower() == "todo: unknown":
        return ""
    return s


def _gate_str(val) -> str:
    if val is None or val is False:
        return ""
    if val is True:
        return "yes"
    return str(_json_safe(val)).strip()


def _read_writing_findings(fpath: Path) -> dict[str, int]:
    counts = {"open": 0, "blocks": 0, "fixed": 0, "rejected": 0}
    if not fpath.is_file():
        return counts
    try:
        with fpath.open(encoding="utf-8", errors="ignore", newline="") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                st = (row.get("status") or "").strip().lower()
                if st == "open":
                    counts["open"] += 1
                    if (row.get("severity") or "").strip().lower() == "blocks":
                        counts["blocks"] += 1
                elif st == "fixed":
                    counts["fixed"] += 1
                elif st == "rejected":
                    counts["rejected"] += 1
    except Exception:
        pass
    return counts


def _read_writing(project: Path) -> tuple[list[dict], dict[str, str]]:
    """Scan docs/writing/* and matching docs/rstack/writing/* control folders. Read only."""
    root = project / "docs/writing"
    if not root.is_dir():
        return [], {}
    ctl_root = project / "docs/rstack/writing"
    pieces, writing_docs = [], {}
    for d in sorted(x for x in root.iterdir() if x.is_dir() and not x.name.startswith(".")):
        sub_path = d / "submissions.yaml"
        sub = _safe_yaml(sub_path)
        pub = _safe_yaml(d / "publication/publication.yaml")
        pub_target = pub.get("target") if isinstance(pub.get("target"), dict) else {}
        pub_lifecycle = pub.get("lifecycle") if isinstance(pub.get("lifecycle"), dict) else {}
        paper = _safe_yaml(d / "paper.yaml")

        piece = _clean_writing_str(sub.get("piece")) or d.name
        ctl_dir = None
        for cand in (d.name, piece):
            if cand and (ctl_root / cand).is_dir():
                ctl_dir = ctl_root / cand
                break

        target_path = (ctl_dir / "target.md") if ctl_dir else None
        has_target = bool(target_path and target_path.is_file())
        fm = _front(target_path) if has_target else {}

        report_ref = _clean_writing_str(fm.get("report"))
        if report_ref.lower() == "none":
            report_ref = ""

        title = _clean_writing_str(sub.get("title"), treat_todo=False) or _clean_writing_str(pub_target.get("title"), treat_todo=False)
        article_type = (
            _clean_writing_str(sub.get("article_type"))
            or _clean_writing_str(pub_target.get("article_type"))
            or _clean_writing_str(fm.get("article_type"))
        )
        current_venue = (
            _clean_writing_str(sub.get("current_venue"))
            or _clean_writing_str(pub_target.get("journal_name"))
            or _clean_writing_str(pub_target.get("journal"))
            or _clean_writing_str(fm.get("venue"))
        )
        status = (
            _clean_writing_str(sub.get("status"))
            or _clean_writing_str(pub_lifecycle.get("state"))
            or _clean_writing_str(paper.get("status"))
        )

        raw_rounds = sub.get("rounds")
        rounds = []
        if isinstance(raw_rounds, list):
            for item in raw_rounds:
                if not isinstance(item, dict):
                    continue
                rounds.append({
                    "venue": "" if item.get("venue") is None else str(_json_safe(item.get("venue"))),
                    "manuscript_id": "" if item.get("manuscript_id") is None else str(_json_safe(item.get("manuscript_id"))),
                    "submitted": "" if item.get("submitted") is None else str(_json_safe(item.get("submitted"))),
                    "decision_date": "" if item.get("decision_date") is None else str(_json_safe(item.get("decision_date"))),
                    "outcome": "" if item.get("outcome") is None else str(_json_safe(item.get("outcome"))),
                    "crate": "" if item.get("crate") is None else str(_json_safe(item.get("crate"))),
                    "notes": "" if item.get("notes") is None else str(_json_safe(item.get("notes"))),
                })

        reconcile_raw = fm.get("reconciled") if fm.get("reconciled") is not None else fm.get("reconcile_passed")
        gates = {
            "report_approved": _gate_str(fm.get("report_approved")),
            "draft_ready": _gate_str(fm.get("draft_ready")),
            "critique_passed": _gate_str(fm.get("critique_passed")),
            "reconcile_passed": _gate_str(reconcile_raw),
            "packaged": _gate_str(fm.get("packaged")),
        }

        submissions_rel = ""
        if sub_path.is_file():
            submissions_rel = sub_path.relative_to(project).as_posix()
            writing_docs[submissions_rel] = sub_path.read_text(errors="ignore")[:150000]
        target_rel = ""
        if has_target and target_path is not None:
            target_rel = target_path.relative_to(project).as_posix()
            writing_docs[target_rel] = target_path.read_text(errors="ignore")[:150000]

        pieces.append({
            "folder": d.name,
            "ctl_folder": ctl_dir.name if ctl_dir else "",
            "piece": piece,
            "title": title,
            "article_type": article_type,
            "status": status,
            "current_venue": current_venue,
            "legacy_folder": check_layout.is_legacy_writing_name(d.name),
            "report": report_ref,
            "stage": _clean_writing_str(fm.get("stage")),
            "key_message": _clean_writing_str(fm.get("key_message")),
            "has_target": has_target,
            "target_rel": target_rel,
            "submissions_rel": submissions_rel,
            "has_crate": (d / "submission-crate/ro-crate-metadata.json").is_file(),
            "has_sources_lock": (d / "media/sources.lock.yaml").is_file(),
            "gates": gates,
            "findings": _read_writing_findings(ctl_dir / "findings.tsv") if ctl_dir else {"open": 0, "blocks": 0, "fixed": 0, "rejected": 0},
            "rounds": rounds,
        })
    return pieces, writing_docs


def _set_task(project: Path, kind: str, phase: str, goal: str, text: str, done: bool) -> str:
    """Tick or untick one checkbox in tasks.md (kind "t") or the README exit gate (kind "g"). Returns "" or an error."""
    path = project / ("docs/rstack/tasks.md" if kind == "t" else "docs/rstack/README.md")
    if kind not in ("t", "g") or not path.is_file():
        return "task file not found"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    cur_phase, cur_goal, hit = "general", None, False
    for i, ln in enumerate(lines):
        row = ln.rstrip("\r\n")
        if kind == "g" and re.match(r"^##\s+Tasks\b", row):
            break
        if kind == "t" and row.startswith("## Phase:"):
            cur_phase = row.split(":", 1)[1].strip()
            continue
        if kind == "t" and row.startswith("### Goal:"):
            cur_goal = row.split(":", 1)[1].strip()
            continue
        m = re.match(r"^(\s*-\s*\[)[ xX](\]\s+)(.+)$", row)
        if m and m[3].strip() == text and (kind == "g" or (cur_phase == phase and (cur_goal or "Tasks") == goal)):
            lines[i] = f"{m[1]}{'x' if done else ' '}{m[2]}{m[3]}" + ln[len(row):]
            hit = True
            break
    if not hit:
        return "task not found, the file may have changed"
    path.write_text("".join(lines), encoding="utf-8")
    if kind == "t":  # keep the README task mirror in step with tasks.md
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        try:
            import sync_readme_tasks
            sync_readme_tasks.sync(project)
        except SystemExit:
            pass
    return ""


# raw-intake.md: YYYYMMDD-HHMMSS (or legacy DDMMYY-HHMMSS)_instrument.mode_[device]_library.study[_r.[remarks]][_f.[flags]][_NNN].ext
RAW_RE = re.compile(r"^(\d{6}|\d{8})-(\d{6})_([^_.]+)\.([^_]+)_\[(.*?)\]_(.+?)(?:_r\.\[(.*?)\])?(?:_f\.\[.*?\])?(?:_\d+)?\.\w+$")


def _norm_raw_date(raw_date: str) -> str:
    """Normalize 6-digit DDMMYY or 8-digit YYYYMMDD date prefix to YYYYMMDD."""
    if len(raw_date) == 6:
        return f"20{raw_date[4:6]}{raw_date[2:4]}{raw_date[0:2]}"
    return raw_date


def _read_analyses(project: Path, out_dir: Path) -> list[dict]:
    """An analysis sits directly under analysis/<name>/ or in a group, analysis/<group>/<name>/ (see analysis-run)."""
    root = project / "analysis"
    out = []
    tops = sorted(d for d in root.iterdir() if d.is_dir() and d.name != "lib") if root.is_dir() else []
    found = []
    for top in tops:  # an analysis holds scripts/, figures/, inputs.yaml or provenance.html; any other folder is a group of analyses
        if any((top / m).exists() for m in ("scripts", "figures", "inputs.yaml", "provenance.html")):
            found.append(("", top))  # a flat analysis has no group
        else:
            found += [(top.name, d) for d in sorted(top.iterdir()) if d.is_dir()]
    for group, d in found:
        def link(rel):
            return _asset(project, out_dir, d / rel) if (d / rel).is_file() else ""
        tables = [{"name": t.name, "rel": t.relative_to(project).as_posix()} for t in sorted((d / "tables").glob("*.csv"))] if (d / "tables").is_dir() else []
        inputs_data = _safe_yaml(d / "inputs.yaml")
        raw_dates_set: set[str] = set()
        samples_set: set[str] = set()
        for item in inputs_data.get("inputs") or [] if isinstance(inputs_data.get("inputs"), list) else []:
            if not isinstance(item, dict):
                continue
            p = item.get("path")
            if not isinstance(p, str) or not p:
                continue
            p_norm = p.replace("\\", "/")
            m_dt = re.search(r"data/raw/(\d{4}-\d{2}-\d{2})", p_norm)
            if m_dt:
                raw_dates_set.add(m_dt.group(1))
            fname = Path(p_norm).name
            m_raw = RAW_RE.match(fname)
            if m_raw:
                if m_raw[5]:
                    samples_set.add(m_raw[5])
            else:
                for m_dev in re.finditer(r"_\[([A-Za-z0-9_.-]+)\]_", fname):
                    samples_set.add(m_dev.group(1))
        out.append({"id": d.relative_to(root).as_posix(), "group": group, "name": d.name,
                    "readme": link("README.md"), "method": link("docs/method.md"), "prov": link("provenance.html"),
                    "tables": tables, "raw_dates": sorted(raw_dates_set), "samples": sorted(samples_set)})
    return out


def _read_raw(project: Path) -> list[dict]:
    root = project / "data/raw"
    out = []
    for d in sorted((x for x in root.iterdir() if x.is_dir()), reverse=True) if root.is_dir() else []:
        files = []
        for f in sorted(d.iterdir()):
            if not f.is_file() or f.name.startswith("."):
                continue
            m = RAW_RE.match(f.name)
            rec = {"n": f.name, "s": f.stat().st_size}
            if m:
                rec.update(inst=m[3], t=m[4], sm=m[5], st=m[6], c=m[7] or "", ts=f"{_norm_raw_date(m[1])}-{m[2]}")
            files.append(rec)
        out.append({"date": d.name, "files": files, "sealed": (d / ".intake.log").is_file()})
    return out


def _num(x, decimal="."):
    try:
        s = str(x or "").strip()
        if not s:
            return None
        if decimal == ",":
            s = s.replace(",", ".")
        elif s.count(",") == 1 and ";" not in s and "." not in s:
            s = s.replace(",", ".")
        return float(s)
    except ValueError:
        return None


def preview_file(project: Path, rel: str, max_pts: int = 250, max_cols: int = 5, profiles: list | None = None) -> dict:
    """Parse a delimited text file into a downsampled column preview using .raw-viewer profiles when present. Read only."""
    p = (project / rel).resolve()
    if project.resolve() not in p.parents or not p.is_file():
        return {"error": "path not allowed"}
    if p.suffix.lower() not in (".txt", ".csv", ".tsv", ".dat"):
        return {"error": "No preview for this file type."}
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import device_browser
    if profiles is None:
        profiles = device_browser._load_rawviewer_profiles(project)

    raw_lines = device_browser._read_lines_sample(p, limit=300000)
    lines = [ln for ln in raw_lines if ln.strip()]
    if not lines:
        return {"error": "empty file"}

    prof = device_browser._match_profile(p, "\n".join(lines[:10]), profiles)
    decimal = "."
    delim = ""
    plot_meta = {}
    if prof is not None:
        prof_lines = device_browser._read_lines_sample(p, encodings=prof["encoding"], limit=300000)
        prof_lines = [ln for ln in prof_lines if ln.strip()]
        if prof_lines:
            lines = prof_lines
        decimal = prof["decimal"]
        delim = prof["delimiter"]
        hdr_idx = max(0, prof["header_row"] - 1)
        data_idx = max(hdr_idx + 1, prof["data_start"] - 1)
        if hdr_idx > 0 and data_idx < len(lines):
            lines = [lines[hdr_idx]] + lines[data_idx:]

    ends = [i for i, ln in enumerate(lines) if ln.startswith("***End_of_Header***")] if lines and lines[0].startswith("LabVIEW Measurement") else []
    if ends:  # LabVIEW: data starts after the last header block; first column is an empty X_Value
        grid = [ln.split("\t") for ln in lines[ends[-1] + 1:]]
        if grid:
            w = len(grid[0])
            grid = [(r + [""] * w)[:w] for r in grid]
            if all(not r[0].strip() for r in grid[1:]):
                grid = [r[1:] for r in grid]
            lines = ["\t".join(r) for r in grid]
    if not lines:
        return {"error": "empty file"}
    if not delim:
        delim = max((";", "\t", ","), key=lambda d: lines[0].count(d))
    if lines[0].count(delim) == 0:
        return {"text": lines[:40], "n_rows": len(lines), "size": p.stat().st_size}
    rows = [ln.split(delim) for ln in lines]
    width = len(rows[0])
    has_header = any(_num(c.strip(), decimal) is None for c in rows[0])
    header = [c.strip() or f"col{i+1}" for i, c in enumerate(rows[0])] if has_header else [f"col{i+1}" for i in range(width)]
    body = [r for r in rows[1 if has_header else 0:] if len(r) == width]
    cols = [[_num(r[i].strip(), decimal) for r in body] for i in range(width)]
    numeric = [bool(c) and sum(v is not None for v in c) >= 0.9 * len(c) for c in cols]
    step = max(1, len(body) // max_pts)

    if prof is not None:
        h_idx = {h: i for i, h in enumerate(header)}
        def _resolve_prof_col(cid):
            spec = prof["columns"].get(cid) if isinstance(prof["columns"], dict) else None
            if isinstance(spec, dict):
                for c in [spec.get("header")] + list(spec.get("aliases") or []):
                    if c and str(c) in h_idx:
                        return str(c), spec
            return (cid, {}) if cid in h_idx else ("", None)
        px_hdr, px_spec = _resolve_prof_col(prof["plot_x"])
        py_hdr, py_spec = ("", None)
        for py in prof["plot_y"]:
            py_hdr, py_spec = _resolve_prof_col(py)
            if py_hdr:
                break
        if px_hdr and py_hdr:
            plot_meta = {
                "x": px_hdr,
                "y": py_hdr,
                "xLabel": device_browser._col_axis_label(px_spec, px_hdr),
                "yLabel": device_browser._col_axis_label(py_spec, py_hdr),
                "xQuantity": str((px_spec or {}).get("quantity") or device_browser._infer_quantity(px_hdr)),
                "yQuantity": str((py_spec or {}).get("quantity") or device_browser._infer_quantity(py_hdr)),
            }

    keep_idxs = [j for j in range(width) if numeric[j]]
    if plot_meta:
        for req_hdr in (plot_meta["x"], plot_meta["y"]):
            if req_hdr in header:
                ri = header.index(req_hdr)
                if ri in keep_idxs:
                    keep_idxs.remove(ri)
                    keep_idxs.insert(0, ri)
    keep_idxs = keep_idxs[:max_cols]

    series = {header[i]: [c if c is None else float(f"{c:.6g}") for c in cols[i][::step]] for i in keep_idxs}
    stats = {header[i]: [min(v for v in cols[i] if v is not None), max(v for v in cols[i] if v is not None)] for i in range(width) if numeric[i]}
    out = {"header": header, "numeric": numeric, "n_rows": len(body), "size": p.stat().st_size,
           "head": body[:12], "series": series, "range": stats}
    if plot_meta:
        out["plot"] = plot_meta
    return out


def _write_previews(project: Path, out_dir: Path, data: dict) -> None:
    """One JS bundle per raw date plus one for tables, rebuilt only when a source file is newer."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import device_browser
    profiles = device_browser._load_rawviewer_profiles(project)
    root = out_dir / ASSET_DIR / "preview"
    root.mkdir(parents=True, exist_ok=True)
    groups = {d["date"]: [f"data/raw/{d['date']}/{f['n']}" for f in d["files"]] for d in data["raw"]}
    groups["tables"] = [t["rel"] for a in data["analyses"] for t in a["tables"]]
    for key, rels in groups.items():
        js = root / f"{key}.js"
        newest = max(((project / r).stat().st_mtime for r in rels), default=0)
        if js.exists() and js.stat().st_mtime >= newest:
            continue
        body = json.dumps({r: preview_file(project, r, profiles=profiles) for r in rels}, ensure_ascii=False)
        js.write_text("window.__RSTACK_PREVIEW=Object.assign(window.__RSTACK_PREVIEW||{}," + body + ");", encoding="utf-8")


def collect(project: Path, out_file: Path) -> dict:
    out_dir = out_file.parent
    meta = inbox_collector.read_readme_meta(project)
    title, state = meta["title"], meta["state"]
    prov_pages, prov_map = _read_provenance_pages(project, out_dir)
    flags_raw = _load_yaml(project / "docs/rstack/flags.yaml")
    flags = flags_raw.get("figures", {}) if isinstance(flags_raw.get("figures"), dict) else {}
    reports_dir = project / "docs/reports"
    papers_dir = project / "docs/literature-review/papers"
    inputs_dir = project / "docs/inputs"
    devices, dev_records, dev_meta, dev_cur, device_registry, batch_matrices, dev_config = _read_devices(project)
    runs = _read_runs(project, out_dir)
    analyses = _read_analyses(project, out_dir)
    raw = _read_raw(project)
    reports, report_docs = _read_reports(project, out_dir, analyses=analyses, runs=runs, raw=raw, devices=devices)
    writing, writing_docs = _read_writing(project)
    tasks = inbox_collector.read_tasks(project)
    decisions = inbox_collector.read_decisions(project)
    inputs, input_docs = inbox_collector.read_inputs(project)
    exit_gate = inbox_collector.read_exit_gate(project)
    inbox = inbox_collector.collect_inbox(
        project,
        state=state,
        reports=reports,
        inputs=inputs,
        tasks=tasks,
        runs=runs,
        decisions=decisions,
        exit_gate=exit_gate,
    )
    extra_docs = dict(input_docs)
    extra_docs.update(writing_docs)
    for rel_yaml in ["docs/reports/resources.yaml", "docs/reports/samples.yaml"] + [
        f"docs/reports/{rep['name']}/samples.yaml" for rep in reports
    ]:
        yp = project / rel_yaml
        if yp.is_file():
            extra_docs[rel_yaml] = yp.read_text(errors="ignore")[:150000]
    return {
        "project": project.name,
        "root": str(project.resolve()),
        "title": title,
        "state": state,
        "aim": meta["aim"],
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "exit_gate": exit_gate,
        "tasks": tasks,
        "decisions": decisions,
        "inputs": inputs,
        "extra_docs": extra_docs,
        "open_todos": inbox["open_todos"],
        "unticked_runs": inbox["unticked_runs"],
        "pending_decisions": [idx for idx, d in enumerate(decisions) if inbox_collector.is_pending_decision(d)],
        "backlog": {
            "brainstorms": [x for x in inputs if x["kind"] == "brainstorm" or "_brainstorm_" in x["name"]],
            "goals": [
                {"phase": g["phase"], "goal": g["goal"], "task_idx": idx, "items": g["items"]}
                for idx, g in enumerate(tasks)
                if re.match(r"^backlog\b", g["goal"], re.I)
            ],
        },
        "provenance_pages": prov_pages,
        "runs": runs,
        "figures": _read_figures(project, out_dir, prov_map),
        "flags": flags,
        "devices": devices,
        "device_config": dev_config,
        "device_registry": device_registry,
        "batch_matrices": batch_matrices,
        "reports": reports,
        "report_docs": report_docs,
        "writing": writing,
        "resources": _read_resources_full(project),
        "dev_records": dev_records,
        "dev_meta": dev_meta,
        "dev_cur": dev_cur,
        "custom_views": [v for v in _read_custom_views(project, out_file, out_dir) if not (devices and v["rel"] == "dashboard/index.html")],
        "illustrations": _read_illustrations(project, out_dir),
        "analyses": analyses,
        "raw": raw,
        "artifacts": {
            "reports": sorted(p.name for p in reports_dir.iterdir() if p.is_dir()) if reports_dir.is_dir() else [],
            "papers": sum(1 for p in papers_dir.iterdir() if p.is_dir()) if papers_dir.is_dir() else 0,
            "inputs": sum(1 for p in inputs_dir.glob("*.md")) if inputs_dir.is_dir() else 0,
        },
    }


def write_dashboard(project: Path, out_file: Path, demo=None) -> Path:
    """demo: None for a normal dashboard; else the page's "back" link ("" for none)."""
    out_file.parent.mkdir(parents=True, exist_ok=True)
    data = collect(project, out_file)
    _write_previews(project, out_file.parent, data)
    payload = json.dumps(data, ensure_ascii=False)
    if demo is not None:
        root = json.dumps(data["root"], ensure_ascii=False)[1:-1]
        payload = json.dumps({**json.loads(payload.replace(root, DEMO_ROOT)), "demo": {"home": demo}}, ensure_ascii=False)
    payload = payload.replace("</", "<\\/")
    html = TPL.read_text(encoding="utf-8").replace("__DATA__", payload)
    out_file.write_text(html, encoding="utf-8")
    return out_file


def _reveal(project: Path, rel: str) -> str:
    """Show a project file in Finder. Returns an error string, or "" on success."""
    root = project.resolve()
    p = (root / rel).resolve()
    if root not in p.parents or not p.is_file():
        return "path not allowed"
    if sys.platform != "darwin":
        return "Reveal in Finder works on macOS only"
    subprocess.run(["open", "-R", str(p)], check=False)
    return ""


VIEW_TIMEOUT = 60


def _view_scripts(project: Path) -> list[Path]:
    """dashboard/views/<name>.py that have a <name>.html output. Nothing outside that folder runs."""
    vdir = (project / "dashboard/views").resolve()
    return [p for p in sorted(vdir.glob("*.py")) if p.resolve().parent == vdir and p.with_suffix(".html").is_file()]


def _run_view(project: Path, py: Path) -> str:
    """Re-run one view script with the project as cwd. Returns an error string, or "" on success."""
    try:
        r = subprocess.run([sys.executable, str(py.relative_to(project))], cwd=project, capture_output=True, text=True, timeout=VIEW_TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"{py.name}: timed out after {VIEW_TIMEOUT}s"
    return "" if r.returncode == 0 else f"{py.name}: " + ((r.stderr.strip().splitlines() or [""])[-1] or f"exit {r.returncode}")


def _with_banner(body: bytes, errors: list[str]) -> bytes:
    """Show refresh errors on the page itself; the file on disk stays the last good one."""
    bar = ('<div style="position:sticky;top:0;z-index:99999;background:#b00020;color:#fff;padding:6px 12px;font:13px monospace">'
           "Refresh failed, showing last good data: " + html_escape("; ".join(errors)) + "</div>").encode()
    return re.sub(rb"(<body[^>]*>)", lambda m: m.group(1) + bar, body, count=1) if b"<body" in body else bar + body


def _with_update_button(body: bytes) -> bytes:
    """Served pages only: one click reloads, and a reload rebuilds from the current files."""
    btn = (b'<button onclick="location.reload()" title="Rebuild from the current files" style="position:fixed;bottom:14px;right:14px;z-index:99998;'
           b'padding:6px 12px;font:13px system-ui;cursor:pointer;border:1px solid rgba(0,0,0,.22);border-radius:6px;background:#fff;color:#000">Update</button>')
    return re.sub(rb"(<body[^>]*>)", lambda m: m.group(1) + btn, body, count=1) if b"<body" in body else btn + body


def serve_dashboard(project: Path, out_file: Path, port: int, open_browser: bool, idle_minutes: float = 0):
    last_request = [time.time()]
    flags_path = project / "docs/rstack/flags.yaml"
    vdir = (project / "dashboard/views").resolve()

    def refresh(target: Path):
        """Rebuild what `target` shows from the current files. Returns errors, or None if target is not a generated page."""
        if target == out_file.resolve():
            errs = [e for e in (_run_view(project, py) for py in _view_scripts(project)) if e]  # views first: the dashboard lists them
            try:
                write_dashboard(project, out_file)
            except Exception as exc:
                errs.append(f"{out_file.name}: {exc}")
            return errs
        py = target.with_suffix(".py")
        if target.parent == vdir and target.suffix == ".html" and py in _view_scripts(project):
            return [e for e in (_run_view(project, py),) if e]
        return None

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(project), **kwargs)

        def do_GET(self):
            last_request[0] = time.time()
            url = unquote(self.path.split("?")[0])
            if url == "/":
                self.send_response(302)
                self.send_header("Location", "/" + _rel_href(out_file, project))
                self.end_headers()
                return
            target = (project / url.lstrip("/")).resolve()
            errs = refresh(target) if project.resolve() in target.parents else None
            if errs is not None and target.is_file():
                body = _with_update_button(target.read_bytes())
                if errs:
                    body = _with_banner(body, errs)
                    print("refresh errors:", *errs, sep="\n  ", file=sys.stderr, flush=True)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                if errs:
                    self.send_header("X-Rstack-Errors", " | ".join(errs).replace("\n", " ").encode("ascii", "replace").decode())
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/api/flags":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
                return
            super().do_GET()

        def do_POST(self):
            last_request[0] = time.time()
            if self.path not in ("/api/flags", "/api/reveal", "/api/task", "/api/metadata"):
                self.send_error(404)
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
                if self.path == "/api/task":
                    err = _set_task(project, str(payload.get("kind", "")), str(payload.get("phase", "")), str(payload.get("goal", "")), str(payload.get("text", "")), bool(payload.get("done")))
                    self.send_response(400 if err else 200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"ok": not err, "error": err}).encode())
                    return
                if self.path == "/api/metadata":
                    err = _save_metadata(
                        project,
                        str(payload.get("device", "")),
                        payload.get("junctions"),
                        payload.get("conditions"),
                        payload.get("files"),
                    )
                    self.send_response(400 if err else 200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"ok": not err, "error": err}).encode())
                    return
                if self.path == "/api/reveal":
                    err = _reveal(project, str(payload.get("path", "")))
                    self.send_response(400 if err else 200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"ok": not err, "error": err}).encode())
                    return
                if not isinstance(payload, dict):
                    raise ValueError("expected JSON object")
                flags_path.parent.mkdir(parents=True, exist_ok=True)
                flags_path.write_text(_dump_flags_yaml(payload), encoding="utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
            except Exception as exc:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(str(exc).encode("utf-8"))

        def log_message(self, fmt, *args):
            pass

    rel_url = _rel_href(out_file, project)
    url = f"http://127.0.0.1:{port}/{rel_url}"
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", port), Handler) as httpd:
        print(f"Serving rstack dashboard at {url} (Ctrl+C to stop)", flush=True)
        if open_browser:
            webbrowser.open(url)
        if not idle_minutes:
            httpd.serve_forever()
        else:  # on-demand mode: stop by itself once nobody has used the page for idle_minutes
            httpd.timeout = 15
            while time.time() - last_request[0] < idle_minutes * 60:
                httpd.handle_request()
            print(f"No request for {idle_minutes:g} min, server stopped.", flush=True)


def selftest():
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d) / "demo-project"
        (proj / "docs/rstack").mkdir(parents=True)
        (proj / "README.md").write_text("# Demo Project\n\nstate: design\n\n## Aim\n\nMeasure proton transport in PDA junctions.\n")
        (proj / "docs/rstack/README.md").write_text("- [x] Scope checked\n- [ ] Design locked\n")
        (proj / "docs/rstack/tasks.md").write_text("## Phase: design\n\n### Goal: Setup\n- [x] First task\n- [ ] Second task\n")
        (proj / "docs/rstack/decisions.tsv").write_text("ts\tphase\tdecision\twhy\tevidence\tresult\n2026-12-05\tdesign\tUse EIS\tDirect\tlog\topen\n")
        (proj / ".rstack/provenance/eis_nyquist/20261205-120000").mkdir(parents=True)
        (proj / ".rstack/provenance/eis_nyquist/20261205-120000/run.yaml").write_text(
            "run_id: 20261205-120000\nanalysis: eis\nfigure: nyquist\nstage: main\nstatus: verified\nstarted: '2026-12-05T12:00:00'\n"
        )
        (proj / ".rstack/provenance/eis_fit_check/20261205-110000").mkdir(parents=True)
        (proj / ".rstack/provenance/eis_fit_check/20261205-110000/run.yaml").write_text(
            "run_id: 20261205-110000\nanalysis: eis\nfigure: fit_check\nstage: check\nstatus: verified\nstarted: '2026-12-05T11:00:00'\napproved_by_user: null\n"
        )
        (proj / ".rstack/provenance/eis_explore/20261205-113000").mkdir(parents=True)
        (proj / ".rstack/provenance/eis_explore/20261205-113000/run.yaml").write_text(
            "run_id: 20261205-113000\nanalysis: eis\nfigure: explore\nstage: main\nstatus: verified\nstarted: '2026-12-05T11:30:00'\napproved_by_user: null\n"
        )
        (proj / "analysis/eis/docs/results").mkdir(parents=True)
        (proj / "analysis/eis/docs/results/nyquist.md").write_text("---\nfigure: nyquist\nrun: 20261205-120000\ncited: true\n---\n\nMain Nyquist claim.\n")
        (proj / "analysis/eis/docs/results/explore.md").write_text("---\nfigure: explore\nrun: 20261205-113000\ncited: false\n---\n\nExploratory.\n")
        (proj / "analysis/eis/figures/nyquist").mkdir(parents=True)
        (proj / "analysis/eis/figures/nyquist/nyquist.png").write_bytes(b"PNG")
        (proj / "analysis/eis/provenance.html").write_text("<html></html>")
        (proj / "docs/rstack/flags.yaml").write_text("figures:\n  analysis/eis/figures/nyquist/nyquist.png:\n    status: approved\n    note: looks good\n")
        (proj / "dashboard/views").mkdir(parents=True)
        (proj / "dashboard/views/custom-view.html").write_text("<html><body>Custom</body></html>")

        (proj / "data/raw/2026-12-05").mkdir(parents=True)
        (proj / "data/raw/2026-12-05/20261205-120000_autolab-usth.cv_[s1]_cv.demo_r.[10 cycles].txt").write_text("E;I\n0;1\n1;2\n2;4\n")
        pv = preview_file(proj, "data/raw/2026-12-05/20261205-120000_autolab-usth.cv_[s1]_cv.demo_r.[10 cycles].txt")
        assert pv["header"] == ["E", "I"] and pv["n_rows"] == 3 and pv["series"]["I"] == [1.0, 2.0, 4.0], pv
        (proj / "docs/rstack").mkdir(parents=True, exist_ok=True)
        tk = proj / "docs/rstack/tasks.md"
        tk.write_text("## Phase: explore\n\n### Goal: G\n- [ ] one\n- [x] two\n")
        assert _set_task(proj, "t", "explore", "G", "one", True) == "" and "- [x] one" in tk.read_text() and "- [x] two" in tk.read_text()
        assert _set_task(proj, "t", "explore", "G", "two", False) == "" and "- [ ] two" in tk.read_text()
        assert _set_task(proj, "t", "explore", "G", "missing", True) and _set_task(proj, "t", "design", "G", "one", False)
        for name, cond in (("20260924-105207_keithley-2400.dual-sweep_[a.2]_iv.dual-sweep.txt", ""), ("20260924-103615_keithley-2400.dual-sweep_[a.1]_iv.dual-sweep_r.[example].txt", "example"),
                           ("20260924-111500_keithley-2400.dual-sweep_[a.3]_iv.dual-sweep_r.[x y]_f.[bad]_002.txt", "x y"),
                           ("061026-140302_keithley-2400.dual-sweep_[a.4]_iv.dual-sweep_r.[skim]_001.txt", "skim")):  # remarks, flags and a counter are optional; 6-digit DDMMYY supported
            m = RAW_RE.match(name)
            assert m and m[5].startswith("a.") and m[6] == "iv.dual-sweep" and (m[7] or "") == cond, (name, m and m.groups())
        assert _norm_raw_date("061026") == "20261006" and _norm_raw_date("20261205") == "20261205"
        lv = proj / "data/raw/2026-12-05/lv.txt"
        lv.write_text("LabVIEW Measurement\t\r\n***End_of_Header***\t\r\n\r\nChannels\t2\r\n***End_of_Header***\t\r\nX_Value\tU\tU1\tComment\r\n\t0.1\t5\tnote\r\n\t0.2\t6\r\n\t0.3\t7\r\n")
        pvl = preview_file(proj, "data/raw/2026-12-05/lv.txt")
        assert pvl["header"] == ["U", "U1", "Comment"] and pvl["numeric"][:2] == [True, True] and pvl["n_rows"] == 3, pvl
        assert preview_file(proj, "../etc/passwd")["error"]
        assert "No preview" in preview_file(proj, "README.md")["error"]
        assert _reveal(proj, "../outside.txt") == "path not allowed" and _reveal(proj, "missing.png") == "path not allowed"
        assert _save_metadata(proj, "s1", {"r1-c2": {"status": "ok", "flags": ["volatile"], "note": "n"}, "r1-c3": {}}) == ""
        assert "volatile" in (proj / "data/metadata/s1.yaml").read_text() and "r1-c3" not in (proj / "data/metadata/s1.yaml").read_text()
        assert _save_metadata(proj, "s1", {"../x": {}}) and _save_metadata(proj, "s1", {"r1-c1": {"status": "bad"}}) and _save_metadata(proj, "s1", [])
        out = write_dashboard(proj, proj / "dashboard/rstack.html")
        text = out.read_text()
        for expected in ("Demo Project", "nyquist.png", "approved", "Custom View", "custom-view.html", "Use EIS"):
            assert expected in text, expected
        assert str(proj.resolve()) in text
        (proj / "analysis/flat/scripts").mkdir(parents=True)  # a flat analysis is one analysis, not one per subfolder
        (proj / "analysis/grp/one/scripts").mkdir(parents=True)  # a group holds analyses
        got = {(a["id"], a["group"]) for a in _read_analyses(proj, proj / "dashboard")}
        assert got == {("eis", ""), ("flat", ""), ("grp/one", "grp")}, got
        # Report procedure <-> log <-> sample <-> raw <-> analysis graph
        rep = proj / "docs/reports/demo-q"
        (rep / "procedure").mkdir(parents=True)
        (proj / "docs/reports/samples.yaml").write_text("devices:\n  gce-pda:\n    name: PDA on GCE\n    kind: electrode\n    used_in: [demo-q]\n")
        (rep / "README.md").write_text(
            "---\nstate: analysis\nupdated: 2026-12-05\n---\n# Demo Question\n\n"
            "## Objective\nTest linkage to `analysis/eis/`.\n\n"
            "## Hypotheses\n\n"
            "| id | hypothesis | what would refute it | status |\n"
            "|---|---|---|---|\n"
            "| H1 | Protonic conduction dominates | Invariant `V_th` under `D2O` | frozen |\n"
            "| | | | |\n"
        )
        (rep / "samples.yaml").write_text("procedure_ref: ./procedure/main-sop.md\nremarks:\n  cv_characterization:\n    pattern: r.[<rate>]\n    analysis: analysis/eis/\n")
        (rep / "procedure/main-sop.md").write_text("# Procedure: Main SOP\n\n## E1: Calibration\nRun `cv.calibration` on `gce-pda`.\n\n## E2: Measurement\nRecord `cv.characterization` into `data/raw/2026-12-05/`.\n")
        (rep / "log.md").write_text("# Bench Log (2026-12-05)\n\n## Session: 2026-12-05 — Main run\n- Deviations from frozen SOP (`main-sop.md`): ran 15 cycles on `gce-pda`.\n- Raw data: `data/raw/2026-12-05/`.\n")
        rep_data = collect(proj, proj / "dashboard/rstack.html")
        assert any(r["device_id"] == "gce-pda" and r["kind"] == "electrode" and r["used_in"] == ["demo-q"] for r in rep_data["device_registry"]), rep_data["device_registry"]
        r0 = rep_data["reports"][0]
        assert rep_data["aim"] == "Measure proton transport in PDA junctions.", rep_data["aim"]
        assert r0["objective"] == "Test linkage to analysis/eis/.", r0["objective"]
        assert r0["hypotheses"] == [{"id": "H1", "hypothesis": "Protonic conduction dominates", "refutes": "Invariant V_th under D2O", "status": "frozen"}], r0["hypotheses"]
        # Table with Evidence column and no id column must not misclassify Evidence as id
        ev_hyps = _extract_report_hypotheses("## Hypotheses\n\n| Hypothesis | Evidence | Status |\n|---|---|---|\n| Protonic | EIS fit | supported |\n")
        assert ev_hyps == [{"id": "", "hypothesis": "Protonic", "refutes": "", "status": "supported"}], ev_hyps
        assert set(rep_data["resources"]) == set(ALL_RES_SECTIONS), rep_data["resources"]
        assert len(r0["procedures"]) == 1 and len(r0["procedures"][0]["steps"]) == 2, r0["procedures"]
        assert len(r0["log_entries"]) == 1 and r0["log_entries"][0]["has_deviation"], r0["log_entries"]
        assert r0["log_entries"][0]["procedures"][0]["rel"] == "docs/reports/demo-q/procedure/main-sop.md", r0["log_entries"]
        g_kinds = {n["kind"] for n in r0["graph"]["nodes"]}
        assert {"report", "procedure", "log", "sample", "raw", "analysis"} <= g_kinds, g_kinds
        assert any(e["from"].startswith("proc:") and e["to"].startswith("log:") and e["kind"] == "deviation" for e in r0["graph"]["edges"]), r0["graph"]["edges"]
        # Front matter: declared links are explicit, an unavailable instrument in a planned procedure is a conflict
        (proj / "docs/reports/resources.yaml").write_text(
            "instruments:\n  - {id: keithley, name: Keithley 2400, status: unavailable, location: old lab, checked: 2026-12-01}\n  - {id: ps-1, name: Potentiostat, status: active, location: lab B, checked: 2026-12-01}\n"
            "materials:\n  - {id: wafer, name: Si/SiO2, status: active, checked: 2026-12-01}\n"
            "chemicals:\n  - {id: da, name: Dopamine, kind: raw, status: active, expires: 2027-01-01}\n"
            "substrates:\n  - {id: gce, name: Glassy carbon, status: active}\n"
            "techniques:\n  - {id: cv, name: Cyclic voltammetry, tier: cheap, instrument: ps-1}\n"
            "safety:\n  - PPE required\n"
        )
        (rep / "procedure/main-sop.md").write_text("---\nkind: procedure\nreport: demo-q\nprocedure_id: main-sop\nstatus: planned\ninstrument_ids: [keithley, ps-1, ghost]\ndevice_ids: [gce-pda]\n---\n" + (rep / "procedure/main-sop.md").read_text())
        rep_full = collect(proj, proj / "dashboard/rstack.html")
        assert len(rep_full["resources"]["instruments"]) == 2
        assert rep_full["resources"]["instruments"][0]["checked"] == "2026-12-01", rep_full["resources"]["instruments"]
        assert rep_full["resources"]["safety"] == ["PPE required"]
        g = rep_full["reports"][0]["graph"]
        ins = {n["label"]: n["status"] for n in g["nodes"] if n["kind"] == "instrument"}
        assert ins == {"keithley": "unavailable", "ps-1": "active", "ghost": "unknown"}, ins
        by = {(e["to"], e["kind"]): e["src"] for e in g["edges"] if e["from"].startswith("proc:")}
        assert by[("inst:keithley", "conflict")] == "explicit" and by[("inst:ps-1", "uses")] == "explicit", by
        assert by[("sample:gce-pda", "uses")] == "explicit" and g["explicit"] >= 4, (by, g["explicit"])
        assert any(e["src"] == "inferred" for e in g["edges"]) and not any("src" not in e for e in g["edges"]), g["edges"]
        (rep / "log.md").write_text("---\nkind: log\nreport: demo-q\nprocedure_ids: [main-sop]\ninstrument_ids: [only-in-log]\ndevice_ids: [gce-pda]\n---\n" + (rep / "log.md").read_text())
        g = collect(proj, proj / "dashboard/rstack.html")["reports"][0]["graph"]
        assert any(e["from"] == "report" and e["to"] == "inst:only-in-log" and e["src"] == "explicit" for e in g["edges"]), g["edges"]
        assert not any(n["kind"] == "instrument" and not any(e["to"] == n["id"] for e in g["edges"]) for n in g["nodes"]), "orphan instrument node"
        demo = write_dashboard(proj, proj / "dashboard/demo.html", "../").read_text()
        assert str(proj.resolve()) not in demo and DEMO_ROOT in demo and '"demo": {"home": "../"}' in demo

        # Overview high-signal sections: inputs, brainstorm shortlist, backlog goals, pending decisions, open TODOs
        (proj / "docs/inputs").mkdir(parents=True, exist_ok=True)
        (proj / "docs/inputs/.hidden.md").write_text("---\nconfirmed: no\n---\n# Ignored\n")
        (proj / "docs/inputs/2026-12-10_brainstorm_extension.md").write_text(
            "---\ncreated: 2026-12-10\nkind: brainstorm\ntopic: proton-kie\nreport: none\nconfirmed: no\n---\n"
            "# Brainstorm: Extension Ideas\n\nPrimary communication is done; extension tests proton transport.\n\n"
            "## Shortlist\n\n"
            "1. **Humidity sweep (`H2O` vs `D2O`)**\n"
            "   - *First experiment:* Measure 3 junctions under dry `N2` then `D2O`.\n"
            "   - *Killed if:* `V_th` is invariant.\n"
            "2. **Symmetric `ITO/PDA/ITO`**\n"
            "   - *First experiment:* Deposit top ITO at partner lab.\n"
        )
        (proj / "docs/inputs/2026-12-11_result-thought_confirmed.md").write_text(
            "---\ncreated: 2026-12-11\nkind: result-thought\ntopic: h1\nreport: demo-q\nconfirmed: user\n---\n"
            "# H1 Confirmed\n\nYes, supported.\n"
        )
        (proj / "docs/rstack/tasks.md").write_text(
            "## Phase: design\n\n### Goal: Active setup\n- [ ] Active task\n\n"
            "## Phase: analysis\n\n### Goal: Backlog / Extension ideas\n- [ ] Cross-phase backlog task\n"
        )
        (proj / "docs/rstack/decisions.tsv").write_text(
            "ts\tphase\tdecision\twhy\tevidence\tresult\n"
            "2026-12-01\tdesign\tOld docx\tDraft\tmanuscript.docx\tdocx renders; not opened in Word\n"
            "2026-12-02\tdesign\tAccepted fig\tChecked\tfig1\tverified, ticked\n"
            "2026-12-03\tdesign\tPending open\tNeeds ok\tlog\topen\n"
            "2026-12-04\tanalysis\tRoutine check\tDiagnostic check\tanalysis/eis/scripts/check/fit_check.py\topen\n"
            "2026-12-04\tdesign\tPending tick\tReview\tfig2\truns verified; not yet ticked\n"
            "2026-12-04\tanalysis\tExploratory run\tCheck trend\tanalysis/eis/figures/explore\tverified; not yet ticked\n"
            "2026-12-05\tanalysis\tRaw intake gate\tSeal batch\tdata/raw/2026-12-05\tawaiting user approval\n"
            "2026-12-05\tanalysis\tAwaiting ok\tManuscript figure\tanalysis/eis/docs/results/nyquist.md (cited: true)\tawaiting user ok\n"
            "2026-12-06\tanalysis\tPending todo\tGap\tlog\textraction is TODO: unknown\n"
        )
        (proj / "docs/reports/resources.yaml").write_text(
            "instruments:\n  - id: keithley-2400\n    software: \"TODO: unknown\"\n"
            "safety:\n  - \"TODO: unknown\"\n"
        )
        (proj / "docs/reports/samples.yaml").write_text(
            "devices:\n  gce-pda:\n    name: PDA on GCE\n    thickness: \"TODO: unknown\"\n"
        )
        (rep / "README.md").write_text("---\nstate: analysis\nupdated: 2026-12-05\n---\n# Demo Question\n\n- Owner: TODO: unknown\n")
        (rep / "samples.yaml").write_text("remarks:\n  sweep:\n    notes: \"TODO: unknown\"\n")
        (rep / "procedure/main-sop.md").write_text(
            "---\nkind: procedure\n---\n# SOP\n\n- Plasma parameters: `TODO: unknown`\n"
        )
        (rep / "log.md").write_text("# Log\n\n| `TODO: unknown` | pending |\n")
        closed_rep = proj / "docs/reports/closed-q"
        (closed_rep / "procedure").mkdir(parents=True)
        (closed_rep / "README.md").write_text("---\nstate: closed\n---\n# Closed Report\n")
        (closed_rep / "procedure/old-sop.md").write_text("# Old SOP\n\n- Ignored `TODO: unknown`\n")
        (closed_rep / "log.md").write_text("# Old Log\n\n- Ignored `TODO: unknown`\n")

        ov = collect(proj, proj / "dashboard/rstack.html")
        assert len(ov["inputs"]) == 2, ov["inputs"]
        unconf = [x for x in ov["inputs"] if x["unconfirmed"]]
        assert len(unconf) == 1 and unconf[0]["name"] == "2026-12-10_brainstorm_extension.md" and unconf[0]["confirmed"] == "no", unconf
        assert unconf[0]["report"] == "" and len(unconf[0]["shortlist"]) == 2, unconf[0]
        assert "Humidity sweep" in unconf[0]["shortlist"][0]["title"] and "Killed if:" in unconf[0]["shortlist"][0]["detail"], unconf[0]["shortlist"]
        assert "docs/inputs/2026-12-10_brainstorm_extension.md" in ov["extra_docs"]
        assert "docs/reports/resources.yaml" in ov["extra_docs"]
        assert "docs/reports/samples.yaml" in ov["extra_docs"]
        assert "docs/reports/demo-q/samples.yaml" in ov["extra_docs"]
        assert "docs/inputs/2026-12-10_brainstorm_extension.md" not in ov["report_docs"]

        assert [r["key"] for r in ov["unticked_runs"]] == ["eis|nyquist|20261205-120000"], ov["unticked_runs"]

        pending_decs = [ov["decisions"][i]["decision"] for i in ov["pending_decisions"]]
        assert pending_decs == ["Pending todo", "Awaiting ok", "Raw intake gate", "Pending open"], pending_decs
        assert len(ov["backlog"]["brainstorms"]) == 1 and len(ov["backlog"]["goals"]) == 1
        assert ov["backlog"]["goals"][0]["phase"] == "analysis" and ov["backlog"]["goals"][0]["items"][0]["text"] == "Cross-phase backlog task"

        todo_rels = {x["rel"]: x for x in ov["open_todos"]}
        assert set(todo_rels) == {
            "docs/reports/resources.yaml",
            "docs/reports/samples.yaml",
            "docs/reports/demo-q/README.md",
            "docs/reports/demo-q/samples.yaml",
            "docs/reports/demo-q/procedure/main-sop.md",
            "docs/reports/demo-q/log.md",
        }, todo_rels
        assert todo_rels["docs/reports/resources.yaml"]["excerpts"][0]["text"] == "keithley-2400 · software: TODO: unknown"
        assert todo_rels["docs/reports/resources.yaml"]["excerpts"][1]["text"] == "safety: TODO: unknown"
        assert todo_rels["docs/reports/samples.yaml"]["excerpts"][0]["text"] == "gce-pda · thickness: TODO: unknown"
        assert todo_rels["docs/reports/demo-q/samples.yaml"]["excerpts"][0]["text"] == "sweep · notes: TODO: unknown"
        assert "TODO: unknown" in todo_rels["docs/reports/demo-q/procedure/main-sop.md"]["excerpts"][0]["text"]
        assert "`" not in todo_rels["docs/reports/demo-q/procedure/main-sop.md"]["excerpts"][0]["text"]

        ov_html = write_dashboard(proj, proj / "dashboard/rstack-ov.html").read_text()
        for expected in (
            "Review in Tasks → Needs You",
            "Verified runs awaiting approval",
            "Active Tasks",
            "Extension Backlog",
            "Devices & Conditions",
            "Provenance",
            "pending_decisions",
            "open_todos",
            "unticked_runs",
            "docs/reports/samples.yaml",
            "demo-q/README.md",
            '"aim":',
            '"resources":',
        ):
            assert expected in ov_html, expected

        # Resolving TODOs and ticking run removes them from collect()
        (proj / "docs/reports/resources.yaml").write_text("instruments:\n  - id: keithley-2400\n    software: LabVIEW\n")
        (proj / "docs/reports/samples.yaml").write_text("devices:\n  gce-pda:\n    name: PDA on GCE\n    thickness: 12 nm\n")
        (rep / "README.md").write_text("---\nstate: analysis\nupdated: 2026-12-05\n---\n# Demo Question\n\n- Owner: Tai\n")
        (rep / "samples.yaml").write_text("remarks:\n  sweep:\n    notes: done\n")
        (rep / "procedure/main-sop.md").write_text("---\nkind: procedure\n---\n# SOP\n\n- Plasma parameters: 30 W\n")
        (rep / "log.md").write_text("# Log\n\n| 30 W | ok |\n")
        (proj / ".rstack/provenance/eis_nyquist/20261205-120000/run.yaml").write_text(
            "run_id: 20261205-120000\nanalysis: eis\nfigure: nyquist\nstage: main\nstatus: verified\nstarted: '2026-12-05T12:00:00'\napproved_by_user: '2026-12-05T13:00:00'\n"
        )
        ov_resolved = collect(proj, proj / "dashboard/rstack.html")
        assert ov_resolved["open_todos"] == [], ov_resolved["open_todos"]
        assert ov_resolved["unticked_runs"] == [], ov_resolved["unticked_runs"]

        # Writing tab & Overview Manuscripts strip: venue-agnostic piece + legacy folder
        wr_vp = proj / "docs/writing/volatile-pda-comm"
        (wr_vp / "submission-crate").mkdir(parents=True)
        (wr_vp / "media").mkdir(parents=True)
        (wr_vp / "submission-crate/ro-crate-metadata.json").write_text("{}")
        (wr_vp / "media/sources.lock.yaml").write_text("sources: {}\n")
        (wr_vp / "submissions.yaml").write_text(
            "schema_version: '1.0'\n"
            "piece: volatile-pda-comm\n"
            "title: Volatile Protonic PDA Communication\n"
            "article_type: Communication\n"
            "status: major-revision\n"
            "current_venue: J. Am. Chem. Soc.\n"
            "rounds:\n"
            "  - venue: J. Am. Chem. Soc.\n"
            "    manuscript_id: ja-2026-00001\n"
            "    submitted: 2026-06-01\n"
            "    decision_date: 2026-07-15\n"
            "    outcome: major-revision\n"
            "    crate: submission-crate/\n"
            "    notes: Two referees requested stability control\n"
        )
        wr_ctl = proj / "docs/rstack/writing/volatile-pda-comm"
        wr_ctl.mkdir(parents=True)
        (wr_ctl / "target.md").write_text(
            "---\n"
            "piece: volatile-pda-comm\n"
            "kind: paper\n"
            "report: demo-q\n"
            "venue: J. Am. Chem. Soc.\n"
            "article_type: Communication\n"
            "key_message: Protonic switching in volatile PDA.\n"
            "stage: package\n"
            "report_approved: 2026-05-01\n"
            "critique_passed: 2026-05-20\n"
            "reconciled: 2026-05-25\n"
            "---\n# Target\n"
        )
        (wr_ctl / "findings.tsv").write_text(
            "id\tround\tmode\tseverity\tlocation\tfinding\tstatus\treason\n"
            "F001\t1\tevidence\tblocks\tsec1.qmd:10\tCheck baseline\tfixed\t\n"
            "F002\t1\treader\tnote\tsec2.qmd:5\tClarify unit\topen\t\n"
        )
        wr_leg = proj / "docs/writing/jacs_legacy-demo"
        (wr_leg / "publication").mkdir(parents=True)
        (wr_leg / "publication/publication.yaml").write_text(
            "target:\n  journal_name: JACS\n  title: Legacy PDA Draft\n  article_type: Article\n"
            "lifecycle:\n  state: drafting\n"
        )
        (proj / "docs/writing/broken_yaml").mkdir(parents=True)
        (proj / "docs/writing/broken_yaml/submissions.yaml").write_text(":::bad: [\n")
        (proj / "docs/writing/broken_yaml/paper.yaml").write_text("status: preparing\n")

        ov_wr = collect(proj, proj / "dashboard/rstack.html")
        assert ov_wr["artifacts"]["papers"] == 0, ov_wr["artifacts"]
        by_folder = {w["folder"]: w for w in ov_wr["writing"]}
        assert set(by_folder) == {"broken_yaml", "jacs_legacy-demo", "volatile-pda-comm"}, by_folder
        vp = by_folder["volatile-pda-comm"]
        assert not vp["legacy_folder"] and vp["piece"] == "volatile-pda-comm" and vp["status"] == "major-revision", vp
        assert vp["report"] == "demo-q" and vp["has_crate"] and vp["has_sources_lock"], vp
        assert vp["gates"]["report_approved"] == "2026-05-01" and vp["gates"]["critique_passed"] == "2026-05-20" and vp["gates"]["reconcile_passed"] == "2026-05-25", vp["gates"]
        assert vp["findings"] == {"open": 1, "blocks": 0, "fixed": 1, "rejected": 0}, vp["findings"]
        assert len(vp["rounds"]) == 1 and vp["rounds"][0]["submitted"] == "2026-06-01" and vp["rounds"][0]["decision_date"] == "2026-07-15", vp["rounds"]
        assert "docs/writing/volatile-pda-comm/submissions.yaml" in ov_wr["extra_docs"]
        assert "docs/rstack/writing/volatile-pda-comm/target.md" in ov_wr["extra_docs"]
        leg = by_folder["jacs_legacy-demo"]
        assert leg["legacy_folder"] is True and leg["current_venue"] == "JACS" and leg["title"] == "Legacy PDA Draft" and leg["status"] == "drafting", leg
        assert by_folder["broken_yaml"]["legacy_folder"] is True and by_folder["broken_yaml"]["status"] == "preparing", by_folder["broken_yaml"]

        wr_html = write_dashboard(proj, proj / "dashboard/rstack-wr.html").read_text()
        for expected in (
            'prop("pen","Manuscripts"',
            'item("writing:","pen","Writing"',
            "function vWriting()",
            "Volatile Protonic PDA Communication",
            "ja-2026-00001",
            "jacs_legacy-demo",
            "legacy folder",
            "reconcile-passed",
        ):
            assert expected in wr_html, expected

        # Per-procedure badges, objective, inputs.yaml -> analysis linking, results linking, lane 5, and legacy fundamental/note.md
        raw_rec = next(f for r in _read_raw(proj) if r["date"] == "2026-12-05" for f in r["files"] if f["n"].startswith("20261205-120000_"))
        assert raw_rec["inst"] == "autolab-usth", raw_rec
        (proj / "data/raw/2026-12-05/20261205-120100_autolab-usth.cv_[gce-pda]_cv.demo.txt").write_text("E;I\n0;1\n")
        (proj / "analysis/flat/inputs.yaml").write_text(
            "inputs:\n  - path: data/raw/2026-12-05/20261205-120100_autolab-usth.cv_[gce-pda]_cv.demo.txt\n"
        )
        ana_flat = next(a for a in _read_analyses(proj, proj / "dashboard") if a["id"] == "flat")
        assert ana_flat["raw_dates"] == ["2026-12-05"] and ana_flat["samples"] == ["gce-pda"], ana_flat
        (proj / "docs/reports/resources.yaml").write_text(
            "instruments:\n"
            "  - {id: autolab-usth, name: Autolab PGSTAT, status: active, location: lab A, checked: 2026-12-01}\n"
            "  - {id: keithley-2400, name: Keithley 2400, status: active, location: lab B, checked: 2026-12-01}\n"
            "chemicals:\n"
            "  - {id: dopamine-hcl, name: Dopamine hydrochloride, kind: raw, status: active}\n"
            "  - {id: stock-pb-ph71, name: 'pH 7.1 Phosphate Buffer (0.1 M)', kind: stock, status: active}\n"
        )
        (rep / "procedure/main-sop.md").write_text(
            "---\nkind: procedure\nprocedure_id: explicit-sop\nstatus: active\n"
            "instrument_ids: [keithley-2400]\nchemical_ids: [dopamine-hcl]\ndevice_ids: [gce-pda]\n---\n"
            "# Explicit SOP\n\n### 1. Objective and scope\n- **Objective:** Explicit SOP objective.\n- **Scope:** Demo scope.\n"
        )
        (rep / "procedure/inferred-sop.md").write_text(
            "# Inferred SOP\n\nMeasure Dopamine hydrochloride in pH 7.1 Phosphate Buffer using `data/raw/2026-12-05/`.\n"
        )
        (rep / "log.md").write_text(
            "---\nkind: log\nprocedure_ids: [inferred-sop]\ninstrument_ids: [autolab-usth, only-in-log]\n---\n"
            "# Log\n\n## Session: 2026-12-05\n- Raw data: `data/raw/2026-12-05/` on `gce-pda`.\n"
        )
        (rep / "results").mkdir(parents=True, exist_ok=True)
        (rep / "results/01-inferred.md").write_text("# Result 1\n\nSummary for `data/raw/2026-12-05/`.\n")
        (rep / "results/02-explicit.md").write_text("# Result 2\n\nSummary for `main-sop.md`.\n")
        (rep / "fundamental").mkdir(parents=True, exist_ok=True)
        (rep / "fundamental/note.md").write_text("# Fundamental Notes\n\nLegacy note content.\n")

        enr = collect(proj, proj / "dashboard/rstack.html")
        assert "docs/reports/demo-q/fundamental/note.md" in enr["report_docs"]
        enr_r0 = next(r for r in enr["reports"] if r["name"] == "demo-q")
        procs_by_slug = {p["slug"]: p for p in enr_r0["procedures"]}
        p_exp = procs_by_slug["main-sop"]
        p_inf = procs_by_slug["inferred-sop"]
        assert p_exp["procedure_id"] == "explicit-sop" and p_exp["status"] == "active", p_exp
        assert p_exp["objective"] == "Explicit SOP objective.", p_exp["objective"]
        assert [i["id"] for i in p_exp["instruments"]] == ["keithley-2400"] and p_exp["instruments"][0]["src"] == "explicit", p_exp["instruments"]
        assert [c["id"] for c in p_exp["chemicals"]] == ["dopamine-hcl"] and p_exp["chemicals"][0]["src"] == "explicit", p_exp["chemicals"]
        assert p_exp["results"] == ["docs/reports/demo-q/results/02-explicit.md"], p_exp["results"]

        assert p_inf["procedure_id"] == "inferred-sop" and p_inf["objective"] == "Measure Dopamine hydrochloride in pH 7.1 Phosphate Buffer using data/raw/2026-12-05/.", p_inf
        assert [i["id"] for i in p_inf["instruments"]] == ["autolab-usth"] and p_inf["instruments"][0]["src"] == "inferred", p_inf["instruments"]
        assert {c["id"] for c in p_inf["chemicals"]} == {"dopamine-hcl", "stock-pb-ph71"} and all(c["src"] == "inferred" for c in p_inf["chemicals"]), p_inf["chemicals"]
        assert "flat" in p_inf["analyses"], p_inf["analyses"]
        assert p_inf["results"] == ["docs/reports/demo-q/results/01-inferred.md"], p_inf["results"]

        enr_g = enr_r0["graph"]
        rep_node = next(n for n in enr_g["nodes"] if n["id"] == "report")
        assert [i["id"] for i in rep_node["instruments"]] == ["only-in-log"], rep_node["instruments"]
        inf_node = next(n for n in enr_g["nodes"] if n["id"] == p_inf["id"])
        assert inf_node["instruments"] == p_inf["instruments"], inf_node
        res_nodes = [n for n in enr_g["nodes"] if n["kind"] == "result"]
        assert len(res_nodes) == 2 and all(n["lane"] == 5 for n in res_nodes), res_nodes
        assert any(e["from"] == "raw:2026-12-05" and e["to"] == "analysis:flat" and e["kind"] == "analyzes" for e in enr_g["edges"]), enr_g["edges"]
        enr_html = write_dashboard(proj, proj / "dashboard/rstack-enr.html").read_text()

        # Batch matrix, inline crossbar + plot panel, right-side Tasks & Needs drawer, 1180px responsive rules
        assert enr["batch_matrices"] == [], enr["batch_matrices"]
        (proj / "data/raw/2026-12-01").mkdir(parents=True, exist_ok=True)
        (proj / "data/raw/2026-12-01/.intake.log").write_text("sealed\n")
        (proj / "data/raw/2026-12-01/20261201-133500_inst-a.cv_[film.s16-sub.2]_cv.dep.txt").write_text(
            "Potential applied (V);Time (s);Channel.Current (A)\n0.0;0.1;1e-7\n0.5;0.2;2e-7\n"
        )
        (proj / "data/raw/2026-12-01/20261201-134000_smu-1.dual-sweep_[top-film.s16-sub.2_r2-c3]_iv.sweep_r.[skim]_001.txt").write_text(
            "LabVIEW Measurement\n***End_of_Header***\nX_Value\tUntitled\tUntitled 1\tUntitled 2\tComment\n"
            "\t0.00\t1e-9\t0\tVoltage list: 0.00;1.00;0.00\n\t1.00\t1e-6\t1\n"
        )
        (proj / "docs/reports/samples.yaml").write_text(
            "devices:\n"
            "  film.s16-sub.2:\n    kind: device\n    name: Film s16\n    used_in: [demo-q]\n"
            "  top-film.s16-sub.2:\n    kind: device\n    parent: film.s16-sub.2\n    crossbar: {rows: 6, cols: 6}\n    used_in: [demo-q]\n"
        )
        (rep / "samples.yaml").write_text(
            "report: demo-q\n"
            "conditions:\n"
            "  C0_anchor:\n"
            "    devices: [film.s16-sub.2, top-film.s16-sub.2]\n"
            "    pretreatment: plasma\n"
            "    deposition: 10 cycles\n"
            "    treatment: '+0.25 V, 60 s'\n"
            "    batches: ['B1 (2026-12-01)']\n"
            "  C2_120s:\n"
            "    devices: []\n"
            "    planned_devices: [film.s24-sub.2, film.s26-sub.2]\n"
            "    pretreatment: plasma\n"
            "    batches: ['B3 (planned)', 'B4 x2 s2s (planned)']\n"
        )
        bm_data = collect(proj, proj / "dashboard/rstack.html")
        assert len(bm_data["batch_matrices"]) == 1, bm_data["batch_matrices"]
        bm0 = bm_data["batch_matrices"][0]
        assert [b["id"] for b in bm0["batches"]] == ["B1", "B3", "B4"], bm0["batches"]
        c0_pill = bm0["conditions"][0]["cells"]["B1"][0]
        assert c0_pill["pill_id"] == "s16" and c0_pill["sealed"] is True and c0_pill["status"] == "sealed", c0_pill
        c2_b4 = bm0["conditions"][1]["cells"]["B4"]
        assert [x["pill_id"] for x in c2_b4] == ["s24", "s26"] and all(x["planned"] for x in c2_b4), c2_b4
        bm_dev = next(d for d in bm_data["devices"] if d["id"] == "s16-sub.2")
        assert bm_dev["sealed"] is True and bm_dev["has_crossbar"] is True, bm_dev
        bm_html = write_dashboard(proj, proj / "dashboard/rstack-bm.html").read_text()
        for expected in (
            "function batchMatrixHTML",
            "function crossbarWorkbenchHTML",
            "function activeCrossbarId",
            "function rightPlotHTML",
            "function resolveRightTab",
            'id="xbPlot"',
            'id="rbackdrop"',
            'data-rtab="',
            'data-pin',
            "@media (max-width:1180px)",
            '"batch_matrices":',
            '"pill_id": "s16"',
        ):
            assert expected in bm_html, expected

        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import check_view
        assert not check_view.core_problems(ov_html), check_view.core_problems(ov_html)
        assert not check_view.core_problems(wr_html), check_view.core_problems(wr_html)
        assert not check_view.core_problems(enr_html), check_view.core_problems(enr_html)
        assert not check_view.core_problems(bm_html), check_view.core_problems(bm_html)
        ov_errs = []
        for hdr, body in check_view._parse_tokens(check_view._strip_non_css(bm_html)[0])[2]:
            if any(tok in hdr for tok in (".ov-", ".tabs", ".tab", ".idea-", ".res-", ".wr-", ".bm-", ".xb-", ".rdrawer-", ".rb-", ".tbadge", ".rbackdrop")):
                check_view._check_decls(check_view._split_decls(body), hdr, ov_errs)
        assert not ov_errs, ov_errs

        # Schema-driven All-Samples Matrix when docs/reports/samples.csv exists (with 6-digit DDMMYY raw files)
        (proj / "data/raw/2026-10-05").mkdir(parents=True, exist_ok=True)
        (proj / "data/raw/2026-10-06").mkdir(parents=True, exist_ok=True)
        (proj / "data/raw/2026-10-05/20261005-142100_inst-a.cv_[film.s13-sub.2]_cv.dep_r.[5cycles].txt").write_text(
            "Potential applied (V);Time (s);Channel.Current (A);Scan\n0;0;1e-7;1\n0.5;5;2e-7;10\n"
        )
        (proj / "data/raw/2026-10-05/20261005-151800_inst-a.ca_[film.s13-sub.2]_ca.treat_r.[0.25V-60s].txt").write_text(
            "Time (s);Channel.Potential (V);Channel.Current (A)\n0;0.25;1e-6\n60;0.25;1e-6\n"
        )
        (proj / "data/raw/2026-10-06/061026-140302_smu-1.dual-sweep_[top-film.s13-sub.2_r1-c1]_iv.sweep_r.[skim]_001.txt").write_text(
            "LabVIEW Measurement\n***End_of_Header***\nX_Value\tU\tI\n\t0\t1e-9\n\t1\t1e-6\n"
        )
        (proj / "data/raw/2026-05-12").mkdir(parents=True, exist_ok=True)
        (proj / "data/raw/2026-05-12/20260512-100000_smu-1.dual-sweep_[ctrl.c1-sub.1_r1-c1]_iv.sweep.txt").write_text(
            "LabVIEW Measurement\n***End_of_Header***\nX_Value\tU\tI\n\t0\t1e-9\n"
        )
        (proj / "docs/reports/samples.yaml").write_text(
            "matrix:\n"
            "  id_col: sample\n"
            "  batch_col: made\n"
            "  row_cols: [ca, cycles]\n"
            "  primary_studies: [iv.]\n"
            "  fabrication_studies: [cv.dep, ca.treat]\n"
            "  study_extractors:\n"
            "    cycles: {study: cv.dep, column: Scan, agg: sum_max, format: '{val} cycles'}\n"
            "    ca: {study: ca.treat, column: 'Channel.Potential (V)', time_column: 'Time (s)', agg: median_duration, format: '+{val:.2f} V, {dur} s'}\n"
            "  value_formats:\n"
            "    ca: {'\\+?([\\d.]+)V-(\\d+)s': '+{0} V, {1} s'}\n"
            "    cycles: {'(\\d+)': '{0} cycles'}\n"
            "devices:\n"
            "  film.s13-sub.2:\n    kind: device\n    name: Film s13\n"
            "  top-film.s13-sub.2:\n    kind: device\n    parent: film.s13-sub.2\n    crossbar: {rows: 6, cols: 6}\n"
        )
        (proj / "docs/reports/samples.csv").write_text(
            "sample,pretreatment,top_electrode,cycles,ca,made,note\n"
            "s7,none,Au,5,0.25V-60s,2026-08-10,no sweep yet\n"
            "s13,none,Au,,,,\n"
        )
        all_data = collect(proj, proj / "dashboard/rstack.html")
        assert len(all_data["batch_matrices"]) == 1 and all_data["batch_matrices"][0]["kind"] == "all-samples", all_data["batch_matrices"]
        all_pills = {p["id"]: p for c in all_data["batch_matrices"][0]["conditions"] for ps in c["cells"].values() for p in ps}
        assert all_pills["s13"]["status"] == "measured" and all_pills["s13"]["device_key"] == "s13-sub.2", all_pills["s13"]
        assert all_pills["s7"]["status"] == "made" and all_pills["s24"]["status"] == "planned"
        assert any(d["id"] == "c1-sub.1" for d in all_data["devices"])
        all_html = write_dashboard(proj, proj / "dashboard/rstack-all.html").read_text()
        for expected in (
            "function sampleCardHTML",
            "All Samples Matrix",
            "DEVST.selectedSample",
            ".bm-pill.is-measured",
            ".bm-pill.is-made",
            '"kind": "all-samples"',
            '"s13-sub.2"',
        ):
            assert expected in all_html, expected
        assert not check_view.core_problems(all_html), check_view.core_problems(all_html)
        err_c = _save_metadata(
            proj,
            "s13-sub.2",
            conditions={"r1-c1 | iv.sweep": {"verdict": "reference", "flags": ["sub-threshold"], "note": "screen"}},
            files={"061026-140302_smu-1.dual-sweep_[top-film.s13-sub.2_r1-c1]_iv.sweep_r.[skim]_001.txt": {"verdict": "discard", "flags": ["noisy"]}},
        )
        assert not err_c, err_c
        cur_cov = collect(proj, proj / "dashboard/rstack-cur.html")
        assert cur_cov["dev_cur"]["s13-sub.2"]["conditions"]["r1-c1 | iv.sweep"]["verdict"] == "reference"
        assert "061026-140302_smu-1.dual-sweep_[top-film.s13-sub.2_r1-c1]_iv.sweep_r.[skim]_001.txt" in cur_cov["dev_cur"]["s13-sub.2"]["files"]
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    else:
        ap = argparse.ArgumentParser(description="Generate (and optionally serve) a read-only rstack Project Dashboard.")
        ap.add_argument("project", help="Project root directory")
        ap.add_argument("--out", help="Output HTML file (default: <project>/dashboard/rstack.html)")
        ap.add_argument("--serve", action="store_true", help="Serve project over HTTP so flags save live to docs/rstack/flags.yaml")
        ap.add_argument("--port", type=int, default=8785, help="Port for --serve (default: 8785)")
        ap.add_argument("--open", action="store_true", help="Open dashboard in default browser")
        ap.add_argument("--idle", type=float, default=0, metavar="MIN", help="With --serve: stop after MIN minutes without a request (default 0 = run until stopped)")
        ap.add_argument("--demo", nargs="?", const="", metavar="HOME_URL", help="Mark the page as a demo on example data and hide the absolute project path; HOME_URL adds a link back")
        args = ap.parse_args()
        proj = Path(args.project).resolve()
        out_file = Path(args.out).resolve() if args.out else proj / "dashboard/rstack.html"
        write_dashboard(proj, out_file, args.demo)
        print(f"wrote {out_file}")
        if args.serve:
            serve_dashboard(proj, out_file, args.port, args.open, args.idle)
        elif args.open:
            webbrowser.open(out_file.as_uri())

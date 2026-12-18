#!/usr/bin/env python3
"""Read the device data of a project: file-name parser, crossbar junctions, previews, junction metadata.

A library for rstack_dashboard.py (the Devices view). It has no interface of its own.
Reads (never modifies) <PROJECT_DIR>/data/raw/YYYY-MM-DD/ and <PROJECT_DIR>/data/metadata/*.yaml.
save_device_metadata() is the only writer: it writes <PROJECT_DIR>/data/metadata/<device>.yaml.

Usage: device_browser.py --selftest
"""
import csv
import json
import math
import re
import sys
import tempfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None

DATE_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FNAME_RE = re.compile(
    r"^(?P<date>\d{6}|\d{8})-(?P<time>\d{6})_"
    r"(?P<inst>[a-z0-9-]+(?:\.[a-z0-9-]+)?)_"
    r"\[(?P<device>[^\]]+)\]_"
    r"(?P<study>[a-z0-9-]+(?:\.[a-z0-9-]+)?)"
    r"(?:_r\.\[(?P<remarks>[^\]]*)\])?"
    r"(?:_f\.\[(?P<flags>[^\]]*)\])?"
    r"(?:_(?P<idx>\d{3}))?"
    r"\.(?P<ext>[A-Za-z0-9]+)$"
)
CROSSBAR_RE = re.compile(r"^(?P<chip>.+?)_r(?P<row>\d+)-c(?P<col>\d+)$")
SERIAL_TAG_RE = re.compile(r"\.(?P<lot>[a-z]+)(?P<num>\d+)(?:-(?P<sub>[a-z0-9.]+))?$")
GENERIC_NUM_RE = re.compile(r"^(?P<lot>[a-zA-Z]+)[-_]?(?P<num>\d+)(?:[-_.].*)?$")
ARTIFACT_RE = re.compile(r"^(backup.*|.*\.tmp|~.*)$")
IGNORE_FILES = {".DS_Store", ".intake.log"}
NON_DEVICE_KINDS = frozenset({"electrode", "coupon", "benchmark", "control", "reference"})
PREVIEW_EXTS = frozenset({".txt", ".csv", ".tsv", ".dat"})
DEFAULT_JUNCTION_STATUSES = ("untested", "ok", "short", "open", "noisy", "other")
DEFAULT_CURATION_VERDICTS = ("use", "reference", "discard")
DEFAULT_CURATION_FLAGS = ("forming", "sub-threshold", "volatile", "compliance-hit", "breakdown", "noisy", "contact-lost")
_SKIP_DEV_META_KEYS = frozenset({
    "kind", "name", "parent", "crossbar", "used_in", "devices", "planned_devices", "batches", "batch", "status",
})


def _normalize_fname_date(raw_date):
    """Format 8-digit YYYYMMDD or 6-digit DDMMYY filename prefix as YYYY-MM-DD."""
    if len(raw_date) == 6:
        return f"20{raw_date[4:6]}-{raw_date[2:4]}-{raw_date[0:2]}"
    return f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"


def parse_filename(name):
    m = FNAME_RE.match(name)
    if not m:
        return None
    d = m.groupdict()
    d["iso_date"] = _normalize_fname_date(d["date"])
    cb = CROSSBAR_RE.match(d["device"])
    if cb:
        d["chip_id"] = cb.group("chip")
        d["row"] = int(cb.group("row"))
        d["col"] = int(cb.group("col"))
    else:
        d["chip_id"] = d["device"]
        d["row"] = None
        d["col"] = None
    return d


def is_real_device(chip_id, is_crossbar, samples_cfg):
    reg_devs = samples_cfg.get("devices") if isinstance(samples_cfg, dict) else None
    dev_meta = (reg_devs or {}).get(chip_id) or {}
    kind = str(dev_meta.get("kind") or "").lower()
    if kind in NON_DEVICE_KINDS:
        return False
    if kind == "device" or is_crossbar:
        return True
    if SERIAL_TAG_RE.search(chip_id) or GENERIC_NUM_RE.match(chip_id):
        return True
    return not bool(reg_devs)


def canonical_device_key(chip_id):
    m = SERIAL_TAG_RE.search(chip_id)
    if m:
        lot = f"{m.group('lot')}{m.group('num')}"
        sub = m.group("sub")
        key = f"{lot}-{sub}" if sub else lot
        return key, lot, m.group("lot"), int(m.group("num"))
    gm = GENERIC_NUM_RE.match(chip_id)
    if gm:
        series = gm.group("lot").lower()
        num = int(gm.group("num"))
        return chip_id, chip_id, series, num
    return chip_id, chip_id, chip_id[:1].lower() or "z", 0


def fmt_si_current(val):
    a = abs(val)
    if a == 0:
        return "0 A"
    if a >= 1e-3:
        return f"{val * 1e3:.3g} mA"
    if a >= 1e-6:
        return f"{val * 1e6:.3g} µA"
    if a >= 1e-9:
        return f"{val * 1e9:.3g} nA"
    return f"{val:.2e} A"


def fmt_si_voltage(val):
    if abs(val) < 1 and val != 0:
        return f"{val * 1e3:.3g} mV"
    return f"{val:.3g} V"


def summarize_voltage_sweep(vs):
    if len(vs) < 2:
        return None, None, None
    diffs = [round(vs[i + 1] - vs[i], 6) for i in range(len(vs) - 1) if abs(vs[i + 1] - vs[i]) > 1e-9]
    step = min((abs(d) for d in diffs), default=None)
    step_str = fmt_si_voltage(step) if step is not None else None

    v_min, v_max = min(vs), max(vs)
    if abs(v_min + v_max) < 1e-6 and v_max > 0:
        v_range = f"±{v_max:g} V"
    else:
        v_range = f"{v_min:g} .. {v_max:g} V"

    pts = [vs[0]]
    prev_dir = 0
    for i in range(len(vs) - 1):
        d = vs[i + 1] - vs[i]
        cur_dir = 1 if d > 1e-9 else (-1 if d < -1e-9 else 0)
        if cur_dir != 0:
            if prev_dir != 0 and cur_dir != prev_dir:
                pts.append(vs[i])
            prev_dir = cur_dir
    pts.append(vs[-1])
    clean = []
    for p in pts:
        if not clean or abs(p - clean[-1]) > 1e-6:
            clean.append(p)
    if len(clean) > 8:
        sweep_str = v_range
    else:
        fmt_pts = [f"{p:+.2f}".rstrip("0").rstrip(".") if abs(p) > 1e-6 else "0" for p in clean]
        sweep_str = " → ".join(fmt_pts) + " V"
    return sweep_str, step_str, v_range


def parse_keithley_comment(comment_str):
    sweep_str, step_str, comp_str, v_range = None, None, None, None
    if not comment_str:
        return sweep_str, step_str, comp_str, v_range
    m_v = re.search(r"Voltage list:\s*([0-9eE.+\-; ]+)", comment_str)
    if m_v:
        try:
            vs = [float(x) for x in m_v.group(1).strip().split(";") if x.strip()]
            sweep_str, step_str, v_range = summarize_voltage_sweep(vs)
        except ValueError:
            pass
    m_c = re.search(r"Compliance level:\s*([0-9eE.+\-]+)", comment_str)
    if m_c:
        try:
            comp_str = fmt_si_current(float(m_c.group(1)))
        except ValueError:
            pass
    return sweep_str, step_str, comp_str, v_range


def downsample(xs, ys, max_pts=600):
    n = len(xs)
    if n <= max_pts:
        return [round(v, 6) for v in xs], [float(f"{v:.4g}") for v in ys]
    step = (n - 1) / (max_pts - 1)
    idx = [round(i * step) for i in range(max_pts)]
    return [round(xs[i], 6) for i in idx], [float(f"{ys[i]:.4g}") for i in idx]


def _parse_float(raw, decimal="."):
    s = str(raw or "").strip()
    if not s:
        return None
    if decimal == ",":
        s = s.replace(",", ".")
    elif s.count(",") == 1 and "." not in s:
        s = s.replace(",", ".")
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def _load_rawviewer_profiles(project):
    """Load Schema v3/v4 instrument profiles from <project>/.raw-viewer/profiles/*.yaml."""
    if yaml is None:
        return []
    specs = []
    search_dirs = [Path(project) / ".raw-viewer/profiles", Path.home() / ".config/raw-viewer/profiles"]
    seen_files = set()
    for pdir in search_dirs:
        if not pdir.is_dir():
            continue
        for yp in sorted(pdir.glob("*.yaml")):
            rpath = str(yp.resolve())
            if rpath in seen_files:
                continue
            seen_files.add(rpath)
            try:
                doc = yaml.safe_load(yp.read_text(encoding="utf-8")) or {}
            except Exception:
                continue
            if not isinstance(doc, dict) or not isinstance(doc.get("variants"), dict):
                continue
            for vname, v in doc["variants"].items():
                if not isinstance(v, dict):
                    continue
                when = v.get("when") if isinstance(v.get("when"), dict) else {}
                fmt = v.get("format") if isinstance(v.get("format"), dict) else {}
                rows = v.get("rows") if isinstance(v.get("rows"), dict) else {}
                cols = v.get("columns") if isinstance(v.get("columns"), dict) else {}
                plot = v.get("plot") if isinstance(v.get("plot"), dict) else {}
                specs.append({
                    "variant": str(vname),
                    "extensions": [str(e).lower() for e in (fmt.get("extensions") or [])],
                    "filename_contains_all": [str(s) for s in (when.get("filename_contains_all") or [])],
                    "content_contains_any": [str(s) for s in (when.get("content_contains_any") or [])],
                    "delimiter": str(fmt.get("delimiter") or ""),
                    "decimal": str(fmt.get("decimal") or "."),
                    "encoding": [str(e) for e in (fmt.get("encoding") or ["utf-8"])],
                    "header_row": int(rows.get("header") or 1),
                    "data_start": int(rows.get("data_start") or 2),
                    "columns": cols,
                    "plot_x": str(plot.get("x") or ""),
                    "plot_y": [str(y) for y in (plot.get("y") or [])] if isinstance(plot.get("y"), list) else ([str(plot["y"])] if plot.get("y") else []),
                })
    return specs


def _match_profile(path, head_text, profiles):
    ext = path.suffix.lower()
    name = path.name
    for sp in profiles or ():
        if sp["extensions"] and ext not in sp["extensions"]:
            continue
        if sp["filename_contains_all"] and not all(tok in name for tok in sp["filename_contains_all"]):
            continue
        if sp["content_contains_any"] and not any(tok in head_text for tok in sp["content_contains_any"]):
            continue
        if sp["filename_contains_all"] or sp["content_contains_any"]:
            return sp
    return None


def _col_axis_label(col_spec, fallback_header):
    if not isinstance(col_spec, dict):
        return fallback_header
    lbl = str(col_spec.get("label") or "").strip()
    unit = str(col_spec.get("unit") or "").strip()
    if lbl and unit and unit != "1" and f"({unit})" not in lbl:
        return f"{lbl} ({unit})"
    return lbl or str(col_spec.get("header") or fallback_header)


def _infer_quantity(header_name):
    low = str(header_name or "").lower()
    if re.search(r"voltage|potential|\(v\)|^v$", low):
        return "voltage"
    if re.search(r"current|\(a\)|^i$", low):
        return "current"
    if re.search(r"time|\(s\)", low):
        return "time"
    if re.search(r"freq|hz", low):
        return "frequency"
    if re.search(r"z'|z''|impedance|ohm|\|z\|", low):
        return "impedance"
    return ""


def _read_lines_sample(path, encodings=("utf-8-sig", "utf-8", "windows-1252", "iso-8859-1"), limit=15000):
    for enc in encodings:
        try:
            with open(path, "r", encoding=enc, errors="strict") as f:
                lines = []
                for _ in range(limit):
                    ln = f.readline()
                    if not ln:
                        break
                    lines.append(ln.rstrip("\r\n"))
                return lines
        except UnicodeDecodeError:
            continue
        except OSError:
            return []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = []
            for _ in range(limit):
                ln = f.readline()
                if not ln:
                    break
                lines.append(ln.rstrip("\r\n"))
            return lines
    except OSError:
        return []


def _extract_preview_with_profile(lines, study, profile):
    delim = profile["delimiter"] or max((";", "\t", ","), key=lambda d: lines[0].count(d))
    hdr_idx = max(0, profile["header_row"] - 1)
    data_idx = max(hdr_idx + 1, profile["data_start"] - 1)
    if hdr_idx >= len(lines) or data_idx >= len(lines):
        return None
    headers = [c.strip() for c in lines[hdr_idx].split(delim)]
    h_idx = {h: i for i, h in enumerate(headers)}

    def _find_col(col_id):
        spec = profile["columns"].get(col_id) if isinstance(profile["columns"], dict) else None
        if isinstance(spec, dict):
            cands = [spec.get("header")] + list(spec.get("aliases") or [])
            for c in cands:
                if c and str(c) in h_idx:
                    return h_idx[str(c)], spec, str(c)
        if col_id in h_idx:
            return h_idx[col_id], {}, col_id
        return None, None, ""

    xi, xspec, xhdr = _find_col(profile["plot_x"])
    yi, yspec, yhdr = (None, None, "")
    for py in profile["plot_y"]:
        yi, yspec, yhdr = _find_col(py)
        if yi is not None:
            break
    if xi is None or yi is None:
        return None

    dec = profile["decimal"]
    xs, ys = [], []
    for l in lines[data_idx:]:
        if not l.strip():
            continue
        parts = l.split(delim)
        if len(parts) <= max(xi, yi):
            continue
        xv = _parse_float(parts[xi], dec)
        yv = _parse_float(parts[yi], dec)
        if xv is not None and yv is not None:
            xs.append(xv)
            ys.append(yv)
    if not xs:
        return None
    dxs, dys = downsample(xs, ys)
    xq = str((xspec or {}).get("quantity") or _infer_quantity(xhdr))
    yq = str((yspec or {}).get("quantity") or _infer_quantity(yhdr))
    sweep_str, step_str, v_range = (summarize_voltage_sweep(xs) if xq == "voltage" else (None, None, None))
    return {
        "kind": study.split(".")[0] if study else profile["variant"],
        "xLabel": _col_axis_label(xspec, xhdr),
        "yLabel": _col_axis_label(yspec, yhdr),
        "xQuantity": xq,
        "yQuantity": yq,
        "nPts": len(xs),
        "vRange": v_range or "",
        "sweep": sweep_str or "",
        "step": step_str or "",
        "compliance": "",
        "iMax": float(f"{max(abs(y) for y in ys):.3e}"),
        "x": dxs,
        "y": dys,
    }


def _pick_generic_xy(headers, cols_vals, study):
    varying = []
    for i, vals in enumerate(cols_vals):
        nums = [v for v in vals if v is not None]
        if len(nums) >= max(2, int(0.8 * len(vals))) and min(nums) != max(nums):
            varying.append(i)
    if len(varying) < 2:
        return None, None

    study_low = (study or "").lower()
    is_time_first = study_low.startswith(("ca.", "pulse", "t.", "retention", "endurance"))
    is_skip_col = lambda h: bool(re.fullmatch(r"(?:index|scan|n|cycle|group|step|x_value)", h.strip(), re.I))
    non_skip = [i for i in varying if not is_skip_col(headers[i])]
    pool = non_skip if len(non_skip) >= 2 else varying

    xi = None
    if is_time_first:
        xi = next((i for i in pool if re.search(r"time|\(s\)", headers[i], re.I)), None)
    if xi is None:
        xi = next((i for i in pool if re.search(r"voltage|potential|\(v\)|^v$|freq|z'", headers[i], re.I)), None)
    if xi is None:
        xi = pool[0]

    y_cands = [i for i in pool if i != xi]
    yi = next((i for i in y_cands if re.search(r"current|\(a\)|^i$|z''|impedance|intensity|abs", headers[i], re.I)), None)
    if yi is None:
        yi = y_cands[0]
    return xi, yi


_PREVIEWS = {}


def extract_preview(path, study="", profiles=None):
    """Cached per (path, mtime, size): a long-running dashboard server re-scans on every page load."""
    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size, study)
    if key not in _PREVIEWS:
        _PREVIEWS[key] = _extract_preview(path, study, profiles=profiles)
    return _PREVIEWS[key]


def _extract_preview(path, study="", profiles=None):
    if path.suffix.lower() not in PREVIEW_EXTS:
        return None
    lines = [l for l in _read_lines_sample(path) if l.strip()]
    if not lines:
        return None

    head_text = "\n".join(lines[:10])
    prof = _match_profile(path, head_text, profiles)
    if prof is not None:
        prof_lines = _read_lines_sample(path, encodings=prof["encoding"])
        prof_lines = [l for l in prof_lines if l.strip()]
        res = _extract_preview_with_profile(prof_lines or lines, study, prof)
        if res is not None:
            return res

    # LabVIEW Measurement export (strips header blocks and optional empty X_Value column)
    if lines[0].startswith("LabVIEW Measurement"):
        ends = [i for i, l in enumerate(lines[:80]) if l.startswith("***End_of_Header***")]
        if not ends or ends[-1] + 2 >= len(lines):
            return None
        grid = [l.split("\t") for l in lines[ends[-1] + 1:]]
        if len(grid) < 2:
            return None
        w = len(grid[0])
        grid = [(r + [""] * w)[:w] for r in grid]
        if all(not r[0].strip() for r in grid[1:]):
            grid = [r[1:] for r in grid]
        headers = [c.strip() or f"col{i + 1}" for i, c in enumerate(grid[0])]
        body = grid[1:]
        comment_idx = next((i for i, h in enumerate(headers) if h.lower() == "comment"), None)
        comment_str = body[0][comment_idx] if (comment_idx is not None and body and len(body[0]) > comment_idx) else ""
        sweep_str, step_str, comp_str, v_range = parse_keithley_comment(comment_str)

        cols_vals = [[_parse_float(r[i]) for r in body] for i in range(len(headers))]
        xi, yi = _pick_generic_xy(headers, cols_vals, study)
        if xi is None:
            numeric_cols = [i for i, vals in enumerate(cols_vals) if sum(v is not None for v in vals) > 0]
            if len(numeric_cols) >= 2:
                xi, yi = numeric_cols[0], numeric_cols[1]
            else:
                return None

        xs, ys = [], []
        for xv, yv in zip(cols_vals[xi], cols_vals[yi]):
            if xv is not None and yv is not None:
                xs.append(xv)
                ys.append(yv)
        if not xs:
            return None
        xq = _infer_quantity(headers[xi]) or ("voltage" if sweep_str or study.startswith("iv.") else "")
        yq = _infer_quantity(headers[yi]) or ("current" if comp_str or study.startswith("iv.") else "")
        xl = "Voltage (V)" if (xq == "voltage" and headers[xi].startswith("Untitled")) else headers[xi]
        yl = "Current (A)" if (yq == "current" and headers[yi].startswith("Untitled")) else headers[yi]
        if not sweep_str and xq == "voltage":
            sweep_str, step_str, v_range = summarize_voltage_sweep(xs)
        dxs, dys = downsample(xs, ys)
        return {
            "kind": study.split(".")[0] if study else "data",
            "xLabel": xl,
            "yLabel": yl,
            "xQuantity": xq,
            "yQuantity": yq,
            "nPts": len(xs),
            "vRange": v_range or "",
            "sweep": sweep_str or "",
            "step": step_str or "",
            "compliance": comp_str or "",
            "iMax": float(f"{max(abs(y) for y in ys):.3e}"),
            "x": dxs,
            "y": dys,
        }

    delim = max((";", "\t", ","), key=lambda d: lines[0].count(d))
    if lines[0].count(delim) == 0:
        return None
    rows = [l.split(delim) for l in lines]
    width = len(rows[0])
    has_header = any(_parse_float(c) is None for c in rows[0])
    headers = [c.strip() or f"col{i + 1}" for i, c in enumerate(rows[0])] if has_header else [f"col{i + 1}" for i in range(width)]
    body = [r for r in rows[1 if has_header else 0:] if len(r) == width]
    if not body:
        return None
    cols_vals = [[_parse_float(r[i]) for r in body] for i in range(width)]
    xi, yi = _pick_generic_xy(headers, cols_vals, study)
    if xi is None:
        return None

    xs, ys = [], []
    for xv, yv in zip(cols_vals[xi], cols_vals[yi]):
        if xv is not None and yv is not None:
            xs.append(xv)
            ys.append(yv)
    if not xs:
        return None
    xq = _infer_quantity(headers[xi])
    yq = _infer_quantity(headers[yi])
    sweep_str, step_str, v_range = (summarize_voltage_sweep(xs) if xq == "voltage" else (None, None, None))
    dxs, dys = downsample(xs, ys)
    return {
        "kind": study.split(".")[0] if study else "data",
        "xLabel": headers[xi],
        "yLabel": headers[yi],
        "xQuantity": xq,
        "yQuantity": yq,
        "nPts": len(xs),
        "vRange": v_range or "",
        "sweep": sweep_str or "",
        "step": step_str or "",
        "compliance": "",
        "iMax": float(f"{max(abs(y) for y in ys):.3e}"),
        "x": dxs,
        "y": dys,
    }


def load_samples_yaml(project):
    p = project / "docs/reports/samples.yaml"
    if not p.exists() or yaml is None:
        return {}
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except Exception:
        return {}


def load_report_conditions(project):
    """Load per-report condition matrices from docs/reports/*/samples.yaml, keyed by device_id."""
    reports_dir = project / "docs/reports"
    by_dev = defaultdict(list)
    if not reports_dir.is_dir() or yaml is None:
        return by_dev
    for p in sorted(reports_dir.glob("*/samples.yaml")):
        try:
            doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        rep = str(doc.get("report") or p.parent.name)
        conds = doc.get("conditions")
        if not isinstance(conds, dict):
            continue
        for cname, cval in conds.items():
            if not isinstance(cval, dict):
                continue
            devs = cval.get("devices")
            if isinstance(devs, str):
                devs = [devs]
            if not isinstance(devs, list):
                continue
            fields = {
                str(k): str(v)
                for k, v in cval.items()
                if k not in ("devices", "planned_devices", "batches") and v is not None and str(v).strip()
            }
            for did in devs:
                by_dev[str(did)].append({"report": rep, "condition": str(cname), "fields": fields})
    return by_dev


def _format_condition_details(fields, skip=("pretreatment", "status")):
    """Compact summary of condition fields."""
    parts = []
    for k, v in fields.items():
        if k in skip:
            continue
        label = k.replace("_", " ")
        parts.append(f"{label}: {v}")
    return " · ".join(parts)


def _human_label(key):
    return str(key or "").replace("_", " ").strip().capitalize()


def _device_extra_fields(meta, parent_meta=None):
    out = {}
    for src in (parent_meta or {}, meta or {}):
        if not isinstance(src, dict):
            continue
        for k, v in src.items():
            ks = str(k)
            if ks in _SKIP_DEV_META_KEYS or ks in out or v is None:
                continue
            if isinstance(v, (str, int, float, bool)) and str(v).strip():
                out[ks] = str(v).strip()
    return out


_BATCH_ID_RE = re.compile(r"^([A-Za-z]+\d+|[A-Za-z0-9_-]+)")
_BATCH_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_BATCH_SLOTS_RE = re.compile(r"\bx(\d+)\b", re.I)
_BATCH_SORT_RE = re.compile(r"^([A-Za-z]+)(\d+)$")


def _parse_batch_spec(item, fallback_id=None):
    """Parse a batch entry (string or dict) into {id, label, date, planned, slots}."""
    if isinstance(item, dict):
        bid = str(item.get("id") or item.get("batch") or fallback_id or "").strip()
        date = str(item.get("date") or "").strip()
        label = str(item.get("label") or "").strip()
        st_low = str(item.get("status") or "").lower()
        planned = bool(item.get("planned")) or st_low == "planned" or "planned" in label.lower()
        if not label:
            if date:
                label = f"{bid} ({date})"
            elif planned:
                label = f"{bid} (planned)"
            else:
                label = bid
        if not date:
            m_dt = _BATCH_DATE_RE.search(label)
            date = m_dt.group(1) if m_dt else ""
        m_sl = _BATCH_SLOTS_RE.search(label)
        slots = int(item.get("slots") or (int(m_sl.group(1)) if m_sl else 1))
        return {"id": bid or label, "label": label, "date": date, "planned": planned, "slots": max(1, slots)}
    raw = str(item or fallback_id or "").strip()
    m_id = _BATCH_ID_RE.match(raw)
    bid = m_id.group(1) if m_id else (str(fallback_id or raw).strip())
    m_dt = _BATCH_DATE_RE.search(raw)
    date = m_dt.group(1) if m_dt else ""
    planned = "planned" in raw.lower()
    m_sl = _BATCH_SLOTS_RE.search(raw)
    slots = int(m_sl.group(1)) if m_sl else 1
    return {"id": bid or raw, "label": raw, "date": date, "planned": planned, "slots": max(1, slots)}


def _canonical_batch_col_label(spec):
    if spec["date"]:
        return f"{spec['id']} ({spec['date']})"
    if spec["planned"]:
        return f"{spec['id']} (planned)"
    return spec["label"] or spec["id"]


def _pill_entries(raw_list):
    """Normalize a devices / planned_devices field into [(device_id, explicit_batch)]."""
    if isinstance(raw_list, str):
        raw_list = [raw_list]
    elif isinstance(raw_list, dict):
        out = []
        for k, v in raw_list.items():
            eb = str(v.get("batch") or "") if isinstance(v, dict) else (str(v) if isinstance(v, str) else "")
            out.append((str(k), eb))
        return out
    if not isinstance(raw_list, list):
        return []
    out = []
    for item in raw_list:
        if isinstance(item, dict):
            did = str(item.get("id") or item.get("device") or item.get("device_id") or "").strip()
            if did:
                out.append((did, str(item.get("batch") or "").strip()))
        elif item is not None and str(item).strip():
            out.append((str(item).strip(), ""))
    return out


def _preferred_device_id(member_ids, reg_devs, dev_obj):
    chip_ids = set(dev_obj.get("chip_ids") or ()) if dev_obj else set()
    has_junc = bool(dev_obj and dev_obj.get("junction_count", 0) > 0)

    def _score(did):
        meta = reg_devs.get(did) if isinstance(reg_devs.get(did), dict) else {}
        is_cb = bool(isinstance(meta.get("crossbar"), dict) and meta.get("crossbar"))
        has_parent = bool(meta.get("parent"))
        return (
            1 if is_cb else 0,
            1 if (has_junc and did in chip_ids) else 0,
            1 if has_parent else 0,
            1 if did in chip_ids else 0,
            did,
        )

    return max(member_ids, key=_score)


def _assign_planned_batch_slots(items, planned_batches):
    """Assign planned items (with optional explicit_batch) to planned batch column specs."""
    used_slots = {b["id"]: 0 for b in planned_batches}
    assigned = []
    unassigned = []
    for item in items:
        eb = item.get("explicit_batch") or ""
        if eb:
            eb_spec = _parse_batch_spec(eb)
            matched = next((b for b in planned_batches if b["id"] == eb_spec["id"]), None)
            if matched is not None:
                used_slots[matched["id"]] += 1
            else:
                matched = eb_spec
            assigned.append((item, matched))
        else:
            unassigned.append(item)

    if unassigned:
        if not planned_batches:
            fb = {"id": "Planned", "label": "Planned", "date": "", "planned": True, "slots": 1}
            for item in unassigned:
                assigned.append((item, fb))
        else:
            rem_by_b = {b["id"]: max(0, b["slots"] - used_slots[b["id"]]) for b in planned_batches}
            total_rem = sum(rem_by_b.values())
            if len(unassigned) >= total_rem and total_rem > 0:
                slots = [b for b in planned_batches for _ in range(rem_by_b[b["id"]])]
                for i, item in enumerate(unassigned):
                    assigned.append((item, slots[min(i, len(slots) - 1)]))
            else:
                multi_slots = [b for b in planned_batches if b["slots"] > 1 for _ in range(rem_by_b[b["id"]])]
                if len(multi_slots) >= len(unassigned):
                    chosen = multi_slots[-len(unassigned):]
                else:
                    all_slots = [b for b in planned_batches for _ in range(max(1, rem_by_b[b["id"]]))]
                    chosen = all_slots[-len(unassigned):]
                for item, b in zip(unassigned, chosen):
                    assigned.append((item, b))
    return assigned


def _sample_sort_key(sample_id):
    m = re.match(r"^([a-zA-Z]+)[-_]?(\d+)$", str(sample_id))
    if m:
        return (0, m.group(1).lower(), int(m.group(2)), str(sample_id))
    return (1, "", 0, str(sample_id))


def _batch_id_sort_key(bid):
    m = _BATCH_SORT_RE.match(str(bid))
    if m:
        return (0, m.group(1).lower(), int(m.group(2)), str(bid))
    return (1, "", 0, str(bid))


def _sample_lot_and_prefix(token):
    t = str(token or "").strip()
    m = re.fullmatch(r"([a-zA-Z]+)(\d+)", t)
    if m:
        return t.lower(), m.group(1).lower()
    _, lot, prefix, _ = canonical_device_key(t)
    has_num = bool(re.search(r"\d+$", lot))
    return lot.lower(), (prefix if has_num and prefix != "z" else "")


def _raw_folder_date(path, raw_root):
    parts = path.relative_to(raw_root).parts
    if not parts:
        return ""
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", parts[0])
    if not m:
        return ""
    return f"{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}"


def _read_delim_rows(path, delimiter=None):
    lines = _read_lines_sample(path, limit=50000)
    if not lines:
        return []
    delim = delimiter or max((";", "\t", ","), key=lambda d: lines[0].count(d))
    return list(csv.DictReader(lines, delimiter=delim))


def _run_study_extractor(fs, raw_root, ext_cfg):
    """Run one declarative study extractor from matrix.study_extractors against a sample's raw files."""
    if not isinstance(ext_cfg, dict):
        return ""
    study_tok = str(ext_cfg.get("study") or "").strip()
    if not study_tok:
        return ""
    exclude_tok = str(ext_cfg.get("exclude") or "discard").strip()
    matched = [
        f for f in fs
        if study_tok in f.name and (not exclude_tok or exclude_tok not in f.name)
    ]
    if not matched:
        return ""
    agg = str(ext_cfg.get("agg") or "count").strip()
    col = str(ext_cfg.get("column") or "").strip()
    tcol = str(ext_cfg.get("time_column") or "Time (s)").strip()
    delim = str(ext_cfg.get("delimiter") or "") or None
    decimal = str(ext_cfg.get("decimal") or ".")
    fmt_tpl = str(ext_cfg.get("format") or "{val}")

    if agg == "count":
        return fmt_tpl.format(val=len(matched))

    if agg == "sum_max" and col:
        total = 0
        saw = False
        for f in matched:
            max_v = 0
            for r in _read_delim_rows(f, delim):
                v = _parse_float(r.get(col), decimal)
                if v is not None:
                    max_v = max(max_v, int(round(v)))
                    saw = True
            total += max_v
        if saw and total:
            return fmt_tpl.format(val=total)
        return ""

    if agg == "median_duration" and col:
        res_str = ""
        for f in matched:
            rows = _read_delim_rows(f, delim)
            pts = []
            for r in rows:
                v = _parse_float(r.get(col), decimal)
                t = _parse_float(r.get(tcol), decimal)
                if v is not None and t is not None:
                    pts.append((v, t))
            if pts:
                med_v = sorted(p[0] for p in pts)[len(pts) // 2]
                dur = round(pts[-1][1] - pts[0][1])
                res_str = fmt_tpl.format(val=med_v, dur=dur)
        return res_str

    if agg == "remark":
        pat = str(ext_cfg.get("pattern") or "")
        for f in matched:
            p = parse_filename(f.name)
            rem = (p or {}).get("remarks") or ""
            if pat:
                m = re.search(pat, rem)
                if m:
                    return fmt_tpl.format(val=m.group(1) if m.groups() else m.group(0))
            elif rem:
                return fmt_tpl.format(val=rem)
    return ""


def _extract_sample_file_metrics(fs, raw_root, matrix_cfg):
    """Extract study counts, active dates, and declarative extractor values from a sample's raw files."""
    study_counts = {}
    dates = sorted({dt for dt in (_raw_folder_date(f, raw_root) for f in fs) if dt})
    first_file = min(dates) if dates else ""

    primary_prefixes = [str(s).lower() for s in (matrix_cfg.get("primary_studies") or []) if str(s).strip()]
    fab_prefixes = [str(s).lower() for s in (matrix_cfg.get("fabrication_studies") or []) if str(s).strip()]
    primary_count = 0
    primary_days = set()
    fab_days = set()

    for f in fs:
        parsed = parse_filename(f.name)
        st = parsed["study"] if parsed else "other"
        study_counts[st] = study_counts.get(st, 0) + 1
        dt = _raw_folder_date(f, raw_root)
        st_low = st.lower()
        if primary_prefixes and any(st_low.startswith(p) or p in f.name.lower() for p in primary_prefixes):
            primary_count += 1
            if dt:
                primary_days.add(dt)
        if fab_prefixes and any(st_low.startswith(p) or p in f.name.lower() for p in fab_prefixes):
            if dt:
                fab_days.add(dt)

    if not primary_prefixes:
        primary_count = len(fs)
        primary_days = set(dates)

    extracted = {}
    extractors = matrix_cfg.get("study_extractors") if isinstance(matrix_cfg.get("study_extractors"), dict) else {}
    for k, ecfg in extractors.items():
        val = _run_study_extractor(fs, raw_root, ecfg)
        if val:
            extracted[str(k)] = val

    return {
        "study_counts": study_counts,
        "file_count_raw": len(fs),
        "primary_count": primary_count,
        "primary_days": sorted(primary_days),
        "made": min(fab_days) if fab_days else None,
        "dates": dates,
        "first_file": first_file,
        "extracted": extracted,
    }


def _collect_report_sample_plans(project, reg_devs):
    """Collect condition metadata and planned batch assignments from docs/reports/*/samples.yaml."""
    planned_by_lot = {}
    cond_by_lot = {}
    reports_dir = project / "docs/reports"
    if not reports_dir.is_dir() or yaml is None:
        return planned_by_lot, cond_by_lot

    for p in sorted(reports_dir.glob("*/samples.yaml")):
        try:
            doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        conds = doc.get("conditions")
        if not isinstance(conds, dict):
            continue
        rep = str(doc.get("report") or p.parent.name)

        top_batch_specs = []
        explicit_batch_by_dev = {}
        top_batches = doc.get("batches")
        if isinstance(top_batches, dict):
            for bk, bv in top_batches.items():
                bk_s = str(bk).strip()
                if isinstance(bv, str):
                    bv_s = bv.strip()
                    lbl = f"{bk_s} ({bv_s})" if _BATCH_DATE_RE.fullmatch(bv_s) else (bv_s if bv_s.startswith(bk_s) else f"{bk_s} ({bv_s})")
                    spec = _parse_batch_spec(lbl, fallback_id=bk_s)
                else:
                    spec = _parse_batch_spec(bv, fallback_id=bk_s)
                top_batch_specs.append(spec)
                if isinstance(bv, dict):
                    for key_name in ("devices", "planned_devices"):
                        for did, _ in _pill_entries(bv.get(key_name)):
                            explicit_batch_by_dev[did] = spec["id"]
        elif isinstance(top_batches, list):
            top_batch_specs = [_parse_batch_spec(item) for item in top_batches]

        for cname_raw, cval in conds.items():
            if not isinstance(cval, dict):
                continue
            cname = str(cname_raw)
            raw_cb = cval.get("batches")
            if isinstance(raw_cb, str):
                raw_cb = [raw_cb]
            cond_batches = [_parse_batch_spec(b) for b in (raw_cb or []) if b is not None and str(b).strip()]
            cond_fields = {
                str(k): str(v).strip()
                for k, v in cval.items()
                if k not in ("devices", "planned_devices", "batches", "status", "description")
                and v is not None and str(v).strip()
            }

            for did, _ in _pill_entries(cval.get("devices")):
                lot, _ = _sample_lot_and_prefix(did)
                entry = cond_by_lot.setdefault(lot, {
                    "report": rep,
                    "condition": cname,
                    "fields": dict(cond_fields),
                    "device_ids": [],
                })
                if did not in entry["device_ids"]:
                    entry["device_ids"].append(did)

            plan_grouped = {}
            plan_order = []
            for did, eb in _pill_entries(cval.get("planned_devices")):
                lot, _ = _sample_lot_and_prefix(did)
                if lot not in plan_grouped:
                    plan_grouped[lot] = {"lot": lot, "ids": [], "explicit_batch": ""}
                    plan_order.append(lot)
                if did not in plan_grouped[lot]["ids"]:
                    plan_grouped[lot]["ids"].append(did)
                if not eb:
                    dm = reg_devs.get(did) if isinstance(reg_devs.get(did), dict) else {}
                    eb = str(dm.get("batch") or explicit_batch_by_dev.get(did) or "").strip()
                if eb and not plan_grouped[lot]["explicit_batch"]:
                    plan_grouped[lot]["explicit_batch"] = eb

            if not plan_order:
                continue
            planned_batches = [b for b in cond_batches if b["planned"]]
            if not planned_batches and not cond_batches:
                planned_batches = [b for b in top_batch_specs if b["planned"]]
            plan_items = [plan_grouped[lot] for lot in plan_order]
            for item, bspec in _assign_planned_batch_slots(plan_items, planned_batches):
                lot = item["lot"]
                if lot not in planned_by_lot:
                    planned_by_lot[lot] = {
                        "report": rep,
                        "condition": cname,
                        "fields": dict(cond_fields),
                        "batch_id": bspec["id"],
                        "device_ids": list(item["ids"]),
                    }
    return planned_by_lot, cond_by_lot


def _normalize_field_value(col_name, val, value_rules):
    raw = str(val or "").strip()
    if not raw or not isinstance(value_rules, dict):
        return raw
    rules = value_rules.get(col_name)
    if not isinstance(rules, dict):
        return raw
    for pat, tmpl in rules.items():
        m = re.fullmatch(str(pat), raw)
        if m:
            try:
                return str(tmpl).format(*m.groups(), raw=raw)
            except Exception:
                return str(tmpl)
    return raw


def _load_all_samples_matrix(project, samples_csv_path, samples_cfg, devices_by_key):
    """Build schema-driven All-Samples Matrix from docs/reports/samples.csv, data/raw/, and planned_devices."""
    reg_devs = samples_cfg.get("devices") if isinstance(samples_cfg, dict) and isinstance(samples_cfg.get("devices"), dict) else {}
    matrix_cfg = samples_cfg.get("matrix") if isinstance(samples_cfg, dict) and isinstance(samples_cfg.get("matrix"), dict) else {}

    csv_headers = []
    csv_rows = {}
    try:
        with samples_csv_path.open(encoding="utf-8", errors="replace", newline="") as f:
            reader = csv.DictReader(f)
            csv_headers = [h for h in (reader.fieldnames or []) if h is not None]
            id_col = str(matrix_cfg.get("id_col") or "").strip()
            if not id_col or id_col not in csv_headers:
                id_col = next((c for c in ("sample", "id", "device", "device_id") if c in csv_headers), csv_headers[0] if csv_headers else "sample")
            for row in reader:
                raw_s = (row.get(id_col) or "").strip()
                if not raw_s:
                    continue
                lot, _ = _sample_lot_and_prefix(raw_s)
                csv_rows[lot] = {k: (v or "").strip() for k, v in row.items() if k is not None}
    except OSError:
        return []

    planned_by_lot, cond_by_lot = _collect_report_sample_plans(project, reg_devs)

    allowed_series = set()
    known_lots = set()
    for tok in list(csv_rows.keys()) + [did for info in planned_by_lot.values() for did in info["device_ids"]]:
        lot, prefix = _sample_lot_and_prefix(tok)
        known_lots.add(lot)
        if prefix:
            allowed_series.add(prefix)

    files_by_lot = defaultdict(list)
    raw_root = project / "data/raw"
    prefix_re = None
    if allowed_series:
        alts = "|".join(re.escape(s) for s in sorted(allowed_series))
        prefix_re = re.compile(rf"[\[._-]({alts}\d+)(?:-|_|\.|\]|$)", re.I)

    if raw_root.is_dir():
        for f in sorted(raw_root.rglob("*")):
            if not f.is_file() or f.name in IGNORE_FILES or ARTIFACT_RE.match(f.name):
                continue
            if any(part.startswith(".") for part in f.relative_to(raw_root).parts):
                continue
            try:
                if f.stat().st_size == 0:
                    continue
            except OSError:
                continue
            lot = ""
            parsed = parse_filename(f.name)
            if parsed:
                _, p_lot, p_ser, _ = canonical_device_key(parsed["chip_id"])
                p_lot = p_lot.lower()
                if p_lot in known_lots or (p_ser and p_ser in allowed_series):
                    lot = p_lot
            elif prefix_re is not None:
                m = prefix_re.search(f.name)
                if m:
                    lot = m.group(1).lower()
            if lot:
                files_by_lot[lot].append(f)

    devs_by_lot = {}
    for dev_obj in devices_by_key.values():
        lot = str(dev_obj.get("lot") or "").lower()
        if not lot:
            continue
        prev = devs_by_lot.get(lot)
        if prev is None or (dev_obj.get("junction_count", 0), dev_obj.get("file_count", 0), dev_obj["id"]) > (
            prev.get("junction_count", 0), prev.get("file_count", 0), prev["id"]
        ):
            devs_by_lot[lot] = dev_obj

    reg_ids_by_lot = defaultdict(list)
    for did in reg_devs:
        lot, _ = _sample_lot_and_prefix(did)
        reg_ids_by_lot[lot].append(str(did))

    all_lots = sorted(set(csv_rows) | set(files_by_lot) | set(planned_by_lot), key=_sample_sort_key)
    if not all_lots:
        return []

    batch_col = str(matrix_cfg.get("batch_col") or "").strip()
    if not batch_col:
        batch_col = next((c for c in ("batch", "made", "date") if c in csv_headers), "")
    batch_prefix = str(matrix_cfg.get("batch_prefix") or "Batch").strip()

    row_cols = [str(c) for c in (matrix_cfg.get("row_cols") or []) if str(c).strip()]
    if not row_cols:
        auto_row_col = next((c for c in ("condition", "group", "treatment") if c in csv_headers), "")
        if auto_row_col:
            row_cols = [auto_row_col]

    value_rules = matrix_cfg.get("value_formats") if isinstance(matrix_cfg.get("value_formats"), dict) else {}
    col_labels = matrix_cfg.get("column_labels") if isinstance(matrix_cfg.get("column_labels"), dict) else {}
    cond_map = matrix_cfg.get("condition_fields") if isinstance(matrix_cfg.get("condition_fields"), dict) else {}

    has_primary_cfg = bool(matrix_cfg.get("primary_studies"))
    status_labels = matrix_cfg.get("status_labels") if isinstance(matrix_cfg.get("status_labels"), dict) else {}
    legend_primary = str(status_labels.get("primary") or "Measured")
    legend_made = str(status_labels.get("made") or status_labels.get("partial") or ("Logged" if not has_primary_cfg else "Made"))
    legend_planned = str(status_labels.get("planned") or "Planned")

    sample_items = []
    for lot in all_lots:
        e = csv_rows.get(lot, {})
        fs = files_by_lot.get(lot, [])
        metrics = _extract_sample_file_metrics(fs, raw_root, matrix_cfg) if fs else {
            "study_counts": {}, "file_count_raw": 0, "primary_count": 0,
            "primary_days": [], "made": None, "dates": [], "first_file": "", "extracted": {},
        }

        p_info = planned_by_lot.get(lot)
        c_info = cond_by_lot.get(lot)
        made_val = (e.get(batch_col) if batch_col else "") or metrics["made"] or ""
        is_planned = bool(p_info and not fs and not made_val)
        src_info = p_info if is_planned else (c_info or p_info or {})
        src_fields = src_info.get("fields") or {}

        # Merge values from CSV -> extracted raw metrics -> report condition fields
        merged_vals = {}
        for col in csv_headers:
            if col == id_col:
                continue
            v = _normalize_field_value(col, e.get(col) or "", value_rules)
            if v:
                merged_vals[col] = v
        for k, v in (metrics["extracted"] or {}).items():
            if k not in merged_vals and v:
                merged_vals[k] = _normalize_field_value(k, v, value_rules)
        for src_k, dst_k in cond_map.items():
            if str(dst_k) not in merged_vals and src_fields.get(str(src_k)):
                merged_vals[str(dst_k)] = _normalize_field_value(str(dst_k), src_fields[str(src_k)], value_rules)
        for k, v in src_fields.items():
            if k not in merged_vals and v:
                merged_vals[k] = _normalize_field_value(k, v, value_rules)

        if is_planned:
            col_id = f"planned:{p_info['batch_id']}"
            planned_bid = p_info["batch_id"]
        else:
            col_id = made_val or ("unscheduled" if batch_col else (metrics["first_file"] or "unscheduled"))
            planned_bid = ""

        # Compute condition row grouping key
        if row_cols:
            row_vals = [merged_vals.get(rc, "") for rc in row_cols]
            row_tuple = tuple(row_vals) if any(row_vals) else None
        elif src_info.get("condition"):
            row_tuple = (src_info["condition"],)
        else:
            row_tuple = ("all",)

        dev_obj = devs_by_lot.get(lot)
        in_devices = dev_obj is not None
        candidate_ids = []
        for did in (list(dev_obj.get("chip_ids") or ()) if dev_obj else []) + reg_ids_by_lot.get(lot, []) + list(src_info.get("device_ids") or ()):
            if did not in candidate_ids:
                candidate_ids.append(did)
        preferred_id = _preferred_device_id(candidate_ids, reg_devs, dev_obj) if candidate_ids else lot
        meta = reg_devs.get(preferred_id) if isinstance(reg_devs.get(preferred_id), dict) else {}
        parent_id = str(meta.get("parent") or "")
        parent_meta = reg_devs.get(parent_id) if parent_id and isinstance(reg_devs.get(parent_id), dict) else {}

        total_junc = 0
        for did in candidate_ids:
            dm = reg_devs.get(did) if isinstance(reg_devs.get(did), dict) else {}
            cb = dm.get("crossbar") if isinstance(dm.get("crossbar"), dict) else {}
            if cb.get("rows") and cb.get("cols"):
                total_junc = int(cb["rows"]) * int(cb["cols"])
                break
        if not total_junc and in_devices and bool(dev_obj.get("has_crossbar")):
            total_junc = int(dev_obj.get("rows", 0)) * int(dev_obj.get("cols", 0))

        film = str(
            (dev_obj.get("film") if in_devices else "")
            or meta.get("film")
            or parent_meta.get("film")
            or ""
        )
        if has_primary_cfg:
            if metrics["primary_count"] > 0:
                status = "measured"
            elif is_planned:
                status = "planned"
            else:
                status = "made"
        else:
            if metrics["file_count_raw"] > 0 or (in_devices and dev_obj.get("file_count", 0) > 0):
                status = "measured"
            elif is_planned:
                status = "planned"
            else:
                status = "made"

        rep_name = str(src_info.get("report") or "")
        if not rep_name:
            used_in = meta.get("used_in") or parent_meta.get("used_in") or []
            if isinstance(used_in, list) and used_in:
                rep_name = str(used_in[0])

        # Build ordered fields list for the UI card (all CSV columns + extracted keys)
        ordered_keys = []
        for k in list(csv_headers) + list(merged_vals.keys()):
            if k in (id_col, batch_col, "note") or k in ordered_keys:
                continue
            ordered_keys.append(k)
        fields_list = [
            {"key": k, "label": str(col_labels.get(k) or _human_label(k)), "value": merged_vals.get(k, "")}
            for k in ordered_keys
            if merged_vals.get(k, "") or k in csv_headers
        ]

        sample_items.append({
            "lot": lot,
            "col": col_id,
            "planned": is_planned,
            "planned_bid": planned_bid,
            "row_tuple": row_tuple,
            "status": status,
            "primary_count": metrics["primary_count"],
            "primary_days": metrics["primary_days"],
            "study_counts": metrics["study_counts"],
            "file_count_raw": metrics["file_count_raw"],
            "first_file": metrics["first_file"],
            "note": e.get("note") or "",
            "fields": fields_list,
            "condition": str(src_info.get("condition") or ""),
            "report": rep_name,
            "in_devices": in_devices,
            "sealed": bool(dev_obj.get("sealed")) if in_devices else False,
            "device_key": dev_obj["id"] if in_devices else "",
            "device_id": preferred_id,
            "file_count": int(dev_obj.get("file_count", 0)) if in_devices else 0,
            "junction_count": int(dev_obj.get("junction_count", 0)) if in_devices else 0,
            "measured_junctions": len(dev_obj.get("cells") or {}) if in_devices else 0,
            "total_junctions": total_junc,
            "dates": sorted(dev_obj.get("dates") or ()) if in_devices else metrics["dates"],
            "film": film,
        })

    batches = []
    if any(not s["planned"] and s["col"] == "unscheduled" for s in sample_items):
        batches.append({"id": "unscheduled", "label": "Date unknown", "sublabel": "unscheduled", "date": "", "planned": False})
    actual_cols = sorted({s["col"] for s in sample_items if not s["planned"] and s["col"] != "unscheduled"})
    for idx, col_val in enumerate(actual_cols, 1):
        is_iso = bool(_BATCH_DATE_RE.fullmatch(col_val))
        if is_iso:
            batches.append({"id": col_val, "label": f"{batch_prefix} {idx}", "sublabel": col_val, "date": col_val, "planned": False})
        else:
            batches.append({"id": col_val, "label": col_val, "sublabel": "", "date": "", "planned": False})
    planned_bids = sorted({s["planned_bid"] for s in sample_items if s["planned"] and s["planned_bid"]}, key=_batch_id_sort_key)
    for bid in planned_bids:
        reps = sorted({s["report"] for s in sample_items if s["planned"] and s["planned_bid"] == bid and s["report"]})
        rep_txt = ", ".join(reps) if reps else "plan"
        batches.append({"id": f"planned:{bid}", "label": f"Planned ({bid})", "sublabel": f"{rep_txt}", "date": "", "planned": True})

    col_meta = {b["id"]: b for b in batches}
    distinct_rows = sorted({s["row_tuple"] for s in sample_items if s["row_tuple"] is not None}, key=lambda r: tuple(str(x) for x in r))
    if any(s["row_tuple"] is None for s in sample_items):
        distinct_rows.append(None)

    cond_rows = []
    for rt in distinct_rows:
        if rt is None:
            row_id = "Condition unknown"
            row_label = "Condition unknown"
            row_sub = ""
        elif rt == ("all",):
            row_id = "All samples"
            row_label = "All samples"
            row_sub = ""
        else:
            non_empty = [str(x) for x in rt if str(x).strip()]
            row_id = " · ".join(non_empty) if non_empty else "Condition unknown"
            row_label = non_empty[0] if non_empty else "Condition unknown"
            row_sub = " · ".join(non_empty[1:]) if len(non_empty) > 1 else ""

        cells = {}
        row_samples = sorted((s for s in sample_items if s["row_tuple"] == rt), key=lambda s: _sample_sort_key(s["lot"]))
        for s in row_samples:
            b = col_meta[s["col"]]
            blabel = f"{b['label']} ({b['date']})" if b["date"] else b["label"]
            pill = {
                "id": s["lot"],
                "pill_id": s["lot"],
                "col": s["col"],
                "batch": s["col"],
                "batch_label": blabel,
                "row": row_id,
                "status": s["status"],
                "primary_count": s["primary_count"],
                "primary_days": s["primary_days"],
                "study_counts": s["study_counts"],
                "first_file": s["first_file"],
                "fields": s["fields"],
                "note": s["note"],
                "condition": s["condition"],
                "report": s["report"],
                "planned": s["planned"],
                "in_devices": s["in_devices"],
                "sealed": s["sealed"],
                "device_key": s["device_key"],
                "device_id": s["device_id"],
                "file_count": s["file_count"],
                "junction_count": s["junction_count"],
                "measured_junctions": s["measured_junctions"],
                "total_junctions": s["total_junctions"],
                "dates": s["dates"],
                "film": s["film"],
            }
            cells.setdefault(s["col"], []).append(pill)

        cond_rows.append({
            "id": row_id,
            "label": row_label,
            "sublabel": row_sub,
            "status": "",
            "retired": False,
            "cells": cells,
        })

    return [{
        "report": "all-samples",
        "kind": "all-samples",
        "title": str(matrix_cfg.get("title") or "All Samples Matrix"),
        "description": str(matrix_cfg.get("description") or "All samples across batches and conditions"),
        "legend": {
            "measured": legend_primary,
            "made": legend_made,
            "planned": legend_planned,
        },
        "batches": batches,
        "conditions": cond_rows,
    }]


def load_batch_matrices(project, samples_cfg, devices_by_key, sealed_dates):
    """Load All-Samples matrix when docs/reports/samples.csv exists, else per-report YAML matrices."""
    samples_csv = project / "docs/reports/samples.csv"
    if samples_csv.is_file():
        return _load_all_samples_matrix(project, samples_csv, samples_cfg, devices_by_key)
    return _load_yaml_batch_matrices(project, samples_cfg, devices_by_key, sealed_dates)


def _load_yaml_batch_matrices(project, samples_cfg, devices_by_key, sealed_dates):
    """Load per-report Batch x Condition matrices from docs/reports/*/samples.yaml."""
    reports_dir = project / "docs/reports"
    if not reports_dir.is_dir() or yaml is None:
        return []
    reg_devs = samples_cfg.get("devices") if isinstance(samples_cfg, dict) and isinstance(samples_cfg.get("devices"), dict) else {}
    matrices = []

    for p in sorted(reports_dir.glob("*/samples.yaml")):
        try:
            doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        conds = doc.get("conditions")
        top_batches = doc.get("batches")
        if not isinstance(conds, dict) and not top_batches:
            continue

        rep = str(doc.get("report") or p.parent.name)
        batch_cols = {}
        batch_order = {}
        explicit_batch_by_dev = {}

        top_batch_specs = []

        def _ensure_col(spec, from_top=False):
            bid = spec["id"]
            if from_top:
                top_batch_specs.append(spec)
            if bid not in batch_cols:
                batch_order[bid] = len(batch_order)
                batch_cols[bid] = {
                    "id": bid,
                    "label": _canonical_batch_col_label(spec),
                    "date": spec["date"],
                    "planned": spec["planned"],
                }
            else:
                if spec["date"] and not batch_cols[bid]["date"]:
                    batch_cols[bid]["date"] = spec["date"]
                if not spec["planned"]:
                    batch_cols[bid]["planned"] = False
                batch_cols[bid]["label"] = _canonical_batch_col_label(batch_cols[bid] | {"label": batch_cols[bid]["label"]})

        if isinstance(top_batches, dict):
            for bk, bv in top_batches.items():
                bk_s = str(bk).strip()
                if isinstance(bv, str):
                    bv_s = bv.strip()
                    lbl = f"{bk_s} ({bv_s})" if _BATCH_DATE_RE.fullmatch(bv_s) else (bv_s if bv_s.startswith(bk_s) else f"{bk_s} ({bv_s})")
                    spec = _parse_batch_spec(lbl, fallback_id=bk_s)
                else:
                    spec = _parse_batch_spec(bv, fallback_id=bk_s)
                _ensure_col(spec, from_top=True)
                if isinstance(bv, dict):
                    for key_name in ("devices", "planned_devices"):
                        for did, _ in _pill_entries(bv.get(key_name)):
                            explicit_batch_by_dev[did] = spec["id"]
        elif isinstance(top_batches, list):
            for item in top_batches:
                _ensure_col(_parse_batch_spec(item), from_top=True)

        if not isinstance(conds, dict) or not conds:
            if isinstance(top_batches, dict):
                default_devs = []
                default_planned = []
                for bk, bv in top_batches.items():
                    if isinstance(bv, dict):
                        for did, _ in _pill_entries(bv.get("devices")):
                            default_devs.append({"id": did, "batch": str(bk)})
                        for did, _ in _pill_entries(bv.get("planned_devices")):
                            default_planned.append({"id": did, "batch": str(bk)})
                conds = {"all": {"devices": default_devs, "planned_devices": default_planned, "batches": list(batch_cols.values())}}
            else:
                continue

        cond_rows = []
        used_cols = set(batch_cols.keys())

        for cname_raw, cval in conds.items():
            if not isinstance(cval, dict):
                continue
            cname = str(cname_raw)
            raw_cb = cval.get("batches")
            if isinstance(raw_cb, str):
                raw_cb = [raw_cb]
            cond_batches = [_parse_batch_spec(b) for b in (raw_cb or []) if b is not None and str(b).strip()]
            for spec in cond_batches:
                _ensure_col(spec)
                used_cols.add(spec["id"])

            c_status = str(cval.get("status") or "").strip()
            is_retired_cond = "retired" in c_status.lower() or "retired" in cname.lower()
            cond_fields = {
                str(k): str(v)
                for k, v in cval.items()
                if k not in ("devices", "planned_devices", "batches", "status", "description") and v is not None and str(v).strip()
            }
            cond_summary = " · ".join(f"{v}" for v in cond_fields.values())

            def _group_entries(entries):
                grouped = {}
                order = []
                for did, eb in entries:
                    dk, lot, _, _ = canonical_device_key(did)
                    if dk not in grouped:
                        grouped[dk] = {"lot": lot, "ids": [], "explicit_batch": ""}
                        order.append(dk)
                    if did not in grouped[dk]["ids"]:
                        grouped[dk]["ids"].append(did)
                    if eb and not grouped[dk]["explicit_batch"]:
                        grouped[dk]["explicit_batch"] = eb
                return order, grouped

            meas_order, meas_grouped = _group_entries(_pill_entries(cval.get("devices")))
            plan_order, plan_grouped = _group_entries(_pill_entries(cval.get("planned_devices")))

            def _make_pill(dk, info, from_planned):
                member_ids = info["ids"]
                dev_obj = devices_by_key.get(dk)
                in_devices = dev_obj is not None
                preferred_id = _preferred_device_id(member_ids, reg_devs, dev_obj)
                meta = reg_devs.get(preferred_id) if isinstance(reg_devs.get(preferred_id), dict) else {}
                parent_id = str(meta.get("parent") or "")
                parent_meta = reg_devs.get(parent_id) if parent_id and isinstance(reg_devs.get(parent_id), dict) else {}

                dates = sorted(dev_obj.get("dates") or ()) if in_devices else []
                if in_devices:
                    sealed = bool(dev_obj["sealed"]) if "sealed" in dev_obj else (bool(dates) and all(dt in sealed_dates for dt in dates))
                else:
                    sealed = False

                total_junc = 0
                for did in member_ids:
                    dm = reg_devs.get(did) if isinstance(reg_devs.get(did), dict) else {}
                    cb = dm.get("crossbar") if isinstance(dm.get("crossbar"), dict) else {}
                    if cb.get("rows") and cb.get("cols"):
                        total_junc = int(cb["rows"]) * int(cb["cols"])
                        break
                if not total_junc and in_devices and bool(dev_obj.get("has_crossbar")):
                    total_junc = int(dev_obj.get("rows", 0)) * int(dev_obj.get("cols", 0))

                is_retired = is_retired_cond or str(meta.get("status") or "").lower() == "retired"
                planned_flag = bool(from_planned and not in_devices)
                if is_retired:
                    st = "retired"
                elif planned_flag:
                    st = "planned"
                elif in_devices:
                    st = "sealed" if sealed else "measured"
                else:
                    st = "planned"
                    planned_flag = True

                explicit_b = info["explicit_batch"]
                if not explicit_b:
                    for did in member_ids:
                        dm = reg_devs.get(did) if isinstance(reg_devs.get(did), dict) else {}
                        explicit_b = str(dm.get("batch") or explicit_batch_by_dev.get(did) or "").strip()
                        if explicit_b:
                            break
                if not explicit_b:
                    explicit_b = str(parent_meta.get("batch") or "").strip()

                film = str(
                    (dev_obj.get("film") if in_devices else "")
                    or meta.get("film")
                    or parent_meta.get("film")
                    or _format_condition_details(cond_fields, skip=())
                    or ""
                )
                merged_f = dict(cond_fields)
                for fk, fv in _device_extra_fields(meta, parent_meta).items():
                    merged_f.setdefault(fk, fv)
                fields_list = [
                    {"key": fk, "label": _human_label(fk), "value": fv}
                    for fk, fv in merged_f.items()
                ]
                return {
                    "pill_id": info["lot"],
                    "device_id": preferred_id,
                    "device_ids": member_ids,
                    "device_key": dk,
                    "in_devices": in_devices,
                    "sealed": sealed,
                    "planned": planned_flag,
                    "status": st,
                    "file_count": int(dev_obj.get("file_count", 0)) if in_devices else 0,
                    "study_counts": dict(dev_obj.get("study_counts") or {}) if in_devices else {},
                    "junction_count": int(dev_obj.get("junction_count", 0)) if in_devices else 0,
                    "measured_junctions": len(dev_obj.get("cells") or {}) if in_devices else 0,
                    "total_junctions": total_junc,
                    "dates": dates,
                    "film": film,
                    "fields": fields_list,
                    "name": str(meta.get("name") or (dev_obj.get("name") if in_devices else "") or preferred_id),
                    "condition": cname,
                    "report": rep,
                    "batch": "",
                    "batch_label": "",
                    "_explicit_batch": explicit_b,
                }

            cells = {}

            def _add_to_batch(pill, bid, blabel):
                pill["batch"] = bid
                pill["batch_label"] = blabel
                pill.pop("_explicit_batch", None)
                cells.setdefault(bid, []).append(pill)
                used_cols.add(bid)

            search_batches = cond_batches if cond_batches else top_batch_specs
            for dk in meas_order:
                pill = _make_pill(dk, meas_grouped[dk], from_planned=False)
                eb = pill["_explicit_batch"]
                matched = None
                if eb:
                    eb_spec = _parse_batch_spec(eb)
                    matched = next((b for b in search_batches if b["id"] == eb_spec["id"]), None)
                    if matched is None:
                        _ensure_col(eb_spec)
                        matched = eb_spec
                if matched is None and pill["dates"]:
                    date_set = set(pill["dates"])
                    matched = next((b for b in search_batches if b["date"] and b["date"] in date_set), None)
                if matched is None:
                    non_planned = [b for b in cond_batches if not b["planned"]]
                    if len(non_planned) == 1:
                        matched = non_planned[0]
                if matched is not None:
                    _add_to_batch(pill, matched["id"], matched["label"])
                elif pill["status"] == "retired":
                    _add_to_batch(pill, "Retired", "Retired")
                else:
                    _add_to_batch(pill, "Other", "Other")

            planned_only = [dk for dk in plan_order if dk not in meas_grouped]
            if planned_only:
                planned_batches = [b for b in cond_batches if b["planned"]]
                if not planned_batches and not cond_batches:
                    planned_batches = [b for b in top_batch_specs if b["planned"]]
                planned_pills = [_make_pill(dk, plan_grouped[dk], from_planned=True) for dk in planned_only]
                for p in planned_pills:
                    p["explicit_batch"] = p["_explicit_batch"]
                for pill, matched in _assign_planned_batch_slots(planned_pills, planned_batches):
                    pill.pop("explicit_batch", None)
                    _ensure_col(matched)
                    _add_to_batch(pill, matched["id"], matched["label"])

            cond_rows.append({
                "id": cname,
                "label": cname,
                "sublabel": cond_summary,
                "status": c_status,
                "retired": is_retired_cond,
                "fields": cond_fields,
                "cells": cells,
            })

        for fb in ("Planned", "Other", "Retired"):
            if fb in used_cols and fb not in batch_cols:
                batch_order[fb] = len(batch_order)
                batch_cols[fb] = {"id": fb, "label": fb, "date": "", "planned": fb == "Planned"}

        def _col_sort_key(col):
            cid = col["id"]
            if cid == "Planned":
                return (2, "", 0, cid)
            if cid == "Other":
                return (3, "", 0, cid)
            if cid == "Retired":
                return (4, "", 0, cid)
            m = _BATCH_SORT_RE.match(cid)
            if m:
                return (0, m.group(1).lower(), int(m.group(2)), cid)
            return (1, "", batch_order.get(cid, 0), cid)

        ordered_cols = sorted((c for c in batch_cols.values() if c["id"] in used_cols), key=_col_sort_key)
        if cond_rows and ordered_cols:
            matrices.append({
                "report": rep,
                "kind": "report-matrix",
                "title": f"Batch × Condition Matrix",
                "description": str(doc.get("description") or ""),
                "batches": ordered_cols,
                "conditions": cond_rows,
            })

    return matrices


def build_device_registry(samples_cfg, report_conditions, chip_stats, devices_by_key):
    """Build one row per device registered in docs/reports/samples.yaml with merged making conditions."""
    reg_devs = samples_cfg.get("devices") if isinstance(samples_cfg, dict) else None
    if not isinstance(reg_devs, dict):
        return []
    rows = []
    for dev_id, raw_meta in reg_devs.items():
        did = str(dev_id)
        meta = raw_meta if isinstance(raw_meta, dict) else {}
        parent_id = str(meta.get("parent") or "")
        parent_meta = reg_devs.get(parent_id) if parent_id and isinstance(reg_devs.get(parent_id), dict) else {}

        cond_entries = list(report_conditions.get(did) or [])
        if not cond_entries and parent_id:
            cond_entries = list(report_conditions.get(parent_id) or [])
        cond_names = []
        merged_fields = {}
        for ce in cond_entries:
            if ce["condition"] not in cond_names:
                cond_names.append(ce["condition"])
            for fk, fv in ce["fields"].items():
                if fk not in merged_fields:
                    merged_fields[fk] = fv

        cb = meta.get("crossbar") if isinstance(meta.get("crossbar"), dict) else {}
        substrate = str(meta.get("substrate") or parent_meta.get("substrate") or cb.get("bottom_electrode") or "")
        pretreatment = str(merged_fields.get("pretreatment") or meta.get("pretreatment") or parent_meta.get("pretreatment") or "")
        film_base = str(meta.get("film") or parent_meta.get("film") or "")
        cond_details = _format_condition_details(merged_fields)
        film = film_base or cond_details

        used_in = []
        raw_used = meta.get("used_in")
        if isinstance(raw_used, list):
            used_in.extend(str(x) for x in raw_used if x)
        elif isinstance(raw_used, str) and raw_used:
            used_in.append(raw_used)
        for ce in cond_entries:
            if ce["report"] and ce["report"] not in used_in:
                used_in.append(ce["report"])

        cb_rows = int(cb.get("rows", 0)) if cb else 0
        cb_cols = int(cb.get("cols", 0)) if cb else 0
        total_junctions = cb_rows * cb_cols if cb_rows and cb_cols else 0
        cb_label = ""
        if cb_rows and cb_cols:
            cb_label = f"{cb_rows}×{cb_cols}"
            top_e, bot_e = cb.get("top_electrode"), cb.get("bottom_electrode")
            if top_e and bot_e:
                cb_label += f" ({top_e}/{bot_e})"

        st = chip_stats.get(did) or {}
        dev_key = canonical_device_key(did)[0]
        extra = _device_extra_fields(meta, parent_meta)
        for fk, fv in merged_fields.items():
            extra.setdefault(fk, fv)
        rows.append({
            "device_id": did,
            "device_key": dev_key,
            "in_devices": dev_key in devices_by_key,
            "name": str(meta.get("name") or ""),
            "kind": str(meta.get("kind") or ""),
            "state": str(meta.get("state") or parent_meta.get("state") or ""),
            "substrate": substrate,
            "pretreatment": pretreatment,
            "film": film,
            "fields": extra,
            "condition": ", ".join(cond_names),
            "condition_details": cond_details if film_base else "",
            "parent": parent_id,
            "used_in": used_in,
            "crossbar": cb_label,
            "total_junctions": total_junctions,
            "measured_junctions": len(st.get("cells") or ()),
            "file_count": int(st.get("file_count", 0)),
            "device_wide_count": int(st.get("device_wide_count", 0)),
            "junction_count": int(st.get("junction_count", 0)),
            "dates": sorted(st.get("dates") or ()),
            "studies": sorted(st.get("studies") or ()),
        })
    return rows


def load_metadata(project):
    """Load per-device junction, condition-group, and file curation from <project>/data/metadata/*.yaml."""
    meta_dir = Path(project) / "data/metadata"
    out = {}
    if not meta_dir.is_dir() or yaml is None:
        return out
    for p in sorted(meta_dir.glob("*.yaml")):
        try:
            doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            dev_id = doc.get("device") or p.stem
            out[dev_id] = {
                "device": dev_id,
                "junctions": doc.get("junctions") or {},
                "conditions": doc.get("conditions") or {},
                "files": doc.get("files") or {},
            }
        except Exception:
            continue
    return out


def save_device_metadata(project, device_id, junctions_dict=None, conditions_dict=None, files_dict=None):
    """Write <project>/data/metadata/<device_id>.yaml cleanly, preserving omitted sections."""
    meta_dir = Path(project) / "data/metadata"
    meta_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", device_id)
    out_path = meta_dir / f"{safe_name}.yaml"
    existing = {}
    if out_path.is_file() and yaml is not None:
        try:
            existing = yaml.safe_load(out_path.read_text(encoding="utf-8")) or {}
        except Exception:
            existing = {}
    junc = junctions_dict if junctions_dict is not None else (existing.get("junctions") or {})
    conds = conditions_dict if conditions_dict is not None else (existing.get("conditions") or {})
    files = files_dict if files_dict is not None else (existing.get("files") or {})
    payload = {
        "device": device_id,
        "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "junctions": junc,
    }
    if conds:
        payload["conditions"] = conds
    if files:
        payload["files"] = files
    if yaml is not None:
        out_path.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
    else:
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out_path


def _parse_curation_config(samples_cfg, metadata):
    raw = samples_cfg.get("curation") if isinstance(samples_cfg, dict) else None
    verdicts = list(DEFAULT_CURATION_VERDICTS)
    flags = list(DEFAULT_CURATION_FLAGS)
    if isinstance(raw, dict):
        if isinstance(raw.get("verdicts"), list) and raw["verdicts"]:
            verdicts = [str(v).strip() for v in raw["verdicts"] if str(v).strip()]
        if isinstance(raw.get("flags"), list) and raw["flags"]:
            flags = [str(v).strip() for v in raw["flags"] if str(v).strip()]
    for dev in (metadata or {}).values():
        for bucket in ("conditions", "files"):
            for entry in (dev.get(bucket) or {}).values():
                if not isinstance(entry, dict):
                    continue
                vd = str(entry.get("verdict") or "").strip()
                if vd and vd not in verdicts:
                    verdicts.append(vd)
                for fl in entry.get("flags") or []:
                    fls = str(fl).strip()
                    if fls and fls not in flags:
                        flags.append(fls)
    return {"verdicts": verdicts, "flags": flags}


def record_condition_label(record):
    """Canonical UI condition string matching dashboard.html cond(r)."""
    if record.get("scope") != "junction":
        return str(record.get("study") or "")
    p = record.get("preview") or {}
    vr = str(p.get("vRange") or record.get("vRange") or "").strip()
    comp = str(p.get("compliance") or record.get("compliance") or "").strip()
    step = str(p.get("step") or record.get("step") or "").strip()
    parts = [x for x in (vr, f"limit {comp}" if comp else "", f"step {step}" if step else "") if x]
    return ", ".join(parts) or str(record.get("study") or "")


def condition_curation_key(record):
    """Canonical condition-group key: '<scope> | <condition_label>'."""
    scope_key = (
        f"r{record['row']}-c{record['col']}"
        if record.get("scope") == "junction" and record.get("row") is not None and record.get("col") is not None
        else "device"
    )
    return f"{scope_key} | {record_condition_label(record)}"


def _split_tokens(raw):
    return [t.strip() for t in re.split(r"[,;\s]+", str(raw or "")) if t.strip()]


def resolve_record_curation(record, dev_meta=None):
    """Resolve effective verdict/flags/note with precedence: filename _f.[...] < condition < file."""
    verdict = ""
    flags = []
    seen_flags = set()
    note = ""
    source = "default"

    def _add_flag(tok):
        tl = tok.lower()
        if tl in ("discard", "use", "valid", "reference"):
            return
        if tok not in seen_flags:
            seen_flags.add(tok)
            flags.append(tok)

    for tok in _split_tokens(record.get("flags")):
        tl = tok.lower()
        if tl == "discard":
            verdict = "discard"
            source = "filename"
        elif tl in ("valid", "use") and verdict != "discard":
            verdict = "use"
            source = "filename"
        else:
            _add_flag(tok)

    if isinstance(dev_meta, dict):
        conds = dev_meta.get("conditions") or {}
        ck_scoped = condition_curation_key(record)
        ck_plain = record_condition_label(record)
        c_entry = conds.get(ck_scoped) or conds.get(ck_plain)
        if isinstance(c_entry, dict):
            cv = str(c_entry.get("verdict") or "").strip()
            if cv:
                verdict = cv
                source = "condition"
            for tok in c_entry.get("flags") or []:
                _add_flag(str(tok).strip())
            if c_entry.get("note"):
                note = str(c_entry["note"])

        files = dev_meta.get("files") or {}
        f_entry = files.get(record.get("name")) or files.get(record.get("path"))
        if isinstance(f_entry, dict):
            fv = str(f_entry.get("verdict") or "").strip()
            if fv:
                verdict = fv
                source = "file"
            for tok in f_entry.get("flags") or []:
                _add_flag(str(tok).strip())
            if f_entry.get("note"):
                note = str(f_entry["note"])

    return {"verdict": verdict, "flags": flags, "note": note, "source": source}


def filter_curated_records(project_or_scan, device=None, junction=None, include_discarded=False, include_reference=True):
    """Return curated raw records for scripts, applying filename < condition < file precedence cleanly."""
    scan = project_or_scan if isinstance(project_or_scan, dict) else scan_project(project_or_scan, preview=True)
    meta = scan.get("metadata") or {}
    out = []
    for r in scan.get("records") or []:
        if device and r.get("device_key") != device and r.get("chip_id") != device:
            continue
        if junction:
            ck = f"r{r['row']}-c{r['col']}" if r.get("row") is not None and r.get("col") is not None else "device"
            if ck != junction.lower():
                continue
        cur = resolve_record_curation(r, meta.get(r.get("device_key")))
        if not include_discarded and cur["verdict"] == "discard":
            continue
        if not include_reference and cur["verdict"] == "reference":
            continue
        rec = dict(r)
        rec["curation"] = cur
        out.append(rec)
    return out


def _parse_series_order(samples_cfg):
    raw = samples_cfg.get("series_order") if isinstance(samples_cfg, dict) else None
    if isinstance(raw, list):
        return {str(s).lower(): i for i, s in enumerate(raw)}
    if isinstance(raw, dict):
        return {str(k).lower(): int(v) for k, v in raw.items() if isinstance(v, (int, float))}
    return {}


def _parse_junction_statuses(samples_cfg, metadata):
    raw = samples_cfg.get("junction_statuses") if isinstance(samples_cfg, dict) else None
    statuses = []
    if isinstance(raw, list) and raw:
        statuses = [str(s).strip() for s in raw if str(s).strip()]
    else:
        statuses = list(DEFAULT_JUNCTION_STATUSES)
    for dev in (metadata or {}).values():
        for jv in (dev.get("junctions") or {}).values():
            st = str((jv or {}).get("status") or "").strip()
            if st and st not in statuses:
                statuses.append(st)
    return statuses


def scan_project(project, preview=True, include_all=False):
    project = Path(project).resolve()
    raw_root = project / "data/raw"
    samples_cfg = load_samples_yaml(project)
    report_conditions = load_report_conditions(project)
    metadata = load_metadata(project)
    profiles = _load_rawviewer_profiles(project) if preview else []

    raw_records = []
    unparsed = []
    chip_stats = {}
    sealed_dates = set()

    if raw_root.is_dir():
        sealed_dates = {d.name for d in raw_root.iterdir() if d.is_dir() and (d / ".intake.log").is_file()}
        for d in sorted(raw_root.iterdir()):
            if not d.is_dir() or not DATE_DIR_RE.match(d.name):
                continue
            for f in sorted(d.iterdir()):
                if not f.is_file() or f.name in IGNORE_FILES or ARTIFACT_RE.match(f.name):
                    continue
                parsed = parse_filename(f.name)
                rel = str(f.relative_to(project))
                size = f.stat().st_size
                if not parsed:
                    unparsed.append({"date": d.name, "name": f.name, "path": rel, "size": size})
                    continue
                is_cb = parsed["row"] is not None and parsed["col"] is not None
                cid = parsed["chip_id"]
                cs = chip_stats.setdefault(cid, {"file_count": 0, "device_wide_count": 0, "junction_count": 0, "cells": set(), "dates": set(), "studies": set()})
                cs["file_count"] += 1
                cs["dates"].add(d.name)
                cs["studies"].add(parsed["study"])
                if is_cb:
                    cs["junction_count"] += 1
                    cs["cells"].add(f"r{parsed['row']}-c{parsed['col']}")
                else:
                    cs["device_wide_count"] += 1
                if not include_all and not is_real_device(cid, is_cb, samples_cfg):
                    continue
                dev_key, lot_label, series_char, lot_num = canonical_device_key(parsed["chip_id"])
                scope = "junction" if is_cb else "device"
                raw_records.append({
                    "id": len(raw_records),
                    "date": d.name,
                    "timestamp": f"{parsed['iso_date']} {parsed['time'][:2]}:{parsed['time'][2:4]}:{parsed['time'][4:6]}",
                    "instrument": parsed["inst"],
                    "raw_device": parsed["device"],
                    "chip_id": parsed["chip_id"],
                    "device_key": dev_key,
                    "lot": lot_label,
                    "series": series_char,
                    "lot_num": lot_num,
                    "scope": scope,
                    "row": parsed["row"],
                    "col": parsed["col"],
                    "study": parsed["study"],
                    "remarks": parsed["remarks"] or "",
                    "flags": parsed["flags"] or "",
                    "idx": parsed["idx"] or "",
                    "ext": parsed["ext"],
                    "name": f.name,
                    "path": rel,
                    "size": size,
                    "preview": extract_preview(f, parsed["study"], profiles=profiles) if preview else None,
                })

    devices = {}
    for r in raw_records:
        dk = r["device_key"]
        if dk not in devices:
            dev_meta = (samples_cfg.get("devices") or {}).get(r["chip_id"]) or (samples_cfg.get("devices") or {}).get(dk) or {}
            parent_id = dev_meta.get("parent") or ""
            parent_meta = (samples_cfg.get("devices") or {}).get(parent_id) or {} if parent_id else {}
            cb_meta = dev_meta.get("crossbar") or {}
            cond_entries = report_conditions.get(r["chip_id"]) or (report_conditions.get(parent_id) if parent_id else None) or []
            cond_fields = {}
            for ce in cond_entries:
                for fk, fv in ce["fields"].items():
                    cond_fields.setdefault(fk, fv)
            has_cb = isinstance(cb_meta, dict) and bool(cb_meta)
            extra = _device_extra_fields(dev_meta, parent_meta)
            for fk, fv in cond_fields.items():
                extra.setdefault(fk, fv)
            devices[dk] = {
                "id": dk,
                "lot": r["lot"],
                "series": r["series"],
                "lot_num": r["lot_num"],
                "chip_ids": set(),
                "name": dev_meta.get("name", dk),
                "substrate": dev_meta.get("substrate") or parent_meta.get("substrate") or (cb_meta.get("bottom_electrode") if has_cb else "") or "",
                "pretreatment": cond_fields.get("pretreatment") or dev_meta.get("pretreatment") or parent_meta.get("pretreatment") or "",
                "film": dev_meta.get("film") or parent_meta.get("film") or _format_condition_details(cond_fields) or None,
                "fields": extra,
                "used_in": list(dev_meta.get("used_in") or parent_meta.get("used_in") or []),
                "has_crossbar": has_cb,
                "rows": int(cb_meta.get("rows") or 0) if has_cb else 0,
                "cols": int(cb_meta.get("cols") or 0) if has_cb else 0,
                "dates": set(),
                "studies": set(),
                "study_counts": defaultdict(int),
                "file_count": 0,
                "device_wide_count": 0,
                "junction_count": 0,
                "cells": defaultdict(int),
                "cell_first_ts": {},
                "stages": {},
            }
        d = devices[dk]
        d["chip_ids"].add(r["chip_id"])
        d["dates"].add(r["date"])
        d["studies"].add(r["study"])
        d["study_counts"][r["study"]] += 1
        d["file_count"] += 1
        st_key = (r["date"], r["scope"], r["study"])
        d["stages"][st_key] = d["stages"].get(st_key, 0) + 1
        if r["scope"] == "junction":
            d["has_crossbar"] = True
            d["junction_count"] += 1
            d["rows"] = max(d["rows"], r["row"], 1)
            d["cols"] = max(d["cols"], r["col"], 1)
            ck = f"r{r['row']}-c{r['col']}"
            d["cells"][ck] += 1
            if ck not in d["cell_first_ts"] or r["timestamp"] < d["cell_first_ts"][ck]:
                d["cell_first_ts"][ck] = r["timestamp"]
        else:
            d["device_wide_count"] += 1

    series_order = _parse_series_order(samples_cfg)
    sorted_keys = sorted(
        devices.keys(),
        key=lambda k: (
            series_order.get(devices[k]["series"], 99),
            devices[k]["series"],
            -devices[k]["lot_num"],
            k,
        ),
    )

    device_list = []
    for dk in sorted_keys:
        d = devices[dk]
        stages = [
            {"date": k[0], "scope": k[1], "study": k[2], "count": v}
            for k, v in sorted(d["stages"].items())
        ]
        ordered_cells = [k for k, _ in sorted(d["cell_first_ts"].items(), key=lambda kv: (kv[1], kv[0]))]
        cell_order = {k: i + 1 for i, k in enumerate(ordered_cells)}
        device_list.append({
            "id": d["id"],
            "lot": d["lot"],
            "series": d["series"],
            "lot_num": d["lot_num"],
            "chip_ids": sorted(d["chip_ids"]),
            "name": d["name"],
            "substrate": d["substrate"],
            "pretreatment": d["pretreatment"],
            "film": d["film"],
            "fields": d["fields"],
            "used_in": d["used_in"],
            "has_crossbar": d["has_crossbar"],
            "rows": (d["rows"] or 6) if d["has_crossbar"] else 0,
            "cols": (d["cols"] or 6) if d["has_crossbar"] else 0,
            "dates": sorted(d["dates"]),
            "studies": sorted(d["studies"]),
            "study_counts": dict(d["study_counts"]),
            "file_count": d["file_count"],
            "device_wide_count": d["device_wide_count"],
            "junction_count": d["junction_count"],
            "cells": dict(d["cells"]),
            "cell_order": cell_order,
            "stages": stages,
            "sealed": bool(d["dates"]) and all(dt in sealed_dates for dt in d["dates"]),
        })

    devices_by_key = {d["id"]: d for d in device_list}
    registry = build_device_registry(samples_cfg, report_conditions, chip_stats, devices_by_key)
    batch_matrices = load_batch_matrices(project, samples_cfg, devices_by_key, sealed_dates)
    junction_statuses = _parse_junction_statuses(samples_cfg, metadata)
    curation_cfg = _parse_curation_config(samples_cfg, metadata)

    return {
        "project": project.name,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "devices": device_list,
        "registry": registry,
        "batch_matrices": batch_matrices,
        "records": raw_records,
        "metadata": metadata,
        "unparsed": unparsed,
        "config": {
            "junction_statuses": junction_statuses,
            "series_order": series_order,
            "curation": curation_cfg,
        },
    }


def selftest():
    # 1. Generic non-PDA project (catalysis / solar cells, .csv + .raw-viewer profile, non-crossbar + crossbar)
    with tempfile.TemporaryDirectory() as td0:
        p0 = Path(td0)
        (p0 / ".raw-viewer/profiles").mkdir(parents=True)
        (p0 / ".raw-viewer/profiles/gamry.yaml").write_text(
            "schema_version: 4\n"
            "variants:\n"
            "  lsv:\n"
            "    when:\n"
            "      filename_contains_all: [gamry, .lsv_]\n"
            "      content_contains_any: [Vf]\n"
            "    format:\n"
            "      extensions: [.csv]\n"
            "      delimiter: ','\n"
            "      decimal: '.'\n"
            "    rows:\n"
            "      header: 1\n"
            "      data_start: 2\n"
            "    columns:\n"
            "      vf: {header: Vf, label: Applied Potential, unit: V, quantity: voltage}\n"
            "      im: {header: Im, label: Current Density, unit: mA/cm2, quantity: current}\n"
            "    plot:\n"
            "      x: vf\n"
            "      y: [im]\n"
        )
        d0 = p0 / "data/raw/2026-11-10"
        d0.mkdir(parents=True)
        (d0 / ".intake.log").write_text("sealed\n")
        (d0 / "20261110-091500_gamry.lsv_[cat-1]_lsv.oer_r.[ph13].csv").write_text(
            "Vf,Im\n1.20,0.5\n1.50,12.4\n1.65,45.0\n"
        )
        (d0 / "20261110-093000_uvvis.abs_[cat-1]_uvvis.film.txt").write_text(
            "Wavelength (nm)\tAbsorbance (a.u.)\n400\t0.12\n500\t0.85\n600\t0.21\n"
        )
        (p0 / "docs/reports/oer-activity").mkdir(parents=True)
        (p0 / "docs/reports/samples.yaml").write_text(
            "devices:\n"
            "  cat-1:\n"
            "    kind: device\n"
            "    name: NiFe-LDH / Ni foam\n"
            "    catalyst: NiFe-LDH\n"
            "    electrolyte: 1 M KOH\n"
            "    used_in: [oer-activity]\n"
            "  ref-pt:\n"
            "    kind: reference\n"
            "    name: Pt foil ref\n"
        )
        (p0 / "docs/reports/samples.csv").write_text(
            "sample,catalyst,loading_mg_cm2,electrolyte,made,note\n"
            "cat-1,NiFe-LDH,0.35,1 M KOH,2026-11-10,baseline\n"
            "cat-2,CoFe-LDH,0.40,1 M KOH,,planned next\n"
        )
        (p0 / "docs/reports/oer-activity/samples.yaml").write_text(
            "report: oer-activity\n"
            "conditions:\n"
            "  NiFe_1MKOH:\n"
            "    devices: [cat-1]\n"
            "    planned_devices: [cat-2]\n"
            "    electrolyte: 1 M KOH\n"
            "    batches: ['B1 (2026-11-10)', 'B2 (planned)']\n"
        )
        gdata = scan_project(p0, preview=True)
        assert len(gdata["devices"]) == 1 and gdata["devices"][0]["id"] == "cat-1", gdata["devices"]
        assert gdata["devices"][0]["has_crossbar"] is False and gdata["devices"][0]["rows"] == 0
        assert gdata["devices"][0]["fields"]["catalyst"] == "NiFe-LDH"
        lsv_rec = next(r for r in gdata["records"] if r["study"] == "lsv.oer")
        assert lsv_rec["preview"]["xLabel"] == "Applied Potential (V)", lsv_rec["preview"]
        assert lsv_rec["preview"]["yLabel"] == "Current Density (mA/cm2)", lsv_rec["preview"]
        uv_rec = next(r for r in gdata["records"] if r["study"] == "uvvis.film")
        assert uv_rec["preview"]["xLabel"] == "Wavelength (nm)" and uv_rec["preview"]["yLabel"] == "Absorbance (a.u.)", uv_rec["preview"]
        mat0 = gdata["batch_matrices"][0]
        assert mat0["legend"]["measured"] == "Measured" and mat0["legend"]["planned"] == "Planned"
        pills0 = {p["id"]: p for c in mat0["conditions"] for ps in c["cells"].values() for p in ps}
        assert pills0["cat-1"]["status"] == "measured" and pills0["cat-2"]["status"] == "planned"
        assert any(f["key"] == "catalyst" and f["value"] == "NiFe-LDH" for f in pills0["cat-1"]["fields"])

    # 2. Crossbar + Batch x Condition YAML matrix (no samples.csv)
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        d1 = p / "data/raw/2026-12-01"
        d2 = p / "data/raw/2026-12-02"
        d1.mkdir(parents=True)
        d2.mkdir(parents=True)
        (d1 / ".intake.log").write_text("sealed\n")
        (d1 / "20261201-133500_inst-a.cv_[film.s16-sub.2]_cv.synth.txt").write_text(
            "Potential applied (V);Time (s);Channel.Current (A)\n0.0;0.1;1e-7\n0.5;0.2;2e-7\n"
        )
        (d2 / "20261202-133700_smu-1.dual-sweep_[top-film.s16-sub.2_r2-c3]_iv.sweep_r.[skim]_001.txt").write_text(
            "LabVIEW Measurement\n***End_of_Header***\nX_Value\tUntitled\tUntitled 1\tUntitled 2\tComment\n"
            "\t0.00\t1e-9\t0\tVoltage list: 0.00;0.05;1.00;0.00;-1.00;0.00 | Compliance level: 0.000100\n"
            "\t0.05\t1e-6\t1\n"
        )
        (p / "docs/reports/cond-s").mkdir(parents=True)
        (p / "docs/reports/samples.yaml").write_text(
            "devices:\n"
            "  film.s16-sub.2:\n"
            "    kind: device\n"
            "    name: Film s16\n"
            "    substrate: FTO\n"
            "    pretreatment: plasma\n"
            "    film: Polymer + CA 0.25V 60s\n"
            "    used_in: [cond-s]\n"
            "  top-film.s16-sub.2:\n"
            "    kind: device\n"
            "    parent: film.s16-sub.2\n"
            "    name: Crossbar s16\n"
            "    crossbar: {rows: 6, cols: 6, bottom_electrode: FTO, top_electrode: Au}\n"
            "    used_in: [cond-s]\n"
        )
        (p / "docs/reports/cond-s/samples.yaml").write_text(
            "report: cond-s\n"
            "conditions:\n"
            "  cond_025v_60s:\n"
            "    devices: [film.s16-sub.2, top-film.s16-sub.2]\n"
            "    pretreatment: O2 plasma\n"
            "    deposition: 10 cycles\n"
            "    anneal: 80 C\n"
        )
        save_device_metadata(p, "s16-sub.2", {"r2-c3": {"status": "ok", "flags": ["volatile"], "note": "good"}})
        data = scan_project(p, preview=True)
        assert data["metadata"]["s16-sub.2"]["junctions"]["r2-c3"]["status"] == "ok"
        iv_rec = [r for r in data["records"] if r["study"] == "iv.sweep"][0]
        assert iv_rec["preview"]["vRange"] == "±1 V"
        reg = {r["device_id"]: r for r in data["registry"]}
        assert set(reg) == {"film.s16-sub.2", "top-film.s16-sub.2"}
        assert reg["top-film.s16-sub.2"]["parent"] == "film.s16-sub.2"
        assert reg["top-film.s16-sub.2"]["measured_junctions"] == 1
        assert reg["top-film.s16-sub.2"]["total_junctions"] == 36
        assert data["devices"][0]["has_crossbar"] is True
        assert data["devices"][0]["sealed"] is False

        # Empty batch_matrices when report samples.yaml has neither conditions nor batches
        (p / "docs/reports/cond-s/samples.yaml").write_text("report: cond-s\nremarks:\n  iv: {pattern: skim}\n")
        assert scan_project(p, preview=False)["batch_matrices"] == []

        # Multi-batch YAML matrix
        d3 = p / "data/raw/2026-12-03"
        d3.mkdir(parents=True)
        (d3 / ".intake.log").write_text("sealed\n")
        (d3 / "20261203-100000_inst-a.cv_[film.s17-sub.2]_cv.synth.txt").write_text("Potential applied (V);Channel.Current (A)\n0;1e-7\n")
        (d3 / "20261203-101000_smu-1.dual-sweep_[top-film.s17-sub.2_r1-c1]_iv.sweep.txt").write_text("LabVIEW Measurement\n***End_of_Header***\nX_Value\tU\tI\n\t0\t1e-9\n")
        (d1 / "20261201-090000_inst-a.cv_[film.s15-sub.2]_cv.synth.txt").write_text("Potential applied (V);Channel.Current (A)\n0;1e-7\n")
        (p / "docs/reports/samples.yaml").write_text(
            "devices:\n"
            "  film.s15-sub.2:\n    kind: device\n    name: Film s15\n"
            "  film.s16-sub.2:\n    kind: device\n    name: Film s16\n"
            "  top-film.s16-sub.2:\n    kind: device\n    parent: film.s16-sub.2\n    crossbar: {rows: 6, cols: 6}\n"
            "  film.s17-sub.2:\n    kind: device\n    name: Film s17\n"
            "  top-film.s17-sub.2:\n    kind: device\n    parent: film.s17-sub.2\n    crossbar: {rows: 6, cols: 6}\n"
        )
        (p / "docs/reports/cond-s/samples.yaml").write_text(
            "report: cond-s\n"
            "conditions:\n"
            "  C0_anchor:\n"
            "    devices: [film.s16-sub.2, top-film.s16-sub.2]\n"
            "    batches: ['B1 (2026-12-01)']\n"
            "  C2_120s:\n"
            "    devices: [film.s17-sub.2, top-film.s17-sub.2]\n"
            "    planned_devices: [film.s24-sub.2, film.s26-sub.2]\n"
            "    batches: ['B2 (2026-12-03)', 'B3 (planned)', 'B4 x2 s2s (planned)']\n"
            "  C1_60s:\n"
            "    devices: []\n"
            "    planned_devices: [film.s21-sub.2, film.s28-sub.2, film.s30-sub.2]\n"
            "    batches: ['B3 (planned)', 'B5 x2 s2s (planned)']\n"
            "  retired_s15:\n"
            "    devices: [film.s15-sub.2]\n"
            "    status: retired from main comparison\n"
        )
        mdata = scan_project(p, preview=False)
        mat = mdata["batch_matrices"][0]
        assert [b["id"] for b in mat["batches"]] == ["B1", "B2", "B3", "B4", "B5", "Retired"], mat["batches"]
        by_c = {c["id"]: c for c in mat["conditions"]}
        c0_b1 = by_c["C0_anchor"]["cells"]["B1"]
        assert c0_b1[0]["pill_id"] == "s16" and c0_b1[0]["device_id"] == "top-film.s16-sub.2", c0_b1
        assert [x["pill_id"] for x in by_c["C2_120s"]["cells"]["B4"]] == ["s24", "s26"]
        assert [x["pill_id"] for x in by_c["C1_60s"]["cells"]["B3"]] == ["s21"]
        assert [x["pill_id"] for x in by_c["C1_60s"]["cells"]["B5"]] == ["s28", "s30"]
        assert by_c["retired_s15"]["cells"]["Retired"][0]["status"] == "retired"

    # 3. Schema-driven All-Samples Matrix (samples.csv + matrix: config + 6-digit DDMMYY + .quarantine)
    with tempfile.TemporaryDirectory() as td2:
        p2 = Path(td2)
        for sub in ("2026-05-12", "2026-10-05", "2026-10-06", "2026-12-01", "2026-10-06/.quarantine"):
            (p2 / "data/raw" / sub).mkdir(parents=True)
        (p2 / "data/raw/2026-05-12/20260512-100000_smu-1.dual-sweep_[ctrl.c1-sub.1_r1-c1]_iv.sweep.txt").write_text(
            "LabVIEW Measurement\n***End_of_Header***\nX_Value\tU\tI\n\t0\t1e-9\n"
        )
        (p2 / "data/raw/2026-10-05/20261005-142100_inst-a.cv_[film.s13-sub.2]_cv.dep_r.[5cycles].txt").write_text(
            "Potential applied (V);Time (s);Channel.Current (A);Scan\n0.0;0;1e-7;1\n0.5;10;2e-7;5\n"
        )
        (p2 / "data/raw/2026-10-05/20261005-150700_inst-a.cv_[film.s13-sub.2]_cv.dep_r.[5cycles].txt").write_text(
            "Potential applied (V);Time (s);Channel.Current (A);Scan\n0.0;0;1e-7;1\n0.5;10;2e-7;5\n"
        )
        (p2 / "data/raw/2026-10-05/20261005-151800_inst-a.ca_[film.s13-sub.2]_ca.treat_r.[0.25V-60s].txt").write_text(
            "Time (s);Channel.Potential (V);Channel.Current (A)\n0.0;0.25;1e-6\n60.0;0.25;1e-6\n"
        )
        (p2 / "data/raw/2026-10-06/061026-140302_smu-1.dual-sweep_[top-film.s13-sub.2_r1-c1]_iv.sweep_r.[skim]_001.txt").write_text(
            "LabVIEW Measurement\n***End_of_Header***\nX_Value\tU\tI\n\t0\t1e-9\n\t1\t1e-6\n"
        )
        (p2 / "data/raw/2026-10-06/061026-000000_smu-1.dual-sweep_[top-film.s13-sub.2_r1-c2]_iv.sweep.txt").write_bytes(b"")
        (p2 / "data/raw/2026-10-06/.quarantine/061026-000000_smu-1.dual-sweep_[top-film.s13-sub.2_r1-c3]_iv.sweep.txt").write_text("x\n")
        (p2 / "data/raw/2026-12-01/20261201-090000_inst-a.cv_[film.s15-sub.2]_cv.dep.txt").write_text(
            "Potential applied (V);Time (s);Channel.Current (A);Scan\n0.0;0;1e-7;10\n"
        )
        (p2 / "data/raw/2026-12-01/20261201-091000_inst-a.ca_[film.s15-sub.2]_ca.treat.txt").write_text(
            "Time (s);Channel.Potential (V);Channel.Current (A)\n0.0;0.25;1e-6\n60.0;0.25;1e-6\n"
        )
        (p2 / "docs/reports/cond-study").mkdir(parents=True)
        (p2 / "docs/reports/samples.yaml").write_text(
            "matrix:\n"
            "  title: 'All Samples Matrix'\n"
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
            "  condition_fields:\n"
            "    treat: ca\n"
            "    dep: cycles\n"
            "  status_labels:\n"
            "    primary: 'Primary data'\n"
            "    made: 'Fabricated only'\n"
            "    planned: 'Planned'\n"
            "devices:\n"
            "  film.s13-sub.2:\n    kind: device\n    name: Film s13\n"
            "  top-film.s13-sub.2:\n    kind: device\n    parent: film.s13-sub.2\n    crossbar: {rows: 6, cols: 6, bottom_electrode: FTO, top_electrode: Au}\n"
            "  film.s15-sub.2:\n    kind: device\n    name: Film s15\n"
        )
        (p2 / "docs/reports/cond-study/samples.yaml").write_text(
            "report: cond-study\n"
            "conditions:\n"
            "  C2_120s:\n"
            "    devices: []\n"
            "    planned_devices: [film.s24-sub.2, film.s26-sub.2]\n"
            "    dep: '10 cycles'\n"
            "    treat: '+0.35 V, 120 s'\n"
            "    batches: ['B3 (planned)', 'B4 x2 s2s (planned)']\n"
        )
        (p2 / "docs/reports/samples.csv").write_text(
            "sample,pretreatment,top_electrode,cycles,ca,made,note\n"
            "s1,none,Au,10,+0.20V-60s,2026-05-11,manual note\n"
            "s3,none,Au,10,0.25V-60s,,no date yet\n"
            "s7,none,Au,5,0.25V-60s,2026-08-10,made without raw\n"
            "s13,none,Au,,,,\n"
            "s15,plasma,TBD,,,,\n"
        )
        all_data = scan_project(p2, preview=False)
        recs_s13 = [r for r in all_data["records"] if r["device_key"] == "s13-sub.2" and r["study"] == "iv.sweep" and r["size"] > 0]
        assert len(recs_s13) == 1 and recs_s13[0]["timestamp"] == "2026-10-06 14:03:02", recs_s13
        devs_map = {d["id"]: d for d in all_data["devices"]}
        assert devs_map["s13-sub.2"]["cells"].get("r1-c1") == 1 and devs_map["s13-sub.2"]["junction_count"] == 2
        assert "c1-sub.1" in devs_map
        amat = all_data["batch_matrices"][0]
        assert amat["report"] == "all-samples" and amat["kind"] == "all-samples"
        assert [b["id"] for b in amat["batches"]] == ["unscheduled", "2026-05-11", "2026-08-10", "2026-10-05", "2026-12-01", "planned:B4"], amat["batches"]
        pills_by_id = {p["id"]: p for c in amat["conditions"] for ps in c["cells"].values() for p in ps}
        assert set(pills_by_id) == {"s1", "s3", "s7", "s13", "s15", "s24", "s26"}, set(pills_by_id)
        assert pills_by_id["s1"]["status"] == "made" and pills_by_id["s3"]["col"] == "unscheduled"
        p13 = pills_by_id["s13"]
        assert p13["status"] == "measured" and p13["primary_count"] == 1 and p13["primary_days"] == ["2026-10-06"]
        assert p13["device_key"] == "s13-sub.2" and p13["device_id"] == "top-film.s13-sub.2"
        assert pills_by_id["s15"]["status"] == "made" and pills_by_id["s24"]["status"] == "planned"
        row_025_10 = next(c for c in amat["conditions"] if c["id"] == "+0.25 V, 60 s · 10 cycles")
        assert [p["id"] for p in row_025_10["cells"]["2026-10-05"]] == ["s13"]

        # 4. Condition-group + per-file curation precedence & partial save preservation
        f_bad = "061026-140302_smu-1.dual-sweep_[top-film.s13-sub.2_r1-c1]_iv.sweep_r.[skim]_001.txt"
        save_device_metadata(
            p2,
            "s13-sub.2",
            junctions_dict={"r1-c1": {"status": "ok", "flags": ["volatile"], "note": ""}},
            conditions_dict={"r1-c1 | iv.sweep": {"verdict": "reference", "flags": ["sub-threshold"], "note": ""}},
            files_dict={f_bad: {"verdict": "discard", "flags": ["contact-lost"], "note": "probe slipped"}},
        )
        # Re-saving junctions alone preserves conditions & files
        save_device_metadata(p2, "s13-sub.2", junctions_dict={"r1-c1": {"status": "ok", "flags": ["volatile"], "note": "kept"}})
        cscan = scan_project(p2, preview=False)
        assert cscan["metadata"]["s13-sub.2"]["conditions"]["r1-c1 | iv.sweep"]["verdict"] == "reference"
        assert cscan["metadata"]["s13-sub.2"]["files"][f_bad]["verdict"] == "discard"
        kept = filter_curated_records(cscan, device="s13-sub.2", include_discarded=False)
        assert all(r["name"] != f_bad for r in kept), kept
        all_with_disc = filter_curated_records(cscan, device="s13-sub.2", include_discarded=True)
        match_bad = next(r for r in all_with_disc if r["name"] == f_bad)
        assert match_bad["curation"]["verdict"] == "discard" and match_bad["curation"]["source"] == "file"
        assert "sub-threshold" in match_bad["curation"]["flags"] and "contact-lost" in match_bad["curation"]["flags"]
    print("selftest passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    else:
        sys.exit("device_browser is a library for rstack_dashboard.py. Build the dashboard with rstack_dashboard.py <project>.")

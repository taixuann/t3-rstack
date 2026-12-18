#!/usr/bin/env python3
"""Read the device data of a project: file-name parser, crossbar junctions, previews, junction metadata.

A library for rstack_dashboard.py (the Devices view). It has no interface of its own.
Reads (never modifies) <PROJECT_DIR>/data/raw/YYYY-MM-DD/ and <PROJECT_DIR>/data/metadata/*.yaml.
save_device_metadata() is the only writer: it writes <PROJECT_DIR>/data/metadata/<device>.yaml.

Usage: device_browser.py --selftest
"""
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
    r"^(?P<date>\d{8})-(?P<time>\d{6})_"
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
ARTIFACT_RE = re.compile(r"^(backup.*|.*\.tmp|~.*)$")
IGNORE_FILES = {".DS_Store", ".intake.log"}


def parse_filename(name):
    m = FNAME_RE.match(name)
    if not m:
        return None
    d = m.groupdict()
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
    dev_meta = (samples_cfg.get("devices") or {}).get(chip_id) or {}
    kind = dev_meta.get("kind")
    if kind in ("electrode", "coupon", "benchmark"):
        return False
    if kind == "device" or is_crossbar:
        return True
    return bool(SERIAL_TAG_RE.search(chip_id))


def canonical_device_key(chip_id):
    m = SERIAL_TAG_RE.search(chip_id)
    if m:
        lot = f"{m.group('lot')}{m.group('num')}"
        sub = m.group("sub")
        key = f"{lot}-{sub}" if sub else lot
        return key, lot, m.group("lot"), int(m.group("num"))
    return chip_id, chip_id, "z", 0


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


_PREVIEWS = {}


def extract_preview(path, study):
    """Cached per (path, mtime, size): a long-running dashboard server re-scans on every page load."""
    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size, study)
    if key not in _PREVIEWS:
        _PREVIEWS[key] = _extract_preview(path, study)
    return _PREVIEWS[key]


def _extract_preview(path, study):
    if path.suffix.lower() != ".txt":
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = [f.readline() for _ in range(15000)]
    except OSError:
        return None
    lines = [l.rstrip("\r\n") for l in lines if l]
    if not lines:
        return None

    if lines[0].startswith("LabVIEW Measurement"):
        hdr_end = -1
        for i, l in enumerate(lines[:60]):
            if l.startswith("***End_of_Header***"):
                hdr_end = i
        if hdr_end == -1 or hdr_end + 2 >= len(lines):
            return None
        comment_str = ""
        first_data = lines[hdr_end + 2].split("\t")
        if len(first_data) >= 5:
            comment_str = first_data[4]
        sweep_str, step_str, comp_str, v_range = parse_keithley_comment(comment_str)

        xs, ys = [], []
        for l in lines[hdr_end + 2:]:
            parts = l.split("\t")
            if len(parts) < 3:
                continue
            try:
                v = float(parts[1])
                c = float(parts[2])
            except ValueError:
                continue
            if math.isfinite(v) and math.isfinite(c):
                xs.append(v)
                ys.append(c)
        if not xs:
            return None
        if not sweep_str:
            sweep_str, step_str, v_range = summarize_voltage_sweep(xs)
        dxs, dys = downsample(xs, ys)
        abs_y = [abs(y) for y in ys]
        return {
            "kind": "iv",
            "xLabel": "Voltage (V)",
            "yLabel": "Current (A)",
            "nPts": len(xs),
            "vRange": v_range or "",
            "sweep": sweep_str or "",
            "step": step_str or "",
            "compliance": comp_str or "",
            "iMax": float(f"{max(abs_y):.3e}"),
            "x": dxs,
            "y": dys,
        }

    if ";" in lines[0]:
        cols = [c.strip() for c in lines[0].split(";")]
        col_idx = {c: i for i, c in enumerate(cols)}
        is_ca = study.startswith("ca.")
        x_col = "Time (s)" if is_ca else "Potential applied (V)"
        y_col = "WE(1).Current (A)"
        if x_col not in col_idx or y_col not in col_idx:
            return None
        xi, yi = col_idx[x_col], col_idx[y_col]
        xs, ys = [], []
        for l in lines[1:]:
            parts = l.split(";")
            if len(parts) <= max(xi, yi):
                continue
            try:
                xv = float(parts[xi])
                yv = float(parts[yi])
            except ValueError:
                continue
            if math.isfinite(xv) and math.isfinite(yv):
                xs.append(xv)
                ys.append(yv)
        if not xs:
            return None
        dxs, dys = downsample(xs, ys)
        return {
            "kind": "ca" if is_ca else "cv",
            "xLabel": x_col,
            "yLabel": "Current (A)",
            "nPts": len(xs),
            "vRange": "",
            "sweep": "",
            "step": "",
            "compliance": "",
            "iMax": float(f"{max(abs(y) for y in ys):.3e}"),
            "x": dxs,
            "y": dys,
        }
    return None


def load_samples_yaml(project):
    p = project / "docs/reports/samples.yaml"
    if not p.exists() or yaml is None:
        return {}
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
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
            fields = {str(k): str(v) for k, v in cval.items() if k != "devices" and v is not None and str(v).strip()}
            for did in devs:
                by_dev[str(did)].append({"report": rep, "condition": str(cname), "fields": fields})
    return by_dev


def _format_condition_details(fields):
    """Compact summary of non-pretreatment condition fields (deposition, protonation, etc.)."""
    parts = []
    for k, v in fields.items():
        if k in ("pretreatment", "status"):
            continue
        label = k.replace("_", " ")
        parts.append(f"{label}: {v}")
    return " · ".join(parts)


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
        return (
            1 if is_cb else 0,
            1 if did.startswith("cu-ec-") else 0,
            1 if (has_junc and did in chip_ids) else 0,
            did,
        )
    return max(member_ids, key=_score)


def load_batch_matrices(project, samples_cfg, devices_by_key, sealed_dates):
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
                if k not in ("devices", "planned_devices", "batches") and v is not None and str(v).strip()
            }

            # Group devices and planned_devices by canonical_device_key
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
                if not total_junc and in_devices and int(dev_obj.get("junction_count", 0)) > 0:
                    total_junc = int(dev_obj.get("rows", 6)) * int(dev_obj.get("cols", 6))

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
                    or _format_condition_details(cond_fields)
                    or ""
                )
                pretreatment = str(
                    cval.get("pretreatment")
                    or (dev_obj.get("pretreatment") if in_devices else "")
                    or meta.get("pretreatment")
                    or parent_meta.get("pretreatment")
                    or ""
                )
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
                    "junction_count": int(dev_obj.get("junction_count", 0)) if in_devices else 0,
                    "measured_junctions": len(dev_obj.get("cells") or {}) if in_devices else 0,
                    "total_junctions": total_junc,
                    "dates": dates,
                    "film": film,
                    "pretreatment": pretreatment,
                    "cv_deposition": str(cval.get("cv_deposition") or ""),
                    "ca_protonation": str(cval.get("ca_protonation") or ""),
                    "name": str(meta.get("name") or (dev_obj.get("name") if in_devices else "") or preferred_id),
                    "condition": cname,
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

            # 1. Assign measured/registered devices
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

            # 2. Assign planned_devices to planned batches
            planned_only = [dk for dk in plan_order if dk not in meas_grouped]
            if planned_only:
                planned_batches = [b for b in cond_batches if b["planned"]]
                if not planned_batches and not cond_batches:
                    planned_batches = [b for b in top_batch_specs if b["planned"]]
                planned_pills = [_make_pill(dk, plan_grouped[dk], from_planned=True) for dk in planned_only]
                used_slots = {b["id"]: 0 for b in planned_batches}
                unassigned = []
                for pill in planned_pills:
                    eb = pill["_explicit_batch"]
                    if eb:
                        eb_spec = _parse_batch_spec(eb)
                        matched = next((b for b in planned_batches if b["id"] == eb_spec["id"]), None)
                        if matched is None:
                            _ensure_col(eb_spec)
                            matched = eb_spec
                        else:
                            used_slots[matched["id"]] += 1
                        _add_to_batch(pill, matched["id"], matched["label"])
                    else:
                        unassigned.append(pill)

                if unassigned:
                    if not planned_batches:
                        for pill in unassigned:
                            _add_to_batch(pill, "Planned", "Planned")
                    else:
                        rem_by_b = {b["id"]: max(0, b["slots"] - used_slots[b["id"]]) for b in planned_batches}
                        total_rem = sum(rem_by_b.values())
                        if len(unassigned) >= total_rem and total_rem > 0:
                            slots = [b for b in planned_batches for _ in range(rem_by_b[b["id"]])]
                            for i, pill in enumerate(unassigned):
                                b = slots[min(i, len(slots) - 1)]
                                _add_to_batch(pill, b["id"], b["label"])
                        else:
                            multi_slots = [b for b in planned_batches if b["slots"] > 1 for _ in range(rem_by_b[b["id"]])]
                            if len(multi_slots) >= len(unassigned):
                                chosen = multi_slots[-len(unassigned):]
                            else:
                                all_slots = [b for b in planned_batches for _ in range(max(1, rem_by_b[b["id"]]))]
                                chosen = all_slots[-len(unassigned):]
                            for pill, b in zip(unassigned, chosen):
                                _add_to_batch(pill, b["id"], b["label"])

            cond_rows.append({
                "id": cname,
                "pretreatment": str(cval.get("pretreatment") or ""),
                "cv_deposition": str(cval.get("cv_deposition") or ""),
                "ca_protonation": str(cval.get("ca_protonation") or ""),
                "status": c_status,
                "retired": is_retired_cond,
                "fields": cond_fields,
                "cells": cells,
            })

        # Ensure fallback columns exist only if used by a pill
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
    """Load per-device junction flags & notes from <project>/data/metadata/*.yaml."""
    meta_dir = project / "data/metadata"
    out = {}
    if not meta_dir.is_dir() or yaml is None:
        return out
    for p in sorted(meta_dir.glob("*.yaml")):
        try:
            doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            dev_id = doc.get("device") or p.stem
            out[dev_id] = {"device": dev_id, "junctions": doc.get("junctions") or {}}
        except Exception:
            continue
    return out


def save_device_metadata(project, device_id, junctions_dict):
    """Write <project>/data/metadata/<device_id>.yaml cleanly."""
    meta_dir = project / "data/metadata"
    meta_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", device_id)
    out_path = meta_dir / f"{safe_name}.yaml"
    payload = {
        "device": device_id,
        "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "junctions": junctions_dict,
    }
    if yaml is not None:
        out_path.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
    else:
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out_path


def scan_project(project, preview=True, include_all=False):
    project = Path(project).resolve()
    raw_root = project / "data/raw"
    samples_cfg = load_samples_yaml(project)
    report_conditions = load_report_conditions(project)
    metadata = load_metadata(project)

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
                    "timestamp": f"{parsed['date'][:4]}-{parsed['date'][4:6]}-{parsed['date'][6:8]} {parsed['time'][:2]}:{parsed['time'][2:4]}:{parsed['time'][4:6]}",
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
                    "preview": extract_preview(f, parsed["study"]) if preview else None,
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
            devices[dk] = {
                "id": dk,
                "lot": r["lot"],
                "series": r["series"],
                "lot_num": r["lot_num"],
                "chip_ids": set(),
                "name": dev_meta.get("name", dk),
                "substrate": dev_meta.get("substrate") or parent_meta.get("substrate") or cb_meta.get("bottom_electrode") or "",
                "pretreatment": cond_fields.get("pretreatment") or dev_meta.get("pretreatment") or parent_meta.get("pretreatment") or "",
                "film": dev_meta.get("film") or parent_meta.get("film") or _format_condition_details(cond_fields) or None,
                "used_in": list(dev_meta.get("used_in") or parent_meta.get("used_in") or []),
                "rows": int(cb_meta.get("rows", 6)),
                "cols": int(cb_meta.get("cols", 6)),
                "dates": set(),
                "studies": set(),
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
        d["file_count"] += 1
        st_key = (r["date"], r["scope"], r["study"])
        d["stages"][st_key] = d["stages"].get(st_key, 0) + 1
        if r["scope"] == "junction":
            d["junction_count"] += 1
            d["rows"] = max(d["rows"], r["row"])
            d["cols"] = max(d["cols"], r["col"])
            ck = f"r{r['row']}-c{r['col']}"
            d["cells"][ck] += 1
            if ck not in d["cell_first_ts"] or r["timestamp"] < d["cell_first_ts"][ck]:
                d["cell_first_ts"][ck] = r["timestamp"]
        else:
            d["device_wide_count"] += 1

    series_order = {"q": 0, "n": 1, "c": 2}
    sorted_keys = sorted(
        devices.keys(),
        key=lambda k: (series_order.get(devices[k]["series"], 9), -devices[k]["lot_num"], k),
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
            "used_in": d["used_in"],
            "rows": d["rows"],
            "cols": d["cols"],
            "dates": sorted(d["dates"]),
            "studies": sorted(d["studies"]),
            "file_count": d["file_count"],
            "device_wide_count": d["device_wide_count"],
            "junction_count": d["junction_count"],
            "cells": dict(d["cells"]),
            "cell_order": cell_order,
            "stages": stages,
            "sealed": bool(d["dates"]) and all(dt in sealed_dates for dt in d["dates"]),
        })

    devices_by_key = {d["id"]: d for d in device_list}
    registry = build_device_registry(samples_cfg, report_conditions, chip_stats, devices)
    batch_matrices = load_batch_matrices(project, samples_cfg, devices_by_key, sealed_dates)

    return {
        "project": project.name,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "devices": device_list,
        "registry": registry,
        "batch_matrices": batch_matrices,
        "records": raw_records,
        "metadata": metadata,
        "unparsed": unparsed,
    }


def selftest():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        d1 = p / "data/raw/2026-12-01"
        d2 = p / "data/raw/2026-12-02"
        d1.mkdir(parents=True)
        d2.mkdir(parents=True)
        (d1 / ".intake.log").write_text("sealed\n")
        (d1 / "20261201-133500_autolab-usth.cv_[pda.q16-ito.2]_cv.deposition.txt").write_text(
            "Potential applied (V);Time (s);WE(1).Current (A)\n0.0;0.1;1e-7\n0.5;0.2;2e-7\n"
        )
        (d2 / "20261202-133700_keithley-2400.dual-sweep_[cu-ec-pda.q16-ito.2_r2-c3]_iv.dual-sweep_r.[skim]_001.txt").write_text(
            "LabVIEW Measurement\n***End_of_Header***\nX_Value\tUntitled\tUntitled 1\tUntitled 2\tComment\n"
            "\t0.00\t1e-9\t0\tVoltage list: 0.00;0.05;1.00;0.00;-1.00;0.00 | Compliance level: 0.000100\n"
            "\t0.05\t1e-6\t1\n"
        )
        (p / "docs/reports/cond-q").mkdir(parents=True)
        (p / "docs/reports/samples.yaml").write_text(
            "devices:\n"
            "  pda.q16-ito.2:\n"
            "    kind: device\n"
            "    name: PDA q16\n"
            "    substrate: ITO\n"
            "    pretreatment: plasma\n"
            "    film: PDA + CA 0.25V 60s\n"
            "    used_in: [cond-q]\n"
            "  cu-ec-pda.q16-ito.2:\n"
            "    kind: device\n"
            "    parent: pda.q16-ito.2\n"
            "    name: Crossbar q16\n"
            "    crossbar: {rows: 6, cols: 6, bottom_electrode: ITO, top_electrode: Cu/eC}\n"
            "    used_in: [cond-q]\n"
        )
        (p / "docs/reports/cond-q/samples.yaml").write_text(
            "report: cond-q\n"
            "conditions:\n"
            "  plasma_025v_60s:\n"
            "    devices: [pda.q16-ito.2, cu-ec-pda.q16-ito.2]\n"
            "    pretreatment: plasma before CV\n"
            "    cv_deposition: 10 cycles\n"
            "    ca_protonation: '+0.25 V, 60 s'\n"
        )
        save_device_metadata(p, "q16-ito.2", {"r2-c3": {"status": "ok", "flags": ["volatile"], "note": "good"}})
        data = scan_project(p, preview=True)
        assert data["metadata"]["q16-ito.2"]["junctions"]["r2-c3"]["status"] == "ok"
        iv_rec = [r for r in data["records"] if r["study"] == "iv.dual-sweep"][0]
        assert iv_rec["preview"]["vRange"] == "±1 V"
        reg = {r["device_id"]: r for r in data["registry"]}
        assert set(reg) == {"pda.q16-ito.2", "cu-ec-pda.q16-ito.2"}
        assert reg["cu-ec-pda.q16-ito.2"]["parent"] == "pda.q16-ito.2"
        assert reg["cu-ec-pda.q16-ito.2"]["substrate"] == "ITO"
        assert reg["cu-ec-pda.q16-ito.2"]["pretreatment"] == "plasma before CV"
        assert reg["cu-ec-pda.q16-ito.2"]["measured_junctions"] == 1
        assert reg["cu-ec-pda.q16-ito.2"]["total_junctions"] == 36
        assert reg["pda.q16-ito.2"]["device_wide_count"] == 1
        # q16 has files in both sealed 2026-12-01 and unsealed 2026-12-02 -> sealed is False
        assert data["devices"][0]["sealed"] is False

        # Empty batch_matrices when report samples.yaml has neither conditions nor batches
        (p / "docs/reports/cond-q/samples.yaml").write_text("report: cond-q\nremarks:\n  iv: {pattern: skim}\n")
        assert scan_project(p, preview=False)["batch_matrices"] == []

        # Full Batch x Condition matrix with sealed, measured, planned, and retired devices
        d3 = p / "data/raw/2026-12-03"
        d3.mkdir(parents=True)
        (d3 / ".intake.log").write_text("sealed\n")
        (d3 / "20261203-100000_autolab-usth.cv_[pda.q17-ito.2]_cv.deposition.txt").write_text("Potential applied (V);WE(1).Current (A)\n0;1e-7\n")
        (d3 / "20261203-101000_keithley-2400.dual-sweep_[cu-ec-pda.q17-ito.2_r1-c1]_iv.dual-sweep.txt").write_text("LabVIEW Measurement\n***End_of_Header***\nX_Value\tU\tI\n\t0\t1e-9\n")
        (d1 / "20261201-090000_autolab-usth.cv_[pda.q15-ito.2]_cv.deposition.txt").write_text("Potential applied (V);WE(1).Current (A)\n0;1e-7\n")
        (p / "docs/reports/samples.yaml").write_text(
            "devices:\n"
            "  pda.q15-ito.2:\n    kind: device\n    name: PDA q15\n"
            "  pda.q16-ito.2:\n    kind: device\n    name: PDA q16\n"
            "  cu-ec-pda.q16-ito.2:\n    kind: device\n    parent: pda.q16-ito.2\n    crossbar: {rows: 6, cols: 6}\n"
            "  pda.q17-ito.2:\n    kind: device\n    name: PDA q17\n"
            "  cu-ec-pda.q17-ito.2:\n    kind: device\n    parent: pda.q17-ito.2\n    crossbar: {rows: 6, cols: 6}\n"
        )
        (p / "docs/reports/cond-q/samples.yaml").write_text(
            "report: cond-q\n"
            "conditions:\n"
            "  C0_anchor:\n"
            "    devices: [pda.q16-ito.2, cu-ec-pda.q16-ito.2]\n"
            "    pretreatment: plasma\n"
            "    cv_deposition: 10 cycles\n"
            "    ca_protonation: '+0.25 V, 60 s'\n"
            "    batches: ['B1 (2026-12-01)']\n"
            "  C2_120s:\n"
            "    devices: [pda.q17-ito.2, cu-ec-pda.q17-ito.2]\n"
            "    planned_devices: [pda.q24-ito.2, pda.q26-ito.2]\n"
            "    pretreatment: plasma\n"
            "    cv_deposition: 10 cycles\n"
            "    ca_protonation: '+0.35 V, 120 s'\n"
            "    batches: ['B2 (2026-12-03)', 'B3 (planned)', 'B4 x2 s2s (planned)']\n"
            "  C1_60s:\n"
            "    devices: []\n"
            "    planned_devices: [pda.q21-ito.2, pda.q28-ito.2, pda.q30-ito.2]\n"
            "    pretreatment: plasma\n"
            "    cv_deposition: 10 cycles\n"
            "    ca_protonation: '+0.35 V, 60 s'\n"
            "    batches: ['B3 (planned)', 'B5 x2 s2s (planned)']\n"
            "  retired_q15:\n"
            "    devices: [pda.q15-ito.2]\n"
            "    pretreatment: none\n"
            "    status: retired from main comparison\n"
        )
        mdata = scan_project(p, preview=False)
        devs_by_id = {d["id"]: d for d in mdata["devices"]}
        assert devs_by_id["q17-ito.2"]["sealed"] is True
        assert devs_by_id["q16-ito.2"]["sealed"] is False
        assert len(mdata["batch_matrices"]) == 1
        mat = mdata["batch_matrices"][0]
        assert [b["id"] for b in mat["batches"]] == ["B1", "B2", "B3", "B4", "B5", "Retired"], mat["batches"]
        by_c = {c["id"]: c for c in mat["conditions"]}
        c0_b1 = by_c["C0_anchor"]["cells"]["B1"]
        assert len(c0_b1) == 1 and c0_b1[0]["pill_id"] == "q16" and c0_b1[0]["device_id"] == "cu-ec-pda.q16-ito.2", c0_b1
        assert c0_b1[0]["status"] == "measured" and c0_b1[0]["sealed"] is False and c0_b1[0]["in_devices"] is True
        c2_b2 = by_c["C2_120s"]["cells"]["B2"]
        assert len(c2_b2) == 1 and c2_b2[0]["pill_id"] == "q17" and c2_b2[0]["status"] == "sealed" and c2_b2[0]["sealed"] is True
        assert "B3" not in by_c["C2_120s"]["cells"], by_c["C2_120s"]["cells"]
        assert [x["pill_id"] for x in by_c["C2_120s"]["cells"]["B4"]] == ["q24", "q26"], by_c["C2_120s"]["cells"]["B4"]
        assert all(x["planned"] and x["status"] == "planned" and not x["in_devices"] for x in by_c["C2_120s"]["cells"]["B4"])
        assert [x["pill_id"] for x in by_c["C1_60s"]["cells"]["B3"]] == ["q21"]
        assert [x["pill_id"] for x in by_c["C1_60s"]["cells"]["B5"]] == ["q28", "q30"]
        assert by_c["retired_q15"]["cells"]["Retired"][0]["status"] == "retired"
    print("selftest passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    else:
        sys.exit("device_browser is a library for rstack_dashboard.py. Build the dashboard with rstack_dashboard.py <project>.")

"""Case discovery and ``result.json`` assembly.

The platform hands each case to the skill as ``/input/case.json`` plus a
``task.md`` and a small tree of inputs.  ``case.json`` also carries the
``output_contract`` for that case, which differs between cases; this module
discovers the inputs defensively and fills every field the contract names.
"""

from __future__ import annotations

import glob
import json
import os
import re

_IMAGE_EXT = (".svg", ".png", ".pdf", ".jpg", ".jpeg", ".webp", ".eps")
_FIGURE_CONTAINER_KEYS = ("figures", "series", "panels", "items", "screens",
                          "files", "drawings")
_STYLE_KEYS = ("style", "style_json", "style_sheet", "stylesheet",
               "reference_style", "tokens", "design")
_ASSET_KEYS = ("assets_map", "asset_map", "assets", "asset_mapping",
               "materials", "material_map")
_TERM_KEYS = ("terms", "terms_csv", "glossary", "terminology")
_CONTRACT_KEYS = ("output_contract", "outputContract", "contract", "outputs",
                  "deliverables")
_CASE_ID_KEYS = ("case_id", "caseId", "id", "case")
_SERIES_KEYS = ("series_id", "seriesId", "series", "style_id")


def _read_json(path):
    try:
        # utf-8-sig: tolerate a BOM, which editors on some platforms add
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _first_str(d, keys):
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _walk_files(root, exts):
    out = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            if name.lower().endswith(exts):
                out.append(os.path.join(dirpath, name))
    return sorted(out)


def _figure_files(root):
    files = _walk_files(root, (".svg",)) if os.path.isdir(root) else []
    # ignore asset SVGs that are obviously icons when a series dir also exists
    return [f for f in files if os.path.basename(f).lower() not in
            ("style.svg", "legend.svg")]


def _resolve(base, rel):
    if not rel:
        return None
    if os.path.isabs(rel):
        return rel if os.path.exists(rel) else None
    cand = os.path.abspath(os.path.join(base, rel))
    if os.path.exists(cand):
        return cand
    return None


def discover(input_dir, extra_roots=()):
    """Return a normalised case description."""
    input_dir = os.path.abspath(input_dir)
    roots = [input_dir] + [os.path.abspath(r) for r in extra_roots if r]
    case_json = None
    for root in roots + [os.path.dirname(input_dir)]:
        for name in ("case.json", "case.jsonl"):
            p = os.path.join(root, os.path.basename(name))
            if os.path.isfile(p):
                data = _read_json(p)
                if isinstance(data, dict):
                    case_json = (p, data)
                    break
        if case_json:
            break

    case = {
        "input_dir": input_dir,
        "case_json_path": case_json[0] if case_json else None,
        "case_id": None,
        "series_id": None,
        "figures": [],
        "figure_ids": [],
        "style_path": None,
        "assets_map_path": None,
        "terms_path": None,
        "contract": None,
        "warnings": [],
        "raw": case_json[1] if case_json else {},
    }
    data = case["raw"] or {}
    if case_json:
        case["case_id"] = _first_str(data, _CASE_ID_KEYS)
        case["series_id"] = _first_str(data, _SERIES_KEYS)
        for key in _CONTRACT_KEYS:
            if isinstance(data.get(key), (dict, list)):
                case["contract"] = data[key]
                break

    inputs = data.get("inputs") if isinstance(data.get("inputs"), dict) else {}
    merged = dict(data)
    merged.update(inputs)

    # ---- figures -------------------------------------------------------
    declared = None
    for key in _FIGURE_CONTAINER_KEYS:
        v = merged.get(key)
        if isinstance(v, list) and v:
            declared = v
            break
    series_dir = _find_series_dir(input_dir, merged, roots)
    if declared:
        for item in declared:
            if isinstance(item, str):
                p = _resolve(series_dir or input_dir, item) or _resolve(input_dir,
                                                                       item)
                if p:
                    case["figures"].append(p)
            elif isinstance(item, dict):
                p = None
                for k in ("path", "file", "source", "svg", "src"):
                    p = p or _resolve(series_dir or input_dir, item.get(k))
                if p:
                    case["figures"].append(p)
    if not case["figures"]:
        candidates = []
        if series_dir:
            candidates = _figure_files(series_dir)
        if not candidates:
            candidates = _figure_files(input_dir)
        case["figures"] = candidates
    # drop duplicates, keep deterministic order
    seen = set()
    figs = []
    for f in case["figures"]:
        rf = os.path.abspath(f)
        if rf in seen:
            continue
        seen.add(rf)
        figs.append(rf)
    case["figures"] = sorted(figs)
    case["figure_ids"] = [_figure_id(f) for f in case["figures"]]
    if not case["figures"]:
        case["warnings"].append("no figure SVG found under %s" % input_dir)

    # ---- style / assets / terms ---------------------------------------
    case["style_path"] = _find_named(input_dir, merged, _STYLE_KEYS,
                                     ("style.json", "style.yml", "style.yaml",
                                      "tokens.json", "theme.json"),
                                     roots)
    case["assets_map_path"] = _find_named(input_dir, merged, _ASSET_KEYS,
                                          ("assets_map.json", "asset_map.json",
                                           "assets.json", "mapping.json"),
                                          roots)
    case["terms_path"] = _find_named(input_dir, merged, _TERM_KEYS,
                                     ("terms.csv", "glossary.csv",
                                      "terminology.csv", "terms.tsv"), roots)

    # asset SVGs that are not figures (same dir, named like an object)
    case["asset_dir"] = os.path.dirname(case["assets_map_path"]) if case[
        "assets_map_path"] else (series_dir or input_dir)

    if case_json is None:
        case["warnings"].append("case.json not found; using discovered defaults")
    return case


def _find_series_dir(input_dir, merged, roots):
    cand = []
    for key in ("series_dir", "figures_dir", "series", "drawing_dir"):
        v = merged.get(key)
        if isinstance(v, str):
            cand.append(v)
    cand += ["inputs/series", "series", "figures", "input/series", "inputs"]
    for root in [input_dir] + list(roots):
        for rel in cand:
            p = os.path.join(root, rel)
            if os.path.isdir(p) and glob.glob(os.path.join(p, "*.svg")):
                return p
    return None


def _find_named(input_dir, merged, keys, filenames, roots):
    for key in keys:
        v = merged.get(key)
        if isinstance(v, str):
            p = _resolve(input_dir, v)
            if p:
                return p
    for root in [input_dir] + list(roots):
        for name in filenames:
            p = os.path.join(root, name)
            if os.path.isfile(p):
                return p
            for sub in ("inputs", "inputs/series", "series", "config"):
                p2 = os.path.join(root, sub, name)
                if os.path.isfile(p2):
                    return p2
    return None


def _figure_id(path):
    base = os.path.splitext(os.path.basename(path))[0]
    return re.sub(r"[^0-9A-Za-z_.-]+", "-", base).strip("-") or "figure"


# --------------------------------------------------------------------------
# output contract
# --------------------------------------------------------------------------

DEFAULT_CONTRACT = {
    "figures_dir": "figures",
    "figure_formats": ["svg", "png"],
    "style_config": "config/style.lock.json",
    "assets_map": "config/assets_map.json",
    "terms_map": "config/term_map.json",
    "verification": "reports/verification.json",
    "required_result_fields": ["case_id", "series_id", "figures",
                               "style_config", "assets_map", "verification"],
}


def contract_expectations(contract):
    """Normalise the per-case output contract."""
    exp = dict(DEFAULT_CONTRACT)
    extra_files = []
    if isinstance(contract, list):
        exp["required_result_fields"] = [str(x) for x in contract if isinstance(
            x, str)] or exp["required_result_fields"]
        return exp, extra_files
    if not isinstance(contract, dict):
        return exp, extra_files

    def pick(*keys):
        for k in keys:
            if k in contract and contract[k] is not None:
                return contract[k]
        return None

    req = pick("required_result_fields", "required_fields", "required",
               "result_fields", "fields")
    if isinstance(req, list):
        exp["required_result_fields"] = [str(x) for x in req]
    elif isinstance(req, dict):
        exp["required_result_fields"] = list(req.keys())

    figs = pick("figures", "figure_outputs", "drawings")
    if isinstance(figs, str):
        exp["figures_dir"] = figs
    elif isinstance(figs, dict):
        exp["figures_dir"] = figs.get("dir") or figs.get("path") or exp["figures_dir"]
        fmts = figs.get("formats") or figs.get("format")
        if isinstance(fmts, str):
            fmts = [f.strip(".") for f in re.split(r"[,;/ ]+", fmts) if f.strip()]
        if isinstance(fmts, list):
            exp["figure_formats"] = [str(f).strip(".") for f in fmts]
        elif isinstance(figs.get("png"), bool):
            exp["figure_formats"] = ["svg"] + (["png"] if figs["png"] else [])
    d = pick("figures_dir", "figure_dir", "output_figures_dir")
    if isinstance(d, str):
        exp["figures_dir"] = d
    fmts = pick("figure_formats", "formats", "figure_format", "format")
    if isinstance(fmts, str):
        exp["figure_formats"] = [f.strip(".") for f in
                                 re.split(r"[,;/ ]+", fmts) if f.strip()]
    elif isinstance(fmts, list):
        exp["figure_formats"] = [str(f).strip(".") for f in fmts]

    for key, target in (("style_config", "style_config"), ("style", "style_config"),
                        ("style_lock", "style_config"), ("palette_config",
                                                         "style_config"),
                        ("assets_map", "assets_map"), ("asset_map", "assets_map"),
                        ("material_map", "assets_map"), ("mapping", "assets_map"),
                        ("terms_map", "terms_map"), ("term_map", "terms_map"),
                        ("verification", "verification"),
                        ("verification_report", "verification")):
        v = pick(key)
        if isinstance(v, str):
            exp[target] = v
        elif isinstance(v, dict):
            p = v.get("path") or v.get("file")
            if isinstance(p, str):
                exp[target] = p

    # any other path-looking value is an extra required artefact; walk nested
    # structures too, because contracts sometimes nest {"outputs": [{"path": ...}]}
    known = {v for v in exp.values() if isinstance(v, str)}
    for _key, value in _iter_path_specs(contract):
        if value not in known and not value.startswith("http"):
            extra_files.append((_key, value))
    return exp, extra_files


def _iter_path_specs(obj, key="output"):
    """Yield (key, path-like string) pairs found anywhere in the contract."""
    ext_re = re.compile(r"\.(svg|png|pdf|json|md|csv|txt)$", re.I)
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and ext_re.search(v) and not v.startswith("http"):
                yield k, v
            else:
                for item in _iter_path_specs(v, k):
                    yield item
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, str) and ext_re.search(v) and not v.startswith("http"):
                yield key, v
            else:
                for item in _iter_path_specs(v, key):
                    yield item


def result_field_values(context):
    """Map contract field names onto values the skill can actually produce."""
    figs = context["figures"]
    return {
        "case_id": context["case_id"],
        "series_id": context["series_id"],
        "status": context["status"],
        "figures": [{"figure_id": f["id"], "svg": f["svg_rel"],
                     "png": f["png_rel"], "source": f["source_rel"],
                     "width": f["width"], "height": f["height"],
                     "sha256": f["svg_sha256"]} for f in figs],
        "figure_files": [f["svg_rel"] for f in figs],
        "outputs": context["outputs"],
        "artifacts": context["outputs"],
        "files": context["outputs"],
        "style": context["style_lock"],
        "style_config": context["style_rel"],
        "style_lock": context["style_rel"],
        "palette_config": context["style_rel"],
        "assets": context["assets_doc"],
        "assets_map": context["assets_rel"],
        "asset_map": context["assets_rel"],
        "mapping": context["assets_rel"],
        "terms": context.get("terms_doc"),
        "terms_map": context.get("terms_rel"),
        "verification": context["verification"],
        "checks": context["verification"]["checks"],
        "qa": context["verification"],
        "summary": context["verification"]["summary"],
        "metrics": context["verification"]["metrics"],
        "notes": context["notes"],
        "limitations": context["notes"],
        "method": context["method"],
        "contract": context["contract"],
        "manifest": context["manifest"],
    }


def build_result(contract, context):
    """Assemble result.json so every contract field is present."""
    exp, extra_files = contract_expectations(contract)
    values = result_field_values(context)
    missing = []
    contract_fields = {}
    for field in exp["required_result_fields"]:
        key = str(field)
        if key in values:
            contract_fields[key] = values[key]
            continue
        norm = re.sub(r"[^0-9a-z]+", "_", key.lower()).strip("_")
        if norm in values:
            contract_fields[key] = values[norm]
            continue
        # keep unknown fields present (null) and record why
        contract_fields[key] = None
        missing.append(key)
    result = {
        "schema_version": "1.0",
        "skill": "series-figure-style",
        "case_id": context["case_id"],
        "series_id": context["series_id"],
        "status": context["status"],
        "generated_by": {"name": "series-figure-style",
                         "entry": "scripts/serieskit.py run",
                         "version": context.get("skill_version", "1.0.0")},
        "figures": values["figures"],
        "outputs": context["outputs"],
        "style_config": context["style_rel"],
        "assets_map": context["assets_rel"],
        "verification": context["verification"],
        "summary": context["verification"]["summary"],
        "contract": {
            "source": "case.json/output_contract" if contract else "defaults",
            "fields": exp["required_result_fields"],
            "missing_fields": missing,
            "figure_formats": exp["figure_formats"],
            "figures_dir": exp["figures_dir"],
            "extra_files": [{"field": k, "path": v} for k, v in extra_files],
        },
        "notes": context["notes"],
    }
    for key, value in contract_fields.items():
        result.setdefault(key, value)
    if context.get("terms_rel"):
        result.setdefault("terms_map", context["terms_rel"])
    if context.get("terms_doc"):
        result.setdefault("terms", context["terms_doc"])
    return result, missing


def write_json(path, payload):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False, sort_keys=False)
        f.write("\n")
    return path

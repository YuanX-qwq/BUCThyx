"""analyze.py -- deterministic statistical analysis engine for research tables.

Usage
-----
python3 analyze.py --input /input --output /app/output
python3 analyze.py --verify --output /app/output

Design goals
------------
1. Never guess silently: every coercion, drop, sentinel and exclusion is logged
   with row/column/value/action.
2. Pick the test from the design and the diagnostics, not from habit:
   normality -> variance structure -> paired/independent -> k groups.
3. Report estimates with intervals and effect sizes next to every p-value, and
   say what the interval does *not* mean.
4. Re-runnable: fixed seed, hashed inputs, recorded versions, --verify mode that
   recomputes headline numbers from the written cleaned tables.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import platform
import re
import sqlite3
import sys
import traceback
import unicodedata
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import statlib as S            # noqa: E402
import statlib_tests as T      # noqa: E402
import pipeline as P           # noqa: E402
import report as R             # noqa: E402

DEFAULT_RULES = {
    "alpha": 0.05,
    "normality_alpha": 0.05,
    "variance_alpha": 0.05,
    "min_n_for_normality": 8,
    "min_group_n": 2,
    "max_group_levels": 8,
    "outlier_iqr_k": 1.5,
    "outlier_mad_k": 3.5,
    "missing_warn_fraction": 0.2,
    "missing_fail_fraction": 0.5,
    "bootstrap_B": 2000,
    "seed": 20240101,
    "max_predictors": 8,
    "top_correlations": 10,
    "decimal_places": 4,
}

from cells import (MISSING_TOKENS, CENSORED_LT, SENTINELS, ID_HINTS, GROUP_HINTS,
                   TARGET_HINTS, nfkc, norm_header, looks_numeric_token, to_number,
                   unit_from_header, dedupe_headers)

# --------------------------------------------------------------------------
# file loading
# --------------------------------------------------------------------------
def decode_bytes(b):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return b.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", "replace"), "utf-8-replace"


def sniff_delimiter(line):
    best, best_n = ",", -1
    for d in [",", ";", "\t", "|"]:
        n = line.count(d)
        if n > best_n:
            best, best_n = d, n
    return best


def parse_csv_text(text, delim=None):
    lines = text.splitlines()
    # skip leading prose / instrument preamble: first line with >=2 delimiters
    start = 0
    for i, line in enumerate(lines[:30]):
        d = delim or sniff_delimiter(line)
        if line.count(d) >= 1 and not line.strip().startswith("#"):
            start = i
            break
    body = "\n".join(lines[start:])
    d = delim or sniff_delimiter(lines[start] if start < len(lines) else "")
    reader = csv.reader(io.StringIO(body), delimiter=d)
    rows = [r for r in reader if any(str(c).strip() for c in r)]
    if not rows:
        return [], []
    header = [norm_header(c) for c in rows[0]]
    header = dedupe_headers(header)
    out = []
    for r in rows[1:]:
        if len(r) < len(header):
            r = list(r) + [""] * (len(header) - len(r))
        out.append({header[i]: r[i] for i in range(len(header))})
    return header, out


def load_json_table(obj):
    """Accept list-of-records, dict-of-columns, {columns, rows}, {data:[...]}."""
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        cols = dedupe_headers([norm_header(k) for k in obj[0].keys()])
        rows = [{c: r.get(k, "") for c, k in zip(cols, obj[0].keys())} for r in obj]
        return cols, rows
    if isinstance(obj, dict):
        for key in ("rows", "records", "data", "table", "values"):
            if key in obj and isinstance(obj[key], list):
                return load_json_table(obj[key])
        if "columns" in obj and isinstance(obj["columns"], list):
            cols = [norm_header(c if isinstance(c, str) else c.get("name", "")) for c in obj["columns"]]
            cols = dedupe_headers(cols)
            data = obj.get("rows") or obj.get("data") or []
            rows = []
            for r in data:
                if isinstance(r, dict):
                    rows.append({c: r.get(c, "") for c in cols})
                elif isinstance(r, list):
                    rows.append({c: (r[i] if i < len(r) else "") for i, c in enumerate(cols)})
            return cols, rows
        # dict of columns
        if obj and all(isinstance(v, list) for v in obj.values()):
            cols = dedupe_headers([norm_header(k) for k in obj.keys()])
            n = max(len(v) for v in obj.values())
            rows = [{c: (obj[k][i] if i < len(obj[k]) else "") for c, k in zip(cols, obj.keys())}
                    for i in range(n)]
            return cols, rows
    return [], []


def load_sqlite(path):
    tables = []
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error:
        con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    names = [r[0] for r in cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
    for name in names:
        try:
            cur.execute(f'SELECT * FROM "{name}"')
            rows = [dict(r) for r in cur.fetchall()]
            cols = dedupe_headers([norm_header(k) for k in (rows[0].keys() if rows else [])])
            if cols:
                tables.append({"name": name, "source": os.path.basename(path) + f"#{name}",
                               "columns": cols, "rows": rows,
                               "query": f'SELECT * FROM "{name}"'})
        except sqlite3.Error as exc:
            tables.append({"name": name, "source": os.path.basename(path), "error": str(exc)})
    con.close()
    return tables


def discover_inputs(indir, case):
    """Return list of table dicts from case.json content plus files on disk."""
    tables = []
    # 1) explicit tables inside case.json
    for key in ("tables", "datasets", "table", "data", "rows", "records"):
        obj = case.get(key) if isinstance(case, dict) else None
        if not obj:
            continue
        named_tables = (isinstance(obj, dict) and obj and
                        all(isinstance(v, list) and v and isinstance(v[0], dict) for v in obj.values()))
        if named_tables:
            for tname, tobj in obj.items():
                cols, rows = load_json_table(tobj)
                if rows:
                    tables.append({"name": tname, "source": f"case.json:{key}.{tname}",
                                   "columns": cols, "rows": rows})
        elif isinstance(obj, dict) and not any(isinstance(v, list) for v in obj.values()):
            for tname, tobj in obj.items():
                cols, rows = load_json_table(tobj)
                if rows:
                    tables.append({"name": tname, "source": f"case.json:{key}.{tname}",
                                   "columns": cols, "rows": rows})
        else:
            cols, rows = load_json_table(obj)
            if rows:
                tables.append({"name": key, "source": f"case.json:{key}",
                               "columns": cols, "rows": rows})
    # 2) files
    for root, _dirs, files in os.walk(indir):
        for fn in sorted(files):
            low = fn.lower()
            path = os.path.join(root, fn)
            if low in ("case.json", "task.md", "challenge.json", "config.json",
                       "resources.yaml", "output_contract.md"):
                continue
            try:
                if low.endswith((".csv", ".tsv", ".txt")):
                    with open(path, "rb") as fh:
                        text, enc = decode_bytes(fh.read())
                    delim = "\t" if low.endswith(".tsv") else None
                    cols, rows = parse_csv_text(text, delim)
                    if rows:
                        tables.append({"name": os.path.splitext(fn)[0], "source": fn,
                                       "columns": cols, "rows": rows, "encoding": enc})
                elif low.endswith(".json"):
                    with open(path, "rb") as fh:
                        text, enc = decode_bytes(fh.read())
                    obj = json.loads(text)
                    cols, rows = load_json_table(obj)
                    if rows:
                        tables.append({"name": os.path.splitext(fn)[0], "source": fn,
                                       "columns": cols, "rows": rows, "encoding": enc})
                elif low.endswith((".db", ".sqlite", ".sqlite3")):
                    tables.extend([dict(t, source=t.get("source", fn)) for t in load_sqlite(path)])
                elif low.endswith(".xlsx"):
                    try:
                        import openpyxl  # optional
                        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
                        for ws in wb.worksheets:
                            data = list(ws.iter_rows(values_only=True))
                            if len(data) < 2:
                                continue
                            header = dedupe_headers([norm_header(c if c is not None else "") for c in data[0]])
                            rows = [{header[i]: ("" if r[i] is None else r[i])
                                     for i in range(min(len(header), len(r)))} for r in data[1:]]
                            tables.append({"name": f"{os.path.splitext(fn)[0]}_{ws.title}",
                                           "source": f"{fn}#{ws.title}", "columns": header, "rows": rows})
                    except ImportError:
                        tables.append({"name": os.path.splitext(fn)[0], "source": fn,
                                       "error": "xlsx present but openpyxl unavailable"})
            except Exception as exc:  # a broken file must not kill the run
                tables.append({"name": os.path.splitext(fn)[0], "source": fn,
                               "error": f"{type(exc).__name__}: {exc}"})
    return tables


# --------------------------------------------------------------------------
# case metadata
# --------------------------------------------------------------------------
def read_text(path):
    try:
        with open(path, "rb") as fh:
            return decode_bytes(fh.read())[0]
    except OSError:
        return ""


def first_key(d, keys, default=None):
    if not isinstance(d, dict):
        return default
    for k in keys:
        if k in d and d[k] not in (None, "", [], {}):
            return d[k]
    return default


def normalise_contract(obj):
    """Contract may be a dict, a list of names, or prose with bullet keys."""
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out[str(k)] = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)[:300]
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, str):
                out[v] = ""
            elif isinstance(v, dict):
                name = v.get("key") or v.get("name") or v.get("field") or f"field_{i}"
                out[str(name)] = str(v.get("description") or v.get("requirement") or "")[:300]
    return out


def contract_from_markdown(text):
    out = {}
    for line in text.splitlines():
        m = re.match(r"^\s*[-*]\s*`?([A-Za-z0-9_\-\.]+)`?\s*[:：]?\s*(.*)$", line)
        if m and len(m.group(1)) > 2:
            out[m.group(1)] = m.group(2)[:300]
        m = re.match(r"^\s*\|\s*`?([A-Za-z0-9_\-\.]+)`?\s*\|", line)
        if m and m.group(1).lower() not in ("field", "key", "name"):
            out.setdefault(m.group(1), "")
    return out


def load_case(indir, outdir):
    case = {}
    for name in ("case.json", "input.json", "data.json", "case.yaml.json"):
        p = os.path.join(indir, name)
        if os.path.exists(p):
            try:
                case = json.loads(read_text(p)) or {}
            except json.JSONDecodeError:
                case = {}
            break
    task_text = first_key(case, ("task", "task_md", "prompt", "question", "description",
                                 "instructions", "objective", "task_description"), "")
    if not task_text:
        for name in ("task.md", "TASK.md", "README.md"):
            p = os.path.join(indir, name)
            if os.path.exists(p):
                task_text = read_text(p)
                break
    case_id = first_key(case, ("case_id", "caseId", "id", "slug", "case_name", "name"))
    if not case_id:
        case_id = os.path.basename(os.path.abspath(indir)) or "case"
    contract = normalise_contract(first_key(case, ("output_contract", "outputContract",
                                                   "contract", "outputs", "deliverables",
                                                   "required_outputs"), {}))
    if not contract:
        for name in ("output_contract.md", "output-contract.md", "contract.md"):
            p = os.path.join(indir, name)
            if os.path.exists(p):
                contract = contract_from_markdown(read_text(p))
                if contract:
                    break
    hints = {}
    for k in ("group_column", "group_col", "group", "outcome", "outcome_column", "target",
              "target_column", "paired_columns", "dictionary", "data_dictionary"):
        v = first_key(case, (k,))
        if v is not None:
            hints[k] = v
    return case, str(case_id), task_text, contract, hints


def merge_related(tables):
    """Left-join two tables that share a key column by value overlap.

    Databases exported as normalised tables (samples + measurements) are the
    common case; a skill that only reads one table would silently lose the
    grouping variable.  The join is logged as a derived table, never silently
    substituted for the originals.
    """
    def numeric_key(col, rows):
        vals = []
        for r in rows:
            v = str(r.get(col, "")).strip()
            try:
                vals.append(float(v))
            except ValueError:
                return None
        return vals

    best = None
    for i in range(len(tables)):
        for j in range(i + 1, len(tables)):
            a, b = tables[i], tables[j]
            if not a.get("rows") or not b.get("rows"):
                continue
            for ca in a["columns"]:
                va = numeric_key(ca, a["rows"])
                if not va:
                    continue
                for cb in b["columns"]:
                    vb = numeric_key(cb, b["rows"])
                    if not vb:
                        continue
                    sa, sb = set(va), set(vb)
                    overlap = len(sa & sb) / max(1, min(len(sa), len(sb)))
                    if overlap >= 0.8 and len(sa) > 1 and len(sb) > 1:
                        score = overlap * min(len(sa), len(sb))
                        if best is None or score > best[0]:
                            best = (score, i, j, ca, cb, overlap)

    if not best:
        return None
    _score, i, j, ca, cb, overlap = best
    a, b = tables[i], tables[j]
    index = {}
    for r in b["rows"]:
        try:
            index[float(str(r.get(cb, "")).strip())] = r
        except ValueError:
            continue
    cols = list(a["columns"])
    right_cols = [c for c in b["columns"] if c != cb]
    renamed = {}
    for c in right_cols:
        new = c if c not in cols else f"{c}__{b['name']}"
        renamed[c] = new
        cols.append(new)
    rows, matched = [], 0
    for r in a["rows"]:
        out = dict(r)
        try:
            hit = index.get(float(str(r.get(ca, "")).strip()))
        except ValueError:
            hit = None
        if hit:
            matched += 1
            for c in right_cols:
                out[renamed[c]] = hit.get(c, "")
        else:
            for c in right_cols:
                out[renamed[c]] = ""
        rows.append(out)
    return {"name": f"{a['name']}_joined_{b['name']}", "source": "derived join",
            "columns": cols, "rows": rows,
            "join": {"left": a["name"], "right": b["name"], "on": [ca, cb],
                     "match_rate": round(matched / max(1, len(a["rows"])), 4),
                     "value_overlap": round(overlap, 4)}}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def json_safe(obj):
    if isinstance(obj, float):
        return None if (obj != obj or abs(obj) == float("inf")) else obj
    if isinstance(obj, dict):
        return {k: json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    return obj


# --------------------------------------------------------------------------
# sensitivity analysis
# --------------------------------------------------------------------------
def sensitivity(cleaned, analysis, rules):
    g = analysis.get("groups")
    if not g or not g["outcomes"]:
        return []
    oc = g["outcomes"][0]
    outcome = oc["outcome"]
    flagged = {o["row"] for o in cleaned["outliers"].get(outcome, [])}
    rows = []
    for label, drop in (("all rows (primary)", False), ("flagged outliers excluded", True)):
        groups, labels = [], []
        for lv in g["levels"]:
            xs = [r[outcome] for r in cleaned["rows"]
                  if str(r.get(g["column"])) == lv and r.get(outcome) is not None
                  and not r.get(outcome + "__censor") and (not drop or r["__row__"] not in flagged)]
            if len(xs) >= rules["min_group_n"]:
                groups.append(xs)
                labels.append(lv)
        if len(groups) < 2:
            continue
        try:
            if len(groups) == 2:
                cmp = P.compare_two(groups[0], groups[1], rules, labels[0], labels[1])
                est = cmp["estimate"]["value"] if cmp.get("estimate") else None
                ci = cmp["estimate"]["ci95"] if cmp.get("estimate") else None
            else:
                cmp = P.compare_many(groups, labels, rules, full=False)
                est = None
                ci = None
            eff = cmp.get("effect") or {}
            eff_val = eff.get("hedges_g")
            eff_name = "Hedges g"
            if eff_val is None:
                eff_val = eff.get("eta_squared")
                eff_name = "eta2"
            if eff_val is None:
                eff_val = eff.get("epsilon_squared")
                eff_name = "epsilon2"
            rows.append({"label": label, "estimate": est, "ci95": ci,
                         "p_value": cmp["result"].get("p_value"),
                         "method": cmp["method"], "effect": eff_val,
                         "effect_name": eff_name,
                         "n": sum(len(x) for x in groups)})
        except Exception:
            continue
    return rows


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Design-driven statistical analysis of research tables")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--rules", default=None)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if args.verify:
        rep = R.verify(args.output)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["ok"] else 1

    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    outdir = args.output
    os.makedirs(outdir, exist_ok=True)
    figdir = os.path.join(outdir, "figures")
    os.makedirs(figdir, exist_ok=True)
    os.makedirs(os.path.join(outdir, "code"), exist_ok=True)

    rules = dict(DEFAULT_RULES)
    rules_path = args.rules or os.path.join(HERE, "..", "rules", "analysis_rules.json")
    if os.path.exists(rules_path):
        try:
            with open(rules_path, encoding="utf-8") as fh:
                rules.update(json.load(fh))
        except (OSError, json.JSONDecodeError):
            pass
    if args.seed is not None:
        rules["seed"] = args.seed

    case, case_id, task_text, contract, hints = load_case(args.input, outdir)
    tables_raw = discover_inputs(args.input, case)
    errors = [t for t in tables_raw if t.get("error")]

    # biggest usable tables first, capped so a stray file cannot dominate runtime
    usable = [t for t in tables_raw if t.get("rows")]
    usable.sort(key=lambda t: -len(t["rows"]))
    usable = usable[:6]
    for t in usable:
        if t not in tables_raw:
            tables_raw.append(t)

    joined = merge_related(usable)
    if joined:
        usable = usable + [joined]

    cleaned_tables, analyses = [], []
    for t in usable:
        try:
            cl = P.profile(t, rules)
            if cl["clean_n"] == 0:
                errors.append({"name": t.get("name"), "error": "no usable rows after cleaning"})
                continue
            an = P.analyze_table(cl, rules, hints, task_text)
            cleaned_tables.append({"cleaned": cl, "analysis": an})
        except Exception as exc:
            errors.append({"name": t.get("name"), "error": f"{type(exc).__name__}: {exc}",
                           "trace": traceback.format_exc()[-1200:]})

    if not cleaned_tables:
        if not errors:
            errors.append({"name": "input", "error": "no readable table found under the input directory"})
        result = {"case_id": case_id, "status": "failed",
                  "error": "no table could be read and cleaned",
                  "details": errors,
                  "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        with open(os.path.join(outdir, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(json_safe(result), fh, ensure_ascii=False, indent=2)
        print(json.dumps({"status": "failed", "case_id": case_id, "errors": errors},
                         ensure_ascii=False))
        return 2

    primary_index = max(range(len(cleaned_tables)),
                        key=lambda i: (len(cleaned_tables[i]["analysis"]["numeric_columns"]) +
                                       (4 if cleaned_tables[i]["analysis"].get("group_column") else 0),
                                       cleaned_tables[i]["cleaned"]["clean_n"]))
    primary = P.select_primary(cleaned_tables[primary_index]["analysis"], task_text)

    # write cleaned tables + tabular evidence
    artifacts = []
    cleaned_paths = []
    for t in cleaned_tables:
        fn = f"cleaned_{re.sub(r'[^A-Za-z0-9_\-]+', '_', t['cleaned']['name'])[:40]}.csv"
        R.write_cleaned_csv(t, os.path.join(outdir, fn))
        artifacts.append({"path": fn, "role": "cleaned_data",
                          "table": t["cleaned"]["name"], "bytes": os.path.getsize(os.path.join(outdir, fn))})
        cleaned_paths.append({"path": fn, "table": t["cleaned"]["name"]})

    # descriptives + tests as CSV for reuse
    with open(os.path.join(outdir, "descriptives.csv"), "w", encoding="utf-8", newline="") as fh:
        cols = ["table", "column", "unit", "n", "n_missing", "mean", "sd", "se", "median",
                "q1", "q3", "min", "max", "skewness", "kurtosis_excess", "n_outliers_flagged"]
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for t in cleaned_tables:
            for d in t["analysis"]["descriptives"]:
                row = {k: d.get(k) for k in cols if k != "table"}
                row["table"] = t["cleaned"]["name"]
                w.writerow({k: (f"{v:.10g}" if isinstance(v, float) else v) for k, v in row.items()})
    artifacts.append({"path": "descriptives.csv", "role": "descriptive_statistics",
                      "bytes": os.path.getsize(os.path.join(outdir, "descriptives.csv"))})

    with open(os.path.join(outdir, "tests.csv"), "w", encoding="utf-8", newline="") as fh:
        cols = ["table", "outcome", "group", "method", "statistic", "df", "p_value", "p_holm", "n"]
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for t in cleaned_tables:
            g = t["analysis"].get("groups")
            if not g:
                continue
            for oc in g["outcomes"]:
                cmp = oc.get("comparison")
                if not cmp:
                    continue
                r = cmp["result"]
                w.writerow({"table": t["cleaned"]["name"], "outcome": oc["outcome"],
                            "group": g["column"], "method": cmp["method"],
                            "statistic": r.get("statistic", r.get("F", r.get("H"))),
                            "df": r.get("df", r.get("df1")), "p_value": r.get("p_value"),
                            "p_holm": cmp.get("p_holm"), "n": oc.get("n_used")})
    artifacts.append({"path": "tests.csv", "role": "hypothesis_tests",
                      "bytes": os.path.getsize(os.path.join(outdir, "tests.csv"))})

    # copy code + rules for reproducibility
    for mod in ("analyze.py", "statlib.py", "statlib_tests.py", "pipeline.py", "report.py"):
        src = os.path.join(HERE, mod)
        if os.path.exists(src):
            dst = os.path.join(outdir, "code", mod)
            with open(src, "rb") as fi, open(dst, "wb") as fo:
                fo.write(fi.read())
            artifacts.append({"path": f"code/{mod}", "role": "code",
                              "bytes": os.path.getsize(dst)})
    if os.path.exists(rules_path):
        dst = os.path.join(outdir, "code", "analysis_rules.json")
        with open(rules_path, "rb") as fi, open(dst, "wb") as fo:
            fo.write(fi.read())
        artifacts.append({"path": "code/analysis_rules.json", "role": "rules",
                          "bytes": os.path.getsize(dst)})

    inputs = []
    for root, _dirs, files in os.walk(args.input):
        for fn in sorted(files):
            p = os.path.join(root, fn)
            try:
                inputs.append({"path": os.path.relpath(p, args.input),
                               "sha256": sha256_file(p), "bytes": os.path.getsize(p)})
            except OSError:
                pass
    rules_hash = sha256_file(rules_path) if os.path.exists(rules_path) else ""

    software = {"engine": "research-stats-engine 1.0", "python": sys.version.split()[0],
                "platform": platform.platform(), "scipy_used": False,
                "note": "pure standard-library statistics; optional SciPy only used by crosscheck.py"}

    ctx = {
        "case_id": case_id, "task_text": task_text, "contract": contract, "hints": hints,
        "rules": rules, "tables": cleaned_tables, "primary_index": primary_index,
        "primary": primary, "figures": [], "checks": [], "sensitivity": [],
        "software": software,
        "provenance": {"inputs": inputs, "rules_sha256": rules_hash,
                       "started_utc": started, "finished_utc": None, "seed": rules["seed"]},
        "reproduction": {"command": "python3 scripts/analyze.py --input /input --output /app/output",
                         "verify": "python3 scripts/analyze.py --verify --output /app/output"},
    }

    # figures
    try:
        figs = R.generate_figures(ctx, figdir)
    except Exception as exc:
        figs = []
        errors.append({"name": "figures", "error": f"{type(exc).__name__}: {exc}"})
    for f in figs:
        f["path"] = f"figures/{f['file']}"
        f["bytes"] = os.path.getsize(os.path.join(figdir, f["file"]))
        artifacts.append({"path": f["path"], "role": "figure", "caption": f["caption"],
                          "bytes": f["bytes"]})
    ctx["figures"] = figs

    # sensitivity to flagged outliers
    try:
        ctx["sensitivity"] = sensitivity(cleaned_tables[primary_index]["cleaned"],
                                         cleaned_tables[primary_index]["analysis"], rules)
    except Exception as exc:
        errors.append({"name": "sensitivity", "error": f"{type(exc).__name__}: {exc}"})

    ctx["interpretation"] = R.interpret(ctx)
    ctx["uncertainty"] = [
        "Complete-case analysis: cells that are blank, sentinel-coded or unparseable are excluded per "
        "variable, never imputed; if missingness is informative the estimates are biased.",
        "Censored values (e.g. '<0.05') are counted but excluded from means; treating them as zero or "
        "LOD/2 would change the centre, which is why the choice is recorded rather than silently made.",
        f"Intervals are 95% and two-sided; p-values within one family are Holm-adjusted "
        f"({primary['kind']} family).",
        "Outliers are flagged by two independent rules and retained; the sensitivity table shows the "
        "contrast with and without them.",
        "No adjustment for measured confounders except in the explicit multiple OLS; the design is "
        "observational, so no causal claim is made.",
        "Measurement error, batch effects and selection into the table are not modelled.",
    ]
    ctx["limits"] = [
        "Supports one outcome at a time; no mixed-effects, survival, weighted or repeated-measures models.",
        "Normality tests are underpowered at small n and over-powered at large n; the decision also uses n, "
        "so a 'significant' Shapiro test at n>1000 is not treated as fatal on its own.",
        "Rank tests are interpreted as location shifts only when distribution shapes are similar.",
        "OLS assumes linearity, independence and homoscedasticity; diagnostics are reported, not corrected.",
        "Group labels and units are taken as given; a wrong unit in the header cannot be detected from the data.",
        f"Budgets: the run analyses up to 6 tables; {len(errors)} input(s) reported errors (see run_log.json).",
    ]
    ctx["assumptions_made"] = [
        f"Significance level alpha = {rules['alpha']}; normality and variance thresholds "
        f"{rules['normality_alpha']}/{rules['variance_alpha']}.",
        "A numeric-looking column is treated as numeric when at least 80% of non-empty cells parse as numbers.",
        "Numeric codes -999, -9999, -99, 9999 etc. are treated as missing sentinels when a column is otherwise "
        "positive; each conversion is listed in change_records.",
        "Exact duplicate rows are removed; among key duplicates the first record is kept and conflicts are listed, "
        "never averaged.",
        "Units are read from the column header when present; otherwise reported as 'not stated'.",
    ]
    ctx["finished_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ctx["provenance"]["finished_utc"] = ctx["finished_utc"]
    ctx["provenance"]["errors"] = errors
    ctx["provenance"]["input_table_count"] = len(tables_raw)

    result = R.build_result(ctx)
    result["cleaned_data"] = cleaned_paths
    result["artifacts"] = artifacts

    checks = R.run_checks(ctx, result, outdir, figs)
    result["quality_checks"] = checks

    mapped, mapping = R.map_contract(contract, result)
    result["output_contract"] = mapped
    result["contract_mapping"] = mapping
    result["contract_keys"] = list(contract)

    failed = [c for c in checks if c["status"] == "FAIL"]
    if failed:
        result["status"] = "partial"
    if not contract:
        result["limits"].append("No output_contract was found in the case; every available artifact is indexed.")

    # quality report
    qp = os.path.join(outdir, "quality_report.md")
    ql = [f"# Quality report — {case_id}\n",
          f"Status: **{result['status']}** · {len(checks)} checks · {len(failed)} failing\n",
          "| check | status | detail |", "|-|-|-|"]
    for c in checks:
        ql.append(f"| {c['check']} | **{c['status']}** | {c['detail']} |")
    ql.append("")
    ql.append("## Row accounting\n")
    for t in cleaned_tables:
        cl = t["cleaned"]
        ql.append(f"- `{cl['name']}`: raw {cl['raw_n']} → clean {cl['clean_n']} "
                  f"(exact duplicates {len(cl['duplicates_removed'])}, key conflicts "
                  f"{len(cl['key_duplicates'])}, empty rows {cl.get('empty_rows_dropped', 0)})")
    ql.append("")
    ql.append("## Normalisation changes\n")
    n_changes = sum(len(t["cleaned"]["changes"]) for t in cleaned_tables)
    ql.append(f"{n_changes} cell-level normalisations recorded; the first 200 per table are in `result.json`.")
    ql.append("")
    ql.append("## Honest gaps\n")
    if errors:
        for e in errors:
            ql.append(f"- `{e.get('name')}`: {e.get('error')}")
    else:
        ql.append("- None: every discovered table was read and analysed.")
    with open(qp, "w", encoding="utf-8") as fh:
        fh.write("\n".join(ql))
    artifacts.append({"path": "quality_report.md", "role": "quality_report",
                      "bytes": os.path.getsize(qp)})

    # report
    rp = os.path.join(outdir, "report.md")
    R.write_markdown(ctx, result, rp)
    artifacts.append({"path": "report.md", "role": "report", "bytes": os.path.getsize(rp)})

    # run log
    log = {"case_id": case_id, "started_utc": started, "finished_utc": ctx["finished_utc"],
           "software": software, "rules": rules, "seed": rules["seed"],
           "tables": [{"name": t["cleaned"]["name"], "source": t["cleaned"]["source"],
                       "raw_n": t["cleaned"]["raw_n"], "clean_n": t["cleaned"]["clean_n"]}
                      for t in cleaned_tables],
           "errors": errors, "checks": checks, "primary": primary,
           "provenance": ctx["provenance"]}
    with open(os.path.join(outdir, "run_log.json"), "w", encoding="utf-8") as fh:
        json.dump(json_safe(log), fh, ensure_ascii=False, indent=2)
    artifacts.append({"path": "run_log.json", "role": "run_log",
                      "bytes": os.path.getsize(os.path.join(outdir, "run_log.json"))})

    result["artifacts"] = artifacts
    with open(os.path.join(outdir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(json_safe(result), fh, ensure_ascii=False, indent=2)

    if not args.quiet:
        print(json.dumps({"case_id": case_id, "status": result["status"],
                          "tables": [t["cleaned"]["name"] for t in cleaned_tables],
                          "primary": primary, "checks": len(checks),
                          "failed_checks": [c["check"] for c in failed],
                          "tests": len(result["hypothesis_tests"]),
                          "figures": len(figs)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

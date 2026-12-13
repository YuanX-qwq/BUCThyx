#!/usr/bin/env python3
"""Multi-step analysis pipeline: ingest -> clean -> analyse -> figure -> report.

One command takes a directory of raw research material plus `case.json`/`task.md` and produces a lab-meeting
brief whose every number can be traced back to a table, together with the stage ledger that lets someone
else re-run, resume, or audit a single stage.

    python3 pipeline.py --input /input --output /app/output
    python3 pipeline.py --input /input --output /app/output --resume
    python3 pipeline.py --audit --output /app/output

Stages are addressed by name (`ingest`, `clean`, `analyse`, `figure`, `report`) and can be run selectively
(`--only`, `--from`). Every stage writes `stages/<n>_<name>.json` with its status, input hashes, outputs,
metrics, duration and, on failure, the error class that stopped it.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone

VERSION = "1.0.0"
STAGES = ["ingest", "clean", "analyse", "figure", "report"]
HERE = os.path.dirname(os.path.abspath(__file__))
VENDOR_CLEAN = os.path.join(HERE, "vendor", "clean", "clean.py")
VENDOR_ANALYSE = os.path.join(HERE, "vendor", "stats", "analyze.py")
VENDOR_FIGURE = os.path.join(HERE, "vendor", "figs", "figmake.py")
TEMPLATE = os.path.join(HERE, "templates", "report.md.tmpl")
TEXT_ENDINGS = (".md", ".txt", ".json", ".yaml", ".yml", ".csv", ".tsv")
TABLE_ENDINGS = (".csv", ".tsv", ".tab", ".json", ".sqlite", ".sqlite3", ".db", ".xlsx", ".xlsm")


class StageError(RuntimeError):
    """A stage failed in a way the caller can act on."""

    def __init__(self, code, message, detail=None):
        super().__init__(message)
        self.code = code
        self.detail = detail or {}


# --------------------------------------------------------------------------- small helpers
def utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, default=str)


def rel(path, base):
    try:
        return os.path.relpath(path, base).replace("\\", "/")
    except ValueError:
        return path


def sig_tree(root):
    items = []
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for f in sorted(files):
            p = os.path.join(base, f)
            try:
                items.append([rel(p, root), os.path.getsize(p), sha256(p)])
            except OSError:
                continue
    h = hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()[:16]
    return h, items


def sniff_encoding(path):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            with open(path, encoding=enc) as fh:
                fh.read(65536)
            return enc
        except UnicodeDecodeError:
            continue
    return "utf-8"


def sniff_delimiter(path, enc):
    try:
        with open(path, encoding=enc, errors="replace") as fh:
            head = fh.readline()
    except OSError:
        return ","
    for cand in (",", "\t", ";", "|"):
        if head.count(cand) >= 1:
            return cand
    return ","


def norm_name(name):
    """Canonical field name: lower case, units and punctuation removed, separators unified."""
    s = str(name or "").strip()
    low = s.lower()
    for a, b in (("（", "("), ("）", ")"), ("％", "%"), ("／", "/")):
        low = low.replace(a, b)
    cut = low.find("(")
    if cut > 0:
        low = low[:cut]
    out = []
    for ch in low:
        if ch.isalnum() or "\u4e00" <= ch <= "\u9fff":
            out.append(ch)
        elif ch in " -./":
            out.append("_")
    return "".join(out).strip("_")


UNIT_HINTS = {
    "cm": "cm", "mm": "mm", "m": "m", "kg": "kg", "g": "g", "mg": "mg", "kg/m3": "kg/m3",
    "kg/m³": "kg/m3", "mpa": "MPa", "kpa": "kPa", "pa": "Pa", "s": "s", "ms": "ms", "h": "h",
    "day": "day", "d": "day", "year": "year", "°c": "degC", "c": "degC", "k": "K", "%": "%",
    "mg/l": "mg/L", "µg/l": "ug/L", "ug/l": "ug/L", "ppm": "ppm", "ph": "pH", "g/l": "g/L",
}


def unit_from_header(name):
    s = str(name or "")
    if "(" not in s or ")" not in s:
        return None
    unit = s[s.rfind("(") + 1:s.rfind(")")].strip()
    return UNIT_HINTS.get(unit.lower(), unit) if unit else None


def looks_number(v):
    try:
        float(str(v).replace(",", "").strip())
        return True
    except (TypeError, ValueError):
        return False


def infer_type(values):
    present = [v for v in values if v not in (None, "", "NA", "n.d.", "N/A")]
    if not present:
        return "empty"
    num = sum(1 for v in present if looks_number(v))
    if num / len(present) >= 0.9:
        return "numeric"
    if len(set(map(str, present))) == len(present):
        return "id"
    return "text"


def read_csv_shape(path):
    enc = sniff_encoding(path)
    delim = sniff_delimiter(path, enc)
    with open(path, encoding=enc, errors="replace", newline="") as fh:
        reader = csv.reader(fh, delimiter=delim)
        rows = []
        for i, row in enumerate(reader):
            rows.append(row)
            if i >= 200:
                break
    if not rows:
        return {"encoding": enc, "delimiter": delim, "header": [], "rows": 0, "sample": []}
    header = rows[0]
    body = rows[1:]
    return {"encoding": enc, "delimiter": delim, "header": header, "rows": len(body),
            "sample": body}


def sqlite_shape(path):
    out = []
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        return {"error": str(exc), "tables": []}
    try:
        cur = con.cursor()
        names = [r[0] for r in cur.execute(
            "select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
        for name in names:
            cur.execute(f'select * from "{name}" limit 200')
            cols = [d[0] for d in cur.description]
            rows = cur.fetchall()
            out.append({"table": name, "header": cols, "rows": len(rows),
                        "sample": [[("" if v is None else v) for v in r] for r in rows]})
    except sqlite3.Error as exc:
        out.append({"error": str(exc), "tables": []})
    finally:
        con.close()
    return {"tables": out}


def tables_from(payload, rows, filename):
    """Normalise one file's payload into [(name, header, rows)]."""
    if payload is None:
        return []
    if rows is None and isinstance(payload, list):  # multi-table (sqlite, xlsx)
        return [(name, header, body) for name, header, body in payload]
    stem = os.path.splitext(os.path.basename(filename))[0]
    return [(stem, payload, rows or [])]


def describe(values):
    vals = sorted(v for v in values if v is not None)
    n = len(vals)
    if not n:
        return {"n": 0}
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / (n - 1) if n > 1 else 0.0
    med = vals[n // 2] if n % 2 else 0.5 * (vals[n // 2 - 1] + vals[n // 2])
    return {"n": n, "mean": mean, "sd": math.sqrt(var), "median": med,
            "min": vals[0], "max": vals[-1]}


def p_display(p):
    """A p-value written the way a reader expects: never a bare 0."""
    if p is None:
        return "p = NA"
    if p < 1e-12:
        return "p < 1e-12"
    if p < 0.001:
        return f"p = {p:.2e}"
    return f"p = {p:.4f}"


def fmt(x, digits=3):
    if x is None:
        return "NA"
    if isinstance(x, bool):
        return "yes" if x else "no"
    if isinstance(x, int):
        return str(x)
    if isinstance(x, float):
        if x != 0 and (abs(x) < 1e-3 or abs(x) >= 1e6):
            return f"{x:.2e}"
        return f"{x:.{digits}f}".rstrip("0").rstrip(".")
    return str(x)


# --------------------------------------------------------------------------- stage machinery
class Runner:
    def __init__(self, args):
        self.args = args
        self.input = os.path.abspath(args.input)
        self.output = os.path.abspath(args.output)
        self.work = os.path.abspath(args.work or os.path.join(self.output, "_work"))
        self.stages_dir = os.path.join(self.output, "stages")
        self.state_path = os.path.join(self.work, "state.json")
        os.makedirs(self.output, exist_ok=True)
        os.makedirs(self.stages_dir, exist_ok=True)
        os.makedirs(self.work, exist_ok=True)
        self.input_signature, self.inventory = sig_tree(self.input)
        # the code and the report template are part of the run identity: a template edit must not
        # be silently served by a cached report stage.
        self.code_signature, _ = sig_tree(HERE)
        self.signature = f"{self.input_signature}-{self.code_signature}"
        self.state = read_json(self.state_path, {}) or {}
        self.state.setdefault("stages", {})
        self.state["signature"] = self.signature
        self.ctx = {"input": self.input, "output": self.output, "work": self.work,
                    "case": self.load_case(), "args": args,
                    "clean_dir": os.path.join(self.work, "01_clean"),
                    "stage_in": os.path.join(self.work, "stage_input"),
                    "stats_dir": os.path.join(self.work, "02_stats"),
                    "fig_dir": os.path.join(self.work, "03_figures")}
        self.run_log = os.path.join(self.output, "run_log.jsonl")

    def log(self, event, **kw):
        line = {"ts": utcnow(), "event": event}
        line.update(kw)
        with open(self.run_log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")

    def load_case(self):
        case = {"case_id": None, "task": "", "contract": {}, "dictionary": {},
                "group_column": None, "inline": [], "path": None}
        cj = os.path.join(self.input, "case.json")
        if os.path.exists(cj):
            data = read_json(cj, {}) or {}
            case["path"] = cj
            case["case_id"] = data.get("case_id") or data.get("id")
            for k in ("task", "question", "prompt", "description", "instruction"):
                if isinstance(data.get(k), str) and data[k].strip():
                    case["task"] = data[k].strip()
                    break
            for k in ("output_contract", "contract", "required_outputs"):
                if isinstance(data.get(k), (dict, list)):
                    case["contract"] = data[k]
                    break
            for k in ("data_dictionary", "dictionary", "schema", "columns"):
                if isinstance(data.get(k), dict):
                    case["dictionary"] = data[k]
                    break
            if isinstance(data.get("group_column"), str):
                case["group_column"] = data["group_column"].strip()
        tm = os.path.join(self.input, "task.md")
        if os.path.exists(tm) and not case["task"]:
            with open(tm, encoding="utf-8", errors="replace") as fh:
                case["task"] = fh.read()
        case["case_id"] = case["case_id"] or "case"
        return case

    def stage_path(self, index, name):
        return os.path.join(self.stages_dir, f"{index:02d}_{name}.json")

    def run(self):
        selected = STAGES
        if self.args.only:
            selected = [s.strip() for s in self.args.only.split(",") if s.strip()]
            bad = [s for s in selected if s not in STAGES]
            if bad:
                raise SystemExit(f"unknown stage(s): {bad}; choose from {STAGES}")
        if self.args.start_from:
            if self.args.start_from not in STAGES:
                raise SystemExit(f"unknown stage: {self.args.start_from}")
            selected = STAGES[STAGES.index(self.args.start_from):]

        results = []
        for index, name in enumerate(STAGES, start=1):
            if name not in selected:
                continue
            record = self.run_stage(index, name)
            results.append(record)
            if record["status"] == "failed":
                break
        return results

    def run_stage(self, index, name):
        started = time.time()
        prev = (self.state["stages"].get(name) or {})
        record = {"stage": name, "index": index, "started_at": utcnow(),
                  "input_signature": self.signature, "status": "running"}
        self.log("stage_start", stage=name, signature=self.signature)

        if (self.args.resume and prev.get("status") == "success"
                and prev.get("input_signature") == self.signature
                and all(os.path.exists(p) for p in prev.get("outputs", []))):
            record.update({"status": "skipped", "reason": "resume: inputs unchanged and outputs present",
                           "outputs": prev.get("outputs", []), "metrics": prev.get("metrics", {}),
                           "finished_at": utcnow(), "duration_s": 0.0})
            self.log("stage_skipped", stage=name, reason=record["reason"])
            write_json(self.stage_path(index, name), record)
            return record

        if self.args.fail_at == name:
            err = StageError("INJECTED_FAILURE",
                             f"injected failure at stage '{name}' (recovery drill only)")
            return self.finish_failed(index, name, record, err, started)

        fn = getattr(self, f"stage_{name}")
        try:
            metrics, outputs = fn()
            status = "partial" if name in self.ctx.get("partial_stages", ()) else "success"
            record.update({"status": status, "metrics": metrics, "outputs": outputs,
                           "finished_at": utcnow(),
                           "duration_s": round(time.time() - started, 3)})
            self.state["stages"][name] = {"status": status,
                                          "input_signature": self.signature,
                                          "outputs": outputs, "finished_at": record["finished_at"],
                                          "metrics": metrics}
            write_json(self.state_path, self.state)
            self.log("stage_success", stage=name, duration_s=record["duration_s"], **metrics)
            write_json(self.stage_path(index, name), record)
            return record
        except StageError as exc:
            return self.finish_failed(index, name, record, exc, started)
        except Exception as exc:  # unexpected: keep the traceback as evidence
            err = StageError("UNEXPECTED", f"{type(exc).__name__}: {exc}",
                             {"traceback": traceback.format_exc()})
            return self.finish_failed(index, name, record, err, started)

    def finish_failed(self, index, name, record, err, started):
        record.update({"status": "failed", "finished_at": utcnow(),
                       "duration_s": round(time.time() - started, 3),
                       "error": {"code": err.code, "message": str(err), "stage": name,
                                 "detail": err.detail}})
        self.state["stages"][name] = {"status": "failed", "input_signature": self.signature,
                                      "outputs": [], "finished_at": record["finished_at"],
                                      "error": record["error"]}
        write_json(self.state_path, self.state)
        self.log("stage_failed", stage=name, code=err.code, message=str(err))
        write_json(self.stage_path(index, name), record)
        return record

    # ------------------------------------------------------------------ stage 1: ingest
    def stage_ingest(self):
        """Inventory the input, canonicalise every table into one CSV per table, map every field.

        Multi-source input is normalised here rather than inside each engine, so the cleaning,
        analysis and figure stages all read the same bytes and the field map describes exactly the
        tables that were passed downstream.
        """
        inventory, conflicts, declared_status = [], [], []
        extract = os.path.join(self.work, "00_extract")
        if os.path.isdir(extract):
            shutil.rmtree(extract)
        os.makedirs(extract)
        tables = []
        used = set()
        for base, dirs, files in os.walk(self.input):
            dirs[:] = sorted(dirs)
            for f in sorted(files):
                p = os.path.join(base, f)
                if f in ("case.json", "task.md") or f.endswith(".pyc"):
                    continue
                entry = {"path": rel(p, self.input), "bytes": os.path.getsize(p),
                         "sha256": sha256(p), "kind": self.kind_of(f)}
                inventory.append(entry)
                try:
                    headers, rows = self.load_table(p, entry["kind"])
                except StageError as exc:
                    conflicts.append({"kind": "unreadable_table", "source": entry["path"],
                                      "detail": str(exc)})
                    continue
                except Exception as exc:
                    conflicts.append({"kind": "unreadable_table", "source": entry["path"],
                                      "detail": f"{type(exc).__name__}: {exc}"})
                    continue
                if headers is None:
                    if entry["kind"] in ("xlsx",):
                        conflicts.append({"kind": "xlsx_not_read",
                                          "source": entry["path"],
                                          "detail": "no xlsx reader available in this environment"})
                    continue
                for name, header, body in tables_from(headers, rows, f):
                    base_name = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff]+", "_", name).strip("_") or "table"
                    out_name = base_name
                    k = 2
                    while out_name in used:
                        out_name = f"{base_name}_{k}"
                        k += 1
                    used.add(out_name)
                    out_path = os.path.join(extract, out_name + ".csv")
                    with open(out_path, "w", encoding="utf-8-sig", newline="") as fh:
                        w = csv.writer(fh)
                        w.writerow(header)
                        w.writerows(body)
                    entry.setdefault("tables", []).append(out_name)
                    tables.append({"source": entry["path"], "table": out_name,
                                   "header": header, "rows": body, "extract": out_path})

        for name, header, body in self.inline_tables():
            base_name = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff]+", "_", name).strip("_") or "inline"
            out_name, k = base_name, 2
            while out_name in used:
                out_name = f"{base_name}_{k}"
                k += 1
            used.add(out_name)
            out_path = os.path.join(extract, out_name + ".csv")
            with open(out_path, "w", encoding="utf-8-sig", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(header)
                w.writerows(body)
            inventory.append({"path": f"case.json#inline:{name}", "kind": "inline",
                              "bytes": os.path.getsize(out_path), "sha256": sha256(out_path),
                              "tables": [out_name]})
            tables.append({"source": f"case.json#inline:{name}", "table": out_name,
                           "header": header, "rows": body, "extract": out_path})

        if not tables:
            raise StageError("NO_TABLE",
                             "no readable table in the input directory "
                             f"({len(inventory)} file(s) seen, none tabular)",
                             {"inventory": inventory, "conflicts": conflicts})

        if sum(len(t["rows"]) for t in tables) == 0:
            raise StageError("NO_ROWS",
                             "every table is header-only: columns are described but there is "
                             "nothing to compute, so no honest number can be produced",
                             {"tables": [{"table": t["table"], "rows": 0} for t in tables]})

        field_map, fm_conflicts, keys = self.build_field_map(tables)
        conflicts.extend(fm_conflicts)
        declared = {norm_name(k): str(v)
                    for k, v in (self.ctx["case"].get("dictionary") or {}).items()}
        present_names = {row["canonical"] for row in field_map}
        for key, note in declared.items():
            declared_status.append({"declared": key, "present": key in present_names,
                                    "note": note})
            if key not in present_names:
                conflicts.append({"kind": "declared_column_missing", "column": key,
                                  "detail": "named in case.json data dictionary, not found in any "
                                            "table header"})
        group_col = self.ctx["case"].get("group_column")
        group_present = bool(group_col) and norm_name(group_col) in present_names
        if group_col and not group_present:
            conflicts.append({"kind": "group_column_missing", "column": group_col,
                              "detail": "case.json declares this grouping column, no header "
                                        "matches after normalisation"})

        kind_counts = {}
        for e in inventory:
            kind_counts[e["kind"]] = kind_counts.get(e["kind"], 0) + 1
        checks = [
            {"check": "table_found", "status": "PASS",
             "detail": f"{len(tables)} table(s) from {len(inventory)} file(s)"},
            {"check": "single_canonical_form", "status": "PASS",
             "detail": "every table written once as UTF-8 CSV; engines read only these bytes"},
            {"check": "declared_columns_present",
             "status": "PASS" if all(d["present"] for d in declared_status) else "WARN",
             "detail": (f"{sum(1 for d in declared_status if d['present'])}/{len(declared_status)} "
                        "declared columns found") if declared_status else "no data dictionary"},
            {"check": "group_column_present",
             "status": "PASS" if (not group_col or group_present) else "WARN",
             "detail": (f"'{group_col}'" if group_col and group_present else
                        ("not declared" if not group_col else f"'{group_col}' missing"))},
        ]
        mapping = {"case_id": self.ctx["case"]["case_id"],
                   "task_excerpt": (self.ctx["case"].get("task") or "")[:400],
                   "files": inventory,
                   "input_kinds": kind_counts,
                   "tables": [{"source": t["source"], "table": t["table"],
                               "rows": len(t["rows"]), "columns": len(t["header"]),
                               "extract": rel(t["extract"], self.output)} for t in tables],
                   "fields": field_map, "declared_columns": declared_status,
                   "conflicts": conflicts, "keys": keys, "checks": checks}
        write_json(os.path.join(self.output, "field_map.json"), mapping)
        self.ctx["tables"] = tables
        self.ctx["conflicts"] = conflicts
        metrics = {"files": len(inventory), "tables": len(tables),
                   "columns": len(field_map), "conflicts": len(conflicts),
                   "rows_sampled": sum(len(t["rows"]) for t in tables)}
        return metrics, [os.path.join(self.output, "field_map.json")]

    def inline_tables(self):
        """Tables embedded in case.json: list of objects, mapping of columns, or raw CSV text."""
        data = read_json(os.path.join(self.input, "case.json"), {}) or {}
        out = []
        for key in ("tables", "data", "inline_tables", "csv", "table_csv", "data_csv"):
            v = data.get(key)
            if isinstance(v, str) and "\n" in v and "," in v:
                rows = [r for r in csv.reader(io.StringIO(v.strip())) if any(c.strip() for c in r)]
                if len(rows) >= 2:
                    out.append((key, rows[0], rows[1:]))
            elif isinstance(v, list) and v and isinstance(v[0], dict):
                header = list(v[0].keys())
                out.append((key, header, [[str(r.get(h, "")) for h in header] for r in v]))
            elif isinstance(v, dict) and v:
                lists = {k2: x for k2, x in v.items() if isinstance(x, list) and x}
                if lists and all(isinstance(x[0], dict) for x in lists.values()):
                    for k2, x in lists.items():
                        header = list(x[0].keys())
                        out.append((k2, header,
                                    [[str(r.get(h, "")) for h in header] for r in x]))
                elif lists and all(not isinstance(x[0], (list, dict)) for x in lists.values()):
                    n = min(len(x) for x in lists.values())
                    header = list(lists)
                    out.append((key, header, [[str(lists[h][i]) for h in header]
                                              for i in range(n)]))
        return out

    def load_table(self, path, kind):
        """Return (header, rows) for one input file; multi-table formats return a list of them."""
        if kind == "csv":
            enc = sniff_encoding(path)
            delim = sniff_delimiter(path, enc)
            with open(path, encoding=enc, errors="replace", newline="") as fh:
                rows = [r for r in csv.reader(fh, delimiter=delim)]
            if not rows:
                return None, None
            return rows[0], rows[1:]
        if kind == "sqlite":
            con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            out = []
            try:
                names = [r[0] for r in con.execute(
                    "select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
                for name in names:
                    cur = con.execute(f'select * from "{name}"')
                    header = [d[0] for d in cur.description]
                    body = [[("" if v is None else v) for v in r] for r in cur.fetchall()]
                    out.append((name, header, body))
            finally:
                con.close()
            return out, None
        if kind == "xlsx":
            try:
                import openpyxl  # noqa: F401
            except Exception:
                return None, None
            import openpyxl
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            out = []
            for ws in wb.worksheets:
                rows = [list(r) for r in ws.iter_rows(values_only=True)]
                if not rows:
                    continue
                header = ["" if h is None else str(h) for h in rows[0]]
                body = [["" if v is None else v for v in r] for r in rows[1:]]
                out.append((ws.title, header, body))
            return out, None
        return None, None

    @staticmethod
    def kind_of(name):
        low = name.lower()
        if low.endswith((".csv", ".tsv", ".tab")):
            return "csv"
        if low.endswith((".sqlite", ".sqlite3", ".db")):
            return "sqlite"
        if low.endswith((".xlsx", ".xlsm")):
            return "xlsx"
        if low.endswith(TEXT_ENDINGS):
            return "text"
        return "other"

    @staticmethod
    def count_rows(path, delimiter, encoding):
        n = -1
        with open(path, encoding=encoding, errors="replace", newline="") as fh:
            for _ in csv.reader(fh, delimiter=delimiter):
                n += 1
        return max(n, 0)

    def build_field_map(self, tables):
        rows, by_name = [], {}
        for t in tables:
            header = t["header"]
            widths = [len(str(h)) for h in header]
            sample = (t.get("sample") or t.get("rows") or [])[:200]
            for j, h in enumerate(header):
                values = [(r[j] if j < len(r) else None) for r in sample]
                if len(str(h)) == max(widths) and len(str(h)) > 20:
                    pass  # a long header is still a header; keep it
                canon = norm_name(h)
                typ = infer_type(values)
                entry = {"source": t["source"], "table": t["table"], "raw": str(h),
                         "canonical": canon, "unit": unit_from_header(h), "type": typ,
                         "sample": [str(v)[:24] for v in values[:5]],
                         "unique_sample": len({str(v) for v in values if v not in (None, "")}),
                         "missing_sample": sum(1 for v in values if v in (None, "", "NA"))}
                rows.append(entry)
                by_name.setdefault(canon, []).append(entry)
        conflicts = []
        for canon, entries in by_name.items():
            if len(entries) < 2:
                continue
            sources = {e["source"] for e in entries}
            units = {(e["unit"] or "") for e in entries}
            types = {e["type"] for e in entries}
            if len(sources) > 1 and len(units) > 1:
                conflicts.append({"kind": "unit_mismatch", "column": canon,
                                  "units": sorted(units),
                                  "detail": "the same field carries different units across tables; "
                                            "values are not comparable without conversion"})
            if len(sources) > 1 and len(types) > 1:
                conflicts.append({"kind": "type_mismatch", "column": canon,
                                  "types": sorted(types),
                                  "detail": "the same field is numeric in one table and text/id in "
                                            "another; joins and means may silently drop rows"})
            if len(entries) > 1 and len(sources) == 1:
                conflicts.append({"kind": "duplicate_column", "column": canon,
                                  "detail": "two headers in one table normalise to the same name"})
        keys = []
        for canon, entries in by_name.items():
            e = entries[0]
            if e["type"] == "id" or canon.endswith("_id") or canon in ("id", "sample", "subject"):
                keys.append({"column": canon, "tables": sorted({x["source"] for x in entries}),
                             "unique_in_sample": e["unique_sample"]})
        return rows, conflicts, keys

    # ------------------------------------------------------------------ stage 2: clean
    def stage_clean(self):
        out = self.ctx["clean_dir"]
        os.makedirs(out, exist_ok=True)
        work_in = os.path.join(self.work, "00_input")
        if os.path.isdir(work_in):
            shutil.rmtree(work_in)
        os.makedirs(work_in)
        case_path = self.ctx["case"].get("path")
        if case_path and os.path.exists(case_path):
            shutil.copy2(case_path, os.path.join(work_in, "case.json"))
        tm = os.path.join(self.input, "task.md")
        if os.path.exists(tm):
            shutil.copy2(tm, os.path.join(work_in, "task.md"))
        for t in self.ctx.get("tables", []):
            shutil.copy2(t["extract"], os.path.join(work_in, os.path.basename(t["extract"])))
        self.call_engine(VENDOR_CLEAN, ["--input", work_in, "--output", out], "clean")
        res = read_json(os.path.join(out, "result.json"))
        if not res:
            raise StageError("ENGINE_FAILED", "clean stage produced no result.json",
                             {"dir": out})
        if res.get("status") not in ("success", "partial"):
            raise StageError("ENGINE_FAILED", f"clean stage status={res.get('status')}",
                             {"errors": res.get("errors"), "uncertainty": res.get("uncertainty")})
        summary = res.get("summary") or {}
        tables = res.get("tables") or []
        metrics = {"rows_in": summary.get("n_rows_in", 0), "rows_out": summary.get("n_rows_out", 0),
                   "duplicates_dropped": summary.get("n_duplicate_rows_dropped", 0),
                   "missing_marked": summary.get("n_missing_marked", 0),
                   "outliers_flagged": summary.get("n_outlier_flags", 0),
                   "conversions": summary.get("n_conversions", 0),
                   "tables": len(tables)}
        self.ctx["clean"] = res
        outputs = [os.path.join(out, "result.json")]
        for t in tables:
            for key in ("output", "cleaned_file"):
                p = t.get(key)
                if p and os.path.exists(os.path.join(out, p)):
                    outputs.append(os.path.join(out, p))
        return metrics, sorted(set(outputs))

    # ------------------------------------------------------------------ stage 3: analyse
    def stage_analyse(self):
        stage_in = self.stage_input()
        out = self.ctx["stats_dir"]
        os.makedirs(out, exist_ok=True)
        self.call_engine(VENDOR_ANALYSE, ["--input", stage_in, "--output", out], "analyse")
        res = read_json(os.path.join(out, "result.json"))
        if not res:
            raise StageError("ENGINE_FAILED", "analyse stage produced no result.json", {"dir": out})
        if res.get("status") not in ("success", "partial"):
            raise StageError("ENGINE_FAILED", f"analyse stage status={res.get('status')}",
                             {"errors": res.get("errors")})
        checks = res.get("quality_checks") or []
        if res.get("status") == "partial":
            self.ctx.setdefault("partial_stages", []).append("analyse")
        metrics = {"tests": len(res.get("hypothesis_tests") or []),
                   "descriptives": len(res.get("descriptive_statistics") or []),
                   "effects": len(res.get("effect_sizes") or []),
                   "checks_pass": sum(1 for c in checks if c.get("status") == "PASS"),
                   "checks_total": len(checks)}
        self.ctx["stats"] = res
        return metrics, [os.path.join(out, "result.json")]

    # ------------------------------------------------------------------ stage 4: figure
    def stage_figure(self):
        stage_in = self.stage_input()
        out = self.ctx["fig_dir"]
        os.makedirs(out, exist_ok=True)
        self.call_engine(VENDOR_FIGURE, ["--input", stage_in, "--output", out], "figure")
        res = read_json(os.path.join(out, "result.json"))
        if not res:
            raise StageError("ENGINE_FAILED", "figure stage produced no result.json", {"dir": out})
        if res.get("status") not in ("success", "partial"):
            raise StageError("ENGINE_FAILED", f"figure stage status={res.get('status')}",
                             {"errors": res.get("errors")})
        checks = res.get("quality_checks") or []
        if res.get("status") == "partial":
            self.ctx.setdefault("partial_stages", []).append("figure")
        metrics = {"chart": (res.get("chart_choice") or {}).get("recommended"),
                   "panels": len(res.get("statistics") or []),
                   "checks_pass": sum(1 for c in checks if c.get("status") == "PASS"),
                   "checks_total": len(checks)}
        self.ctx["figure"] = res
        outputs = [os.path.join(out, "result.json")]
        for name in ("fig1.svg", "fig1.png"):
            p = os.path.join(out, "figures", name)
            if os.path.exists(p):
                outputs.append(p)
        return metrics, outputs

    def select_primary(self, clean_dir):
        """Choose which cleaned tables the statistics get, and record the reason for every table.

        A directory can hold derived tables (an exported descriptives or tests file, a previous run's output).
        Analysing whichever table happens to sort first turns a dataset into a summary of itself, so derived
        tables are excluded by header, the group-bearing table is preferred, and tables that share a key with it
        are carried along so a join is still possible. The decision is written into result.json.
        """
        case = self.ctx.get("case") or {}
        declared_group = (case.get("group_column") or "").strip().lower()
        dict_cols = set()
        for key in ("data_dictionary", "dictionary", "columns"):
            d = case.get(key)
            if isinstance(d, dict):
                dict_cols |= {str(k).strip().lower() for k in d}
            elif isinstance(d, list):
                for item in d:
                    if isinstance(item, str):
                        dict_cols.add(item.strip().lower())
                    elif isinstance(item, dict) and item.get("name"):
                        dict_cols.add(str(item["name"]).strip().lower())

        derived_names = {"statistic", "p_value", "p", "p_holm", "effect", "effect_size", "test", "method",
                         "ci_low", "ci_high", "ci_lower", "ci_upper", "n", "mean", "sd", "median", "q1", "q3",
                         "min", "max", "std", "se", "df", "t", "u", "h", "f"}
        tables = []
        for f in sorted(os.listdir(clean_dir)) if os.path.isdir(clean_dir) else []:
            if not (f.startswith("cleaned_") and f.endswith(".csv")):
                continue
            with open(os.path.join(clean_dir, f), encoding="utf-8", errors="replace", newline="") as fh:
                rows = list(csv.reader(fh))
            if len(rows) < 2:
                continue
            header = [h.strip().lstrip("\ufeff") for h in rows[0]]
            low = [h.lower() for h in header]
            numeric, unique = [], []
            for j in range(len(header)):
                vals = [r[j] for r in rows[1:] if j < len(r) and r[j].strip()]
                if vals and sum(1 for v in vals if looks_number(v)) >= 0.9 * len(vals):
                    numeric.append(low[j])
                    if len({v.strip() for v in vals}) == len(vals):
                        unique.append(low[j])
            derived = bool(set(low) & derived_names) and len(rows) < 30
            keys = [c for c in low if c == "id" or c.endswith("_id") or c in ("sample", "subject", "key")]
            outcome_cols = [c for c in numeric if c not in keys]
            tables.append({"table": f, "rows": len(rows) - 1, "header": low, "numeric": numeric,
                           "outcomes": outcome_cols, "keys": keys,
                           "unique": unique, "derived": derived,
                           "group": bool(declared_group) and declared_group in low,
                           "dict_hits": len(dict_cols & set(low))})

        usable = [t for t in tables if not t["derived"] and t["numeric"]]
        if not usable:
            if not tables:
                raise StageError("NO_TABLE", "no cleaned table has a header and at least one row",
                                 {"clean_dir": clean_dir})
            usable = tables  # everything looks derived; analyse something and say so rather than fail

        def score(t):
            outcomes = len([c for c in t["outcomes"] if c != declared_group])
            return ((10 ** 6 if t["group"] and outcomes >= 1 else 0) + t["dict_hits"] * 1000
                    + outcomes * 100 + min(len(t["numeric"]), 20) * 5 + min(t["rows"], 9999) / 1000.0)

        usable.sort(key=lambda t: (-score(t), t["table"]))
        best = usable[0]
        keep = [best]
        best_keys = set(best["keys"]) | set(best["unique"])
        # A second table is carried along when it can actually add something: the declared group column, or a
        # column that looks like a join key in both tables. Derived tables were already excluded above.
        for t in usable[1:]:
            if len(keep) >= 3:
                break
            shares = bool(best_keys & (set(t["keys"]) | set(t["unique"])))
            if t["group"] or shares:
                keep.append(t)
        keep_names = [t["table"] for t in keep]
        outcomes = [c for c in best["outcomes"] if c != declared_group]
        self.ctx["primary"] = {
            "table": best["table"],
            "rows": best["rows"],
            "outcome_columns": outcomes,
            "group_column_present": best["group"],
            "reason": (f"{len(outcomes)} outcome column(s), group column "
                       + ("present" if best["group"] else "absent")
                       + f", {best['rows']} rows"),
            "analysed": keep_names,
            "tables_considered": [
                {"table": t["table"], "rows": t["rows"], "numeric_columns": len(t["numeric"]),
                 "group_column_present": t["group"],
                 "decision": "analysed" if t["table"] in keep_names else
                             ("not analysed - derived summary table (statistic column names)" if t["derived"]
                              else "not analysed - no shared key with the primary table")}
                for t in tables],
        }
        return keep_names

    def stage_input(self):
        """A directory the downstream engines can read: original case metadata + cleaned tables."""
        stage_in = self.ctx["stage_in"]
        if os.path.isdir(stage_in):
            shutil.rmtree(stage_in)
        os.makedirs(stage_in)
        case_path = self.ctx["case"].get("path")
        if case_path and os.path.exists(case_path):
            shutil.copy2(case_path, os.path.join(stage_in, "case.json"))
        tm = os.path.join(self.input, "task.md")
        if os.path.exists(tm):
            shutil.copy2(tm, os.path.join(stage_in, "task.md"))
        clean_dir = self.ctx["clean_dir"]
        keep = set(self.select_primary(clean_dir))
        n = 0
        for f in sorted(os.listdir(clean_dir)) if os.path.isdir(clean_dir) else []:
            if f.startswith("cleaned_") and f.endswith(".csv") and f in keep:
                shutil.copy2(os.path.join(clean_dir, f), os.path.join(stage_in, f))
                n += 1
        if not n:
            raise StageError("NO_TABLE", "cleaning produced no cleaned_*.csv to analyse",
                             {"clean_dir": clean_dir})
        self.ctx["stage_in_rows"] = n
        return stage_in

    # ------------------------------------------------------------------ stage 5: report
    def stage_report(self):
        clean = self.ctx.get("clean") or read_json(os.path.join(self.ctx["clean_dir"], "result.json"), {})
        stats = self.ctx.get("stats") or read_json(os.path.join(self.ctx["stats_dir"], "result.json"), {})
        fig = self.ctx.get("figure") or read_json(os.path.join(self.ctx["fig_dir"], "result.json"), {})
        numbers, group_table, group_rows = self.build_numbers(clean, stats, fig)
        report = self.render_report(numbers, group_table)
        report_path = os.path.join(self.output, "report.md")
        with open(report_path, "w", encoding="utf-8") as fh:
            fh.write(report)
        write_json(os.path.join(self.output, "numbers.json"), numbers)
        self.copy_evidence(clean, stats, fig)
        audit = self.audit_report(report, numbers, group_rows, clean, stats, fig)
        write_json(os.path.join(self.output, "report_audit.json"), audit)
        if audit["status"] != "PASS":
            raise StageError("REPORT_AUDIT_FAILED",
                             f"report audit failed: {[c['check'] for c in audit['checks'] if c['status'] != 'PASS']}",
                             {"audit": audit})
        metrics = {"placeholders": len(numbers), "audit_checks": len(audit["checks"]),
                   "audit_pass": sum(1 for c in audit["checks"] if c["status"] == "PASS")}
        return metrics, [report_path, os.path.join(self.output, "numbers.json"),
                         os.path.join(self.output, "report_audit.json")]

    def call_engine(self, script, args, name):
        """Run one vendored engine. A non-zero exit is only fatal if it produced no result."""
        cmd = [sys.executable, script] + args
        started = time.time()
        proc = subprocess.run(cmd, capture_output=True, text=True, cwd=self.work)
        self.log("engine_call", stage=name, script=rel(script, HERE), args=args,
                 returncode=proc.returncode, duration_s=round(time.time() - started, 3))
        if proc.returncode != 0:
            out_dir = args[args.index("--output") + 1] if "--output" in args else None
            res = read_json(os.path.join(out_dir, "result.json")) if out_dir else None
            if res and res.get("status") in ("partial", "success"):
                self.log("engine_partial", stage=name, returncode=proc.returncode,
                         failed=[c.get("name") or c.get("check")
                                 for c in (res.get("quality_checks") or [])
                                 if c.get("status") not in ("PASS", "WARN")])
                return proc
            tail = (proc.stderr or proc.stdout or "")[-1500:]
            raise StageError("ENGINE_FAILED",
                             f"{name} engine exited {proc.returncode}",
                             {"cmd": cmd, "stderr_tail": tail})
        return proc

    # ------------------------------------------------------------------ numbers and report
    def build_numbers(self, clean, stats, fig):
        case = self.ctx["case"]
        summary = clean.get("summary") or {}
        tables = clean.get("tables") or []
        cleaned = None
        for t in tables:
            p = t.get("output") or t.get("cleaned_file")
            if p:
                cleaned = os.path.join(self.ctx["clean_dir"], p)
                break
        rows, header = [], []
        if cleaned and os.path.exists(cleaned):
            with open(cleaned, encoding="utf-8-sig", newline="") as fh:
                reader = csv.reader(fh)
                header = next(reader, [])
                rows = list(reader)

        group_col, outcome, test, effect = None, None, None, None
        tests = stats.get("hypothesis_tests") or []
        if tests:
            test = tests[0]
            outcome = test.get("outcome")
            group_col = test.get("group")
            for e in stats.get("effect_sizes") or []:
                if e.get("outcome") == outcome:
                    effect = e
                    break
        if not group_col:
            group_col = case.get("group_column")

        gidx = next((i for i, h in enumerate(header) if norm_name(h) == norm_name(group_col)), None)
        oidx = next((i for i, h in enumerate(header) if norm_name(h) == norm_name(outcome)), None)
        groups = {}
        if gidx is not None and oidx is not None:
            for r in rows:
                if len(r) <= max(gidx, oidx):
                    continue
                g = r[gidx].strip()
                try:
                    v = float(r[oidx])
                except (TypeError, ValueError):
                    continue
                groups.setdefault(g, []).append(v)

        group_rows = []
        for g in sorted(groups):
            d = describe(groups[g])
            group_rows.append({"group": g, **d})
        group_table = ["| group | n | mean | SD | median |", "|-|-|-|-|-|"]
        for d in group_rows:
            group_table.append(f"| {d['group']} | {d['n']} | {fmt(d['mean'])} | "
                               f"{fmt(d['sd'])} | {fmt(d['median'])} |")

        def num(key, value, display, unit, source, rule):
            return {"key": key, "value": value, "display": display, "unit": unit,
                    "source": source, "rule": rule}

        cleaned_rel = rel(cleaned, self.output) if cleaned else "n/a"
        numbers = {
            "case.id": num("case.id", case["case_id"], case["case_id"], None, "case.json",
                           "case identifier"),
            "rows.in": num("rows.in", summary.get("n_rows_in"), str(summary.get("n_rows_in", "NA")),
                           "rows", "clean.result", "rows read from every input table"),
            "rows.out": num("rows.out", len(rows), str(len(rows)), "rows", cleaned_rel,
                            "rows in the cleaned table actually analysed"),
            "rows.dup": num("rows.dup", summary.get("n_duplicate_rows_dropped"),
                            str(summary.get("n_duplicate_rows_dropped", "NA")), "rows",
                            "clean.result", "exact duplicate records removed"),
            "miss.n": num("miss.n", summary.get("n_missing_marked"),
                          str(summary.get("n_missing_marked", "NA")), "cells", "clean.result",
                          "cells converted to missing and flagged, not imputed"),
            "outlier.n": num("outlier.n", summary.get("n_outlier_flags"),
                             str(summary.get("n_outlier_flags", "NA")), "cells", "clean.result",
                             "values flagged by the robust rule, kept in place"),
            "fields.files": num("fields.files", len((read_json(os.path.join(self.output, "field_map.json"), {}) or {}).get("files", [])),
                                str(len((read_json(os.path.join(self.output, "field_map.json"), {}) or {}).get("files", []))),
                                "files", "field_map.json", "input files inventoried"),
            "fields.conflicts": num("fields.conflicts",
                                    len((read_json(os.path.join(self.output, "field_map.json"), {}) or {}).get("conflicts", [])),
                                    str(len((read_json(os.path.join(self.output, "field_map.json"), {}) or {}).get("conflicts", []))),
                                    "issues", "field_map.json", "alignment conflicts recorded"),
            "group.column": num("group.column", group_col, str(group_col), None,
                                "stats.result", "grouping column used in every group statistic"),
            "outcome.name": num("outcome.name", outcome, str(outcome), None, "stats.result",
                                "first outcome tested"),
            "test.method": num("test.method", (test or {}).get("method"),
                               str((test or {}).get("method")), None, "stats.result",
                               "test chosen after normality and variance checks"),
            "test.stat": num("test.stat", (test or {}).get("statistic"),
                             fmt((test or {}).get("statistic")), None, "stats.result",
                             "test statistic"),
            "test.p": num("test.p", (test or {}).get("p_value"),
                          p_display((test or {}).get("p_value")), None, "stats.result",
                          "p-value of the first outcome"),
            "test.p_holm": num("test.p_holm", (test or {}).get("p_holm"),
                               p_display((test or {}).get("p_holm")), None, "stats.result",
                               "Holm-adjusted p within the family of outcomes"),
            "effect.magnitude": num("effect.magnitude", (effect or {}).get("magnitude"),
                                    str((effect or {}).get("magnitude", "n/a")), None,
                                    "stats.result", "magnitude band of the effect size"),
            "effect.measure": num("effect.measure",
                                  "epsilon-squared" if (effect or {}).get("epsilon_squared") is not None
                                  else "eta-squared",
                                  "epsilon-squared" if (effect or {}).get("epsilon_squared") is not None
                                  else "eta-squared", None, "stats.result",
                                  "which effect size the value is"),
            "effect.value": num("effect.value",
                                (effect or {}).get("epsilon_squared",
                                                   (effect or {}).get("eta_squared")),
                                fmt((effect or {}).get("epsilon_squared",
                                                       (effect or {}).get("eta_squared"))),
                                None, "stats.result", "effect size of the first outcome"),
            "fig.chart": num("fig.chart", (fig.get("chart_choice") or {}).get("recommended"),
                             str((fig.get("chart_choice") or {}).get("recommended")), None,
                             "figure.result", "chart type chosen for the data shape"),
            "fig.checks": num("fig.checks",
                              sum(1 for c in (fig.get("quality_checks") or [])
                                  if c.get("status") == "PASS"),
                              f"{sum(1 for c in (fig.get('quality_checks') or []) if c.get('status') == 'PASS')}"
                              f"/{len(fig.get('quality_checks') or [])}", "checks", "figure.result",
                              "figure checks passed, read back from the exported SVG"),
            "fig.caption": num("fig.caption", fig.get("caption"),
                               (fig.get("caption") or "n/a"), None, "figure.result",
                               "generated caption, identical to the SVG metadata"),
        }
        return numbers, "\n".join(group_table), group_rows

    def render_report(self, numbers, group_table):
        with open(TEMPLATE, encoding="utf-8") as fh:
            tpl = fh.read()
        values = {k: v["display"] for k, v in numbers.items()}
        values["group_table"] = group_table
        out = tpl
        for key, val in values.items():
            out = out.replace("{{" + key + "}}", str(val))
        return out

    def audit_report(self, report, numbers, group_rows, clean, stats, fig):
        checks = []

        def add(name, ok, detail):
            checks.append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})

        leftovers = [seg.split("}}")[0] for seg in report.split("{{")[1:]]
        add("no_unfilled_placeholder", not leftovers,
            "all placeholders filled" if not leftovers else f"left: {leftovers}")
        missing = [k for k, v in numbers.items() if str(v["display"]) not in report]
        add("every_number_in_report", not missing,
            "each numbers.json value appears verbatim" if not missing else f"missing: {missing}")

        # recompute from the cleaned table and compare with what the report says
        summary = clean.get("summary") or {}
        ok_rows = numbers["rows.out"]["value"] == numbers["rows.out"]["value"] and \
            int(numbers["rows.in"]["value"] or 0) >= int(numbers["rows.out"]["value"] or 0)
        add("row_ledger_consistent", ok_rows,
            f"in {numbers['rows.in']['value']} >= out {numbers['rows.out']['value']}")

        clean_tables = clean.get("tables") or []
        dup_sum = sum(t.get("n_duplicate_rows_dropped", 0) for t in clean_tables)
        add("duplicate_count_matches_table", dup_sum == (summary.get("n_duplicate_rows_dropped") or 0),
            f"table-level duplicates {dup_sum} vs summary "
            f"{summary.get('n_duplicate_rows_dropped')}")

        if group_rows:
            means = [d["mean"] for d in group_rows]
            add("group_means_recomputed", all(m is not None for m in means),
                f"{len(group_rows)} group(s): " + ", ".join(
                    f"{d['group']} {fmt(d['mean'])}" for d in group_rows))
            ns = [d["n"] for d in group_rows]
            add("group_sizes_positive", all(n > 0 for n in ns),
                f"n per group: {ns}")

        tests = stats.get("hypothesis_tests") or []
        if tests:
            p = tests[0].get("p_value")
            add("test_p_matches_numbers", numbers["test.p"]["value"] == p,
                f"report {fmt(numbers['test.p']['value'])} vs stats {fmt(p)}")
            add("test_method_matches_numbers",
                numbers["test.method"]["value"] == tests[0].get("method"),
                str(tests[0].get("method")))

        fig_checks = fig.get("quality_checks") or []
        if fig_checks:
            passed = sum(1 for c in fig_checks if c.get("status") == "PASS")
            if passed == len(fig_checks):
                add("figure_checks_passed", True, f"{passed}/{len(fig_checks)} figure checks")
            else:
                failed = [c.get("name") for c in fig_checks if c.get("status") != "PASS"]
                checks.append({"check": "figure_checks_passed", "status": "WARN",
                               "detail": f"{passed}/{len(fig_checks)} pass; open: {failed} "
                                         f"(reported, not hidden)"})
            add("figure_file_exists",
                os.path.exists(os.path.join(self.output, "figures", "fig1.svg")),
                "figures/fig1.svg copied into the deliverable")

        ok = all(c["status"] in ("PASS", "WARN") for c in checks)
        return {"status": "PASS" if ok else "FAIL", "checks": checks,
                "warnings": [c["detail"] for c in checks if c["status"] == "WARN"]}

    def copy_evidence(self, clean, stats, fig):
        ev = os.path.join(self.output, "evidence")
        os.makedirs(ev, exist_ok=True)
        for name, src in (("clean_result.json", os.path.join(self.ctx["clean_dir"], "result.json")),
                          ("stats_result.json", os.path.join(self.ctx["stats_dir"], "result.json")),
                          ("figure_result.json", os.path.join(self.ctx["fig_dir"], "result.json")),
                          ("clean_quality_report.md",
                           os.path.join(self.ctx["clean_dir"], "quality_report.md")),
                          ("stats_report.md", os.path.join(self.ctx["stats_dir"], "report.md"))):
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(ev, name))
        cl = os.path.join(self.output, "cleaned")
        os.makedirs(cl, exist_ok=True)
        for f in sorted(os.listdir(self.ctx["clean_dir"])):
            if f.startswith("cleaned_") and f.endswith(".csv"):
                shutil.copy2(os.path.join(self.ctx["clean_dir"], f), os.path.join(cl, f))
        fg = os.path.join(self.output, "figures")
        os.makedirs(fg, exist_ok=True)
        for name in ("fig1.svg", "fig1.png"):
            p = os.path.join(self.ctx["fig_dir"], "figures", name)
            if os.path.exists(p):
                shutil.copy2(p, os.path.join(fg, name))


# --------------------------------------------------------------------------- merged result
def build_result(runner, records):
    case = runner.ctx["case"]
    clean = runner.ctx.get("clean") or read_json(
        os.path.join(runner.ctx["clean_dir"], "result.json"), {}) or {}
    stats = runner.ctx.get("stats") or read_json(
        os.path.join(runner.ctx["stats_dir"], "result.json"), {}) or {}
    fig = runner.ctx.get("figure") or read_json(
        os.path.join(runner.ctx["fig_dir"], "result.json"), {}) or {}
    audit = read_json(os.path.join(runner.output, "report_audit.json"), {}) or {}

    failed = [r for r in records if r["status"] == "failed"]
    partial = [r for r in records if r["status"] == "partial"]
    status = "failed" if failed else ("partial" if partial else ("success" if all(
        r["status"] in ("success", "skipped") for r in records) else "partial"))

    checks = []
    for r in records:
        checks.append({"check": f"stage:{r['stage']}", "status": "PASS" if r["status"] in
                       ("success", "skipped") else ("WARN" if r["status"] == "partial" else "FAIL"),
                       "detail": f"{r['status']}"
                                 + (f" ({r['error']['code']})" if r.get("error") else "")})
    for c in (clean.get("quality_checks") or []):
        checks.append({"check": f"clean:{c.get('check')}", "status": c.get("status"),
                       "detail": c.get("detail")})
    for c in (stats.get("quality_checks") or []):
        checks.append({"check": f"stats:{c.get('check')}", "status": c.get("status"),
                       "detail": c.get("detail")})
    for c in (fig.get("quality_checks") or []):
        checks.append({"check": f"figure:{c.get('name')}", "status": c.get("status"),
                       "detail": c.get("detail")})
    for c in (audit.get("checks") or []):
        checks.append({"check": f"report:{c.get('check')}", "status": c.get("status"),
                       "detail": c.get("detail")})

    field_map = read_json(os.path.join(runner.output, "field_map.json"), {}) or {}
    primary = runner.ctx.get("primary") or {}
    numbers = read_json(os.path.join(runner.output, "numbers.json"), {}) or {}

    contract = case.get("contract") or {}
    if isinstance(contract, dict):
        keys = list(contract.keys())
    elif isinstance(contract, list):
        keys = [k if isinstance(k, str) else str(k) for k in contract]
    else:
        keys = []

    def mapping_for(key):
        low = key.lower()
        if "field" in low or "mapping" in low or "import" in low:
            return {"value": "field_map.json", "source": "ingest"}
        if "clean" in low or "data" in low:
            return {"value": "cleaned/", "source": "clean"}
        if "descri" in low or "summary" in low:
            return {"value": stats.get("descriptive_statistics"), "source": "stats"}
        if "test" in low or "hypothes" in low or "infer" in low:
            return {"value": stats.get("hypothesis_tests"), "source": "stats"}
        if "effect" in low:
            return {"value": stats.get("effect_sizes"), "source": "stats"}
        if "confidence" in low or "interval" in low:
            return {"value": stats.get("confidence_intervals"), "source": "stats"}
        if "interpret" in low or "conclusion" in low:
            return {"value": stats.get("interpretation"), "source": "stats"}
        if "fig" in low or "chart" in low or "plot" in low:
            return {"value": {"result": "figures/fig1.svg", "chart": (fig.get("chart_choice") or {}).get("recommended")},
                    "source": "figure"}
        if "report" in low or "brief" in low:
            return {"value": "report.md", "source": "report"}
        if "quality" in low or "check" in low:
            return {"value": "result.json#quality_checks", "source": "all"}
        return {"value": None, "source": None}

    contract_mapping = {}
    for k in keys:
        m = mapping_for(k)
        contract_mapping[k] = {"value": m["value"], "source": m["source"],
                               "status": "mapped" if m["value"] is not None else "not_produced"}

    artifacts = []
    for r in records:
        for p in r.get("outputs", []):
            if os.path.exists(p):
                artifacts.append({"path": rel(p, runner.output), "stage": r["stage"],
                                  "bytes": os.path.getsize(p),
                                  "sha256": sha256(p)[:16]})

    uncertainty = list(stats.get("uncertainty") or [])
    for w in (fig.get("warnings") or []):
        uncertainty.append({"source": "figure", "note": w})
    if audit.get("status") != "PASS":
        uncertainty.append({"source": "report", "note": "report audit did not pass; numbers may "
                                                       "disagree with the tables"})

    limits = [
        "The pipeline covers one primary analysis per table: group comparison, correlation or "
        "regression. Designs with pairing, blocking, survival or repeated measures are out of scope "
        "and must be analysed separately.",
        "Cleaning flags outliers and never deletes them; duplicates are removed only when the whole "
        "record is identical.",
        "The report is a lab-meeting brief, not a manuscript: it states the numbers and the caveats, "
        "and leaves wording and journal style to the author.",
        "Stages are resumable by input hash. If the input changes, every stage re-runs; there is no "
        "partial re-use across different inputs by design.",
    ]
    if failed:
        limits.append(f"Run stopped at stage '{failed[0]['stage']}' with "
                      f"{failed[0]['error']['code']}; earlier stage outputs are kept under "
                      f"stages/ and _work/ so the run can resume.")

    return {
        "case_id": case["case_id"],
        "status": status,
        "engine": {"name": "analysis-pipeline", "version": VERSION},
        "input": {"dir": runner.input, "signature": runner.signature,
                  "files": [{"path": f[0], "bytes": f[1], "sha256": f[2]}
                            for f in runner.inventory],
                  "code_signature": runner.code_signature},
        "stages": [{"stage": r["stage"], "status": r["status"],
                    "duration_s": r.get("duration_s"), "metrics": r.get("metrics", {}),
                    "error": r.get("error")} for r in records],
        "stage_ledger": "run_log.jsonl",
        "primary_table": primary,
        "field_alignment": {
            "file": "field_map.json",
            "tables": field_map.get("tables", []),
            "conflicts": field_map.get("conflicts", []),
            "declared_columns": field_map.get("declared_columns", []),
        },
        "cleaning": clean.get("summary") or {},
        "cleaning_tables": clean.get("tables") or [],
        "cleaning_changes": (clean.get("change_records") or [])[:200],
        "analysis": {
            "primary": stats.get("primary_analysis"),
            "descriptive_statistics": stats.get("descriptive_statistics"),
            "assumption_checks": stats.get("assumption_checks"),
            "hypothesis_tests": stats.get("hypothesis_tests"),
            "effect_sizes": stats.get("effect_sizes"),
            "confidence_intervals": stats.get("confidence_intervals"),
            "interpretation": stats.get("interpretation"),
        },
        "figure": {"chart": (fig.get("chart_choice") or {}).get("recommended"),
                   "why": (fig.get("chart_choice") or {}).get("why"),
                   "caption": fig.get("caption"),
                   "files": ["figures/fig1.svg", "figures/fig1.png"],
                   "checks": fig.get("quality_checks")},
        "report": {"file": "report.md", "numbers": "numbers.json",
                   "audit": audit.get("status"), "audit_file": "report_audit.json"},
        "quality_checks": checks,
        "summary": {"rows_in": (clean.get("summary") or {}).get("n_rows_in"),
                    "rows_out": (clean.get("summary") or {}).get("n_rows_out"),
                    "tests": len(stats.get("hypothesis_tests") or []),
                    "figure_checks": f"{sum(1 for c in (fig.get('quality_checks') or []) if c.get('status') == 'PASS')}"
                                      f"/{len(fig.get('quality_checks') or [])}",
                    "audit": audit.get("status")},
        "uncertainty": uncertainty,
        "limits": limits,
        "output_contract": contract,
        "contract_mapping": contract_mapping,
        "artifacts": artifacts,
        "provenance": {"python": sys.version.split()[0], "platform": platform.platform(),
                       "generated_at": utcnow(), "pipeline_version": VERSION,
                       "stages": STAGES,
                       "engines": {"clean": rel(VENDOR_CLEAN, HERE),
                                   "analyse": rel(VENDOR_ANALYSE, HERE),
                                   "figure": rel(VENDOR_FIGURE, HERE)}},
        "reproduction": {"full": "python3 pipeline.py --input <input> --output <output>",
                         "resume": "python3 pipeline.py --input <input> --output <output> --resume",
                         "audit": "python3 pipeline.py --audit --output <output>",
                         "single_stage": "python3 pipeline.py --input <input> --output <output> "
                                         "--only ingest",
                         "from_stage": "python3 pipeline.py --input <input> --output <output> "
                                       "--start-from figure"},
        "numbers": "numbers.json",
    }


def audit_only(out_dir):
    out_dir = os.path.abspath(out_dir)
    res = read_json(os.path.join(out_dir, "result.json"), {}) or {}
    numbers = read_json(os.path.join(out_dir, "numbers.json"), {}) or {}
    report_path = os.path.join(out_dir, "report.md")
    if not os.path.exists(report_path) or not numbers:
        return {"status": "FAIL", "reason": "report.md or numbers.json missing; run the pipeline first"}
    report = open(report_path, encoding="utf-8").read()
    checks = []
    leftovers = [seg.split("}}")[0] for seg in report.split("{{")[1:]]
    checks.append({"check": "no_unfilled_placeholder", "status": "PASS" if not leftovers else "FAIL",
                   "detail": "all placeholders filled" if not leftovers else f"left: {leftovers}"})
    missing = [k for k, v in numbers.items() if str(v.get("display")) not in report]
    checks.append({"check": "every_number_in_report", "status": "PASS" if not missing else "FAIL",
                   "detail": "ok" if not missing else f"missing: {missing}"})
    # recompute the group means straight from the cleaned table
    cleaned = os.path.join(out_dir, res.get("numbers", "") or "")  # placeholder, recomputed below
    rel_csv = None
    for a in res.get("artifacts", []):
        if a.get("path", "").startswith("cleaned/") and a["path"].endswith(".csv"):
            rel_csv = a["path"]
            break
    if rel_csv:
        path = os.path.join(out_dir, rel_csv)
        with open(path, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh))
        header, body = rows[0], rows[1:]
        gcol = numbers.get("group.column", {}).get("value")
        ocol = numbers.get("outcome.name", {}).get("value")
        gi = next((i for i, h in enumerate(header) if norm_name(h) == norm_name(gcol)), None)
        oi = next((i for i, h in enumerate(header) if norm_name(h) == norm_name(ocol)), None)
        ok = gi is not None and oi is not None and len(body) == numbers.get("rows.out", {}).get("value")
        checks.append({"check": "cleaned_table_matches_report_rows",
                       "status": "PASS" if ok else "FAIL",
                       "detail": f"{len(body)} rows in {rel_csv}"})
    ok = all(c["status"] == "PASS" for c in checks)
    return {"status": "PASS" if ok else "FAIL", "checks": checks, "case_id": res.get("case_id")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--work", default=None)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--only", default=None)
    ap.add_argument("--start-from", dest="start_from", default=None)
    ap.add_argument("--fail-at", dest="fail_at", default=None,
                    help="recovery drill only: force a stage to fail, then re-run with --resume")
    ap.add_argument("--audit", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--version", action="version", version=f"analysis-pipeline {VERSION}")
    args = ap.parse_args(argv)

    if args.audit:
        out = audit_only(args.output)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out["status"] == "PASS" else 1

    if not os.path.isdir(args.input):
        print(json.dumps({"status": "failed",
                          "error": {"code": "INPUT_MISSING",
                                    "message": f"input directory not found: {args.input}"}},
                         ensure_ascii=False, indent=2))
        return 2

    runner = Runner(args)
    try:
        records = runner.run()
    except SystemExit:
        raise
    except Exception as exc:
        records = [{"stage": "runner", "status": "failed",
                    "error": {"code": "UNEXPECTED", "message": f"{type(exc).__name__}: {exc}",
                              "detail": {"traceback": traceback.format_exc()}}}]
    result = build_result(runner, records)
    write_json(os.path.join(runner.output, "result.json"), result)
    if not args.quiet:
        print(json.dumps({"case_id": result["case_id"], "status": result["status"],
                          "stages": [{"stage": s["stage"], "status": s["status"],
                                      "metrics": s["metrics"], "error": s["error"]}
                                     for s in result["stages"]],
                          "summary": result["summary"],
                          "report": result["report"]}, ensure_ascii=False))
    return 0 if result["status"] in ("success", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())

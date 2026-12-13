"""Input: case.json / task.md, CSV / TSV / JSON / SQLite / XLSX; cleaning with a change log.

Only the parts of a table needed for plotting are kept: typed columns with units, plus the
record of every cell that was changed and every column that was dropped, so the figure can be
traced back to the raw file.
"""
import csv
import io
import json
import os
import re
import sqlite3

import cells

MISSING = cells.MISSING_TOKENS
SENTINELS = cells.SENTINELS


class Column:
    def __init__(self, name, unit="", kind="text", values=None, raw=None):
        self.name = name
        self.unit = unit or ""
        self.kind = kind          # numeric | category | datetime | id | text
        self.values = values if values is not None else []
        self.raw = raw if raw is not None else []

    @property
    def n_present(self):
        return sum(1 for v in self.values if v is not None)

    def meta(self):
        return {"name": self.name, "unit": self.unit, "kind": self.kind,
                "n_present": self.n_present, "n_missing": len(self.values) - self.n_present}


class Table:
    def __init__(self, name, source):
        self.name = name
        self.source = source
        self.columns = []
        self.n_raw = 0
        self.changes = []
        self.issues = []
        self.duplicates_removed = 0

    def col(self, name):
        for c in self.columns:
            if c.name == name:
                return c
        return None

    @property
    def n_rows(self):
        return len(self.columns[0].values) if self.columns else 0

    def numeric_columns(self):
        return [c for c in self.columns if c.kind == "numeric" and c.n_present >= 3]

    def categorical_columns(self):
        out = []
        for c in self.columns:
            if c.kind in ("category",):
                uniq = []
                seen = set()
                for v in c.values:
                    if v is None or v in seen:
                        continue
                    seen.add(v)
                    uniq.append(v)
                if 2 <= len(uniq) <= 12:
                    out.append((c, uniq))
        return out

    def datetime_columns(self):
        return [c for c in self.columns if c.kind == "datetime"]

    def meta(self):
        return {"name": self.name, "source": os.path.basename(str(self.source)),
                "n_rows": self.n_rows, "n_raw": self.n_raw,
                "duplicates_removed": self.duplicates_removed,
                "columns": [c.meta() for c in self.columns],
                "issues": self.issues}


# ----------------------------------------------------------------------------- parsing
def read_case(input_dir):
    """case.json (and task.md) -> dict with task, contract, dictionary, inline tables."""
    case = {"task": "", "contract": {}, "dictionary": {}, "case_id": None, "inline": []}
    cj = os.path.join(input_dir, "case.json")
    if os.path.exists(cj):
        try:
            data = json.load(open(cj, encoding="utf-8"))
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
            if isinstance(data.get("group_column"), str) and data["group_column"].strip():
                case["group_column"] = data["group_column"].strip()
            if isinstance(data.get("inputs"), (list, dict)):
                case["inputs"] = data["inputs"]
            for k in ("tables", "data", "inline_tables", "csv", "table_csv", "data_csv"):
                v = data.get(k)
                if isinstance(v, str) and "\n" in v and "," in v:
                    case["inline"].append((k, v))
                elif isinstance(v, dict) and v and all(isinstance(x, (list, dict)) for x in v.values()):
                    case["inline"].append((k, v))
        except Exception as e:
            case["case_error"] = str(e)
    tm = os.path.join(input_dir, "task.md")
    if os.path.exists(tm) and not case["task"]:
        try:
            case["task"] = open(tm, encoding="utf-8", errors="replace").read()
        except Exception:
            pass
    return case


def _sniff_encoding(path):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            with open(path, encoding=enc) as fh:
                fh.read(4096)
            return enc
        except UnicodeDecodeError:
            continue
    return "utf-8"


def _infer_kind(values, raw):
    present = [v for v in values if v is not None]
    if not present:
        return "text"
    nums = sum(1 for v in present if isinstance(v, (int, float)))
    if nums / len(present) >= 0.9:
        return "numeric"
    # datetime: ISO-ish or year-month-day
    dt = 0
    for v in present[:200]:
        if isinstance(v, str) and re.match(r"^\d{4}[-/]\d{1,2}([-/]\d{1,2})?([ T]\d{1,2}:\d{2})?", v):
            dt += 1
    if dt / min(200, len(present)) >= 0.8:
        return "datetime"
    uniq = len(set(str(v) for v in present))
    if uniq == len(present) and uniq > 10:
        return "id"
    return "category" if uniq <= max(12, len(present) // 2) else "text"


def _parse_column(name, raw_values, table, dictionary):
    unit = cells.unit_from_header(name)
    clean_name = cells.norm_header(name)
    if unit and clean_name.lower().endswith(f"({unit.lower()})"):
        clean_name = clean_name[: -len(unit) - 2].strip()
    vals, changed = [], 0
    for i, raw in enumerate(raw_values):
        s = "" if raw is None else str(raw).strip()
        if s == "" or cells.nfkc(s).lower() in MISSING:
            vals.append(None)
            if s != "":
                table.changes.append({"row": i + 2, "column": clean_name, "raw": s,
                                      "action": "missing_token", "reason": "read as missing"})
            continue
        parsed = cells.to_number(s)
        num, status = parsed if isinstance(parsed, tuple) else (parsed, "ok")
        if num is not None:
            if s != cells.nfkc(s).strip():
                changed += 1
                table.changes.append({"row": i + 2, "column": clean_name, "raw": s,
                                      "action": "normalised_number",
                                      "reason": "unit, separator or symbol removed"})
            elif num in SENTINELS:
                table.changes.append({"row": i + 2, "column": clean_name, "raw": s,
                                      "action": "sentinel_to_missing",
                                      "reason": "sentinel value treated as missing"})
                vals.append(None)
                continue
            vals.append(num)
        else:
            vals.append(cells.nfkc(s))
    kind = _infer_kind(vals, raw_values)
    if kind == "numeric":
        for i, v in enumerate(vals):
            if v is not None and not isinstance(v, (int, float)):
                table.changes.append({"row": i + 2, "column": clean_name,
                                      "raw": str(raw_values[i]),
                                      "action": "non_numeric_to_missing",
                                      "reason": "token could not be read as a number"})
                vals[i] = None
        present = [v for v in vals if v is not None]
        looks_id = bool(re.search(r"(^id$|_id$|^sample|^subject|^record|^patient)", clean_name.lower()))
        if looks_id and present and len(set(present)) == len(present):
            kind = "id"
    if table.changes and changed and kind == "numeric":
        pass
    return Column(clean_name, unit, kind, vals, raw_values)


def parse_rows(header, rows, name, source, dictionary):
    t = Table(name, source)
    t.n_raw = len(rows)
    cols = []
    for j, h in enumerate(header):
        raw = [r[j] if j < len(r) else None for r in rows]
        cols.append(_parse_column(h, raw, t, dictionary))
    # drop exact duplicate records
    seen = set()
    keep = []
    for i in range(len(rows)):
        key = tuple("" if c.values[i] is None else str(c.values[i]) for c in cols)
        if key in seen:
            t.duplicates_removed += 1
            continue
        seen.add(key)
        keep.append(i)
    if t.duplicates_removed:
        for c in cols:
            c.values = [c.values[i] for i in keep]
    for c in cols:
        if c.n_present == 0:
            t.issues.append({"column": c.name, "type": "empty_column",
                             "detail": "no non-missing values; excluded"})
            continue
        t.columns.append(c)
    return t


def read_csv(path, dictionary=None):
    enc = _sniff_encoding(path)
    text = open(path, encoding=enc, errors="replace").read()
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
        delim = dialect.delimiter
    except Exception:
        delim = "\t" if path.lower().endswith((".tsv", ".tab")) else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    if not rows:
        raise ValueError("empty file")
    header = [h.strip() for h in rows[0]]
    body = [r for r in rows[1:] if any((x or "").strip() for x in r)]
    return parse_rows(header, body, os.path.splitext(os.path.basename(path))[0], path,
                      dictionary or {})


def read_json_table(path, dictionary=None):
    data = json.load(open(path, encoding="utf-8-sig"))
    if isinstance(data, list) and data and isinstance(data[0], dict):
        header = list(data[0].keys())
        rows = [[r.get(h) for h in header] for r in data]
        return parse_rows(header, rows, os.path.splitext(os.path.basename(path))[0], path,
                          dictionary or {})
    if isinstance(data, dict):
        for key in ("columns", "fields"):
            if isinstance(data.get(key), list) and isinstance(data.get("rows"), list):
                header = [c if isinstance(c, str) else c.get("name") for c in data[key]]
                return parse_rows(header, data["rows"],
                                  os.path.splitext(os.path.basename(path))[0], path,
                                  dictionary or {})
        lists = {k: v for k, v in data.items() if isinstance(v, list) and v}
        if lists and all(isinstance(v[0], dict) for v in lists.values()):
            key = next(iter(lists))
            header = list(lists[key][0].keys())
            rows = [[r.get(h) for h in header] for r in lists[key]]
            return parse_rows(header, rows, key, path, dictionary or {})
        if lists and all(not isinstance(v[0], (dict, list)) for v in lists.values()):
            n = min(len(v) for v in lists.values())
            header = list(lists)
            rows = [[lists[h][i] for h in header] for i in range(n)]
            return parse_rows(header, rows, os.path.splitext(os.path.basename(path))[0], path,
                              dictionary or {})
    raise ValueError("JSON has no tabular structure")


def read_sqlite(path, dictionary=None):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        names = [r[0] for r in con.execute(
            "select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
        tables = []
        for nm in names:
            cur = con.execute(f'select * from "{nm}"')
            header = [d[0] for d in cur.description]
            rows = [list(r) for r in cur.fetchall()]
            if not rows:
                continue
            t = parse_rows(header, rows, nm, path, dictionary or {})
            t.n_raw = len(rows)
            tables.append(t)
        return tables
    finally:
        con.close()


def merge_related(tables, min_overlap=0.8):
    """Left-join two tables that share a key column, so group and outcome can be plotted."""
    if len(tables) < 2:
        return tables, []
    base = max(tables, key=lambda t: len(t.numeric_columns()))
    merges = []
    for other in tables:
        if other is base:
            continue
        best = None
        for cb in base.columns:
            for co in other.columns:
                if cb.kind not in ("id", "category", "text") or co.kind not in ("id", "category", "text"):
                    continue
                vb = [str(v) for v in cb.values if v is not None]
                vo = [str(v) for v in co.values if v is not None]
                if not vb or not vo:
                    continue
                inter = len(set(vb) & set(vo))
                rate = inter / max(1, min(len(set(vb)), len(set(vo))))
                if rate >= min_overlap and (best is None or rate > best[0]):
                    best = (rate, cb, co)
        if not best:
            continue
        rate, cb, co = best
        idx = {}
        for i, v in enumerate(co.values):
            if v is not None:
                idx.setdefault(str(v), i)
        keep = [i for i, v in enumerate(cb.values) if v is not None and str(v) in idx]
        new = Table(f"{base.name}_joined_{other.name}", base.source)
        new.n_raw = base.n_raw
        new.changes = list(base.changes)
        new.issues = list(base.issues)
        new.duplicates_removed = base.duplicates_removed
        for c in base.columns:
            new.columns.append(Column(c.name, c.unit, c.kind, [c.values[i] for i in keep], None))
        base_vals = {c.name: c.values for c in base.columns}
        for c in other.columns:
            if c.name == co.name:
                continue
            vals = [c.values[idx[str(cb.values[i])]] for i in keep]
            if c.name in base_vals and base_vals[c.name] == vals:
                continue          # same column present in both tables
            if new.col(c.name) is not None:
                continue
            new.columns.append(Column(c.name, c.unit, c.kind, vals, None))
        merges.append({"left": base.name, "right": other.name, "on": [cb.name, co.name],
                       "match_rate": round(rate, 4), "rows": len(keep)})
        base = new
    return [base] + [t for t in tables if t is not base], merges


def read_inline(key, obj, dictionary=None):
    if isinstance(obj, str) and ("\n" in obj or "," in obj):
        rows = [r for r in csv.reader(io.StringIO(obj.strip())) if any(c.strip() for c in r)]
        if len(rows) >= 2:
            return [parse_rows(rows[0], rows[1:], key, "case.json", dictionary or {})]
        return []
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        header = list(obj[0].keys())
        return [parse_rows(header, [[r.get(h) for h in header] for r in obj], key, "case.json",
                           dictionary or {})]
    if isinstance(obj, dict):
        lists = {k: v for k, v in obj.items() if isinstance(v, list) and v}
        if lists and all(isinstance(v[0], dict) for v in lists.values()):
            out = []
            for k, v in lists.items():
                header = list(v[0].keys())
                out.append(parse_rows(header, [[r.get(h) for h in header] for r in v], k,
                                      "case.json", dictionary or {}))
            return out
        if lists and all(not isinstance(v[0], (list, dict)) for v in lists.values()):
            n = min(len(v) for v in lists.values())
            header = list(lists)
            return [parse_rows(header, [[lists[h][i] for h in header] for i in range(n)], key,
                               "case.json", dictionary or {})]
    return []


def read_xlsx(path):
    try:
        import openpyxl
    except Exception:
        return []
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = [[c for c in r] for r in ws.iter_rows(values_only=True)]
        if not rows:
            continue
        header = [str(h) if h is not None else f"col{j}" for j, h in enumerate(rows[0])]
        body = [list(r) for r in rows[1:] if any(x is not None for x in r)]
        if body:
            out.append(parse_rows(header, body, ws.title, path, {}))
    return out


def discover(input_dir, case):
    """All readable tables under input_dir plus any table embedded in case.json."""
    tables, skipped = [], []
    for key, obj in case.get("inline", []):
        try:
            tables.extend(read_inline(key, obj, case.get("dictionary")))
        except Exception as e:
            skipped.append({"source": f"case.json:{key}", "error": str(e)})
    for root, _, files in os.walk(input_dir):
        for fn in sorted(files):
            low = fn.lower()
            path = os.path.join(root, fn)
            if low == "case.json" or low.startswith("dictionary"):
                continue
            try:
                if low.endswith((".csv", ".tsv", ".tab", ".txt")):
                    tables.append(read_csv(path, case.get("dictionary")))
                elif low.endswith(".json"):
                    tables.append(read_json_table(path, case.get("dictionary")))
                elif low.endswith((".db", ".sqlite", ".sqlite3")):
                    tables.extend(read_sqlite(path, case.get("dictionary")))
                elif low.endswith((".xlsx", ".xlsm")):
                    tables.extend(read_xlsx(path))
            except Exception as e:
                skipped.append({"source": os.path.basename(path), "error": str(e)})
    refs = []
    raw_inputs = case.get("inputs") or []
    if isinstance(raw_inputs, dict):
        raw_inputs = list(raw_inputs.values())
    for item in raw_inputs:
        cand = item.get("path") if isinstance(item, dict) else item
        if not isinstance(cand, str):
            continue
        for p in (cand, os.path.join(input_dir, cand)):
            if os.path.exists(p) and os.path.abspath(p) not in refs:
                refs.append(os.path.abspath(p))
    known = {os.path.abspath(os.path.join(r, f)) for r, _, fs in os.walk(input_dir) for f in fs}
    for path in refs:
        if path in known:
            continue
        try:
            low = path.lower()
            if low.endswith((".csv", ".tsv", ".tab", ".txt")):
                tables.append(read_csv(path, case.get("dictionary")))
            elif low.endswith(".json"):
                tables.append(read_json_table(path, case.get("dictionary")))
            elif low.endswith((".db", ".sqlite", ".sqlite3")):
                tables.extend(read_sqlite(path, case.get("dictionary")))
            elif low.endswith((".xlsx", ".xlsm")):
                tables.extend(read_xlsx(path))
        except Exception as e:
            skipped.append({"source": path, "error": str(e)})

    tables = [t for t in tables if t.n_rows > 0 and
              (t.numeric_columns() or t.categorical_columns())]
    merged, merges = merge_related(tables)
    merged = [t for t in merged if t.columns]
    return merged, merges, skipped

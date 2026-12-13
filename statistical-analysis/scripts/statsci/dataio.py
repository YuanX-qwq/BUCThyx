"""Input discovery and table loading.

The platform hands the Skill a case directory containing ``case.json`` (task
description, optional inline data, optional dictionary and ``output_contract``)
plus whatever material files the case ships.  Nothing about the file layout is
guaranteed, so this module:

* walks ``case.json`` recursively looking for table references and inline rows,
* falls back to scanning the case directory for csv/tsv/xlsx/json/sqlite files,
* scores encodings instead of trusting one (GB18030 tables are common in
  Chinese lab exports and silently mangle ``µg/mL``),
* infers column type / unit from the header, the dictionary and the values,
* never invents a value: unparsable cells stay ``None`` with a reason.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

MISSING_TOKENS = {
    "", "na", "n/a", "nan", "null", "none", "nil", "-", "--", "—", "–", ".", "..",
    "missing", "not measured", "not_measured", "nm", "nd", "not detected",
    "not_detected", "n.d.", "n.m.", "?", "??", "#n/a", "无", "空", "缺失", "未测",
    "未检测", "未检出", "未测量", "不详", "待补", "待测",
}
# Values that look numeric but are codes for "not a number" in lab exports.
SENTINEL_VALUES = {-999.0, -9999.0, -99999.0, 9999.0, 99999.0, -1.0e9}

_NUM_RE = re.compile(
    r"^\s*(?P<sign>[<>≤≥~≈]?)\s*(?P<num>[-+]?(?:\d{1,3}(?:[,\s]\d{3})+|\d+)?(?:[.,]\d+)?(?:[eE][-+]?\d+)?)"
    r"\s*(?P<pm>±\s*[-+]?\d+(?:[.,]\d+)?)?\s*(?P<unit>[^\d\s].*)?\s*$"
)

UNIT_TABLE: Dict[str, Dict[str, float]] = {
    "mass": {"g": 1.0, "kg": 1000.0, "mg": 1e-3, "µg": 1e-6, "ug": 1e-6, "mcg": 1e-6,
             "ng": 1e-9, "pg": 1e-12, "lb": 453.59237},
    "volume": {"l": 1.0, "ml": 1e-3, "µl": 1e-6, "ul": 1e-6, "nl": 1e-9, "cm3": 1e-3},
    "mass_concentration": {"g/l": 1.0, "mg/l": 1e-3, "µg/l": 1e-6, "ug/l": 1e-6,
                           "ng/l": 1e-9, "mg/ml": 1.0, "µg/ml": 1e-3, "ug/ml": 1e-3,
                           "ng/ml": 1e-6, "pg/ml": 1e-9, "ppm": 1e-3},
    "length": {"m": 1.0, "cm": 0.01, "mm": 1e-3, "µm": 1e-6, "um": 1e-6, "nm": 1e-9,
               "in": 0.0254, "ft": 0.3048},
    "time": {"s": 1.0, "sec": 1.0, "min": 60.0, "h": 3600.0, "hr": 3600.0,
             "d": 86400.0, "day": 86400.0, "days": 86400.0, "week": 604800.0,
             "year": 31557600.0},
    "pressure": {"pa": 1.0, "kpa": 1e3, "mpa": 1e6, "gpa": 1e9, "bar": 1e5,
                 "psi": 6894.757, "atm": 101325.0},
    "percent": {"%": 1.0, "percent": 1.0},
    "count": {"count": 1.0, "cells": 1.0, "cfu": 1.0},
    "angle": {"deg": 1.0, "degree": 1.0, "rad": 57.29577951308232},
    "temperature": {"°c": 1.0, "c": 1.0, "℃": 1.0},
}

# Canonical display unit per dimension (conversion target when a canonical unit
# cannot be inferred from the majority of values).
CANONICAL_UNIT = {"mass": "g", "volume": "L", "mass_concentration": "mg/L",
                  "length": "mm", "time": "s", "pressure": "MPa", "percent": "%",
                  "count": "count", "angle": "deg", "temperature": "°C"}

HEADER_UNIT_RE = re.compile(r"^\s*(?P<name>.+?)\s*[\(\[]\s*(?P<unit>[^\)\]]+?)\s*[\)\]]\s*$")


def unit_dimension(unit: str) -> Optional[str]:
    u = (unit or "").strip().lower().replace("μ", "µ").replace(" ", "")
    for dim, table in UNIT_TABLE.items():
        if u in table:
            return dim
    return None


def unit_factor(unit: str) -> Optional[Tuple[str, float]]:
    u = (unit or "").strip().lower().replace("μ", "µ").replace(" ", "")
    for dim, table in UNIT_TABLE.items():
        if u in table:
            return dim, table[u]
    return None


def decode_bytes(raw: bytes) -> Tuple[str, str, Dict[str, float]]:
    """Score candidate encodings; prefer the one that decodes cleanly and keeps
    micro signs / CJK intelligible."""
    candidates = ["utf-8-sig", "utf-8", "gb18030", "big5", "latin-1"]
    scores: Dict[str, float] = {}
    best_text, best_enc = None, "utf-8"
    for enc in candidates:
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        score = 0.0
        if "\ufffd" not in text:
            score += 2.0
        # GB18030 happily decodes UTF-8 bytes into mojibake CJK; reward plausible
        # unit glyphs and penalise rare CJK blocks that show up in mojibake.
        score += 0.5 * text.count("µ") + 0.5 * text.count("μ") + 0.3 * text.count("°")
        mojibake = sum(text.count(ch) for ch in "礸鈥鎬娴鏁鍒嗙粍")
        score -= 0.6 * mojibake
        cjk = sum(1 for ch in text[:4000] if "\u4e00" <= ch <= "\u9fff")
        if enc in ("gb18030", "big5") and cjk and mojibake:
            score -= 0.5
        score += min(cjk, 40) * 0.005 if enc in ("gb18030", "big5", "utf-8-sig", "utf-8") else 0
        scores[enc] = score
        if best_text is None or score > scores.get(best_enc, -99):
            best_text, best_enc = text, enc
    if best_text is None:
        best_text, best_enc = raw.decode("latin-1", errors="replace"), "latin-1"
    return best_text, best_enc, scores


def read_text_file(path: str) -> Tuple[str, str]:
    with open(path, "rb") as fh:
        raw = fh.read()
    text, enc, _ = decode_bytes(raw)
    return text, enc


def sniff_delimiter(sample: str) -> str:
    lines = [ln for ln in sample.splitlines() if ln.strip()][:20]
    if not lines:
        return ","
    best, best_score = ",", -1
    for delim in [",", ";", "\t", "|"]:
        counts = [ln.count(delim) for ln in lines]
        if not counts or max(counts) == 0:
            continue
        consistency = sum(1 for c in counts if c == counts[0]) / len(counts)
        score = consistency * 2 + min(max(counts), 20) * 0.05
        if score > best_score:
            best, best_score = delim, score
    return best


def parse_number(cell: Any) -> Tuple[Optional[float], str, Optional[str]]:
    """Parse a numeric cell. Returns (value, flag, unit).

    flag is one of: ok, missing, below_lod, above_ulod, approx, sentinel,
    invalid, ambiguous_decimal.
    """
    if cell is None:
        return None, "missing", None
    if isinstance(cell, bool):
        return None, "invalid", None
    if isinstance(cell, (int, float)):
        v = float(cell)
        if v != v:
            return None, "missing", None
        if v in SENTINEL_VALUES:
            return None, "sentinel", None
        return v, "ok", None
    s = str(cell).strip()
    if s.lower() in MISSING_TOKENS:
        return None, "missing", None
    low = s.lower().replace(" ", "")
    if low.startswith("<") or low.startswith("≤"):
        v, flag, unit = parse_number(s.lstrip("≤<").strip())
        return v, ("below_lod" if v is not None else "invalid"), unit
    if low.startswith(">") or low.startswith("≥"):
        v, flag, unit = parse_number(s.lstrip("≥>").strip())
        return v, ("above_ulod" if v is not None else "invalid"), unit
    m = _NUM_RE.match(s)
    if not m or not m.group("num"):
        return None, "invalid", None
    num = m.group("num").replace(" ", "")
    unit = (m.group("unit") or "").strip() or None
    if "," in num and "." in num:
        # 1,234.5 -> thousands separator; 1.234,5 -> decimal comma
        if num.rfind(",") < num.rfind("."):
            num = num.replace(",", "")
        else:
            num = num.replace(".", "").replace(",", ".")
    elif num.count(",") == 1 and re.search(r",\d{1,2}$", num):
        num = num.replace(",", ".")
    elif num.count(",") >= 1:
        num = num.replace(",", "")
    try:
        v = float(num)
    except ValueError:
        return None, "invalid", unit
    if v in SENTINEL_VALUES:
        return None, "sentinel", unit
    flag = "ok"
    if m.group("sign") in ("~", "≈"):
        flag = "approx"
    return v, flag, unit


DATE_PATTERNS = [
    (re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?"), "ymd"),
    (re.compile(r"^(\d{4})/(\d{1,2})/(\d{1,2})$"), "ymd"),
    (re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$"), "dmy_or_mdy"),
    (re.compile(r"^(\d{4})年(\d{1,2})月(\d{1,2})日$"), "ymd"),
]


def parse_date(cell: str) -> Tuple[Optional[str], Optional[str]]:
    s = str(cell).strip()
    for pattern, kind in DATE_PATTERNS:
        m = pattern.match(s)
        if not m:
            continue
        if kind == "ymd":
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if a > 12 and b <= 12:
                d, mo = a, b
                kind = "dmy"
            elif b > 12 and a <= 12:
                mo, d = a, b
                kind = "mdy"
            else:
                d, mo = a, b
                kind = "dmy_or_mdy_ambiguous"
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            continue
        return "%04d-%02d-%02d" % (y, mo, d), kind
    return None, None


@dataclass
class Column:
    name: str
    raw_name: str
    unit: Optional[str] = None
    kind: str = "text"          # numeric | categorical | date | text
    values: List[Any] = field(default_factory=list)
    flags: List[str] = field(default_factory=list)
    missing_count: int = 0
    invalid_count: int = 0
    notes: List[str] = field(default_factory=list)
    role: Optional[str] = None  # id | group | outcome | covariate | time
    description: Optional[str] = None

    def valid_pairs(self) -> List[Tuple[int, float]]:
        return [(i, v) for i, (v, f) in enumerate(zip(self.values, self.flags))
                if v is not None and f in ("ok", "approx", "below_lod", "above_ulod")]

    def numeric(self) -> List[float]:
        return [v for _, v in self.valid_pairs()]


@dataclass
class Table:
    name: str
    columns: List[Column]
    source: str
    encoding: Optional[str] = None
    delimiter: Optional[str] = None
    n_rows: int = 0
    notes: List[str] = field(default_factory=list)
    query: Optional[str] = None

    def col(self, name: str) -> Optional[Column]:
        for c in self.columns:
            if c.name == name:
                return c
        return None

    def to_records(self) -> List[Dict[str, Any]]:
        out = []
        for i in range(self.n_rows):
            out.append({c.name: (c.values[i] if i < len(c.values) else None) for c in self.columns})
        return out


def _clean_header(h: str, idx: int) -> str:
    h = (h or "").strip().strip('"').replace("\ufeff", "")
    return h if h else "col_%d" % (idx + 1)


def build_table(name: str, headers: Sequence[str], rows: Sequence[Sequence[Any]],
                source: str, dictionary: Optional[Dict[str, Any]] = None,
                encoding: Optional[str] = None, delimiter: Optional[str] = None) -> Table:
    headers = [_clean_header(h, i) for i, h in enumerate(headers)]
    cols: List[Column] = []
    for j, h in enumerate(headers):
        m = HEADER_UNIT_RE.match(h)
        base, unit = (m.group("name").strip(), m.group("unit").strip()) if m else (h, None)
        c = Column(name=base, raw_name=h, unit=unit)
        if dictionary:
            meta = dictionary.get(h) or dictionary.get(base) or {}
            if isinstance(meta, dict):
                c.unit = meta.get("unit") or c.unit
                c.role = meta.get("role")
                c.description = meta.get("description") or meta.get("desc")
                if meta.get("type") in ("numeric", "categorical", "date", "text"):
                    c.kind = meta["type"]
        cols.append(c)

    for row in rows:
        for j, c in enumerate(cols):
            cell = row[j] if j < len(row) else None
            c.values.append(cell)

    for c in cols:
        _infer_column(c)
    t = Table(name=name, columns=cols, source=source, encoding=encoding,
              delimiter=delimiter, n_rows=len(rows))
    return t


def _infer_column(c: Column) -> None:
    raw = c.values
    non_missing = [v for v in raw if v is not None and str(v).strip().lower() not in MISSING_TOKENS]
    if not non_missing:
        c.kind = "text"
        c.flags = ["missing"] * len(raw)
        c.missing_count = len(raw)
        return
    numeric_ok, flags, units, dates = 0, [], [], 0
    date_kinds = set()
    for v in raw:
        if v is None or str(v).strip().lower() in MISSING_TOKENS:
            flags.append("missing")
            continue
        num, flag, unit = parse_number(v)
        if num is not None and flag in ("ok", "approx", "below_lod", "above_ulod", "sentinel"):
            numeric_ok += 1
            flags.append(flag)
            if unit:
                units.append(unit)
            continue
        d, kind = parse_date(str(v))
        if d:
            dates += 1
            date_kinds.add(kind)
            flags.append("ok")
            continue
        flags.append("invalid")
    n = len(raw)
    c.flags = flags
    c.missing_count = flags.count("missing")
    c.invalid_count = flags.count("invalid")
    if numeric_ok >= max(3, 0.8 * (n - c.missing_count)) and numeric_ok >= dates:
        c.kind = "numeric"
        if not c.unit and units:
            # majority unit wins; mixed units are kept and reported
            counts: Dict[str, int] = {}
            for u in units:
                counts[u] = counts.get(u, 0) + 1
            c.unit = max(counts, key=counts.get)
            if len(counts) > 1:
                c.notes.append("mixed units in cells: " + ", ".join(sorted(counts)))
        # convert to float in place; keep raw strings for the change record
        new_vals, new_flags = [], []
        for v, f in zip(raw, flags):
            if f == "missing":
                new_vals.append(None)
                new_flags.append("missing")
                continue
            num, flag, unit = parse_number(v)
            if num is None:
                new_vals.append(None)
                new_flags.append(flag if flag != "ok" else "invalid")
            else:
                new_vals.append(num)
                new_flags.append(flag)
        c.values, c.flags = new_vals, new_flags
        c.missing_count = new_flags.count("missing")
        c.invalid_count = new_flags.count("invalid")
        if c.invalid_count:
            c.notes.append("%d cell(s) not numeric; kept as missing with reason invalid_text" % c.invalid_count)
    elif dates >= max(3, 0.8 * (n - c.missing_count)):
        c.kind = "date"
        c.values = [parse_date(str(v))[0] if v is not None and str(v).strip().lower() not in MISSING_TOKENS else None
                    for v in raw]
        if "dmy_or_mdy_ambiguous" in date_kinds:
            c.notes.append("day/month order ambiguous for some dates; ISO assumed d/m/y and flagged")
    else:
        # categorical if few distinct labels, otherwise free text
        distinct = {str(v).strip() for v in non_missing}
        c.kind = "categorical" if len(distinct) <= max(20, 0.2 * len(non_missing)) else "text"
        c.values = [None if (v is None or str(v).strip().lower() in MISSING_TOKENS) else str(v).strip()
                    for v in raw]


def load_csv_text(text: str, name: str, source: str, dictionary=None,
                  encoding=None) -> Table:
    # Skip instrument preamble: find the first line whose field count equals the
    # modal field count of the following lines.
    lines = text.splitlines()
    start = 0
    while start < len(lines) and not lines[start].strip():
        start += 1
    probe = "\n".join(lines[start:start + 40])
    delim = sniff_delimiter(probe)
    counts = [len(ln.split(delim)) for ln in lines[start:start + 40] if ln.strip()]
    if counts:
        modal = max(set(counts), key=counts.count)
        for i in range(start, min(len(lines), start + 30)):
            if lines[i].strip() and len(lines[i].split(delim)) == modal:
                start = i
                break
    reader = csv.reader(io.StringIO("\n".join(lines[start:])), delimiter=delim)
    rows = [r for r in reader if any(str(x).strip() for x in r)]
    if not rows:
        return Table(name=name, columns=[], source=source, encoding=encoding)
    headers = rows[0]
    body = rows[1:]
    # Drop fully empty trailing columns produced by trailing delimiters.
    width = len(headers)
    body = [r + [""] * (width - len(r)) if len(r) < width else r[:width] for r in body]
    return build_table(name, headers, body, source, dictionary, encoding, delim)


def load_csv(path: str, name: str, dictionary=None) -> Table:
    text, enc = read_text_file(path)
    return load_csv_text(text, name, path, dictionary, enc)


def load_json_records(data: Any, name: str, source: str, dictionary=None) -> Table:
    if isinstance(data, dict):
        for key in ("rows", "records", "data", "items", "values", "table"):
            if key in data and isinstance(data[key], list):
                data = data[key]
                break
        else:
            # column-oriented {"a": [...], "b": [...]}
            if data and all(isinstance(v, list) for v in data.values()):
                keys = list(data.keys())
                n = max(len(v) for v in data.values())
                rows = [[data[k][i] if i < len(data[k]) else None for k in keys] for i in range(n)]
                return build_table(name, keys, rows, source, dictionary)
            data = [data]
    if not isinstance(data, list):
        raise ValueError("unsupported JSON table shape")
    headers: List[str] = []
    for rec in data:
        if isinstance(rec, dict):
            for k in rec:
                if k not in headers:
                    headers.append(k)
    if not headers:
        raise ValueError("JSON records have no keys")
    rows = [[rec.get(h) for h in headers] if isinstance(rec, dict) else list(rec) for rec in data]
    return build_table(name, headers, rows, source, dictionary)


def load_sqlite(path: str, table: Optional[str] = None, query: Optional[str] = None,
                dictionary=None) -> List[Table]:
    con = sqlite3.connect("file:%s?mode=ro" % path.replace("\\", "/"), uri=True)
    try:
        con.row_factory = sqlite3.Row
        cur = con.cursor()
        tables = []
        if query:
            cur.execute(query)
            cols = [d[0] for d in cur.description]
            rows = [[r[c] for c in cols] for r in cur.fetchall()]
            tables.append(build_table(table or "query_result", cols, rows,
                                      "%s :: %s" % (path, query), dictionary))
            return tables
        names = [r[0] for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
        if table:
            names = [n for n in names if n == table] or names
        for n in names:
            try:
                cur.execute('SELECT * FROM "%s"' % n)
                cols = [d[0] for d in cur.description]
                rows = [[r[c] for c in cols] for r in cur.fetchall()]
                if rows:
                    tables.append(build_table(n, cols, rows, "%s#%s" % (path, n), dictionary))
            except sqlite3.Error:
                continue
        return tables
    finally:
        con.close()


def load_xlsx(path: str, dictionary=None) -> List[Table]:
    try:
        from openpyxl import load_workbook  # type: ignore
    except Exception as exc:  # pragma: no cover - optional dependency
        raise RuntimeError("openpyxl not installed: %s" % exc)
    wb = load_workbook(path, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = [[c for c in r] for r in ws.iter_rows(values_only=True)]
        rows = [r for r in rows if any(v is not None and str(v).strip() for v in r)]
        if len(rows) < 2:
            continue
        out.append(build_table(ws.title, [str(h) if h is not None else "" for h in rows[0]],
                               rows[1:], "%s#%s" % (path, ws.title), dictionary))
    return out


DATA_EXTS = (".csv", ".tsv", ".txt", ".tab", ".xlsx", ".xlsm", ".json", ".db",
             ".sqlite", ".sqlite3")


def load_any(path: str, name: Optional[str] = None, dictionary=None,
             table: Optional[str] = None, query: Optional[str] = None) -> List[Table]:
    lower = path.lower()
    if lower.endswith((".db", ".sqlite", ".sqlite3")):
        return load_sqlite(path, table, query, dictionary)
    if lower.endswith((".xlsx", ".xlsm")):
        return load_xlsx(path, dictionary)
    if lower.endswith(".json"):
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
        return [load_json_records(data, name or os.path.basename(path), path, dictionary)]
    text, enc = read_text_file(path)
    if lower.endswith(".tsv") or lower.endswith(".tab"):
        delim = "\t"
        t = load_csv_text(text, name or os.path.basename(path), path, dictionary, enc)
        t.delimiter = delim
        return [t]
    return [load_csv_text(text, name or os.path.basename(path), path, dictionary, enc)]

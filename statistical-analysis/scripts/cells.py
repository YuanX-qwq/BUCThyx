"""cells.py -- cell-level parsing shared by the loader, the cleaner and the tests.

Kept in its own module so `analyze.py` and `pipeline.py` can both import it
without a circular import.
"""

from __future__ import annotations

import re
import unicodedata

MISSING_TOKENS = {
    "", "na", "n/a", "n.a.", "nan", "null", "none", "nil", "-", "--", "---", "—", "–",
    "?", ".", "*", "nd", "n.d.", "n.d", "nm", "not measured", "not detected", "missing",
    "no data", "bdl", "<lod", "n/d", "na.", "未测", "未检出", "缺失", "无",
}
CENSORED_LT = {"<lod", "< loq", "<loq", "bdl", "<dl", "<ldl"}
SENTINELS = {-999, -9999, -99999, -99, 9999, 99999, 999999}
UNIT_PREFIXES = {"mg", "ug", "µg", "ng", "kg", "ml", "cm", "mm", "nm", "um", "µm",
                 "min", "day", "days", "hr", "hrs"}

ID_HINTS = ("id", "sample", "record", "subject", "patient", "observation",
            "no", "index", "case", "specimen", "well", "row_id")
GROUP_HINTS = ("group", "class", "species", "cultivar", "treatment", "condition", "arm",
               "site", "batch", "category", "type", "label", "cohort", "grade", "sex",
               "gender", "location", "dose_group", "variety", "cluster", "strain")
TARGET_HINTS = ("strength", "score", "target", "response", "outcome", "y", "value",
                "measurement", "result", "rate", "price", "conc", "concentration",
                "dose", "yield", "growth", "weight", "length", "width", "depth")


def nfkc(s):
    return unicodedata.normalize("NFKC", str(s))


def norm_header(s):
    s = nfkc(s).strip().strip('"').strip("'")
    s = re.sub(r"\s+", " ", s)
    return s


def looks_numeric_token(tok):
    if tok is None:
        return False
    t = tok.strip()
    if t == "":
        return False
    t = t.replace("−", "-").replace("–", "-").replace("—", "-")
    t = t.replace("\u00a0", "").replace(" ", "")
    if re.fullmatch(r"[<>≤≥]?\s*-?\d+(\.\d+)?([eE][+-]?\d+)?%?", t):
        return True
    if re.fullmatch(r"[<>≤≥]?\s*-?\d{1,3}(,\d{3})+(\.\d+)?", t):
        return True
    return False


def to_number(raw):
    """Return (value, kind).  kind: ok | censored_lt | censored_gt | missing | invalid."""
    if raw is None:
        return None, "missing"
    s = nfkc(raw).strip()
    if s == "" or s.lower() in MISSING_TOKENS:
        low = s.lower()
        if low in CENSORED_LT or low.startswith("<"):
            m = re.search(r"-?\d+(\.\d+)?", low)
            return (float(m.group()) if m else None, "censored_lt")
        return None, "missing"
    t = s.replace("−", "-").replace("–", "-").replace("—", "-").replace("\u00a0", "")
    t = t.replace(" ", "")
    prefix = ""
    for p in ("<=", "≤", ">=", "≥", "<", ">"):
        if t.startswith(p):
            prefix = p
            t = t[len(p):]
            break
    if t.endswith("%"):
        t = t[:-1]
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", t):
        t = t.replace(",", "")
    elif re.fullmatch(r"-?\d+,\d{1,2}", t) and "." not in t:
        t = t.replace(",", ".")
    t = t.replace(",", "")
    m = re.fullmatch(r"([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)([A-Za-zµμ%°/²³·\-]*)", t)
    if not m:
        # unit prefix such as "mg12.3" is only accepted for real unit tokens;
        # otherwise an identifier like "S001" would silently become 1.0
        m2 = re.fullmatch(r"([A-Za-zµμ]+)([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)", t)
        if m2 and m2.group(1).lower() in UNIT_PREFIXES:
            try:
                v = float(m2.group(2))
            except ValueError:
                return None, "invalid"
            return (v, "censored_lt" if prefix in ("<", "<=", "≤") else
                    "censored_gt" if prefix in (">", ">=", "≥") else "ok")
        return None, "invalid"
    try:
        v = float(m.group(1))
    except ValueError:
        return None, "invalid"
    if prefix in ("<", "<=", "≤"):
        return v, "censored_lt"
    if prefix in (">", ">=", "≥"):
        return v, "censored_gt"
    return v, "ok"


def unit_from_header(name):
    m = re.search(r"[\(\[]\s*([^\)\]]{1,24})\s*[\)\]]\s*$", name)
    if m:
        return m.group(1).strip()
    m = re.search(r"\s(µg/mL|ug/mL|mg/L|g/L|mg/kg|µg/kg|ug/kg|mg/m3|µg/m3|mg/m³|"
                  r"kg/m3|kg/m³|MPa|kPa|Pa|GPa|°C|C|%|mm|cm|m|nm|µm|um|mL|L|g|mg|µg|ug|"
                  r"h|min|s|day|days|year|years|ppm|ppb|mol/L|mmol/L|µmol/L|umol/L)\s*$", name)
    if m:
        return m.group(1)
    return None


def dedupe_headers(header):
    seen, out = {}, []
    for h in header:
        h = h or "column"
        if h in seen:
            seen[h] += 1
            out.append(f"{h}_{seen[h]}")
        else:
            seen[h] = 0
            out.append(h)
    return out

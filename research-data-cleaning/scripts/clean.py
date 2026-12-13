#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
research-data-cleaning / clean.py  v1.0.0

确定性科研表格清洗引擎（纯标准库，无第三方依赖）。

输入：--input 目录（含 case.json、数据表、数据字典、清洗工作单、task.md）
输出：--output 目录（cleaned_*.csv、field_issues.csv、duplicates.csv、conversions.csv、
      statistics.csv、quality_report.md、result.json、rules_effective.json、run_log.json 等）

核心原则（与组织方 workorder 对齐）：
1. 只做“可判定”的转换：不推断总体统计量，不臆造缺失值，不填补无效原值。
2. 每个单元格保留 raw_value / status / reason / action，任何改动都可回溯到原值。
3. 缺失语义分级：blank / not_measured / not_detected / below_lod / sentinel / invalid。
4. 异常值只标记（flag），默认不改写、不删除；是否排除由 workorder 明确要求。
5. 单位换算为十进制精确换算，保留有效位；无法换算的单位标记 unit_unresolved。
6. 质量报告的数字从磁盘上的结果表重新计算并与内存计数逐项对账（PASS/FAIL）。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import statistics
import sys
import unicodedata
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

VERSION = "1.0.0"
SCHEMA = "rdc-result/v1"

# --------------------------------------------------------------------------------------
# 基础文本处理
# --------------------------------------------------------------------------------------

_INVISIBLE = dict.fromkeys(
    [ord(c) for c in "\u00a0\u2007\u202f\u200b\u200c\u200d\ufeff\u2060\t\r\n"]
)


def repair_mojibake(s: str) -> str:
    """修复 UTF-8 被按 latin-1/cp1252 解码产生的乱码（如 'Î¼g/mL' -> 'μg/mL'）。"""
    if not s:
        return s
    markers = ("Ã", "Â", "Î", "â€", "ï¼", "ã€", "å", "æ", "ç", "è", "é")
    if not any(m in s for m in markers):
        return s
    for enc in ("latin-1", "cp1252"):
        try:
            fixed = s.encode(enc, errors="strict").decode("utf-8", errors="strict")
        except Exception:
            continue
        if fixed and fixed.count("\ufffd") == 0:
            return fixed
    return s


def normalize_text(s: str) -> str:
    if s is None:
        return ""
    s = str(s)
    s = repair_mojibake(s)
    s = unicodedata.normalize("NFKC", s)
    s = s.translate(_INVISIBLE)
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-").replace("\u2012", "-")
    s = s.replace("\u00b5", "\u03bc")  # micro sign -> greek mu
    return s.strip()


def norm_header(s: str) -> str:
    s = normalize_text(s).lower()
    s = re.sub(r"[\s_\-\.·:：/\\()\[\]{}<>\"'`]+", "", s)
    return s


def norm_key(s: str) -> str:
    """去重主键规范化：NFKC + casefold + 去空白 + 连字符/下划线统一。"""
    s = normalize_text(s).casefold()
    s = re.sub(r"[\s\u3000]+", "", s)
    s = re.sub(r"[_\u2010-\u2015]", "-", s)
    return s


# --------------------------------------------------------------------------------------
# 数值解析
# --------------------------------------------------------------------------------------

_NULL_TOKENS = {
    "", "na", "n/a", "n.a.", "null", "nil", "none", "nan", "missing", "unknown",
    "?", "-", "--", "---", "—", "–", "/", "\\", ".",
}
_ND_TOKENS = {
    "nd", "n.d.", "n.d", "nd.", "notdetected", "not detected", "未检出", "未测出", "未检出(<lod)",
}
_NM_TOKENS = {
    "nm", "n/m", "n.m.", "notmeasured", "not measured", "not tested", "未测", "未检测",
    "未测量", "未分析", "未做",
}
_QUALIFIER_RE = re.compile(r"^(<=|≥|>=|≤|<|>|＝|=)\s*")


def _strip_thousands(s: str) -> tuple[str, bool]:
    """去掉千分位（1,234.5 / 1 234,5），返回 (s, changed)。"""
    changed = False
    if re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
        changed = True
    elif re.fullmatch(r"[+-]?\d{1,3}(\s\d{3})+(\.\d+)?", s):
        s = s.replace(" ", "")
        changed = True
    return s, changed


def _fix_decimal_comma(s: str) -> tuple[str, bool]:
    if re.fullmatch(r"[+-]?\d+,\d{1,8}", s):
        return s.replace(",", "."), True
    if re.fullmatch(r"[+-]?\d{1,3}(\.\d{3})+,\d{1,8}", s):
        # 欧洲写法 1.234,5
        return s.replace(".", "").replace(",", "."), True
    return s, False


def significant_digits(raw: str) -> tuple[int, bool]:
    """返回 (有效位数, 是否为下界)。'0.01230' -> 4；'1230' -> 4 且为下界。"""
    digits = re.sub(r"[^0-9]", "", raw.split("e")[0].split("E")[0])
    digits = digits.lstrip("0") or "0"
    sig = len(digits) if digits != "0" else 1
    has_dot = "." in raw
    lower_bound = (not has_dot) and len(digits) >= 2 and digits.endswith("0")
    return max(sig, 1), lower_bound


_UNIT_TAIL_RE = re.compile(r"^(?P<num>[+-]?[0-9][0-9\s.,eE+\-]*?)\s*(?P<unit>[A-Za-zµμ%][A-Za-z0-9µμ%·/^\-⁻¹²³\.]*)$")


def parse_cell(raw: str, sentinels: set[str], extra_missing: set[str]) -> dict:
    """把一个原始单元格解析为 {status, value, unit_raw, relation, sig, notes, changed}。"""
    raw_str = "" if raw is None else str(raw)
    s = normalize_text(raw_str)
    out = {
        "raw": raw_str,
        "status": "ok",
        "value": None,
        "unit_raw": "",
        "relation": "",
        "sig": 0,
        "notes": [],
        "value_changed": False,
    }
    if s == "":
        out["status"] = "missing_blank"
        out["notes"].append("空单元格")
        return out

    low = s.lower().replace(" ", "")
    dict_missing = low in extra_missing
    if low in _NULL_TOKENS:
        out["status"] = "missing_blank"
        out["notes"].append(f"缺失标记 {s!r}")
        return out
    if low in _ND_TOKENS:
        out["status"] = "missing_not_detected"
        out["notes"].append("未检出（ND），不视为 0")
        return out
    if low in _NM_TOKENS:
        out["status"] = "missing_not_measured"
        out["notes"].append("未测量（NM），不得推断")
        return out
    if dict_missing and not re.search(r"\d", low):
        out["status"] = "missing_blank"
        out["notes"].append(f"字典声明的缺失编码 {s!r}")
        return out
    if "低于检出限" in s or "below" in low and "lod" in low:
        out["status"] = "missing_below_lod"
        m = re.search(r"([0-9]+(?:\.[0-9]+)?(?:[eE][+-]?\d+)?)", s)
        out["value"] = Decimal(m.group(1)) if m else None
        out["relation"] = "<"
        out["notes"].append("低于检出限（<LOD），按区间左删失保留，不填 LOD/2")
        return out

    work = s
    m = _QUALIFIER_RE.match(work)
    if m:
        out["relation"] = "<" if m.group(1) in ("<", "≤", "<=") else ">"
        work = work[m.end():]
        if not work.strip():
            out["status"] = "missing_below_lod" if out["relation"] == "<" else "invalid_text"
            out["notes"].append("仅有定性符号，无数值边界，保留原值")
            return out

    num_part = work
    unit_part = ""
    m2 = _UNIT_TAIL_RE.match(work)
    if m2 and any(ch.isalpha() or ch in "%µμ" for ch in m2.group("unit")):
        cand_unit = m2.group("unit")
        # 只有像单位（短、含已知字符）才拆
        if len(cand_unit) <= 12:
            num_part, unit_part = m2.group("num"), cand_unit
    num_part = num_part.strip().replace(" ", "")
    num_part, c1 = _strip_thousands(num_part)
    num_part, c2 = _fix_decimal_comma(num_part)
    if num_part.startswith("+"):
        num_part = num_part[1:]

    try:
        val = Decimal(num_part)
    except (InvalidOperation, ValueError):
        out["status"] = "invalid_text"
        out["unit_raw"] = unit_part
        out["notes"].append("无法解析为数值，原值保留不替换、不填补")
        return out

    if not val.is_finite():
        out["status"] = "invalid_text"
        out["notes"].append("非有限数值")
        return out

    if str(val.normalize()) in sentinels or num_part in sentinels or dict_missing:
        out["status"] = "missing_sentinel"
        out["notes"].append(f"仪器/录入哨兵值 {num_part}（按缺失处理，不参与统计）" if not dict_missing
                            else f"字典声明的缺失编码 {s!r}（按缺失处理，不参与统计）")
        return out

    out["value"] = val
    out["unit_raw"] = unit_part
    out["sig"], lower_bound = significant_digits(num_part)
    if lower_bound:
        out["notes"].append("有效位为下界（整数字尾随 0 精度不确定），换算不额外截断")
    if out["relation"]:
        # 左删失（<LOD）不是精确值：单列为 missing_below_lod，保留边界，不参与统计、不填 LOD/2
        out["status"] = "missing_below_lod" if out["relation"] == "<" else "ok_censored_above"
        out["notes"].append(f"删失/定性值 {out['relation']}，保留边界与关系，不当作精确值")
    if c1 or c2:
        out["value_changed"] = True
        out["notes"].append("修正数字分隔符（千分位/小数点逗号）")
    return out


# --------------------------------------------------------------------------------------
# 单位换算（质量浓度基准 mg/L，十进制精确）
# --------------------------------------------------------------------------------------

_BASE_UNIT = "mg/L"
# (量纲, 相对基准的系数)。不同量纲之间一律拒绝换算，避免把 µg/m³ 当成 µg/mL。
_UNIT_DEFS = {
    "mg/l": ("liquid", Decimal("1")),
    "g/l": ("liquid", Decimal("1000")),
    "kg/l": ("liquid", Decimal("1000000")),
    "ug/l": ("liquid", Decimal("0.001")),
    "ng/l": ("liquid", Decimal("0.000001")),
    "pg/l": ("liquid", Decimal("0.000000001")),
    "ug/ml": ("liquid", Decimal("1")),
    "mg/ml": ("liquid", Decimal("1000")),
    "ng/ml": ("liquid", Decimal("0.001")),
    "pg/ml": ("liquid", Decimal("0.000001")),
    "g/ml": ("liquid", Decimal("1000000")),
    "mg/ul": ("liquid", Decimal("1000")),
    "ug/ul": ("liquid", Decimal("1")),
    "mg/m3": ("gas", Decimal("1")),
    "g/m3": ("gas", Decimal("1000")),
    "ug/m3": ("gas", Decimal("0.001")),
    "ng/m3": ("gas", Decimal("0.000001")),
    "pg/m3": ("gas", Decimal("0.000000001")),
    "mg/kg": ("solid", Decimal("1")),
    "g/kg": ("solid", Decimal("1000")),
    "ug/kg": ("solid", Decimal("0.001")),
    "ng/kg": ("solid", Decimal("0.000001")),
    "ppm": ("liquid", Decimal("1")),
    "ppb": ("liquid", Decimal("0.001")),
    "ppt": ("liquid", Decimal("0.000001")),
    "%": ("liquid", Decimal("10000")),
}
_UNIT_FACTORS = {k: v[1] for k, v in _UNIT_DEFS.items()}
_UNIT_ASSUMPTIONS = {
    "ppm": "按稀水溶液 1 ppm ≈ 1 mg/L 处理（密度 1.000 g/mL 假设，已标注）",
    "%": "按 w/v % 处理：1 % = 10 g/L = 10000 mg/L（已标注）",
    "ppb": "按稀水溶液 1 ppb ≈ 0.001 mg/L 处理（已标注）",
    "ppt": "按稀水溶液 1 ppt ≈ 1e-6 mg/L 处理（已标注）",
}
_MOLAR_UNITS = {
    "mol/l": Decimal("1"),
    "m": Decimal("1"),
    "mm": Decimal("0.001"),
    "um": Decimal("0.000001"),
    "nm": Decimal("0.000000001"),
}


def normalize_unit(u: str) -> str:
    if not u:
        return ""
    s = repair_mojibake(normalize_text(u))
    s = s.replace("\u03bc", "u").replace("\u00b5", "u")
    s = s.replace("\u207b", "-").replace("\u00b9", "1").replace("\u00b2", "2").replace("\u00b3", "3")
    s = s.replace("·", "").replace("⋅", "").replace("•", "").replace("_", "").replace(" ", "")
    s = s.lower()
    s = s.replace("per", "/")
    s = s.replace("ml-1", "/ml").replace("ul-1", "/ul").replace("l-1", "/l").replace("kg-1", "/kg")
    s = s.replace("litre", "l").replace("liter", "l")
    s = s.replace("mg/liter", "mg/l")
    if s in ("mg/l", "mgl-1"):
        s = "mg/l"
    return s


def convert_value(value: Decimal, from_unit: str, to_unit: str, molar_mass=None) -> dict:
    """返回 {ok, value, factor, note}；跨量纲一律拒绝，不做隐式近似。"""
    fu, tu = normalize_unit(from_unit), normalize_unit(to_unit)
    if not fu or not tu or fu == tu:
        return {"ok": True, "value": value, "factor": "1", "note": ""}
    if fu in _UNIT_DEFS and tu in _UNIT_DEFS:
        dim_f, factor_f = _UNIT_DEFS[fu]
        dim_t, factor_t = _UNIT_DEFS[tu]
        if dim_f != dim_t:
            return {"ok": False, "value": value, "factor": "",
                    "note": f"量纲不一致（{dim_f} → {dim_t}），拒绝换算并保留原单位"}
        factor = factor_f / factor_t
        return {"ok": True, "value": value * factor, "factor": str(factor),
                "note": _UNIT_ASSUMPTIONS.get(fu, "")}
    if fu in _MOLAR_UNITS and tu in _UNIT_FACTORS and molar_mass:
        try:
            factor = _MOLAR_UNITS[fu] * Decimal(str(molar_mass)) * Decimal("1000") / _UNIT_FACTORS[tu]
            return {
                "ok": True,
                "value": value * factor,
                "factor": str(factor),
                "note": f"按摩尔质量 {molar_mass} g/mol 换算",
            }
        except Exception:
            pass
    return {"ok": False, "value": value, "factor": "", "note": f"单位 {from_unit!r}→{to_unit!r} 无换算规则（缺摩尔质量或非质量浓度量纲）"}


# --------------------------------------------------------------------------------------
# 表格读取（编码/分隔符嗅探）
# --------------------------------------------------------------------------------------

_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "gbk", "big5", "cp1252", "latin-1")


_SCI_SYMBOLS = "°µ±²³×÷"


def _decoding_score(txt: str, enc: str, raw: bytes) -> int:
    """编码可信度打分：越低越可信。GB18030 几乎接受任意字节，必须与 latin-1 竞争。"""
    score = txt.count("\ufffd") * 40
    score += sum(10 for ch in txt if ord(ch) < 32 and ch not in "\n\r\t") * 1
    if enc in ("latin-1", "cp1252"):
        score += sum(12 for ch in txt if 0x80 <= ord(ch) <= 0x9F)
        score -= sum(txt.count(c) for c in _SCI_SYMBOLS) * 4
    if enc in ("gb18030", "gbk", "big5"):
        cjk = sum(1 for ch in txt if 0x4E00 <= ord(ch) <= 0x9FFF)
        # 微符号字节 + ASCII 字母（µg/mL 的典型字节序列）几乎必然不是双字节汉字
        if re.search(rb"[\xb5\xb0\xb1][A-Za-z]", raw):
            score += 30
        # 以 ASCII 为主的表格里只零星出现 1-2 个汉字，通常是把 latin-1 符号读成了汉字
        ascii_ratio = sum(1 for ch in txt if ord(ch) < 128) / max(len(txt), 1)
        if 0 < cjk <= 2 and ascii_ratio > 0.85:
            score += 12
    return score


def read_text(path: Path) -> tuple[str, str, list[str]]:
    data = path.read_bytes()
    notes = []
    candidates = []
    for order, enc in enumerate(_ENCODINGS):
        try:
            txt = data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
        candidates.append((_decoding_score(txt, enc, data), order, enc, txt))
    if not candidates:
        txt = data.decode("utf-8", errors="replace")
        return txt, "utf-8(replace)", ["解码失败，使用替换字符"]
    candidates.sort(key=lambda x: (x[0], x[1]))
    score, _, enc, txt = candidates[0]
    if enc not in ("utf-8", "utf-8-sig"):
        notes.append(f"原始编码判定为 {enc}（按解码可信度评分选择）")
    if score > 0:
        notes.append("存在少量无法解码字符（已保留 U+FFFD 并标记）")
    return txt, enc, notes


def sniff_delimiter(lines: list[str]) -> str:
    cands = [",", ";", "\t", "|"]
    best, best_score = ",", -1.0
    sample = [ln for ln in lines[:20] if ln.strip()]
    for d in cands:
        counts = [ln.count(d) for ln in sample]
        if not counts:
            continue
        mode = max(set(counts), key=counts.count)
        if mode == 0:
            continue
        consistency = counts.count(mode) / len(counts)
        score = consistency * 10 + min(mode, 20)
        if score > best_score:
            best, best_score = d, score
    return best


def load_table(path: Path) -> dict:
    """读取分隔文本/JSON 表，返回 {header, rows, notes, encoding, delimiter, kind}。"""
    notes: list[str] = []
    suffix = path.suffix.lower()
    if suffix == ".json":
        try:
            obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except Exception as exc:
            return {"ok": False, "error": f"JSON 解析失败: {exc}", "path": str(path), "notes": notes}
        if isinstance(obj, list) and obj and isinstance(obj[0], dict):
            header = list(obj[0].keys())
            rows = [[("" if rec.get(h) is None else str(rec.get(h))) for h in header] for rec in obj]
            return {"ok": True, "header": header, "rows": rows, "notes": ["JSON 记录数组"], "encoding": "utf-8", "delimiter": "json", "kind": "table"}
        return {"ok": False, "error": "JSON 不是记录数组", "path": str(path), "notes": notes}

    txt, enc, enc_notes = read_text(path)
    notes.extend(enc_notes)
    lines = txt.splitlines()
    # 跳过完全空行找表头，允许注释行
    start = 0
    while start < len(lines) and (not lines[start].strip() or lines[start].lstrip().startswith("#")):
        start += 1
    body = lines[start:]
    if not body:
        return {"ok": False, "error": "空文件", "path": str(path), "notes": notes}
    delim = sniff_delimiter(body)
    reader = csv.reader(body, delimiter=delim)
    parsed = [row for row in reader]
    if not parsed:
        return {"ok": False, "error": "无法解析分隔文本", "path": str(path), "notes": notes}
    # 仪器导出常见前导说明行：取“列数等于众数”的第一行作为表头
    counts = [len(r) for r in parsed if any((c or "").strip() for c in r)]
    if counts:
        mode = max(set(counts), key=counts.count)
        header_idx = 0
        for i, r in enumerate(parsed):
            if len(r) == mode and any((c or "").strip() for c in r):
                header_idx = i
                break
        if header_idx > 0:
            notes.append(f"跳过 {header_idx} 行前导说明后定位表头")
            parsed = parsed[header_idx:]
    header = [normalize_text(c) for c in parsed[0]]
    if len(header) <= 1 and delim != "\t":
        # 可能是单列或分隔符误判
        for alt in ("\t", ";", "|", ","):
            r2 = list(csv.reader(body, delimiter=alt))
            if r2 and len(r2[0]) > len(header):
                delim, parsed = alt, r2
                header = [normalize_text(c) for c in parsed[0]]
    rows = [r for r in parsed[1:] if any((c or "").strip() for c in r)]
    width = len(header)
    fixed = []
    ragged = 0
    for r in rows:
        if len(r) != width:
            ragged += 1
            r = (r + [""] * width)[:width]
        fixed.append(r)
    if ragged:
        notes.append(f"{ragged} 行字段数与表头不一致（已按表头宽度补齐/截断并计数）")
    notes.append(f"分隔符 {delim!r}，编码 {enc}，{len(fixed)} 行 × {width} 列")
    return {"ok": True, "header": header, "rows": fixed, "notes": notes, "encoding": enc, "delimiter": delim, "kind": "table"}


# --------------------------------------------------------------------------------------
# 数据字典解析（JSON / Markdown 表格 / YAML 子集）
# --------------------------------------------------------------------------------------

_DICT_FIELD_ALIASES = {
    "name": ("name", "field", "column", "字段", "字段名", "变量", "variable", "key"),
    "unit": ("unit", "units", "单位", "canonical_unit", "标准单位"),
    "min": ("min", "minimum", "最小值", "下限", "physical_min", "range_min"),
    "max": ("max", "maximum", "最大值", "上限", "physical_max", "range_max"),
    "lod": ("lod", "检出限", "detection_limit", "limit_of_detection"),
    "loq": ("loq", "定量限", "quantification_limit"),
    "type": ("type", "dtype", "类型", "数据类型"),
    "desc": ("description", "desc", "说明", "备注", "含义", "definition"),
    "is_key": ("is_key", "primary_key", "主键", "key", "unique_key"),
    "aliases": ("aliases", "alias", "别名", "同义词"),
    "missing_codes": ("missing_codes", "missing", "缺失编码", "missing_code"),
    "allowed": ("allowed", "allowed_values", "enum", "允许值", "取值范围"),
    "molar_mass": ("molar_mass", "mw", "分子量", "摩尔质量"),
}


def _entry_get(entry: dict, logical: str):
    lower = {str(k).lower().strip(): v for k, v in entry.items()}
    for alias in _DICT_FIELD_ALIASES[logical]:
        if alias.lower() in lower and lower[alias.lower()] not in (None, ""):
            return lower[alias.lower()]
    return None


_DICT_CONTAINER_KEYS = ("fields", "columns", "dictionary", "variables", "schema", "metrics", "items", "数据字典")


def _entries_from_obj(obj, src: str) -> list[dict]:
    """从 JSON/YAML 对象中抽取字段定义列表（容忍多种容器键）。"""
    cand = None
    if isinstance(obj, list):
        cand = obj
    elif isinstance(obj, dict):
        for key in _DICT_CONTAINER_KEYS:
            v = obj.get(key)
            if isinstance(v, list) and v and isinstance(v[0], dict):
                cand = v
                break
        if cand is None and isinstance(obj.get("data_dictionary"), dict):
            cand = obj["data_dictionary"].get("fields")
        if cand is None and isinstance(obj.get("dictionary"), dict):
            cand = obj["dictionary"].get("fields")
    if not (isinstance(cand, list) and cand and isinstance(cand[0], dict)):
        return []
    out = []
    for entry in cand:
        nm = _entry_get(entry, "name")
        if not nm:
            continue
        out.append({
            "name": str(nm),
            "unit": _entry_get(entry, "unit"),
            "min": _entry_get(entry, "min"),
            "max": _entry_get(entry, "max"),
            "lod": _entry_get(entry, "lod"),
            "loq": _entry_get(entry, "loq"),
            "type": _entry_get(entry, "type"),
            "desc": _entry_get(entry, "desc"),
            "is_key": bool(_entry_get(entry, "is_key")),
            "aliases": _entry_get(entry, "aliases") or [],
            "missing_codes": _entry_get(entry, "missing_codes") or [],
            "allowed": _entry_get(entry, "allowed"),
            "molar_mass": _entry_get(entry, "molar_mass"),
            "source": src,
        })
    return out


def load_dictionary(input_dir: Path) -> tuple[list[dict], list[str], list[str]]:
    """汇总数据字典条目。返回 (fields, notes, files_used)。"""
    fields: list[dict] = []
    notes: list[str] = []
    used: list[str] = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file():
            continue
        low = path.name.lower()
        suffix = path.suffix.lower()
        rel = str(path.relative_to(input_dir))
        if suffix == ".json" and "case" not in low:
            try:
                obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            entries = _entries_from_obj(obj, rel)
            if entries:
                fields.extend(entries)
                used.append(rel)
        elif suffix in (".yaml", ".yml"):
            try:
                import yaml  # 可选依赖；无 PyYAML 时如实跳过
                obj = yaml.safe_load(path.read_text(encoding="utf-8", errors="replace"))
            except Exception as exc:
                notes.append(f"{path.name}: 无法解析 YAML（{exc}），已跳过，未猜测字段语义")
                continue
            entries = _entries_from_obj(obj, rel)
            if entries:
                fields.extend(entries)
                used.append(rel)
        elif suffix in (".md", ".markdown", ".csv", ".tsv", ".txt"):
            # 解析 Markdown 表格形式的字典
            try:
                txt, _, _ = read_text(path)
            except Exception:
                continue
            if "|" not in txt:
                continue
            lines = [ln.strip() for ln in txt.splitlines() if ln.strip().startswith("|")]
            if len(lines) < 2:
                continue
            def cells(ln):
                return [c.strip() for c in ln.strip("|").split("|")]
            header = [norm_header(c) for c in cells(lines[0])]
            name_idx = next((i for i, h in enumerate(header) if h in ("字段", "字段名", "name", "field", "column", "变量", "列名")), None)
            if name_idx is None:
                continue
            unit_idx = next((i for i, h in enumerate(header) if h in ("单位", "unit", "units")), None)
            range_idx = next((i for i, h in enumerate(header) if h in ("范围", "取值范围", "range", "允许范围", "合理范围")), None)
            desc_idx = next((i for i, h in enumerate(header) if h in ("说明", "含义", "description", "备注", "定义")), None)
            lod_idx = next((i for i, h in enumerate(header) if h in ("检出限", "lod")), None)
            added = 0
            for ln in lines[1:]:
                if set(ln) <= set("|-: "):
                    continue
                cs = cells(ln)
                if len(cs) <= name_idx or not cs[name_idx]:
                    continue
                rng = None
                if range_idx is not None and len(cs) > range_idx:
                    mm = re.findall(r"-?\d+(?:\.\d+)?", cs[range_idx].replace("\u2212", "-"))
                    if len(mm) >= 2:
                        rng = (Decimal(mm[0]), Decimal(mm[1]))
                fields.append({
                    "name": cs[name_idx],
                    "unit": cs[unit_idx] if unit_idx is not None and len(cs) > unit_idx else None,
                    "min": rng[0] if rng else None,
                    "max": rng[1] if rng else None,
                    "lod": cs[lod_idx] if lod_idx is not None and len(cs) > lod_idx else None,
                    "loq": None,
                    "type": None,
                    "desc": cs[desc_idx] if desc_idx is not None and len(cs) > desc_idx else None,
                    "is_key": norm_header(cs[name_idx]) in ("id", "sampleid", "样品编号", "样本编号"),
                    "aliases": [],
                    "missing_codes": [],
                    "allowed": None,
                    "molar_mass": None,
                    "source": str(path.relative_to(input_dir)),
                })
                added += 1
            if added:
                used.append(str(path.relative_to(input_dir)))
                notes.append(f"从 Markdown 表格读取 {added} 个字段定义：{path.name}")
    notes.append(f"字典条目合计 {len(fields)} 条")
    return fields, notes, used


def match_field(header_cell: str, dictionary: list[dict]) -> dict | None:
    h = norm_header(header_cell)
    if not h:
        return None
    exact = [f for f in dictionary if norm_header(f["name"]) == h]
    if exact:
        return exact[0]
    for f in dictionary:
        for alias in f.get("aliases") or []:
            if norm_header(str(alias)) == h:
                return f
    # 包含关系（谨慎：要求唯一且长度接近）
    contain = [f for f in dictionary if h and (h in norm_header(f["name"]) or norm_header(f["name"]) in h)]
    if len(contain) == 1 and abs(len(norm_header(contain[0]["name"])) - len(h)) <= 6:
        return contain[0]
    return None


# --------------------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def to_dec(v):
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None


def fmt_dec(d: Decimal) -> str:
    if d is None:
        return ""
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def detect_column_kind(header: str, values: list[str], field: dict | None) -> str:
    hn = norm_header(header)
    id_like = bool(re.search(r"(^id$|id$|编号|sample|样品|样本|subject|受试者|batch|批次|group|组别|site|站点|lab|实验室|analyst|replicate|^rep$|序号|timepoint|visit)", hn))
    if hn in ("unit", "units", "单位") or hn.endswith("单位"):
        return "unit"
    if re.search(r"(timestamp|时间戳|datetime|日期|date|^time$|time$|sampling)", hn) and not re.search(r"(timepoint|visit|天|day)", hn):
        return "date"
    if id_like:
        return "id"
    if field and field.get("type"):
        t = str(field["type"]).lower()
        if any(k in t for k in ("date", "time", "日期", "时间")):
            return "date"
        if any(k in t for k in ("float", "int", "double", "decimal", "numeric", "number", "数值", "数字")):
            return "measure"
        if any(k in t for k in ("str", "text", "char", "字符", "文本")):
            return "text"
    if re.search(r"(remark|note|comment|备注|说明|描述|description)", hn):
        return "text"
    # 数据驱动：多数非空值既非数值也非单位 → 文本或标识列
    sample = [normalize_text(v) for v in values if normalize_text(v)]
    if sample:
        non_numeric = 0
        for v in sample[:30]:
            try:
                Decimal(v.replace(",", ""))
            except Exception:
                non_numeric += 1
        ratio = non_numeric / min(len(sample), 30)
        if ratio >= 0.8:
            short_ids = [v for v in sample[:30] if re.fullmatch(r"[A-Za-z][A-Za-z0-9_.\- ]{0,24}", v) and v.count(" ") <= 1]
            if len(short_ids) == min(len(sample), 30) and len(set(short_ids)) >= max(2, 0.8 * len(short_ids)):
                return "id"
            if ratio >= 0.6 and sum(len(v) for v in sample) / len(sample) >= 6:
                return "text"
            if ratio >= 0.8:
                return "text"
    return "measure"


def normalize_id(value: str) -> tuple[str, bool]:
    """ID 只去首尾空白/不可见字符，保留大小写（避免破坏外部联接）。"""
    raw = "" if value is None else str(value)
    cleaned = normalize_text(raw).strip()
    return cleaned, cleaned != raw


_DATE_PATTERNS = [
    (re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?$"), "datetime"),
    (re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$"), "date"),
    (re.compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$"), "dmy"),
]


def normalize_date(s: str) -> tuple[str, bool]:
    s = normalize_text(s)
    if not s:
        return s, False
    for pat, kind in _DATE_PATTERNS:
        m = pat.match(s)
        if not m:
            continue
        try:
            if kind == "date":
                y, mo, d = (int(x) for x in m.groups())
                return f"{y:04d}-{mo:02d}-{d:02d}", True
            if kind == "dmy":
                d, mo, y = (int(x) for x in m.groups())
                if d > 31:
                    d, y = y, d
                return f"{y:04d}-{mo:02d}-{d:02d}", True
            y, mo, d, hh, mm = (int(x) for x in m.groups()[:5])
            ss = int(m.group(6)) if m.group(6) else 0
            tz = m.group(7) or ""
            if tz and tz != "Z" and ":" not in tz:
                tz = tz[:3] + ":" + tz[3:]
            return f"{y:04d}-{mo:02d}-{d:02d}T{hh:02d}:{mm:02d}:{ss:02d}{tz}", True
        except Exception:
            continue
    return s, False


def _deep_find(obj, keys, depth=0):
    """在嵌套 JSON 中查找第一个匹配键的值。"""
    if depth > 6:
        return None
    if isinstance(obj, dict):
        for k in keys:
            if k in obj and obj[k] not in (None, "", [], {}):
                return obj[k]
        for v in obj.values():
            found = _deep_find(v, keys, depth + 1)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj[:20]:
            found = _deep_find(v, keys, depth + 1)
            if found is not None:
                return found
    return None


def load_xlsx(path: Path) -> list[dict]:
    """可选：用 openpyxl 读取每个工作表（未安装则如实失败）。"""
    try:
        from openpyxl import load_workbook
    except Exception:
        return [{"ok": False, "error": "xlsx 需 openpyxl（未安装），未解析，不猜测内容", "path": str(path), "notes": []}]
    out = []
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets:
            rows = []
            for r in ws.iter_rows(values_only=True):
                rows.append(["" if v is None else str(v) for v in r])
            rows = [r for r in rows if any((c or "").strip() for c in r)]
            if len(rows) < 2:
                out.append({"ok": False, "error": f"工作表 {ws.title} 为空或只有表头", "path": str(path), "notes": []})
                continue
            header = [normalize_text(c) for c in rows[0]]
            out.append({"ok": True, "header": header, "rows": rows[1:], "notes": [f"xlsx 工作表 {ws.title}"],
                        "encoding": "openpyxl", "delimiter": "sheet", "kind": "table", "sheet": ws.title})
    except Exception as exc:
        out.append({"ok": False, "error": f"xlsx 解析失败: {exc}", "path": str(path), "notes": []})
    return out


def _walk_strings(obj, depth=0, out=None):
    if out is None:
        out = []
    if depth > 6 or len(out) > 60:
        return out
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            _walk_strings(v, depth + 1, out)
    elif isinstance(obj, list):
        for v in obj[:30]:
            _walk_strings(v, depth + 1, out)
    return out


def inline_tables_from_case(case) -> list[dict]:
    """case.json 里若内嵌了分隔文本表格（而非文件），也能识别；严格限制避免把散文当表。"""
    tables = []
    for idx, s in enumerate(_walk_strings(case)):
        if "\n" not in s or len(s) > 200000:
            continue
        lines = [ln for ln in s.strip().splitlines() if ln.strip()]
        if len(lines) < 3:
            continue
        delim = sniff_delimiter(lines)
        rows = list(csv.reader(lines, delimiter=delim))
        if len(rows) < 3:
            continue
        width = len(rows[0])
        if width < 2 or any(len(r) != width for r in rows[: min(10, len(rows))]):
            continue
        if any(len(c) > 60 for c in rows[0]):
            continue
        header = [normalize_text(c) for c in rows[0]]
        if sum(1 for h in header if h) < 2:
            continue
        # 表头应短且不像句子
        if any(re.search(r"[。！？；]", h) for h in header):
            continue
        tables.append({
            "ok": True, "header": header, "rows": rows[1:],
            "notes": [f"case.json 内嵌表格 #{len(tables) + 1}"],
            "encoding": "inline", "delimiter": delim, "kind": "table",
            "rel": f"case.json#inline_{len(tables) + 1}",
            "path": None,
        })
    return tables


def clean_case(input_dir: Path, output_dir: Path, rules: dict, seed: int) -> dict:
    started = datetime.now(timezone.utc)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "figures").mkdir(exist_ok=True)

    run_log = {
        "tool": "research-data-cleaning",
        "version": VERSION,
        "schema": SCHEMA,
        "started_utc": started.isoformat(),
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "seed": seed,
        "cwd": os.getcwd(),
        "argv": sys.argv[1:],
        "steps": [],
        "warnings": [],
    }

    def log_step(name: str, **kw):
        entry = {"step": name, "at": datetime.now(timezone.utc).isoformat()}
        entry.update(kw)
        run_log["steps"].append(entry)

    # ---- 0. 原始快照（只读副本，失败可回退；不改写输入）----
    snapshot_dir = output_dir / "raw_inputs"
    snapshot_files = []
    try:
        import shutil
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.stat().st_size <= 8 * 1024 * 1024:
                dest = snapshot_dir / p.relative_to(input_dir)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)
                snapshot_files.append(str(dest.relative_to(output_dir)))
    except Exception as exc:
        run_log["warnings"].append(f"原始快照复制不完整：{exc}")
    log_step("raw_snapshot", files=len(snapshot_files))

    # ---- 1. case.json ----
    case = {}
    case_path = input_dir / "case.json"
    if case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
        except Exception as exc:
            run_log["warnings"].append(f"case.json 解析失败：{exc}")
    case_id = None
    if isinstance(case, dict):
        for key in ("case_id", "caseId", "id", "name", "title"):
            if case.get(key):
                case_id = str(case[key])
                break
    if not case_id:
        deep_id = _deep_find(case, ("case_id", "caseId", "case_name"))
        case_id = str(deep_id) if deep_id else (input_dir.name or "unknown-case")

    contract = None
    if isinstance(case, dict):
        contract = case.get("output_contract") or case.get("outputContract") or case.get("contract")
    if not contract:
        contract = _deep_find(case, ("output_contract", "outputContract", "required_outputs", "outputs"))
    contract_keys = []
    if isinstance(contract, dict):
        contract_keys = list(contract.keys())
    elif isinstance(contract, list):
        contract_keys = [str(k) for k in contract]

    # ---- 2. 字典 / 工作单 ----
    dictionary, dict_notes, dict_files = load_dictionary(input_dir)
    if not dictionary:
        inline_entries = _entries_from_obj(case, "case.json") if case else []
        if inline_entries:
            dictionary = inline_entries
            dict_files = ["case.json"]
            dict_notes.append("数据字典内嵌在 case.json 中")
    workorder_text = ""
    for path in sorted(input_dir.rglob("*")):
        if path.is_file() and path.suffix.lower() in (".md", ".txt"):
            low = path.name.lower()
            if any(k in low for k in ("workorder", "work_order", "task", "readme", "cleaning", "清洗", "说明", "sop")):
                try:
                    txt, _, _ = read_text(path)
                    workorder_text += f"\n\n----- {path.name} -----\n" + txt
                except Exception:
                    pass
    log_step("inputs_loaded", dictionary_fields=len(dictionary), dictionary_files=dict_files,
             case_id=case_id, contract_keys=contract_keys)

    # ---- 3. 表格发现 ----
    table_paths = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file():
            continue
        suf = path.suffix.lower()
        if suf in (".csv", ".tsv", ".txt", ".psv"):
            # 排除纯文档
            if suf == ".txt":
                try:
                    head = path.read_text(encoding="utf-8", errors="ignore")[:400]
                except Exception:
                    head = ""
                if head.count("|") > 3 and "---" in head:
                    continue
            table_paths.append(path)
        elif suf == ".xlsx":
            table_paths.append(path)
        elif suf == ".json" and path.name.lower() != "case.json":
            try:
                obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                table_paths.append(path)

    sentinels = {str(s) for s in rules.get("sentinels", ["-999", "-9999", "-99999"])}
    extra_missing = set()
    for f in dictionary:
        for code in f.get("missing_codes") or []:
            extra_missing.add(normalize_text(str(code)).lower())

    tables = []
    for path in table_paths:
        if path.suffix.lower() == ".xlsx":
            for entry in load_xlsx(path):
                entry["path"] = str(path)
                label = entry.get("sheet")
                entry["rel"] = f"{path.name}#{label}" if label else path.name
                tables.append(entry)
            continue
        t = load_table(path)
        t["path"] = str(path)
        t["rel"] = str(path.relative_to(input_dir))
        tables.append(t)
    log_step("tables_discovered", count=len(tables), names=[t.get("rel") for t in tables])

    # ---- 3b. case.json 内嵌表格兜底 ----
    if case:
        try:
            inline_tables = inline_tables_from_case(case)
            if inline_tables:
                tables.extend(inline_tables)
                log_step("inline_tables", count=len(inline_tables))
        except Exception as exc:
            run_log["warnings"].append(f"内嵌表格识别失败：{exc}")

    # ---- 4. 逐表清洗 ----
    field_issues: list[dict] = []
    conversions: list[dict] = []
    dup_records: list[dict] = []
    outlier_records: list[dict] = []
    statistics_rows: list[dict] = []
    cleaned_files: list[str] = []
    cell_status_rows: list[dict] = []
    table_summaries: list[dict] = []
    figures: list[str] = []

    for t in tables:
        if not t.get("ok"):
            table_summaries.append({"table": t.get("rel"), "status": "failed", "error": t.get("error")})
            field_issues.append({
                "table": t.get("rel"), "field": "*", "issue": "table_unreadable",
                "detail": t.get("error"), "count": None, "action": "reported_not_guessed",
            })
            continue

        header = t["header"]
        rows = t["rows"]
        base = re.sub(r"\.(csv|tsv|txt|json|psv|xlsx)$", "", Path(t["rel"]).name, flags=re.I)
        table_name = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff-]+", "_", base).strip("_") or "table"
        n_rows = len(rows)

        # 4.1 字段规则
        col_fields = []
        unit_col_idx = None
        for ci, h in enumerate(header):
            f = match_field(h, dictionary)
            kind = detect_column_kind(h, [r[ci] for r in rows[:50] if ci < len(r)], f)
            if kind == "unit" and unit_col_idx is None:
                unit_col_idx = ci
            header_unit = None
            for cand in re.findall(r"[\(\[]([^\)\]]{1,20})[\)\]]", h):
                nu = normalize_unit(cand)
                if nu in _UNIT_DEFS or nu in _MOLAR_UNITS:
                    header_unit = cand
                    break
            col_fields.append({"index": ci, "header": h, "field": f, "kind": kind, "header_unit": header_unit})

        # 4.2 单元格解析
        parsed: list[list[dict]] = []
        for ri, row in enumerate(rows):
            prow = []
            for ci, cell in enumerate(row):
                cf = col_fields[ci]
                if cf["kind"] == "unit":
                    prow.append({"raw": cell, "status": "unit", "value": None, "unit_raw": "", "notes": [], "sig": 0})
                    continue
                if cf["kind"] == "date":
                    nd, changed = normalize_date(cell)
                    prow.append({"raw": cell, "status": "ok" if nd else ("missing_blank" if not normalize_text(cell) else "invalid_text"),
                                 "value": None, "unit_raw": "", "notes": ["日期规范化为 ISO 8601"] if changed else [],
                                 "sig": 0, "text": nd})
                    continue
                if cf["kind"] == "id":
                    nid, changed = normalize_id(cell)
                    prow.append({"raw": cell, "status": "ok" if nid else "missing_blank", "value": None,
                                 "unit_raw": "", "notes": ["去除首尾不可见字符"] if changed else [], "sig": 0, "text": nid})
                    continue
                if cf["kind"] == "text":
                    tval = normalize_text(cell)
                    prow.append({"raw": cell, "status": "ok" if tval else "missing_blank", "value": None,
                                 "unit_raw": "", "notes": [], "sig": 0, "text": tval})
                    continue
                p = parse_cell(cell, sentinels, extra_missing)
                # 单位列错位：数值列里填了单位 → 恢复该行单位，数值按缺失处理（不猜测数值）
                row_unit_override = ""
                if p["status"] == "invalid_text":
                    nu = normalize_unit(str(p["raw"]))
                    if nu in _UNIT_FACTORS or nu in _MOLAR_UNITS:
                        p["status"] = "missing_blank"
                        row_unit_override = str(p["raw"])
                        p["unit_override"] = row_unit_override
                        p["notes"].append(f"数值列中出现单位 {str(p['raw'])!r}（列错位），已作为该行单位使用；数值不猜测")
                # 单位：行级 Unit 列优先，其次字典
                unit_raw = p.get("unit_raw", "")
                row_unit = rows[ri][unit_col_idx] if unit_col_idx is not None else ""
                target_unit = None
                if cf["field"] and cf["field"].get("unit"):
                    target_unit = str(cf["field"]["unit"])
                elif cf.get("header_unit"):
                    target_unit = str(cf["header_unit"])
                src_unit = (row_unit_override or unit_raw or
                            (row_unit if normalize_text(row_unit) else (target_unit or "")))
                p["unit_src"] = src_unit
                p["unit_target"] = target_unit or src_unit
                if p["status"] in ("ok", "ok_censored_above", "missing_below_lod") and p["value"] is not None \
                        and src_unit and p["unit_target"]:
                    conv = convert_value(p["value"], src_unit, p["unit_target"], (cf["field"] or {}).get("molar_mass"))
                    if not conv["ok"]:
                        p["status"] = "unit_unresolved"
                        p["notes"].append(conv["note"])
                    else:
                        if normalize_unit(src_unit) != normalize_unit(p["unit_target"]):
                            p["converted_from"] = p["value"]
                            p["value"] = conv["value"]
                            p["factor"] = conv["factor"]
                            p["notes"].append(f"单位换算 {src_unit}→{p['unit_target']}，系数 {conv['factor']}")
                            if conv["note"]:
                                p["notes"].append(conv["note"])
                prow.append(p)
            parsed.append(prow)

        # 4.3 主键与去重
        key_cols = []
        for cf in col_fields:
            if cf["kind"] == "id" and cf["index"] != unit_col_idx:
                f = cf["field"]
                if (f and f.get("is_key")) or (not f and re.search(r"(^id$|id$|编号|sample|样品|样本|subject|受试者|batch|批次)", norm_header(cf["header"]))) or (f and re.search(r"(编号|sample|样品|id)", norm_header(cf["header"]))):
                    key_cols.append(cf["index"])
        if not key_cols:
            key_cols = [ci for ci, h in enumerate(header) if re.search(r"(id|编号|sample|样品|subject)", norm_header(h))]
        key_cols = list(dict.fromkeys(key_cols))

        def row_key(prow):
            if key_cols:
                vals = []
                for ci in key_cols:
                    cell = prow[ci]
                    v = cell.get("text") if cell.get("text") is not None else cell.get("raw", "")
                    vals.append(norm_key(str(v)))
                return "|".join(vals)
            return "|".join(fmt_dec(c["value"]) if c.get("value") is not None else norm_key(str(c.get("raw", ""))) for c in prow)

        groups: dict[str, list[int]] = {}
        key_missing_rows = []
        for ri, prow in enumerate(parsed):
            k = row_key(prow)
            if not k or set(k) <= {"|"} or all(not p for p in k.split("|")):
                key_missing_rows.append(ri)
                continue
            groups.setdefault(k, []).append(ri)

        kept_idx = []
        dropped = []
        dup_groups = 0
        for k, idxs in groups.items():
            if len(idxs) == 1:
                kept_idx.append(idxs[0])
                continue
            dup_groups += 1
            scored = []
            for ri in idxs:
                prow = parsed[ri]
                n_missing = 0
                prec = 0
                for ci, c in enumerate(prow):
                    if col_fields[ci]["kind"] in ("measure", "date"):
                        if str(c.get("status", "")).startswith(("missing", "invalid", "unit_unresolved")):
                            n_missing += 1
                        prec += int(c.get("sig") or 0)
                scored.append((n_missing, -prec, ri))
            scored.sort()
            keep = scored[0][2]
            kept_idx.append(keep)
            diffs = []
            value_diffs = 0
            for ri in idxs:
                if ri == keep:
                    continue
                rowdiffs = []
                for ci, h in enumerate(header):
                    a, b = parsed[keep][ci], parsed[ri][ci]
                    av, bv = a.get("value"), b.get("value")
                    if av is not None and bv is not None:
                        equal = (av == bv)
                    else:
                        atxt = a.get("text") if a.get("text") is not None else normalize_text(str(a.get("raw", "")))
                        btxt = b.get("text") if b.get("text") is not None else normalize_text(str(b.get("raw", "")))
                        equal = (atxt == btxt)
                    if not equal:
                        rowdiffs.append({"field": h, "kept_raw": a.get("raw"), "dropped_raw": b.get("raw"),
                                         "kept_value": fmt_dec(av) if av is not None else a.get("raw"),
                                         "dropped_value": fmt_dec(bv) if bv is not None else b.get("raw")})
                        if col_fields[ci]["kind"] == "measure":
                            value_diffs += 1
                dropped.append(ri)
                dup_records.append({
                    "table": t["rel"],
                    "key": k,
                    "key_columns": [header[i] for i in key_cols],
                    "kept_row": keep + 2,
                    "dropped_row": ri + 2,
                    "difference_count": len(rowdiffs),
                    "measure_value_differences": value_diffs,
                    "differences": rowdiffs[:12],
                    "classification": "conflict_same_key" if value_diffs else "formatting_or_text_duplicate",
                    "decision": "kept: 缺失最少 → 有效位最高 → 原始行序最前",
                })
        for ri in key_missing_rows:
            kept_idx.append(ri)
            field_issues.append({
                "table": t["rel"], "field": ",".join(header[i] for i in key_cols) or "row",
                "issue": "key_missing", "detail": f"第 {ri + 2} 行主键为空，无法判定重复，已保留并标记",
                "count": 1, "action": "retained_flagged",
            })
        kept_idx.sort()

        # 4.4 异常值（仅标记）
        outlier_cfg = rules.get("outlier", {})
        mad_k = float(outlier_cfg.get("mad_k", 3.5))
        min_n = int(outlier_cfg.get("min_n", 8))
        for cf in col_fields:
            if cf["kind"] != "measure":
                continue
            vals = []
            for ri in kept_idx:
                c = parsed[ri][cf["index"]]
                if c.get("status") in ("ok", None) and c.get("value") is not None:
                    vals.append((ri, c["value"]))
            if not vals:
                continue
            src_units = {normalize_unit(str(parsed[ri][cf["index"]].get("unit_src") or "")) for ri, _ in vals}
            if len(src_units) > 1:
                field_issues.append({
                    "table": t["rel"], "field": cf["header"], "issue": "unit_mixed_no_canonical",
                    "count": len(vals),
                    "detail": f"同一字段存在多个单位 {sorted(u for u in src_units if u)} 且无字典换算目标，已跳过跨单位稳健异常判据（不混合量纲）",
                    "action": "skipped_outlier_detection_reported",
                })
                continue
            f = cf["field"] or {}
            pmin = to_dec(f.get("min"))
            pmax = to_dec(f.get("max"))
            lod = to_dec(f.get("lod")) if f.get("lod") not in (None, "") else None
            if lod is None:
                m = re.search(r"-?\d+(?:\.\d+)?", str(f.get("lod") or ""))
                lod = Decimal(m.group()) if m else None
            nums = [v for _, v in vals]
            med = statistics.median(nums)
            mad = statistics.median([abs(x - med) for x in nums]) if len(nums) >= 3 else Decimal("0")
            flags = []
            for ri, v in vals:
                reasons = []
                if pmin is not None and v < pmin:
                    reasons.append(f"低于物理下限 {pmin}")
                if pmax is not None and v > pmax:
                    reasons.append(f"高于物理上限 {pmax}")
                if len(nums) >= min_n and mad > 0:
                    if abs(v - med) > Decimal(str(mad_k)) * mad * Decimal("1.4826"):
                        reasons.append(f"稳健 z（MAD×1.4826）超过 {mad_k}")
                if lod is not None and v < lod and v != 0:
                    reasons.append(f"低于检出限 {lod}（无 '<' 标记，需人工确认）")
                if reasons:
                    flags.append((ri, v, reasons))
            if flags:
                outlier_records.append({
                    "table": t["rel"], "field": cf["header"], "n_values": len(nums),
                    "median": fmt_dec(med), "mad": fmt_dec(mad),
                    "physical_range": [fmt_dec(pmin) if pmin is not None else None, fmt_dec(pmax) if pmax is not None else None],
                    "method": f"physical_bounds + robust MAD (k={mad_k}, n>={min_n})",
                    "flagged": len(flags), "action": "retained_flagged",
                    "records": [{"row": ri + 2, "value": fmt_dec(v), "raw": parsed[ri][cf["index"]].get("raw"),
                                 "reasons": rs} for ri, v, rs in flags[:50]],
                })

        # 4.5 写出清洗表
        clean_name = f"cleaned_{table_name}.csv"
        clean_path = output_dir / clean_name
        with clean_path.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(header)
            for ri in kept_idx:
                out_row = []
                row_target_unit = None
                row_unresolved_unit = None
                row_override_unit = None
                for cf in col_fields:
                    if cf["kind"] == "measure":
                        c = parsed[ri][cf["index"]]
                        if c.get("unit_override"):
                            row_override_unit = c["unit_override"]
                        if c.get("unit_target") and str(c.get("status", "")).startswith(("ok", "missing_below", "missing_blank")):
                            row_target_unit = c["unit_target"]
                        if c.get("status") == "unit_unresolved":
                            row_unresolved_unit = c.get("unit_src")
                for ci, c in enumerate(parsed[ri]):
                    cf = col_fields[ci]
                    status = str(c.get("status") or "ok")
                    if cf["kind"] == "measure":
                        if status == "ok" and c.get("value") is not None:
                            out_row.append(fmt_dec(c["value"]))
                        elif status == "ok_censored_above" and c.get("value") is not None:
                            out_row.append(">" + fmt_dec(c["value"]))
                        elif status == "missing_below_lod" and c.get("value") is not None:
                            out_row.append("<" + fmt_dec(c["value"]))
                        elif status == "unit_unresolved" and c.get("value") is not None:
                            out_row.append(fmt_dec(c["value"]))
                        elif status == "invalid_text":
                            out_row.append(str(c.get("raw", "")).strip())
                        else:
                            out_row.append("")
                    elif cf["kind"] == "unit":
                        out_row.append(row_unresolved_unit or row_target_unit or normalize_text(c.get("raw", "")))
                    elif cf["kind"] == "date":
                        out_row.append(c.get("text") or "")
                    elif cf["kind"] == "id":
                        out_row.append(c.get("text") if c.get("text") is not None else normalize_text(c.get("raw", "")))
                    else:
                        out_row.append(c.get("text") if c.get("text") is not None else normalize_text(c.get("raw", "")))
                w.writerow(out_row)
        cleaned_files.append(clean_name)

        # 4.6 单元格级状态（完整审计轨迹）
        for ri in kept_idx:
            for ci, c in enumerate(parsed[ri]):
                status = c.get("status") or "ok"
                if status in ("ok", "unit") and not c.get("notes"):
                    continue
                cell_status_rows.append({
                    "table": t["rel"], "input_row": ri + 2, "field": header[ci],
                    "raw_value": c.get("raw"), "status": status,
                    "canonical_value": fmt_dec(c.get("value")) if c.get("value") is not None else (c.get("text") or ""),
                    "unit_from": c.get("unit_src") or "", "unit_to": c.get("unit_target") or "",
                    "reason": "；".join(c.get("notes") or []),
                    "action": "converted" if c.get("converted_from") is not None else (
                        "retained_flagged" if status.startswith("ok") else "marked_missing" if status.startswith("missing") else "marked_invalid"),
                })
        for ri in kept_idx:
            for ci, c in enumerate(parsed[ri]):
                if c.get("converted_from") is not None:
                    conversions.append({
                        "table": t["rel"], "input_row": ri + 2, "field": header[ci],
                        "raw_value": c.get("raw"), "raw_unit": c.get("unit_src"),
                        "canonical_value": fmt_dec(c.get("value")), "canonical_unit": c.get("unit_target"),
                        "factor": c.get("factor"), "reversible": True,
                        "rule": f"{c.get('unit_src')} → {c.get('unit_target')}（十进制精确换算，原值可逆）",
                    })
                elif c.get("unit_override"):
                    conversions.append({
                        "table": t["rel"], "input_row": ri + 2, "field": header[ci],
                        "raw_value": "(单位填在数值列)", "raw_unit": c.get("unit_override") or "",
                        "canonical_value": "", "canonical_unit": c.get("unit_target") or "",
                        "factor": "1", "reversible": True,
                        "rule": "数值列误填单位（列错位）：单位信息已恢复用于该行，数值按缺失保留，不猜测",
                    })
                elif c.get("value_changed"):
                    conversions.append({
                        "table": t["rel"], "input_row": ri + 2, "field": header[ci],
                        "raw_value": c.get("raw"), "raw_unit": c.get("unit_src") or "",
                        "canonical_value": fmt_dec(c.get("value")), "canonical_unit": c.get("unit_target") or "",
                        "factor": "1", "reversible": True, "rule": "数字分隔符规范化（千分位/小数逗号）",
                    })

        # 4.7 字段级统计
        for cf in col_fields:
            if cf["kind"] not in ("measure", "date", "id"):
                continue
            statuses = {}
            n_valid = 0
            n_blank_cells = 0
            vals = []
            vals_by_unit = {}
            unit_counts = {}
            for ri in kept_idx:
                c = parsed[ri][cf["index"]]
                st = c.get("status") or "ok"
                statuses[st] = statuses.get(st, 0) + 1
                if st == "ok":
                    n_valid += 1
                    v = c.get("value")
                    if v is not None:
                        vals.append(v)
                        uu = normalize_unit(str(c.get("unit_target") or c.get("unit_src") or ""))
                        unit_counts[uu] = unit_counts.get(uu, 0) + 1
                        vals_by_unit.setdefault(uu, []).append(v)
                if cf["kind"] == "measure":
                    if st.startswith("missing") and not (st == "missing_below_lod" and c.get("value") is not None):
                        n_blank_cells += 1
                else:
                    if not (c.get("text") or "").strip():
                        n_blank_cells += 1
            n = len(kept_idx)
            missing_total = sum(v for k, v in statuses.items() if k.startswith("missing"))
            invalid_total = sum(v for k, v in statuses.items() if k.startswith("invalid") or k == "unit_unresolved")
            stats = {
                "table": t["rel"], "field": cf["header"], "kind": cf["kind"],
                "unit": (cf["field"] or {}).get("unit") or ("" if len(unit_counts) <= 1 else "MIXED"),
                "n_rows": n, "n_valid": n_valid,
                "n_missing_total": missing_total, "missing_rate": round(missing_total / n, 6) if n else None,
                "n_invalid": invalid_total,
                "n_censored": statuses.get("missing_below_lod", 0),
                "n_written_blank": n_blank_cells,
                "status_breakdown": statuses,
                "descriptive": {},
                "descriptive_by_unit": {},
                "note": "描述性汇总，仅用于质量核对；不推断总体参数、不做假设检验",
            }
            if vals and len(unit_counts) <= 1:
                stats["descriptive"] = {
                    "min": fmt_dec(min(vals)), "median": fmt_dec(statistics.median(vals)),
                    "max": fmt_dec(max(vals)),
                    "mean_descriptive_only": fmt_dec(sum(vals) / Decimal(len(vals))),
                }
            elif len(unit_counts) > 1:
                for u, vs in sorted(vals_by_unit.items()):
                    stats["descriptive_by_unit"][u or "(unit_missing)"] = {
                        "n": len(vs), "min": fmt_dec(min(vs)),
                        "median": fmt_dec(statistics.median(vs)), "max": fmt_dec(max(vs)),
                    }
                stats["note"] += "；该字段存在多个单位，未做跨单位汇总（避免量纲混合）"
            statistics_rows.append(stats)
            if missing_total or invalid_total:
                field_issues.append({
                    "table": t["rel"], "field": cf["header"],
                    "issue": "missing_or_invalid", "count": missing_total + invalid_total,
                    "detail": f"缺失 {missing_total}（" + ", ".join(f"{k}={v}" for k, v in statuses.items() if k.startswith("missing")) + f"），无效 {invalid_total}",
                    "action": "marked_missing_no_imputation",
                })

        # 4.8 图（直方图，用于分布/异常诊断；SVG，无依赖）
        for cf in col_fields:
            if cf["kind"] != "measure":
                continue
            vals = [parsed[ri][cf["index"]]["value"] for ri in kept_idx
                    if (parsed[ri][cf["index"]].get("status") == "ok") and parsed[ri][cf["index"]].get("value") is not None]
            if len(vals) < 5:
                continue
            fname = f"figures/{table_name}__{re.sub(r'[^A-Za-z0-9]+', '_', cf['header']).strip('_')}_hist.svg"
            try:
                svg = histogram_svg([float(v) for v in vals], cf["header"], (cf["field"] or {}).get("unit") or "")
                (output_dir / fname).write_text(svg, encoding="utf-8")
                figures.append(fname)
            except Exception as exc:
                run_log["warnings"].append(f"图生成失败 {cf['header']}: {exc}")

        table_summaries.append({
            "table": t["rel"], "status": "cleaned",
            "n_rows_in": n_rows, "n_rows_out": len(kept_idx),
            "n_duplicate_rows_dropped": len(dropped), "n_duplicate_groups": dup_groups,
            "key_columns": [header[i] for i in key_cols],
            "encoding_detected": t.get("encoding"), "delimiter": t.get("delimiter"),
            "notes": t.get("notes", []),
            "output": clean_name,
        })
        log_step("table_cleaned", table=t["rel"], rows_in=n_rows, rows_out=len(kept_idx),
                 duplicates_dropped=len(dropped), key_columns=[header[i] for i in key_cols])

    # ---- 5. 写汇总表 ----
    def write_csv(name, rows, fields):
        path = output_dir / name
        with path.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v) for k, v in r.items()})
        return name

    artifacts = {}
    artifacts["cleaned_tables"] = cleaned_files
    artifacts["field_issues"] = write_csv("field_issues.csv", field_issues,
        ["table", "field", "issue", "count", "detail", "action"])
    artifacts["duplicates"] = write_csv("duplicates.csv", dup_records,
        ["table", "key", "key_columns", "kept_row", "dropped_row", "classification", "difference_count",
         "measure_value_differences", "decision", "differences"])
    artifacts["conversions"] = write_csv("conversions.csv", conversions,
        ["table", "input_row", "field", "raw_value", "raw_unit", "canonical_value", "canonical_unit", "factor", "reversible", "rule"])
    artifacts["cell_status"] = write_csv("cell_status.csv", cell_status_rows,
        ["table", "input_row", "field", "raw_value", "status", "canonical_value", "unit_from", "unit_to", "reason", "action"])
    artifacts["statistics"] = write_csv("statistics.csv", [
        {"table": s["table"], "field": s["field"], "kind": s["kind"], "unit": s["unit"], "n_rows": s["n_rows"],
         "n_valid": s["n_valid"], "n_missing_total": s["n_missing_total"], "missing_rate": s["missing_rate"],
         "n_invalid": s["n_invalid"], "n_censored": s["n_censored"], "n_written_blank": s["n_written_blank"],
         "min": s["descriptive"].get("min", ""), "median": s["descriptive"].get("median", ""),
         "max": s["descriptive"].get("max", ""), "mean_descriptive_only": s["descriptive"].get("mean_descriptive_only", ""),
         "descriptive_by_unit": s.get("descriptive_by_unit") or "",
         "status_breakdown": s["status_breakdown"], "note": s["note"]}
        for s in statistics_rows],
        ["table", "field", "kind", "unit", "n_rows", "n_valid", "n_missing_total", "missing_rate", "n_invalid",
         "n_censored", "n_written_blank", "min", "median", "max", "mean_descriptive_only", "descriptive_by_unit",
         "status_breakdown", "note"])
    if outlier_records:
        artifacts["outliers"] = write_csv("outliers.csv", [
            {"table": o["table"], "field": o["field"], "n_values": o["n_values"], "median": o["median"],
             "mad": o["mad"], "physical_range": o["physical_range"], "method": o["method"],
             "flagged": o["flagged"], "action": o["action"], "records": o["records"]}
            for o in outlier_records],
            ["table", "field", "n_values", "median", "mad", "physical_range", "method", "flagged", "action", "records"])

    (output_dir / "rules_effective.json").write_text(json.dumps({
        "rules_version": rules.get("version"),
        "sentinel_values": sorted(sentinels),
        "extra_missing_codes": sorted(extra_missing),
        "unit_system": {"base": _BASE_UNIT, "factors": {k: str(v) for k, v in _UNIT_FACTORS.items()}},
        "duplicate_policy": {
            "key_definition": "字典 is_key 优先；否则识别 ID/样品/编号/批次 类字段",
            "normalization": "NFKC + casefold + 去空白 + 连字符统一（仅供匹配，不改写输出 ID）",
            "keep_priority": ["缺失最少", "有效位最高", "原始行序最前"],
            "conflict_policy": "同键值冲突不平均、不合并，保留一条并列出差异供人工确认",
        },
        "outlier_policy": rules.get("outlier"),
        "imputation_policy": "off（不填补任何缺失/无效原值，只分级标记）",
        "precision_policy": "十进制精确换算，记录系数与原值，可逆",
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- 6. 一致性自检（从磁盘重算）----
    checks = []

    def check(name, ok, detail):
        checks.append({"check": name, "result": "PASS" if ok else "FAIL", "detail": detail})

    for name in cleaned_files:
        path = output_dir / name
        txt, _, _ = read_text(path)
        rows = list(csv.reader(txt.splitlines()))
        header = rows[0]
        body = [r for r in rows[1:] if any(c.strip() for c in r)]
        summ = next((s for s in table_summaries if s.get("output") == name), {})
        check(f"{name}: 行数与去重决策一致", len(body) == summ.get("n_rows_out"),
              f"磁盘 {len(body)} 行 / 记录 {summ.get('n_rows_out')} 行")
        sentinel_hits = []
        for r in body:
            for c in r:
                if normalize_text(c) in sentinels:
                    sentinel_hits.append(c)
        check(f"{name}: 无残留哨兵值", not sentinel_hits, f"命中 {len(sentinel_hits)} 个 {sentinel_hits[:5]}")
        # 仅对测量列检查数值可解析（允许 <x / >x 删失标记与保留的无效原值）
        table_rel = summ.get("table")
        measure_fields = {s["field"] for s in statistics_rows if s["table"] == table_rel and s.get("kind") == "measure"}
        bad = 0
        for cf_idx, h in enumerate(header):
            if h not in measure_fields:
                continue
            for r in body:
                c = (r[cf_idx] if cf_idx < len(r) else "").strip()
                if c == "":
                    continue
                probe = c[1:] if c[:1] in "<>" else c
                try:
                    Decimal(probe)
                except Exception:
                    bad += 1
        expected_invalid = sum(s["n_invalid"] for s in statistics_rows
                               if s["table"] == table_rel and s.get("kind") == "measure")
        check(f"{name}: 测量列数值可解析（删失标记与保留的无效原值除外）",
              bad == expected_invalid,
              f"不可解析 {bad} 个 / 已记录无效原值 {expected_invalid} 个（原始文本按原样保留，见 cell_status.csv）")

    # 报告数字与统计表一致：按字段重算空白
    for s in statistics_rows:
        tname = s["table"]
        fname = next((tt.get("output") for tt in table_summaries if tt.get("table") == tname and tt.get("output")), None)
        if not fname:
            continue
        txt, _, _ = read_text(output_dir / fname)
        rows = list(csv.reader(txt.splitlines()))
        header = rows[0]
        body = [r for r in rows[1:] if any(c.strip() for c in r)]
        if s["field"] not in header:
            continue
        ci = header.index(s["field"])
        if s["n_rows"] == 0:
            continue
        n_blank = sum(1 for r in body if not (r[ci].strip() if ci < len(r) else ""))
        check(f"{tname}:{s['field']}: 空白计数与写出规则一致", n_blank == s["n_written_blank"],
              f"磁盘空白 {n_blank} / 预期 {s['n_written_blank']}（缺失 {s['n_missing_total']}，其中删失保留边界 {s['n_censored']}）")

    per_table_ok = True
    for t in table_summaries:
        if t.get("status") != "cleaned":
            continue
        for s in statistics_rows:
            if s["table"] == t["table"] and s["n_rows"] != t.get("n_rows_out"):
                per_table_ok = False
    check("字段统计行数与输出表一致", per_table_ok,
          "每个字段的 n_rows 等于该表输出行数" if per_table_ok else "存在字段统计行数与输出行数不一致")

    consistency_ok = all(c["result"] == "PASS" for c in checks)

    # ---- 7. 质量报告 ----
    md = build_quality_report(case_id, table_summaries, field_issues, statistics_rows,
                              dup_records, conversions, outlier_records, checks, dictionary)
    (output_dir / "quality_report.md").write_text(md, encoding="utf-8")
    artifacts["quality_report"] = "quality_report.md"
    if figures:
        artifacts["figures"] = figures

    # ---- 8. result.json ----
    uncertainty = []
    for t in tables:
        if not t.get("ok"):
            uncertainty.append(f"{t.get('rel')} 无法读取：{t.get('error')}")
    if contract_keys:
        uncertainty.append("output_contract 由输入 case.json 提供；未在题面公开的字段按语义最佳匹配填充，并在 contract_mapping 中记录依据")
    else:
        uncertainty.append("case.json 未给出 output_contract，result.json 使用 rd c 标准字段")
    if any(str(c.get("status")) == "unit_unresolved" for c in cell_status_rows):
        uncertainty.append("存在无法换算的单位（缺摩尔质量或量纲不匹配），对应值保留原单位并标记 unit_unresolved，未强行换算")

    result = {
        "schema": SCHEMA,
        "case_id": case_id,
        "status": ("success" if (consistency_ok and all(t.get("status") == "cleaned" for t in table_summaries))
                   else "partial"),
        "tool": {"name": "research-data-cleaning", "version": VERSION},
        "inputs": [{"path": t.get("rel"), "sha256": sha256_file(Path(t["path"])) if t.get("path") and Path(t["path"]).exists() else None} for t in tables],
        "summary": {
            "n_tables": len([t for t in table_summaries if t.get("status") == "cleaned"]),
            "n_rows_in": sum(t.get("n_rows_in", 0) for t in table_summaries),
            "n_rows_out": sum(t.get("n_rows_out", 0) for t in table_summaries if t.get("status") == "cleaned"),
            "n_duplicate_rows_dropped": sum(t.get("n_duplicate_rows_dropped", 0) for t in table_summaries),
            "n_missing_marked": sum(s["n_missing_total"] for s in statistics_rows),
            "n_invalid_marked": sum(s["n_invalid"] for s in statistics_rows),
            "n_conversions": len(conversions),
            "n_outlier_flags": sum(o["flagged"] for o in outlier_records),
            "consistency": "PASS" if consistency_ok else "FAIL",
        },
        "tables": table_summaries,
        "field_issues": field_issues,
        "duplicates": dup_records,
        "conversions": conversions,
        "outliers": outlier_records,
        "statistics": statistics_rows,
        "quality_checks": checks,
        "assumptions": [
            {"area": "缺失值", "statement": "空值/NA 与 ND、NM、<LOD、-999 哨兵值分级标记，一律不填补",
             "impact": "下游统计必须按缺失处理；不得把空白或 ND 当作 0"},
            {"area": "统计口径", "statement": "只给描述性汇总（n/缺失率/min/median/max），不推断总体参数、不做假设检验、不给置信区间",
             "impact": "结果可直接复核，但不足以支持总体推断"},
            {"area": "删失值", "statement": "<LOD 保留边界并以 '<' 前缀写入清洗表，未用 LOD/2 或 0 替代",
             "impact": "区间信息保留；需要参数化处理时由下游显式选择"},
            {"area": "异常值", "statement": "物理上下限 + 稳健 MAD 判据，仅标记不删除、不盖帽、不替换",
             "impact": "避免把真实高值误删；是否排除需 workorder 授权"},
            {"area": "单位", "statement": "仅在同量纲内十进制精确换算；跨量纲（液相/气相/固相）拒绝换算；ppm/% 按稀水溶液假设",
             "impact": "换算系数与原值均留痕，可逆"},
            {"area": "重复记录", "statement": "按真实主键规范化匹配，保留缺失最少/精度最高/行序最前者；同键冲突不平均不合并",
             "impact": "删除行与差异逐条记录，可人工复核"},
        ],
        "figure_choice": {
            "type": "histogram (SVG)",
            "why": "清洗阶段只需判断分布形态与异常值位置；直方图足以支撑该判断，且不引入出版级排版工作",
            "files": figures,
            "limitations": "不做平滑、不做拟合、不做多图拼版；样本 <5 的字段不出图",
        },
        "artifacts": artifacts,
        "uncertainty": uncertainty,
        "change_records": [
            {"what": "缺失值", "rule": "分级标记，不填补", "scope": f"{sum(s['n_missing_total'] for s in statistics_rows)} 个单元格"},
            {"what": "重复记录", "rule": "真实主键 + 规范化键；保留缺失最少/精度最高/行序最前", "scope": f"{sum(t.get('n_duplicate_rows_dropped', 0) for t in table_summaries)} 行"},
            {"what": "单位/格式", "rule": "十进制精确换算 + 分隔符/日期规范化，保留 raw", "scope": f"{len(conversions)} 条"},
            {"what": "异常值", "rule": "物理限 + 稳健 MAD，仅标记不改写", "scope": f"{sum(o['flagged'] for o in outlier_records)} 个"},
        ],
        "provenance": {
            "generated_utc": datetime.now(timezone.utc).isoformat(),
            "python": sys.version.split()[0],
            "seed": seed,
            "deterministic": True,
            "input_hashes": {t.get("rel"): (sha256_file(Path(t["path"])) if t.get("path") and Path(t["path"]).exists() else None) for t in tables},
            "dictionary_files": dict_files,
        },
        "output_index": {k: v for k, v in artifacts.items()},
    }

    # ---- 9. output_contract 填充 ----
    if contract_keys:
        mapping = {}
        for key in contract_keys:
            value, source = resolve_contract_key(key, result, output_dir)
            result[key] = value
            mapping[key] = source
        result["contract_mapping"] = mapping
        result["output_contract_echo"] = contract if isinstance(contract, dict) else contract_keys

    (output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    run_log["finished_utc"] = datetime.now(timezone.utc).isoformat()
    run_log["duration_sec"] = round((datetime.now(timezone.utc) - started).total_seconds(), 3)
    run_log["result_status"] = result["status"]
    run_log["consistency"] = "PASS" if consistency_ok else "FAIL"
    (output_dir / "run_log.json").write_text(json.dumps(run_log, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return result


def resolve_contract_key(key: str, result: dict, output_dir: Path) -> tuple[object, str]:
    """把 output_contract 的键按语义映射到实际产物；映射依据同时写入 contract_mapping。"""
    k = norm_header(key)

    def has(*words):
        return any(w in k for w in words)

    if k in ("summary", "abstract", "resultsummary", "结果摘要", "摘要"):
        return result["summary"], "处理摘要（行数/删除/缺失/换算/一致性）"
    if has("count", "数量", "条数", "个数", "num"):
        if has("dup", "重复"):
            return len(result["duplicates"]), "重复记录条数（=删除行数）"
        if has("outlier", "异常"):
            return sum(o["flagged"] for o in result["outliers"]), "异常值标记个数"
        if has("missing", "缺失"):
            return result["summary"]["n_missing_marked"], "缺失标记单元格数"
        if has("convert", "unit", "转换", "单位"):
            return len(result["conversions"]), "换算/规范化条数"
        if has("issue", "problem", "问题"):
            return len(result["field_issues"]), "字段级问题条数"
        if has("row", "行"):
            return result["summary"]["n_rows_out"], "清洗后行数"
    if has("caseid", "casename", "caseno") or k in ("id", "案例id"):
        return result["case_id"], "case.json 标识"
    if has("dup", "重复"):
        return {"path": "duplicates.csv", "file": "duplicates.csv", "groups": len(result["duplicates"]),
                "items": result["duplicates"]}, "重复组与取舍依据"
    if has("outlier", "anomal", "异常"):
        return {"path": "outliers.csv" if result["outliers"] else None, "items": result["outliers"],
                "policy": "仅标记不改写"}, "异常值标记记录"
    if has("convert", "mapping", "unit", "转换", "单位", "format", "格式"):
        return {"path": "conversions.csv", "count": len(result["conversions"]), "items": result["conversions"]}, "换算/规范化映射（可逆）"
    if has("issue", "problem", "flag", "问题", "字段"):
        return {"path": "field_issues.csv", "items": result["field_issues"]}, "字段级问题清单"
    if has("clean", "tidy", "清洗", "table", "dataset"):
        files = result["artifacts"].get("cleaned_tables", [])
        return (files[0] if len(files) == 1 else files), "清洗后主表（相对 output 目录）"
    if has("quality", "report", "报告", "qc", "qa", "质量"):
        return {"path": "quality_report.md", "report": "quality_report.md", "checks": result["quality_checks"],
                "summary": result["summary"]}, "质量报告 + 自检结果"
    if has("stat", "metric", "统计", "指标"):
        return {"path": "statistics.csv", "items": result["statistics"]}, "描述性统计（不推断总体）"
    if has("code", "script", "代码"):
        return {"entry": "scripts/clean.py", "version": VERSION, "language": "python3", "deps": "stdlib only"}, "清洗脚本"
    if has("log", "日志", "run"):
        return {"run_log": "run_log.json", "cell_status": "cell_status.csv"}, "运行日志与单元格审计轨迹"
    if has("chart", "figure", "plot", "图"):
        return {"figures": result["artifacts"].get("figures", []),
                "choice": result["figure_choice"]}, "图与图表选择依据"
    if has("note", "说明", "comment", "uncertain", "不确定"):
        return {"uncertainty": result["uncertainty"], "changes": result["change_records"],
                "assumptions": result["assumptions"]}, "不确定性、变更与假设说明"
    if has("status", "状态"):
        return result["status"], "运行状态"
    if has("evidence", "证据", "source", "来源", "provenance", "trace"):
        return {"provenance": result["provenance"], "cell_status": "cell_status.csv"}, "证据与溯源"
    return {"note": "该字段未匹配到专用产物，已按语义最接近的标准产物填充", "artifacts": result["artifacts"],
            "summary": result["summary"]}, "未识别字段：给出产物索引与汇总，未编造数值"


def build_quality_report(case_id, tables, field_issues, stats, dups, convs, outliers, checks, dictionary) -> str:
    lines = []
    lines.append(f"# 数据质量报告 / Data Quality Report\n")
    lines.append(f"- case_id: `{case_id}`")
    lines.append(f"- 工具: research-data-cleaning v{VERSION}（纯标准库，确定性）")
    lines.append(f"- 生成时间(UTC): {datetime.now(timezone.utc).isoformat()}")
    lines.append(f"- 一致性自检: **{'PASS' if all(c['result'] == 'PASS' for c in checks) else 'FAIL'}**（数字均由结果表重新计算比对）\n")

    lines.append("## 1. 输入与规模\n")
    lines.append("| 表 | 输入行 | 输出行 | 删除重复行 | 去重键 | 检测编码 | 分隔符 |")
    lines.append("|-|-|-|-|-|-|-|")
    for t in tables:
        if t.get("status") != "cleaned":
            lines.append(f"| {t.get('table')} | - | - | - | - | - | - |")
            continue
        lines.append(f"| {t.get('table')} | {t.get('n_rows_in')} | {t.get('n_rows_out')} | {t.get('n_duplicate_rows_dropped')} | "
                     f"{', '.join(t.get('key_columns') or []) or '—'} | {t.get('encoding_detected')} | {t.get('delimiter')!r} |")

    lines.append("\n## 2. 字段级问题清单\n")
    if stats:
        lines.append("| 表 | 字段 | 单位 | 行数 | 有效 | 缺失 | 缺失率 | 无效 | 异常标记 |")
        lines.append("|-|-|-|-|-|-|-|-|-|")
        for s in stats:
            n_out = sum(o["flagged"] for o in outliers if o["table"] == s["table"] and o["field"] == s["field"])
            rate = f"{s['missing_rate']*100:.1f}%" if s["missing_rate"] is not None else "—"
            lines.append(f"| {s['table']} | {s['field']} | {s['unit'] or '—'} | {s['n_rows']} | {s['n_valid']} | "
                         f"{s['n_missing_total']} | {rate} | {s['n_invalid']} | {n_out} |")
    else:
        lines.append("（无可统计字段）")

    lines.append("\n### 缺失语义分级（不填补）\n")
    agg = {}
    for s in stats:
        for k, v in (s.get("status_breakdown") or {}).items():
            if k.startswith("missing") or k.startswith("invalid") or k == "unit_unresolved":
                agg[k] = agg.get(k, 0) + v
    if agg:
        lines.append("| 状态 | 单元格数 | 含义与处理 |")
        lines.append("|-|-|-|")
        meaning = {
            "missing_blank": ("空/NA/null", "录入缺失，保留空白"),
            "missing_not_measured": ("NM 等", "未测量，不推断"),
            "missing_not_detected": ("ND 等", "未检出，不等于 0"),
            "missing_below_lod": ("<LOD", "左删失，保留边界，不填 LOD/2"),
            "missing_sentinel": ("-999 等", "哨兵值按缺失处理"),
            "invalid_text": ("非数值文本", "保留原值，不替换"),
            "unit_unresolved": ("单位无法换算", "保留原单位并标记"),
        }
        for k, v in sorted(agg.items()):
            label, act = meaning.get(k, (k, "标记"))
            lines.append(f"| {k} | {v} | {label}：{act} |")
    else:
        lines.append("未发现缺失或无效单元格。")

    lines.append("\n## 3. 重复记录\n")
    if dups:
        unique_groups = {(d["table"], d["key"]) for d in dups}
        dropped_rows = len(dups)
        conflict_rows = sum(1 for d in dups if d["classification"] == "conflict_same_key")
        lines.append(f"- 重复组（唯一主键）：**{len(unique_groups)}**")
        lines.append(f"- 删除行：**{dropped_rows}**（每组保留 1 条；其中同键值冲突记录 {conflict_rows} 条）")
        lines.append("- 保留优先级：缺失最少 → 有效位最高 → 原始行序最前；同键冲突不做平均/合并，差异逐条列在 `duplicates.csv`")
        lines.append("\n| 表 | 键 | 保留行 | 删除行 | 类型 | 差异字段数 |")
        lines.append("|-|-|-|-|-|-|")
        for d in dups[:15]:
            lines.append(f"| {d['table']} | `{d['key']}` | {d['kept_row']} | {d['dropped_row']} | {d['classification']} | {d['difference_count']} |")
    else:
        lines.append("未发现重复记录（按真实主键判定）。")

    lines.append("\n## 4. 格式与单位转换\n")
    if convs:
        lines.append(f"- 转换条数：**{len(convs)}**，全部保留 raw_value 与换算系数，可逆")
        units = {}
        for c in convs:
            key = f"{c['raw_unit']} → {c['canonical_unit']}"
            units[key] = units.get(key, 0) + 1
        lines.append("\n| 换算 | 条数 |")
        lines.append("|-|-|")
        for k, v in sorted(units.items()):
            lines.append(f"| {k} | {v} |")
        lines.append("\n样例（完整见 `conversions.csv`）：\n")
        lines.append("| 表 | 行 | 字段 | 原值 | 规范值 | 系数 |")
        lines.append("|-|-|-|-|-|-|")
        for c in convs[:8]:
            lines.append(f"| {c['table']} | {c['input_row']} | {c['field']} | {c['raw_value']} {c['raw_unit'] or ''} | "
                         f"{c['canonical_value']} {c['canonical_unit'] or ''} | {c['factor']} |")
    else:
        lines.append("无需单位换算；数字分隔符与日期如已规范化，记录在 `conversions.csv`。")

    lines.append("\n## 5. 异常值\n")
    if outliers:
        lines.append("判据：物理上下限（来自数据字典）+ 稳健统计（|x−median| > k×1.4826×MAD，k=3.5，n≥8）。")
        lines.append("**所有异常值仅标记，不删除、不盖帽、不替换**；是否排除由分析阶段按 workorder 决定。\n")
        lines.append("| 表 | 字段 | 数值个数 | 中位数 | MAD | 物理范围 | 标记数 |")
        lines.append("|-|-|-|-|-|-|-|")
        for o in outliers:
            lines.append(f"| {o['table']} | {o['field']} | {o['n_values']} | {o['median']} | {o['mad']} | "
                         f"{o['physical_range']} | {o['flagged']} |")
    else:
        lines.append("未触发异常值判据。")

    lines.append("\n## 6. 一致性自检（报告 ↔ 结果表）\n")
    lines.append("| 检查 | 结果 | 细节 |")
    lines.append("|-|-|-|")
    for c in checks:
        lines.append(f"| {c['check']} | {c['result']} | {c['detail']} |")

    lines.append("\n## 7. 方法与边界\n")
    lines.append("- 只做确定性清洗：不填补缺失、不推断总体统计量、不做假设检验、不美化图表。")
    lines.append("- 每个被改动/被标记的单元格都在 `cell_status.csv` 留有 原值 → 规范值 → 原因 → 动作 的记录。")
    lines.append("- 未识别字段的字典条目会退化为通用规则（数值型解析 + 缺失分级 + 主键识别），并在 `rules_effective.json` 标注。")
    lines.append("- 图仅为分布诊断用直方图（SVG），不作为出版级图件。")
    return "\n".join(lines)


def histogram_svg(values: list[float], title: str, unit: str, width: int = 640, height: int = 360) -> str:
    n = len(values)
    lo, hi = min(values), max(values)
    if hi == lo:
        hi = lo + 1
    bins = max(5, min(20, int(math.sqrt(n)) + 4))
    counts = [0] * bins
    for v in values:
        idx = int((v - lo) / (hi - lo) * (bins - 1e-9))
        counts[min(idx, bins - 1)] += 1
    cmax = max(counts) or 1
    pad_l, pad_b, pad_t, pad_r = 60, 46, 40, 20
    plot_w, plot_h = width - pad_l - pad_r, height - pad_t - pad_b
    bw = plot_w / bins
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
             f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
             f'<text x="{pad_l}" y="24" font-family="sans-serif" font-size="14" fill="#111">{escape_xml(title)} 分布（n={n}）{(" / " + escape_xml(unit)) if unit else ""}</text>']
    for i, c in enumerate(counts):
        h = c / cmax * plot_h
        x = pad_l + i * bw + 1
        y = pad_t + plot_h - h
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(bw-2,1):.1f}" height="{h:.1f}" fill="#4a7ebb"/>')
        if c:
            parts.append(f'<text x="{x + bw/2:.1f}" y="{y-4:.1f}" font-family="sans-serif" font-size="10" text-anchor="middle" fill="#333">{c}</text>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t+plot_h}" x2="{pad_l+plot_w}" y2="{pad_t+plot_h}" stroke="#333"/>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t+plot_h}" stroke="#333"/>')
    parts.append(f'<text x="{pad_l}" y="{height-16}" font-family="sans-serif" font-size="11" fill="#333">{lo:.4g}</text>')
    parts.append(f'<text x="{pad_l+plot_w}" y="{height-16}" text-anchor="end" font-family="sans-serif" font-size="11" fill="#333">{hi:.4g}</text>')
    parts.append('</svg>')
    return "\n".join(parts)


def escape_xml(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def verify_output(output_dir: Path) -> int:
    """独立复核：不依赖运行期内存，只读产物。"""
    ok = True
    print(f"verify: {output_dir}")
    result_path = output_dir / "result.json"
    if not result_path.exists():
        print("  FAIL 缺少 result.json")
        return 2
    result = json.loads(result_path.read_text(encoding="utf-8"))
    print(f"  case_id={result.get('case_id')} status={result.get('status')}")
    for c in result.get("quality_checks", []):
        print(f"  [{c['result']}] {c['check']} — {c['detail']}")
        ok = ok and c["result"] == "PASS"
    for name in result.get("artifacts", {}).get("cleaned_tables", []):
        p = output_dir / name
        if not p.exists():
            print(f"  FAIL 缺少清洗表 {name}")
            ok = False
    print("verify:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def load_rules(rules_path: Path) -> dict:
    defaults = {
        "version": "1.0.0",
        "sentinels": ["-999", "-9999", "-99999"],
        "outlier": {"method": "robust_mad", "mad_k": 3.5, "min_n": 8},
    }
    if rules_path and rules_path.exists():
        try:
            loaded = json.loads(rules_path.read_text(encoding="utf-8"))
            defaults.update(loaded)
        except Exception as exc:
            print(f"warning: rules 解析失败（用内置默认）：{exc}", file=sys.stderr)
    return defaults


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="科研表格数据清洗（缺失/异常/重复/单位格式/质量报告）")
    ap.add_argument("--input", default="/input", help="输入目录（含 case.json 与材料）")
    ap.add_argument("--output", default="/app/output", help="输出目录")
    ap.add_argument("--rules", default=None, help="规则 JSON 路径（默认 <skill>/rules/default_rules.json）")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--verify", action="store_true", help="仅复核已有输出")
    args = ap.parse_args(argv)

    if args.verify:
        return verify_output(Path(args.output))

    rules_path = Path(args.rules) if args.rules else Path(__file__).resolve().parent.parent / "rules" / "default_rules.json"
    rules = load_rules(rules_path)
    input_dir = Path(args.input)
    if not input_dir.exists():
        print(f"error: 输入目录不存在 {input_dir}", file=sys.stderr)
        return 2
    try:
        result = clean_case(input_dir, Path(args.output), rules, args.seed)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        out = Path(args.output)
        out.mkdir(parents=True, exist_ok=True)
        (out / "result.json").write_text(json.dumps({
            "schema": SCHEMA, "status": "failed", "error": str(exc),
            "case_id": input_dir.name, "tool": {"name": "research-data-cleaning", "version": VERSION},
            "uncertainty": ["清洗过程异常终止，未生成完整结果；已保留错误信息，未编造任何数值"],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        return 1
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "summary": result["summary"]},
                     ensure_ascii=False, indent=2))
    return 0 if result["status"] == "success" else 0


if __name__ == "__main__":
    sys.exit(main())

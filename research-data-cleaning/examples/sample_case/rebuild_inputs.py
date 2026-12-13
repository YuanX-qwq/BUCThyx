# -*- coding: utf-8 -*-
"""重建示例输入（默认 UTF-8，便于版本管理）。

用法：
  python rebuild_inputs.py            # 只写 UTF-8 输入
  python rebuild_inputs.py --gb18030  # 额外生成 GB18030 变体，演示编码嗅探
"""
import csv
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
src = here / "input"

header = ["Sample ID", "Timepoint", "Analyte", "Value", "Unit", "Replicate", "Remark"]
rows = [
    ["S-001", "T0",  "NO3-N", "12.5",     "mg/L",   "1", ""],
    ["S-001", "T0",  "NO3-N", "12.50",    "mg/L",   "1", "重复录入"],
    ["s-001 ", "t0", "NO3-N", "12.5",     "mg l-1", "1", "大小写/空格/单位写法不一致"],
    ["S-001", "T24", "NO3-N", "",         "mg/L",   "1", ""],
    ["S-002", "T0",  "NO3-N", "-999",     "mg/L",   "2", ""],
    ["S-002", "T24", "NO3-N", "ND",       "mg/L",   "2", ""],
    ["S-003", "T0",  "NO3-N", "<0.05",    "mg/L",   "1", ""],
    ["S-003", "T24", "NO3-N", "0.048",    "mg/L",   "1", ""],
    ["S-004", "T0",  "NO3-N", "35.2",     "µg/mL",  "1", ""],
    ["S-004", "T0",  "NO3-N", "53.2",     "µg/mL",  "1", "同键冲突"],
    ["S-005", "T0",  "NO3-N", "µg/mL",    "",       "1", "单位列错位"],
    ["S-005", "T24", "NO3-N", "1,234.5",  "µg/L",   "1", "千分位+科学计数法混排"],
    ["S-006", "T0",  "NO3-N", "1.23E+03", "μg/L",   "1", ""],
    ["S-006", "T24", "NO3-N", "１２.５",   "mg/L",   "1", "全角数字"],
    ["S-007", "T0",  "NO3-N", "NA",       "mg/L",   "1", ""],
    ["S-007", "T24", "NO3-N", "9999",     "mg/L",   "1", "疑似加样失误"],
    ["S-008", "T0",  "NO3-N", "ceci n'est pas un nombre", "mg/L", "1", "无效文本"],
    ["S-008", "T24", "NO3-N", "8.4",      "mg/L",   "1", ""],
    ["S-009", "T0",  "NO3-N", "15.0",     "mg/L",   "2", ""],
    ["S-009", "T24", "NO3-N", "16.1",     "mg/L",   "2", ""],
    ["S-010", "T0",  "NO3-N", "0",        "mg/L",   "1", "真值 0，不是缺失"],
    ["S-010", "T24", "NO3-N", "0.0",      "mg/L",   "1", ""],
]

src.mkdir(parents=True, exist_ok=True)
with (src / "assay_results.csv").open("w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh, delimiter=";")
    w.writerow(header)
    w.writerows(rows)

# GB18030 变体（仅在显式指定时生成，演示编码嗅探）
if "--gb18030" in sys.argv:
    alt = here / "input_gb18030"
    alt.mkdir(parents=True, exist_ok=True)
    with (alt / "assay_results.csv").open("w", encoding="gb18030", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(header)
        w.writerows(rows)
    for name in ("dictionary.json", "workorder.md", "case.json"):
        (alt / name).write_bytes((src / name).read_bytes())
    print("gb18030 variant:", alt)

print("rebuilt:", src)

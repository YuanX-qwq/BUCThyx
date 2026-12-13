"""Run every fixture through the pipeline and print one line per fixture.

Fixtures are the stress cases of this series: iris with duplicates/missing/outliers, concrete, an SQLite
database, a GB18030 table, a table embedded in case.json, 20k rows, 5 rows, mixed units, header-only and a
zero-byte file. Paths are resolved relative to this skill so the run works on any machine that has them.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SIBLING = os.path.abspath(os.path.join(ROOT, "..", "submission-stats", "examples"))

CASES = [
    ("iris", os.path.join(SIBLING, "sample_case"), "success"),
    ("concrete", os.path.join(SIBLING, "stress", "concrete"), "success"),
    ("sqlite", os.path.join(SIBLING, "stress", "sqlite"), "success"),
    ("gb18030", os.path.join(SIBLING, "stress", "gb18030"), "success"),
    ("inline", os.path.join(SIBLING, "stress", "inline"), "success"),
    ("tiny", os.path.join(SIBLING, "stress", "tiny"), "success"),
    ("big", os.path.join(SIBLING, "stress", "big"), "success"),
    ("mixed_units", os.path.join(SIBLING, "stress", "mixed_units"), "partial"),
    ("header_only", os.path.join(SIBLING, "stress", "header_only"), "failed"),
    ("empty", os.path.join(SIBLING, "stress", "empty"), "failed"),
]


def run(py, case, src, expected, out_root):
    out = os.path.join(out_root, case)
    if os.path.exists(out):
        shutil.rmtree(out)
    proc = subprocess.run([py, os.path.join(ROOT, "pipeline.py"), "--input", src, "--output", out, "--quiet"],
                          capture_output=True, text=True)
    try:
        res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    except Exception:
        res = {"status": "missing"}
    status = res.get("status", "missing")
    stages = ",".join(f"{s['stage'][:4]}:{s['status'][:4]}" for s in res.get("stages", []))
    line = f"{case:<12} {status:<8} expected {expected:<8} exit {proc.returncode}  {stages}"
    return {"case": case, "status": status, "expected": expected, "exit": proc.returncode, "line": line,
            "ok": status == expected}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--out", default=os.path.join(ROOT, "..", "work", "selftest"))
    args = ap.parse_args()
    out_root = os.path.abspath(args.out)
    os.makedirs(out_root, exist_ok=True)
    rows = []
    for case, src, expected in CASES:
        if not os.path.isdir(src):
            rows.append({"case": case, "status": "fixture-missing", "expected": expected, "ok": False,
                         "line": f"{case:<12} fixture missing at {src}"})
            continue
        rows.append(run(args.python, case, src, expected, out_root))
    for r in rows:
        print(r["line"])
    bad = [r["case"] for r in rows if not r["ok"]]
    print(f"\n{len(rows) - len(bad)}/{len(rows)} as expected" + (f"; mismatched: {bad}" if bad else ""))
    with open(os.path.join(out_root, "selftest.json"), "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=2)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

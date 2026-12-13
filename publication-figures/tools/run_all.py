"""Run every fixture, then verify, and print one line per case."""
import json
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY = sys.executable
FIX = [
    ("iris", os.path.join(ROOT, "..", "submission-stats", "examples", "sample_case", "input")),
    ("wine", os.path.join(ROOT, "..", "submission-stats", "examples", "stress", "sqlite")),
    ("concrete", os.path.join(ROOT, "..", "submission-stats", "examples", "stress", "concrete")),
    ("corr", os.path.join(ROOT, "work", "corr", "input")),
    ("time", os.path.join(ROOT, "work", "time", "input")),
    ("big", os.path.join(ROOT, "..", "submission-stats", "examples", "stress", "big")),
    ("catonly", os.path.join(ROOT, "work", "edge", "catonly", "input")),
    ("cn", os.path.join(ROOT, "work", "edge", "cn", "input")),
    ("dup", os.path.join(ROOT, "work", "edge", "dup", "input")),
    ("inline", os.path.join(ROOT, "work", "edge", "inline", "input")),
    ("dist", os.path.join(ROOT, "work", "edge", "dist", "input")),
    ("empty", os.path.join(ROOT, "work", "edge", "empty", "input")),
]

for name, src in FIX:
    out = os.path.join(ROOT, "work", "runs", name)
    r = subprocess.run([PY, os.path.join(ROOT, "scripts", "figmake.py"), "--input", src,
                        "--output", out], capture_output=True, text=True)
    line = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr.strip()[-200:]
    try:
        res = json.loads(line)
        rr = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
        passed = sum(1 for c in rr.get("quality_checks", []) if c["status"] == "PASS")
        total = len(rr.get("quality_checks", []))
        v = subprocess.run([PY, os.path.join(ROOT, "scripts", "figmake.py"), "--verify",
                            "--output", out], capture_output=True, text=True)
        try:
            vs = json.loads(v.stdout).get("status")
        except Exception:
            vs = "?"
        print(f"{name:10s} {res['status']:8s} {res['chart']:22s} {passed}/{total}  verify={vs}")
    except Exception:
        print(f"{name:10s} PARSE-FAIL {line[:160]}")

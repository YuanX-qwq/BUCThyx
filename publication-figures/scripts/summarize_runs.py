"""Print a one-line status table for a set of run output directories."""
import json
import os
import sys

DIRS = [
    "work/iris", "work/wine", "work/concrete", "work/corr/out", "work/time/out",
    "work/big", "work/edge/catonly/out", "work/edge/cn/out", "work/edge/dup/out",
    "work/edge/empty/out", "work/edge/dist/out", "work/edge/inline/out",
]

for path in DIRS:
    rp = os.path.join(path, "result.json")
    if not os.path.exists(rp):
        print(f"{path:24s} MISSING")
        continue
    r = json.load(open(rp, encoding="utf-8"))
    checks = r.get("quality_checks", [])
    passed = sum(1 for c in checks if c.get("status") == "PASS")
    chart = r.get("chart_choice", {}).get("recommended", "-")
    failed = [c["name"] for c in checks if c.get("status") != "PASS"]
    print(f"{path:24s} {r.get('status'):8s} {chart:22s} {passed}/{len(checks)}  {','.join(failed)}")

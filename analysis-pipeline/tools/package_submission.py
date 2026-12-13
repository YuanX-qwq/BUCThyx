"""Pack the skill into a text-only submission directory and enforce the platform limits.

Only UTF-8 text travels: the platform rejects binary attachments, so the SVG/PNG of a local run stay in the
working directory and the packaged example ships input plus a written expected-summary instead.
"""
import os
import shutil
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "submission")

INCLUDE_FILES = ["SKILL.md", "README.md", "SUBMISSION.md", "GITHUB_URL.txt", "CHANGELOG.md", "pipeline.py"]
INCLUDE_DIRS = ["docs", "templates", "vendor", "examples", "tools"]
SKIP_EXT = (".pyc", ".png", ".svg", ".sqlite", ".db", ".xlsx", ".zip", ".jsonl")
SKIP_DIRS = ("__pycache__", "submission", "work", "out", "output")
LIMITS = {"files": 50, "file_bytes": 500 * 1024, "total_bytes": 2 * 1024 * 1024}


def collect():
    items = []
    for name in INCLUDE_FILES:
        p = os.path.join(ROOT, name)
        if os.path.exists(p):
            items.append(p)
    for d in INCLUDE_DIRS:
        base = os.path.join(ROOT, d)
        for root, dirs, files in os.walk(base):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
            for f in sorted(files):
                if f.endswith(SKIP_EXT):
                    continue
                items.append(os.path.join(root, f))
    return items


def is_text(path):
    try:
        with open(path, encoding="utf-8") as fh:
            fh.read()
        return True
    except UnicodeDecodeError:
        return False


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    items = collect()
    total = 0
    problems = []
    for src in items:
        rel = os.path.relpath(src, ROOT)
        dst = os.path.join(OUT, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        size = os.path.getsize(src)
        total += size
        if size > LIMITS["file_bytes"]:
            problems.append(f"{rel} is {size} bytes")
        if not is_text(src):
            problems.append(f"{rel} is not UTF-8 text")
    if len(items) > LIMITS["files"]:
        problems.append(f"{len(items)} files > {LIMITS['files']}")
    if total > LIMITS["total_bytes"]:
        problems.append(f"{total} bytes > {LIMITS['total_bytes']}")
    print(f"{len(items)} files, {total} bytes, {len(problems)} problem(s)")
    for p in problems:
        print(" -", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

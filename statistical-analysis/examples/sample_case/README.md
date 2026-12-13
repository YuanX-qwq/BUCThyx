# Sample case (synthetic, for demonstration only)

`input/iris_dirty.csv` is a synthetic, deliberately damaged table: 152 data rows of the classic
three-species Iris measurements with 2 exact duplicates, a `-999` sentinel, an `n.d.` token, two
cells carrying units or decimal commas (`3.0 cm`, `5,1`), and a `sample_id` column. It is built by
`make_demo.py` from a fixed seed. It is **not** the answer to any graded case, and `expected/`
is the output of the bundled skill on this synthetic file, kept only so a reader can see what a
complete run looks like before pointing the skill at real data.

```bash
python3 scripts/analyze.py --input examples/sample_case/input --output /tmp/demo
python3 scripts/analyze.py --verify --output /tmp/demo
```

`expected/result.json` is the full contract-shaped output for this input; `expected/report.md` is
the human report; `expected/tests.csv` and `expected/descriptives.csv` are the flat tables;
`expected/quality_report.md` lists every self-check with its numbers. Re-running the commands above
reproduces `result.json` exactly apart from the run timestamp.

## What the demo is meant to show

| Damage in the file | What the run does | Where to look |
|-|-|-|
| 2 duplicate rows | removed, counted | `report.md` §3, `change_records` |
| `-999` in one cell | read as a missing sentinel, not a value | `change_records`, `descriptive_statistics[].missing` |
| `n.d.` | read as missing | same |
| `5,1`, `3.0 cm` | normalised to numbers, unit kept in the header | `change_records` |
| blank cells | complete-case n per variable, no imputation | `descriptive_statistics[].n` |
| 3 species groups | Kruskal-Wallis per non-normal outcome, ANOVA where the assumptions hold | `tests.csv`, `report.md` §5–6 |
| extreme values | flagged, kept, plus a sensitivity re-run | `report.md` §7 |

The headline result on this file: PetalLength differs across species (one-way ANOVA
F = 2322.34, η² = 0.970 [0.963, 0.977], n = 148); SepalLength (H = 114.45, ε² = 0.770
[0.721, 0.822]), SepalWidth (H = 66.51, ε² = 0.442 [0.334, 0.557]) and PetalWidth
(H = 128.86, ε² = 0.869 [0.834, 0.891]) use the rank-based test because at least one group
departs from normality.

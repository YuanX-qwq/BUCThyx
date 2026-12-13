"""Build a synthetic, deliberately dirty 'iris-like' case for local testing.

Not a real dataset and not a formal case answer -- it exists only so the engine
can be exercised end to end on known numbers.
"""
import csv, json, os, random

random.seed(7)
rows = []
species = [("setosa", 5.01, 3.43, 1.46, 0.25),
           ("versicolor", 5.94, 2.77, 4.26, 1.33),
           ("virginica", 6.59, 2.97, 5.55, 2.03)]
i = 0
for name, sl, sw, pl, pw in species:
    for k in range(50):
        i += 1
        rows.append({
            "sample_id": f"S{i:03d}",
            "species": name,
            "SepalLength (cm)": round(random.gauss(sl, 0.35), 1),
            "SepalWidth (cm)": round(random.gauss(sw, 0.30), 1),
            "PetalLength (cm)": round(random.gauss(pl, 0.30), 1),
            "PetalWidth (cm)": round(random.gauss(pw, 0.20), 1),
        })

# injected faults
rows[3]["SepalLength (cm)"] = ""          # blank
rows[10]["SepalWidth (cm)"] = "NA"        # NA token
rows[20]["PetalLength (cm)"] = "-999"     # sentinel
rows[30]["PetalWidth (cm)"] = "n.d."      # not detected
rows[40]["SepalLength (cm)"] = "5,1"      # decimal comma
rows[50]["SepalWidth (cm)"] = "3.0 cm"    # unit inside cell
rows[60]["PetalLength (cm)"] = "<0.05"    # censored
rows.append(dict(rows[0]))                # exact duplicate
rows.append(dict(rows[1]))                # exact duplicate
rows[70]["SepalLength (cm)"] = 9.9        # impossible outlier
rows[80]["PetalWidth (cm)"] = 8.8         # impossible outlier

out = os.path.join(os.path.dirname(__file__), "input")
os.makedirs(out, exist_ok=True)
with open(os.path.join(out, "iris_dirty.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

case = {
    "case_id": "iris-dirty-demo",
    "task": ("Do sepal and petal measurements differ between iris species? Report descriptive "
             "statistics, the appropriate test after checking normality and variance homogeneity, "
             "effect sizes and 95% confidence intervals, and explain what the result means "
             "practically. Handle missing values, outliers and duplicate records explicitly."),
    "output_contract": {
        "descriptive_statistics": "n, centre, spread, quantiles and shape per variable",
        "hypothesis_tests": "test name, statistic, df, p-value and multiplicity adjustment",
        "effect_sizes": "standardised effect size with interpretation",
        "confidence_intervals": "95% interval for every key estimate",
        "interpretation": "statistical vs practical meaning, caveats, human confirmation",
        "cleaned_data": "cleaned table with a change log",
        "quality_report": "QC checks and known gaps",
    },
    "group_column": "species",
    "dictionary": {
        "SepalLength (cm)": "sepal length in cm",
        "SepalWidth (cm)": "sepal width in cm",
        "PetalLength (cm)": "petal length in cm",
        "PetalWidth (cm)": "petal width in cm",
    },
}
with open(os.path.join(out, "case.json"), "w", encoding="utf-8") as fh:
    json.dump(case, fh, ensure_ascii=False, indent=2)
print("wrote", len(rows), "rows to", out)

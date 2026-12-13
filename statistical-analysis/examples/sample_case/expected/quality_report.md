# Quality report — iris-dirty-demo

Status: **success** · 15 checks · 0 failing

| check | status | detail |
|-|-|-|
| rows_reconcile:iris_dirty | **PASS** | raw 152 = clean 150 + duplicates 2 + empty 0 |
| no_duplicate_rows:iris_dirty | **PASS** | 150 rows, 150 distinct |
| missing_accounted:iris_dirty.SepalLength (cm) | **PASS** | used 149 + missing 1 + censored 0 <= raw 152 (+duplicates) |
| missing_accounted:iris_dirty.SepalWidth (cm) | **PASS** | used 149 + missing 1 + censored 0 <= raw 152 (+duplicates) |
| missing_accounted:iris_dirty.PetalLength (cm) | **PASS** | used 148 + missing 1 + censored 1 <= raw 152 (+duplicates) |
| missing_accounted:iris_dirty.PetalWidth (cm) | **PASS** | used 149 + missing 1 + censored 0 <= raw 152 (+duplicates) |
| p_values_in_range | **PASS** | 19 p-values checked, 0 invalid |
| ci_contains_estimate | **PASS** | 3 intervals, 0 inconsistent |
| tests_have_method_n_p | **PASS** | 19 tests, 0 incomplete |
| units_declared_or_flagged | **PASS** | 0 numeric field(s) have no unit in the header: none; reported as 'not stated' rather than assumed |
| contract_keys_mapped | **PASS** | 7 contract keys, 0 resolved only to the artifact index |
| artifacts_present | **PASS** | 13 artifacts, missing: none |
| figures_valid_svg | **PASS** | 4 figures, invalid: none |
| no_imputation | **PASS** | missing, sentinel and censored cells were set to missing or kept as boundary values; no mean/median/model imputation was applied |
| seed_recorded | **PASS** | bootstrap seed = 20240101, B = 2000 |

## Row accounting

- `iris_dirty`: raw 152 → clean 150 (exact duplicates 2, key conflicts 0, empty rows 0)

## Normalisation changes

5 cell-level normalisations recorded; the first 200 per table are in `result.json`.

## Honest gaps

- None: every discovered table was read and analysed.
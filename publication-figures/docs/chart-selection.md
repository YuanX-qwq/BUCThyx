# Chart selection

The choice is a lookup on two things: **intent** (what the reader must be able to do) and **shape**
(what the columns can carry). Both are recorded in `result.json` under `chart_choice`, together with the
rejected alternatives and the reason each was rejected, so a reviewer can disagree with the decision
without having to guess it.

## Decision table

| Intent | Shape | Chart | Why | Rejected |
| --- | --- | --- | --- | --- |
| trend | time | `line_series` | Position encodes time, a connected line encodes order; rate of change is read directly. | bar (implies discrete categories, hides continuity), pie (no direction) |
| composition | categorical | `stacked_bar` | Parts share one length scale, so parts compare within and across categories. | pie (angles judged worse than lengths, fails past ~5 slices), stacked area (compounding error) |
| relationship | numeric pair | `scatter_fit` | Both axes are position; the fit and its band show trend and the uncertainty of the mean response. | line (invents an order), dual axis (the crossing point is arbitrary) |
| multivariate | many numeric | `correlation_heatmap` | Above ~6 variables a scatter matrix cannot be read at column width; a labelled matrix keeps every pair addressable. | radar (area scales with axis order), scatter matrix (panels below the minimum marker size) |
| distribution | single numeric | `histogram` | Shape, spread and skew in one frame; bin width stated so the smoothing is judgeable. | bar of the mean (hides the distribution), pie (no parts) |
| comparison | numeric by group | `box_strip` | Median/IQR plus raw points: at small n the box alone hides overlap. | mean bar (no spread), pie (continuous outcome) |
| comparison | two categorical factors | `grouped_bar` | Two factors with a numeric outcome read most accurately as grouped lengths from a shared zero. | line (no order to connect), heatmap (a 2 x k table wastes resolution) |
| counts | single categorical | `sorted_bar` | A ranking question: sort by count, horizontal bars so long labels stay readable. | pie (angles inaccurate, labels collide), word cloud (area and position arbitrary) |

## How intent is detected

`figplan.detect_intent` reads the task text for Chinese and English cues and returns one of the eight
intents. Examples of the cues: 比较 / 差异 / differ / difference / 组间 -> comparison; 相关 / 关系 /
correlat / associat -> relationship; 随时间 / 趋势 / over time / trend -> trend; 占比 / 构成 /
composition -> composition; 分布 / distribution -> distribution; 计数 / 频数 / count -> counts;
多变量 / 矩阵 / among all variables -> multivariate.

When the text names no intent, the shape decides: a numeric pair becomes relationship, many numeric
columns become multivariate, one numeric column becomes distribution, numeric by group becomes
comparison, and a table with no numeric column becomes counts.

The first numeric outcome named in the task is placed in panel (a) - readers look there first, so the
variable the case cares about must not be in panel (d).

## Shapes that force a fallback

| Situation | What happens |
| --- | --- |
| task asks for comparison but there is no categorical column | falls back to distribution (histogram) and says so in `chart_choice.why` |
| group sizes below `min_n_per_group` (3) | the group test is refused, the box is still drawn, `statistics.warnings` records it |
| more than `max_legend` (8) categories | sorted, tail grouped or faceted; recorded in `encoding.notes` |
| more than 12 numeric variables for a matrix | the first 12 by variance are kept, the rest listed in `limits` |
| no numeric column at all | counts chart; no statistics block |

## What this skill will not draw

Pie, radar, 3-D, dual axis, word cloud, scatter matrix at column width. Each is a deliberate refusal with
a written reason, not a missing feature: they are the five chart types whose failure mode is invisible in
the rendered image. `docs/limits.md` covers the cases that need a different tool entirely.

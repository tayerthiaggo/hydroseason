# How far to trust the dates

A date in the results is an estimate from monthly satellite maps. This page
explains which date to use, how exact it is, and what the checks behind it
can and cannot show.

## Dates around the dry-season low

The hydrological-years table gives three dates around the dry-season low.
The first two come from the same boundary.

- `trough_boundary_date` is the cycle boundary that the trough method places
  at the end of the dry-season low; [How years are dated](hydrological-state.md)
  explains how it is found and refined. `trough_date` repeats it only when the
  low resolves to a single month; the interval columns give its span
  otherwise.
- The **following year's `start_date`** is the month after that boundary. It
  is always `trough_boundary_date` plus one month, except for the first year
  of the record and a year that starts after a gap.
- `dry_run_end_date` is where the dry season ends: the last month of the
  boundary's low run, before water returns in `rewetting_date`. By the
  method's definition the year boundary is the end of the dry season, and
  in most years the two dates are the same month. On an ephemeral channel
  that stays dry most of the year, the search starts from the end of the
  typical low so the boundary can reach it. Where the two still differ (for
  example a cloudy or noisy year, or a slow rise out of the low), use
  `trough_boundary_date` for the dates the years are built on and
  `dry_run_end_date` for when the dry season ended. In a year with no wet
  season, `dry_run_end_date` can lie past the next boundary.
  `dry_end_status` is `interval` or `censored` (`unavailable` when the cycle
  has no boundary), never `point`. The report's timeline marks the
  trough boundary as "HY Trough" (a circle; open, as "Trough (interval)",
  when its month is not a single point) and the end of the dry season as
  "Dry Season Ends" (an open inverted triangle).

Because both dates come from one boundary, they vary across a catchment in
the same way. In the five case-study catchments a quarter of level-7
subbasins had a typical trough more than a month from their catchment's, so
read these dates for the area your question is about.

**Flat, dry lows.** On a low that sits at zero extent for months, every dry
month ties, so no single lowest month can be named. Since
`hydroseason-v0.3.0`, when the boundary is the last month of such a run and
water was seen to return, the trough label is dated by where the low ends:
its interval runs from `dry_run_end_date` to the month before the next peak
and is graded by that width (`interval` or `broad`, never `point`; a wider
span leaves the label as it was). On `analysis.hydro_years` these rows read
`trough_label_basis = "end_of_dry_run"` (other rows read `"lowest_month"`);
the CSV does not carry this column. Accuracy on such records stays modest:
in a test on records with known answers ("known truth": synthetic seasons,
and seasons injected into real records), among ephemeral records with
yearly results, the boundary
dated the end of the dry season within a month in only about one year in
four to three in ten. Most ephemeral records route to event
characterisation and get no yearly results, and a noisy dry month can end a
dry run early.

**How far to trust a single trough month.** `trough_date` appears only when
the trough status is `point`. That means one month stood out as the lowest
since the cycle's peak by more than the cycle's detectability floor, and
that month is the boundary itself. The months after the trough are not
compared. (A boundary at the end of a flat, dry low is the exception, above:
its label runs forward to the month before the next peak and is never
`point`.) So the low is distinct, but the month is not necessarily exact.
Since `hydroseason-v0.3.0`, when the lowest month is another one, for
example a cloudy month the boundary search skips, the trough's interval is
widened to cover both months and graded by its width (`interval` up to two
months apart, `broad` up to five, `unresolved` beyond). The boundary does not
move. In 0.2.x such a row read `point` for a month the label had not
singled out: about 1 in 10 `point` troughs on 59-236 km² areas and 1 in 30
on subbasins and tiles. Three November 2026 known-truth tests, each on
fresh records, used synthetic seasons and seasons
injected into real records, with today's defaults (the first tested the
identifiability gates, the other two the timing labels):

- On weak cycles (amplitude 3 to 6 times the floor), between 1 in 3 and
  just over 4 in 10 `point` troughs were more than a month from the true
  month.
- On strong, smooth seasons (10 or more times the floor), fewer than 1 in 7
  were.
- Where water recedes slowly to its low, a trough that missed was early
  eight to nine times in ten, by two to five months, whatever the
  amplitude.
- A `point` trough was not right more often than an `interval` one. On
  smooth seasons it was right less often.

On weak cycles, or where the recession is long and flat, read a single
trough month as approximate. Check it against `amplitude_to_floor_ratio`
and the interval columns.

## Scientific uncertainty and calibration semantics

hydroSeason rigorously separates four distinct uncertainty concepts and avoids conflating quality classifications with probabilistic confidence:

1. **Observation uncertainty**: Satellite surface-water measurement error, cloud/shadow gaps, sensor resolution limitations, and historical mask boundaries.
2. **Statistical sampling uncertainty**: Sampling variation across available observation years, quantified via non-parametric bootstrap confidence intervals (e.g., circular timing concentration CIs) and Wilson score intervals for discrete rates.
3. **Model structural uncertainty**: Discretization choices in harmonic order selection, circular statistics assumptions, and rule-based cycle-relative phase thresholding.
4. **Empirical threshold validation**: How the method's thresholds behave on records with known answers: synthetic records with real observation gaps, and seasons injected into real flat records. Real-record checks use 319 national DEA WOfS windows (about 15 km a side, drawn for a gap-filling study), 1,278 subbasins and grid tiles in the five case-study catchments, 40 grid tiles over the Fitzroy catchment (WA), and the case-study catchments themselves. The 0.2.0 validation also used 561 CAMELS-AUS catchments (see [Validation Stages & Denominators](methods.md#validation-stages-denominators)); these are mostly upper catchments with little surface water, so they say little about lowland channels and wetlands. These checks describe behaviour under test conditions; they do not calibrate the thresholds or give an error rate for a real area.

### Post-selection held-out skill (`seasonal_cv_skill`)

The `seasonal_cv_skill` metric measures **post-selection** cross-validation skill: the fraction of variance explained by the fitted seasonal harmonic model evaluated strictly on held-out folds after selecting the harmonic order. It quantifies how well the chosen seasonal cycle predicts unseen years, distinguishing true periodic regularities from in-sample overfitting.

### Benchmark recoverability vs real-world validation

Boundary recoverability metrics (such as leave-one-year-out within-one-month accuracy and MAE) demonstrate algorithmic recoverability on controlled benchmark data with known answers. Real-world boundary accuracy is not claimed as interchangeable with streamflow or gauge discharge without catchment-specific physical validation. Quality grades indicate methodological admissibility under explicit evidentiary thresholds, not probabilities of truth.

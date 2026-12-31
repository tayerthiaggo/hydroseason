# Usage Guide

## Start here: one call

`run_hydroseason` is the function almost everyone needs. It analyzes satellite water data — from a CSV,
a raster, or fetched directly from DEA WOfS — and writes back a self-contained HTML
report, four CSVs, and a run manifest (`<stem>_manifest.json`).

```python
from hydroseason import run_hydroseason

result = run_hydroseason(
    "monthly_extent.csv",
    output_dir="output/report",
    aoi_name="My AOI",
)

print(f"Regime: {result.analysis.regime.regime} | Route: {result.analysis.route}")
print(f"HTML report: {result.artifacts.html}")
print(f"Manifest: {result.artifacts.manifest_json}")
```

See real output first: [Fitzroy River report](examples/fitzroy-river-wa.html)
(seasonal regime) and [Lachlan River report](examples/lachlan-river-nsw.html)
(aseasonal regime).

---

## The four ways to run it

`run_hydroseason` accepts water input in four shapes. Pick the row that
matches what you already have:

| You have... | Pass it as `water_source` | Extra required |
|---|---|---|
| A monthly extent CSV or `pandas.DataFrame` | the CSV path or the DataFrame | none (core install) |
| A NetCDF/Zarr file, or an `xarray` object | the file path, or the `Dataset`/`DataArray` | `hydroseason[raster]` |
| Nothing yet — fetch it from DEA | `None`, plus `aoi=`, `start_date=`, `end_date=` | `hydroseason[stac]` |
| Any of the above, plus rainfall context | add `fetch_rainfall=True` or `rainfall_csv_path=` | `hydroseason[raster]` for SILO fetch |

### 1. From a CSV you already have

```python
result = run_hydroseason(
    "monthly_extent.csv",
    output_dir="output/report",
    aoi_name="My AOI",
)
```

Optional `invalid_pct` defaults to `0.0`, treating the CSV as an
already-screened series. An empty cell in a column that is there means that the
coverage of that month is unknown. The
[building blocks](advanced.md#extent-csv-core-install) read a missing column as
unknown too, so the same table can give other dates there.

Write dates as yyyy-mm-dd. Dates written day first (dd/mm/yyyy) can be read as
month first, which stops the run with an error about duplicate months.

If you have pixel counts, include them as `n_water`, `n_valid`, `n_invalid`
and `n_aoi` columns. hydroSeason then works out the percentages itself:
`extent_pct = 100 * n_water / n_valid`, the wet share of the pixels observed
that month, and `invalid_pct = 100 * n_invalid / n_aoi`. These replace any
percentages in the file, and a warning reports the months where a supplied
`extent_pct` disagrees, for example because it was a share of the whole AOI.
Counts also tell hydroSeason how small a change it can detect. Without them,
on a series that barely changes from month to month, that detectability floor
can fall to effectively zero, so tiny fluctuations pass as a season;
hydroSeason warns when this happens. Pass counts whenever you have them.

### 2. From rasters, NetCDF, or Zarr

Requires `pip install "hydroseason[raster]"`.

```python
result = run_hydroseason(
    "monthly_masks.nc",
    output_dir="output/local",
    water_mask_variable="water_mask",
    aoi_name="Local AOI",
)
```

The map holds `1` for water, `0` for dry, `-1` for cells without data and `-2`
for cells outside the area. True/false maps and unsigned whole numbers work as
well, and in a map of decimal numbers an empty cell (NaN) counts as without
data. Any other value, such as `255` for no data or a water fraction between 0
and 1, stops the run with an error.

### 3. Fetch DEA WOfS for an AOI

Requires `pip install "hydroseason[stac]"`.

```python
result = run_hydroseason(
    output_dir="output/fitzroy",
    aoi="fitzroy.geojson",
    aoi_name="Fitzroy River",
    start_date="2005-01-01",
    end_date="2025-12-01",
)
```

Before any monthly data is fetched, one all-time WOfS Statistics read screens
the AOI for recurrent surface water. An AOI with none raises
`HydroSeasonPreflightError` rather than returning an empty analysis; a
Statistics outage warns and continues instead of being read as "no water".
See [Preflight](preflight.md).

This resolves the fixed historical water mask and separate planning
superset described in [Advanced loading](advanced.md#dea-acquisition-internals).
Regime, hydrological-year, phase, wet-event, and low-spell logic
continues to select from `extent_pct`; no absolute-area columns are added.

### 4. Add rainfall context (optional)

Rainfall is off by default and always ancillary: it enriches the monthly CSV
and HTML report but never changes water regime, route, boundaries, phases,
wet events, or low spells.

```python
result = run_hydroseason(
    "monthly_masks.nc",
    output_dir="output/local",
    water_mask_variable="water_mask",
    aoi_name="Local AOI",
    rainfall_csv_path="monthly_rainfall.csv",
)

# Or fetch SILO rainfall automatically over the resolved water-extent years:
result = run_hydroseason(
    output_dir="output/fitzroy",
    aoi="fitzroy.geojson",
    aoi_name="Fitzroy River",
    start_date="2005-01-01",
    end_date="2025-12-01",
    fetch_rainfall=True,
)
```

`rainfall_csv_path` takes precedence over `fetch_rainfall=True`.
`result.rainfall_status` is one of `disabled`, `provided`, `fetched`,
`provided_failed`, or `fetch_failed`. A supplied/fetched load failure or
comparison failure emits a warning and is recorded on the result, but the
water-only report bundle is still written. Water loading, analysis, and
report-writing failures remain fatal.

### 5. Watch a long run

`run_hydroseason` is silent by default. `progress=True` writes five numbered
step lines to standard error and switches on a bar that ticks once per
calendar year during a DEA fetch:

```python
result = run_hydroseason(
    output_dir="output/fitzroy",
    aoi="data/fitzroy_kimberley_aoi.geojson",
    aoi_name="Fitzroy River (WA)",
    start_date="2005-01-01",
    end_date="2025-12-01",
    cache_dir="cache/fitzroy",
    progress=True,
)
```

Pass a callable instead to receive structured events — one
`hydroseason._progress.ProgressEvent` per step boundary, carrying `step`,
`total_steps`, `label`, `phase`, `detail`, and `elapsed_s` — and no bar:

```python
events = []
result = run_hydroseason(..., progress=events.append)
```

For runs long enough to outlive a notebook session, use the command line
instead; see [CLI Recipes](cli-recipes.md).

!!! note "Both DEA searches share one endpoint"
    The fetch path performs two STAC searches: the monthly `ga_ls_wo_3`
    search and the `ga_ls_wo_fq_myear_3` historical-statistics search that
    fixes the spatial denominator. `stac_url` configures both. Pass
    `statistics_stac_url` only to point them at different services.

---

## What you get back

`run_hydroseason` returns a `HydroSeasonRunResult`:

| Field | Contents |
|---|---|
| `.analysis` | `CatchmentAnalysis` — regime, route, hydrological years, events, low spells |
| `.artifacts.html` | Path to the self-contained HTML report |
| `.artifacts.monthly_csv` | Monthly timeline CSV |
| `.artifacts.hydro_years_csv` | Hydrological-year markers CSV |
| `.artifacts.wet_event_csv` | Wet inundation events CSV |
| `.artifacts.low_spells_csv` | Low-extent spells CSV |
| `.artifacts.manifest_json` | Run manifest: method fingerprint, input and output checksums, versions |
| `.preflight_result` | DEA recurrent-water screen result (`None` for CSV/raster input) |
| `.rainfall`, `.rainfall_status`, `.rainfall_comparison` | Present only when rainfall was requested |
| `.warnings` | Non-fatal issues encountered (e.g. rainfall fetch failure) |

Full CSV column dictionary: [Output files](report-columns.md).

## Which route did my catchment take?

`analyze_catchment` is the routing authority behind `run_hydroseason`. It
assesses calendar timing recurrence and the reproducibility of annual peak and
trough months per usable year. Timing is circular: for peak month `m_y` in
year `y`, it calculates

```text
theta_y = 2*pi*(m_y - 1)/12
R = |mean(exp(i*theta_y))|
```

`R` is the mean resultant length, from 0 (diffuse or cancelling timing) to 1
(the same month every year). Its 95% bootstrap interval resamples usable
annual timings. Circular IQR is retained as a descriptive spread in months;
it is not a regime cutoff. A low `R` can also arise from symmetric bimodality:
January/July preferences cancel even though timing is not uniform. The Kuiper
test complements `R` by testing the discrete 12-month uniform null.

| Regime | Decision rule | Interpretation |
|---|---|---|
| Seasonal | Peak Kuiper p < 0.05 and trough Kuiper p < 0.05, with >= 5 detectable years | Calendar recurrence of annual peak and trough timing is established. |
| Aseasonal | Recurrence not established (peak or trough Kuiper p >= 0.05, or < 5 detectable years) | Timing recurrence is not established; do not force a hydrological year. Report discrete wet events and low-extent spells. |
| Insufficient record | < 5 qualifying calendar years (>= 9 candidate-usable months each) | Do not infer lack of seasonality from inadequate data. |

The regime label and the route are related but separate. Since v0.2.0, the
route additionally requires that annual timing be *identifiable* and satisfy the
**seven-cycle annualization guard**:
- `per_year_detection` is used only for a seasonal record where at least 7 informative peak cycles and at least 7 informative trough cycles are resolved.
- If fewer than 7 cycles are resolved, dynamic annual boundaries are withheld, and the catchment routes to `event_characterisation` instead — wet events and low-extent spells are reported, but no dynamic hydrological-year boundary is published.

When only one extremum recurs, the conjunction decides against seasonality and
the reason says which test failed. A record whose trough returns to the same
month every year while flood peaks land anywhere is aseasonal with reason
`peak_uniformity_not_rejected`; the mirror case gives
`trough_uniformity_not_rejected`. The recurring extremum's test is still
reported: `peak_timing_uniformity_p` and `trough_timing_uniformity_p` are public
on `WaterRegimeAssessment`, and the full test, including each year's
equivalent-month sets and the dominant month, is on
`assessment.seasonality_test`. `mean_monthly_peak_month` and
`mean_monthly_trough_month` are `None` unless the record is seasonal.

Fewer than 30 usable annual timings (not 30 months) keeps the classification
but warns that uncertainty intervals may be wide.

Exact-zero extent is a valid dry observation, not missing data, and zero
frequency (`n_zero_months`, `zero_month_fraction`, `n_whole_zero_years`) is
reported descriptively but never used to decide detectability or route. A
whole-zero year still contributes to dry-duration and event summaries; it
contributes no peak or trough timing observation. See
[How years are dated](hydrological-state.md#diagnostic-columns) for the
per-cycle `timing_status` fields and
[Methods Reference](methods.md) for method specifications.

---

## Many AOIs: one row, one analysis

Use `run_hydroseason_many` for a DEA/STAC run over a multi-row vector layer
(GeoPackage, Shapefile, GeoJSON): one input row produces one analysis and one report.
`run_hydroseason`, by contrast, treats a multi-row AOI as one combined analysis
over the union footprint. A one-row `MultiPolygon` stays one AOI. Results
remain in input order even though the scheduler may start larger AOIs first.

```python
from hydroseason import run_hydroseason_many

batch = run_hydroseason_many(
    "catchments.gpkg",
    output_dir="results",
    cache_dir="cache",
    start_date="2000-01-01",
    end_date="2025-12-01",
    id_col="catchment_id",
    workers="auto",
)

for outcome in batch.outcomes:
    if outcome.succeeded:
        print(outcome.id, outcome.result.artifacts.html)
    else:
        print(outcome.id, outcome.error_type, outcome.error_message)
batch.raise_for_failures()
```

Each run writes `output_dir/<safe-id>/`; a shared cache writes to
`cache_dir/<safe-id>/`. `id_col` values must be nonblank and unique (including
after filename sanitisation). Without it, identifiers follow row order,
`aoi-0001`, `aoi-0002`, and so on, and the run warns: reorder or filter the
AOI file and a rerun into the same `output_dir` writes a different area's
report under an old name. A failed AOI is captured in its
`HydroSeasonAOIOutcome` and does not cancel unrelated rows; call
`batch.raise_for_failures()` after handling any successes to raise one summary
error for all failures.

### Batch memory and threads

With `workers="auto"`, hydroSeason chooses at most the available logical CPU
count but applies a default concurrency cap of 2. By default it uses 80% of
currently available RAM as the global admission budget; pass
`memory_budget_gb=` to set it explicitly. Before each
run, a conservative native-30 m peak-memory estimate is calculated from the
AOI bounding box; the box is intentionally conservative because it includes
space outside irregular geometry. An AOI estimated above the budget emits a
warning and runs alone, never alongside another batch item.

Set `workers=1` for strictly sequential execution, or an explicit positive
integer to override the default worker cap. The global memory admission gate
still applies. A native 30 m whole-catchment run is commonly about 10 GB on a
typical 8–16 GB machine, so sequential execution may be necessary. The outer
thread pool improves I/O overlap; it does not force Dask's internal pool and
does not mean 2x computational throughput.

If you run hydroSeason in your own process pool, for example with
`concurrent.futures.ProcessPoolExecutor` over many CSVs, set
`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1` and `MKL_NUM_THREADS=1` in the
environment before the workers start. Otherwise each worker's numerical
libraries can start one thread per CPU, and the pool oversubscribes the
machine.

## AOI boundary maps

When an AOI is available, hydroSeason carries compact boundary geometry into
the report and embeds Leaflet with that boundary. The report remains readable
without map tiles. At view time its basemap requests online tiles
(from Esri World Topo Map / OpenStreetMap); those requests require an
internet connection. The boundary is embedded locally, so it remains visible if
tiles fail.

`show_map="auto"` previews the boundary before acquisition only in a Jupyter
or IPython kernel. `show_map=True` requests an inline preview (and warns if it
cannot display); `show_map=False` suppresses previews. The display boundary
may be topology-preservingly simplified and rounded for compact output. It is
display-only: the analysed footprint remains the unsimplified acquisition
geometry and fixed historical water mask.

## Data quality before you trust it

Water-mask gaps, cloud/shadow contamination, and missing months can shift
wet/dry boundaries. **Strongly consider gapfilling** (e.g. [WaterMask-TSFill](https://github.com/tayerthiaggo/WaterMask-TSFill))
on raw/incomplete masks before running hydro-year detection. The robust
detector still reports an observed extremum when its month exceeds
`max_invalid_pct=20.0`% invalid coverage. For the TROUGH this still marks
that extremum `low_quality` and the annual cycle `provisional`; low-quality
trough cycles cannot anchor historical condition baselines (only complete,
confirmed cycles with dated timing can; `baseline_eligible` marks them and
`baseline_n` says how many each row is ranked against; see
[How years are dated](hydrological-state.md#annual-interpretation)). The PEAK is
judged differently: it is compared against its own calendar month's typical
invalid coverage (see `peak_quality` below), so routine wet-season cloud over
the peak no longer marks the cycle `provisional` on its own — only a peak
that is anomalous for its own month, or obscured past an absolute backstop,
does. `status_reason` and `trough_refinement_reason` say why a cycle is
partial or provisional; see
[Why a cycle is provisional](report-columns.md#why-a-cycle-is-provisional).

For review-oriented mapping where every finite observation should
contribute to the cycle search, keep the default `quality_policy="flag"` (the
main case-study build uses this mode). Months with partial invalid coverage
remain `usable_month=True`, while `invalid_pct`, `quality_state="low"`,
support, and confidence expose the uncertainty. A month with 100% invalid
coverage or no observed extent remains unusable.


---

## More detail

These sections used to be on this page.

| Topic | Now on |
|---|---|
| <span id="choosing-the-area-to-analyse"></span>What size and kind of area to analyse | [Choosing the area to analyse](choosing-area.md) |
| <span id="dates-around-the-dry-season-low"></span>Which date to use, and how exact it is | [How far to trust the dates](trusting-dates.md) |
| <span id="scientific-uncertainty-and-calibration-semantics"></span>What the uncertainty measures mean | [How far to trust the dates](trusting-dates.md#scientific-uncertainty-and-calibration-semantics): <span id="post-selection-held-out-skill-seasonal_cv_skill"></span>[held-out skill](trusting-dates.md#post-selection-held-out-skill-seasonal_cv_skill), <span id="benchmark-recoverability-vs-real-world-validation"></span>[benchmark and real-world validation](trusting-dates.md#benchmark-recoverability-vs-real-world-validation) |
| <span id="comparing-with-02x-outputs"></span>Comparing with 0.2.x outputs | [Methods Reference](methods.md#comparing-with-02x-outputs) |
| <span id="advanced-calling-the-building-blocks-directly"></span>Calling the building blocks directly | [Advanced loading](advanced.md#calling-the-building-blocks-directly): <span id="extent-csv-core-install"></span>[extent CSV](advanced.md#extent-csv-core-install), <span id="rasters-or-local-zarr"></span>[rasters or local Zarr](advanced.md#rasters-or-local-zarr), <span id="dea-wofs-via-stac"></span>[DEA WOfS via STAC](advanced.md#dea-wofs-via-stac), <span id="report-bundle"></span>[report bundle](advanced.md#report-bundle) |
| <span id="advanced-dea-acquisition-internals"></span>How the DEA download works | [Advanced loading](advanced.md#dea-acquisition-internals): <span id="canonical-mask-shape"></span>[mask shape](advanced.md#canonical-mask-shape), <span id="aoi-and-input-requirements"></span>[AOI and input requirements](advanced.md#aoi-and-input-requirements), <span id="1-fixed-historical-water-mask"></span>[fixed historical water mask](advanced.md#1-fixed-historical-water-mask), <span id="2-conservative-planning-footprint-wetplanningfootprint"></span>[planning footprint](advanced.md#2-conservative-planning-footprint-wetplanningfootprint), <span id="3-mask-cache-integrity-dual-composite-bundles"></span>[mask cache](advanced.md#3-mask-cache-integrity-dual-composite-bundles) |

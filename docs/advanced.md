# Advanced loading

Most people never need this page: `run_hydroseason` does all of it in one
call (see the [Usage Guide](guide.md)).

## Calling the building blocks directly

Skip `run_hydroseason` and call `load_extent_csv`, `analyze_catchment`, and
`generate_catchment_report` yourself. Useful when you need custom loading, or want to inspect/modify the
analysis before generating a report.

### Extent CSV (core install)

```python
from hydroseason import analyze_catchment, load_extent_csv

extent = load_extent_csv("monthly_extent.csv", date_col="date", value_col="extent_pct")
analysis = analyze_catchment(extent)
```

Without an `invalid_pct` column, `analyze_catchment` treats the coverage of
every month as unknown: no year gets more than low confidence, and dates can
differ from `run_hydroseason`, which takes such a table as already screened. If
yours is, set `extent["invalid_pct"] = 0.0` first and both give the same result.

### Rasters or local Zarr

Requires `pip install "hydroseason[raster]"`.

```python
from hydroseason import load_monthly_masks, monthly_water_extent

masks = load_monthly_masks(
    "masks_dir/", "2015-01-01", "2020-12-31",
    aoi="aoi.geojson", encoding="binary",
)
extent = monthly_water_extent(masks)
```

### DEA WOfS via STAC

Requires `pip install "hydroseason[stac]"`.

```python
from hydroseason import load_wofs_monthly_extent

extent = load_wofs_monthly_extent(
    stac_url="https://explorer.dea.ga.gov.au/stac",
    collection="ga_ls_wo_3",
    aoi="aoi.geojson",
    start_date="2005-01-01",
    end_date="2025-12-01",
    cache_dir="output/extent_cache",
    mask_cache_dir="output/wofs_cache",
)
```

### Report bundle

```python
from hydroseason import analyze_catchment, generate_catchment_report, load_extent_csv

extent = load_extent_csv("monthly_extent.csv")
analysis = analyze_catchment(extent)

paths = generate_catchment_report(
    extent,
    output_dir="output/report",
    name="fitzroy_river_wa",  # optional AOI label
    analysis=analysis,
    title="Fitzroy River (WA)",
    subtitle="Surface-water hydrological analysis",
)
```

`name` is optional and can be any AOI label (it does not need to be a
named catchment). If omitted or blank, the report uses **HydroSeason
results** and the files use the `hydroseason-results` stem.

`generate_catchment_report` also writes the run manifest
(`<stem>_manifest.json`, schema `hydroseason-run-manifest-v1`) recording the
method policy (`hydroseason-v0.3.0`) and its fingerprint, package and
dependency versions, and output checksums; `paths.manifest_json` points to it.

## DEA acquisition internals

### Canonical Mask Shape

Every raster loader converges on the same canonical values before detection sees the data (`time`/`y`/`x`, `int8`):

| Value | Meaning |
|---:|---|
| `1` | Water |
| `0` | Dry |
| `-1` | Invalid (cloud, shadow, no-data, out-of-domain code) |
| `-2` | Outside AOI |

`monthly_water_extent` summarizes a canonical cube into a monthly `extent_pct`/`invalid_pct` DataFrame. Only pixels explicitly equal to `0` or `1` count as valid observations (`n_valid`). In the default high-level DEA workflow, `n_aoi` is the fixed historical-water-mask pixel count; invalid pixels outside that mask are `-2` and do not contribute to `invalid_pct`.

### AOI and Input Requirements

`load_monthly_masks` and `load_wofs_from_stac` both require an AOI (`aoi=`, a vector path or `geopandas.GeoDataFrame`, validated by `load_aoi`). If AOI clipping or rasterization fails, the loader raises rather than processing an unclipped raster. `load_monthly_masks_zarr` assumes the Zarr cube is already canonical and AOI-clipped.

### 1. Fixed Historical Water Mask

The default high-level route is:

`user AOI acquisition boundary -> cached DEA Multi-Year Statistics -> fixed unfiltered count_wet > 0 raster -> separate planning superset -> monthly WOfS -> percentage-based analysis -> four CSVs`

hydroSeason queries or reuses exactly one pinned `ga_ls_wo_fq_myear_3` artifact. The scientific mask is exactly `(count_wet > 0) AND rasterized user AOI` on the analysis grid. It has no frequency threshold, closing, buffer, Calendar Year union, or polygon round trip. The same raster is used for every requested month.

The verified manifest pins source product/version, item IDs, lineage, and coverage start/end. The source observed at design time was unfiltered and covered 1987--2025; use the manifest's exact values as authority. If no verified cache exists in offline mode, loading still fails closed and never substitutes the full AOI. If the requested analysis window falls outside `[coverage_start, coverage_end]`, the run instead proceeds with a `HistoricalMaskCoverageWarning`; a window that extends past `coverage_end` carries a one-sentence truncation caveat, since a pixel first inundated after `coverage_end` is invisible to the mask and is not counted in `extent_pct` for the affected months.

**Refresh lifecycle.** A cached historical water mask is pinned to its build vintage: an ordinary run whose window falls entirely inside the cached coverage never touches the network, and the cached artifact is returned as-is. A run whose window overhangs the cached coverage instead probes DEA for a refresh -- a cheap metadata-only check for wider Statistics coverage -- and adopts it if one exists. Adopting a refreshed vintage changes `n_aoi` (the mask's pixel count) and therefore shifts `extent_pct` across the whole record, not only the newly-covered months; that whole-record shift is why adoption warns (`HistoricalMaskRefreshedWarning`) rather than proceeding quietly. The superseded artifact is retained under `artifacts/<digest>/` rather than deleted, so an earlier run built against it stays reproducible. Pass `refresh_historical_mask=False` to pin deliberately and always return the cached artifact unchanged. To force a rebuild of a pinned cache by hand, delete `<cache_root>/historical-water-masks/index/<request_digest>.json` and leave `artifacts/` alone -- the next run resolves a cache miss and rebuilds.

`open_wo_statistics` remains available for direct inspection:
```python
from hydroseason import open_wo_statistics

stats = open_wo_statistics(stac_url="https://explorer.dea.ga.gov.au/stac", aoi="aoi.geojson")
```

### 2. Conservative Planning Footprint (`WetPlanningFootprint`)
To limit tile reads without shrinking the scientific denominator, build a
conservative max-pooled planning footprint from the WOfS statistics:

```python
from hydroseason import acquire_wofs_cache, build_wet_planning_footprint, open_wo_statistics

stats = open_wo_statistics("aoi.geojson")
footprint = build_wet_planning_footprint(stats, requested_years=range(2005, 2026))

handle = acquire_wofs_cache(
    "https://explorer.dea.ga.gov.au/stac",
    "ga_ls_wo_3",
    "aoi.geojson",
    "2005-01-01",
    "2025-12-01",
    cache_root="output/wofs_cache",
    planning_footprint=footprint,  # performance-only read filter
)
```

!!! important "Superset guarantee"
    `WetPlanningFootprint` expands native wet pixels via max pooling. All historical-mask pixels remain inside the planning footprint.
    The exact historical raster, not this performance-only superset, determines
    `n_aoi` and `invalid_pct`.

!!! note "Full-AOI diagnostic mode"
    Pass `use_historical_water_mask=False` to `load_wofs_monthly_extent` only
    when an explicit full-AOI diagnostic/reference result is required.

### 3. Mask Cache Integrity & Dual Composite Bundles
Local cache stores record persistent metadata to prevent tamper or mismatched parameters:
- **`verify_cache_footprints`**: Validates cache footprint integrity against full AOI metadata.
- **`open_completed_mask_cache`**: Opens completed Zarr mask cache handles.
- **`open_completed_dual_extent_counts`**: Retrieves dual max-water and median-water extent count sidecars when `composite_bundle="dual_composite_v1"` is enabled.

`composite_bundle` selects the acquisition's output semantics: `"single_mask"` (the default) preserves every existing result and cache identity byte-for-byte; `"dual_composite_v1"` additionally computes dual max-water/median-water composites for downstream fragment analysis.

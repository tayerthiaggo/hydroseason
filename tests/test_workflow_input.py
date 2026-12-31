import pandas as pd
import pytest

from hydroseason import analyze_catchment, load_extent_csv
from hydroseason._preflight_monthly_input import _prepare_mask
from hydroseason._workflow_input import resolve_water_input


def _extent_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {"extent_pct": [10.0, 20.0, 30.0], "invalid_pct": [0.0, 5.0, 0.0]},
        index=pd.date_range("2020-01-01", periods=3, freq="MS"),
    )


def test_csv_and_dataframe_resolve_to_equivalent_extent(tmp_path):
    frame = _extent_frame()
    csv_path = tmp_path / "extent.csv"
    frame.rename_axis("date").reset_index().to_csv(csv_path, index=False)

    from_csv = resolve_water_input(csv_path)
    from_frame = resolve_water_input(frame)

    assert from_csv.source_kind == "extent_csv"
    assert from_frame.source_kind == "extent_dataframe"
    pd.testing.assert_frame_equal(from_csv.extent, from_frame.extent)


def test_day_first_dates_are_refused_with_the_way_out(tmp_path):
    path = tmp_path / "extent.csv"
    path.write_text(
        "date,extent_pct\n" + "".join(f"01/{month:02d}/2020,{month}\n" for month in range(1, 13)),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate months.*yyyy-mm-dd"):
        resolve_water_input(path)
    with pytest.raises(ValueError, match="duplicate month timestamps.*yyyy-mm-dd"):
        analyze_catchment(load_extent_csv(path))


def test_extent_without_invalid_pct_is_treated_as_quality_screened():
    frame = _extent_frame().drop(columns="invalid_pct")
    resolved = resolve_water_input(frame)

    assert resolved.extent["invalid_pct"].tolist() == [0.0, 0.0, 0.0]


def test_none_source_requires_dea_arguments():
    with pytest.raises(ValueError, match="aoi, start_date, and end_date"):
        resolve_water_input(None)


def test_none_source_calls_dea_loader(monkeypatch, tmp_path):
    expected = _extent_frame()
    calls = {}

    def fake_loader(
        stac_url, collection, aoi, start_date, end_date, *,
        cache_dir, statistics_stac_url, progress, progress_desc, on_warning,
    ):
        calls.update(
            stac_url=stac_url,
            collection=collection,
            aoi=aoi,
            start_date=start_date,
            end_date=end_date,
            cache_dir=cache_dir,
            statistics_stac_url=statistics_stac_url,
        )
        return expected

    monkeypatch.setattr(
        "hydroseason._workflow_input.load_wofs_monthly_extent", fake_loader
    )
    resolved = resolve_water_input(
        None,
        aoi="aoi.geojson",
        start_date="2020-01-01",
        end_date="2020-03-01",
        cache_dir=tmp_path / "cache",
    )

    assert resolved.source_kind == "dea_wofs"
    pd.testing.assert_frame_equal(resolved.extent, expected)
    assert calls["collection"] == "ga_ls_wo_3"
    assert calls["statistics_stac_url"] == calls["stac_url"]


def test_one_configured_stac_url_reaches_both_searches(monkeypatch):
    """The documented one-call workflow must not contact two different
    services. A caller who configures stac_url= has configured the whole
    run: the historical-statistics search inherits it unless a second URL
    is given explicitly."""
    calls = {}

    def fake_loader(
        stac_url, collection, aoi, start_date, end_date, *,
        cache_dir, statistics_stac_url, progress, progress_desc, on_warning,
    ):
        calls.update(stac_url=stac_url, statistics_stac_url=statistics_stac_url)
        return _extent_frame()

    monkeypatch.setattr(
        "hydroseason._workflow_input.load_wofs_monthly_extent", fake_loader
    )
    resolve_water_input(
        None,
        aoi="aoi.geojson",
        start_date="2020-01-01",
        end_date="2020-03-01",
        stac_url="https://example.test/stac",
    )

    assert calls["stac_url"] == "https://example.test/stac"
    assert calls["statistics_stac_url"] == "https://example.test/stac"


def test_supplied_historical_mask_reaches_monthly_loader_without_extra_stats_read(
    monkeypatch,
):
    marker = object()
    calls = {}

    def fake_loader(stac_url, collection, aoi, start_date, end_date, **kwargs):
        calls["historical_water_mask"] = kwargs["historical_water_mask"]
        return _extent_frame()

    monkeypatch.setattr(
        "hydroseason._workflow_input.load_wofs_monthly_extent", fake_loader
    )

    resolve_water_input(
        None,
        aoi="aoi.geojson",
        start_date="2020-01-01",
        end_date="2020-03-01",
        historical_water_mask=marker,
    )

    assert calls["historical_water_mask"] is marker


def test_explicit_statistics_stac_url_is_not_overridden(monkeypatch):
    calls = {}

    def fake_loader(
        stac_url, collection, aoi, start_date, end_date, *,
        cache_dir, statistics_stac_url, progress, progress_desc, on_warning,
    ):
        calls.update(stac_url=stac_url, statistics_stac_url=statistics_stac_url)
        return _extent_frame()

    monkeypatch.setattr(
        "hydroseason._workflow_input.load_wofs_monthly_extent", fake_loader
    )
    resolve_water_input(
        None,
        aoi="aoi.geojson",
        start_date="2020-01-01",
        end_date="2020-03-01",
        stac_url="https://monthly.test/stac",
        statistics_stac_url="https://statistics.test/stac",
    )

    assert calls["stac_url"] == "https://monthly.test/stac"
    assert calls["statistics_stac_url"] == "https://statistics.test/stac"


def test_default_statistics_endpoint_is_the_production_explorer():
    """The sandbox Explorer is a separate deployment from the production one
    users are documented against. Defaulting the statistics search to it gave
    the package two hidden endpoints."""
    from hydroseason._io_dea_stats import DEFAULT_WO_STATISTICS_STAC_URL
    from hydroseason._workflow_input import DEFAULT_STAC_URL

    assert DEFAULT_WO_STATISTICS_STAC_URL == DEFAULT_STAC_URL
    assert "sandbox" not in DEFAULT_WO_STATISTICS_STAC_URL


def _mask_array():
    xr = pytest.importorskip("xarray")
    import numpy as np

    values = np.array(
        [
            [[1, 0], [0, -2]],
            [[1, 1], [-1, -2]],
            [[0, 0], [1, -2]],
        ],
        dtype=np.int8,
    )
    return xr.DataArray(
        values,
        dims=("time", "y", "x"),
        coords={
            "time": pd.date_range("2020-01-01", periods=3, freq="MS"),
            "y": [1, 0],
            "x": [0, 1],
        },
        name="water_mask",
    )


def _netcdf_writer_engine():
    """Return an installed xarray NetCDF writer engine, skipping if there is none."""
    import importlib.util

    for engine, module in (("h5netcdf", "h5netcdf"), ("netcdf4", "netCDF4"), ("scipy", "scipy")):
        if importlib.util.find_spec(module) is not None:
            return engine
    pytest.skip("no NetCDF writer engine installed (h5netcdf, netCDF4, or scipy)")


@pytest.mark.filterwarnings("ignore:numpy.ndarray size changed.*:RuntimeWarning")
def test_dataarray_dataset_netcdf_and_zarr_match(tmp_path):
    pytest.importorskip("xarray")
    mask = _mask_array()
    dataset = mask.to_dataset(name="water_mask")
    netcdf_path = tmp_path / "masks.nc"
    zarr_path = tmp_path / "masks.zarr"
    # xarray's default writer engine order is netcdf4 then scipy, neither of
    # which this project declares; the `raster` extra ships h5netcdf instead.
    # Pick whichever writer the environment actually resolved.
    dataset.to_netcdf(netcdf_path, engine=_netcdf_writer_engine())
    dataset.to_zarr(zarr_path, mode="w")

    resolved = [
        resolve_water_input(mask),
        resolve_water_input(dataset),
        resolve_water_input(netcdf_path),
        resolve_water_input(zarr_path),
    ]

    assert [item.source_kind for item in resolved] == [
        "xarray_dataarray",
        "xarray_dataset",
        "netcdf_mask",
        "zarr_mask",
    ]
    for item in resolved[1:]:
        pd.testing.assert_frame_equal(item.extent, resolved[0].extent)


@pytest.mark.filterwarnings("ignore:numpy.ndarray size changed.*:RuntimeWarning")
def test_netcdf_fill_value_does_not_turn_outside_code_into_nan(tmp_path):
    mask = _mask_array()
    path = tmp_path / "filled.nc"
    mask.to_dataset(name="water_mask").to_netcdf(
        path, engine=_netcdf_writer_engine(), encoding={"water_mask": {"_FillValue": -2}}
    )
    pd.testing.assert_frame_equal(resolve_water_input(path).extent, resolve_water_input(mask).extent)


def test_dataset_variable_selection_is_explicit_when_ambiguous():
    xr = pytest.importorskip("xarray")
    mask = _mask_array()
    dataset = xr.Dataset({"first": mask, "second": mask})

    with pytest.raises(ValueError, match="available variables.*first.*second"):
        resolve_water_input(dataset)

    selected = resolve_water_input(dataset, water_mask_variable="second")
    assert selected.source_kind == "xarray_dataset"


def test_mask_rejects_missing_dimensions_and_unknown_codes():
    xr = pytest.importorskip("xarray")
    import numpy as np

    missing_x = xr.DataArray(
        np.zeros((2, 2), dtype=np.int8),
        dims=("time", "y"),
        coords={"time": pd.date_range("2020-01-01", periods=2, freq="MS")},
    )
    with pytest.raises(ValueError, match="time, y, and x"):
        resolve_water_input(missing_x)

    invalid = _mask_array().copy()
    invalid.values[0, 0, 0] = 9
    with pytest.raises(ValueError, match="canonical values"):
        resolve_water_input(invalid)


@pytest.mark.parametrize("dtype", ["bool", "uint8", "uint16", "float32"])
def test_a_month_without_data_is_never_water(dtype):
    """True/false and unsigned maps have no room for the code -1 that such a month gets."""
    pytest.importorskip("xarray")
    extent = resolve_water_input(_mask_array().clip(0).isel(time=[0, 2]).astype(dtype)).extent
    assert extent["n_water"].tolist() == [1, 0, 1]
    assert extent["invalid_pct"].tolist() == [0.0, 100.0, 0.0]


def test_empty_cells_of_a_float_map_are_missing():
    pytest.importorskip("xarray")
    mask = _mask_array()
    empty = mask.where(mask != -1).astype("float32")
    pd.testing.assert_frame_equal(resolve_water_input(empty).extent, resolve_water_input(mask).extent)


@pytest.mark.parametrize(
    "dtype, code",
    [("int8", -3), ("int32", 65536), ("uint8", 255), ("uint32", 2**32 - 1), ("float32", 9.0), ("float32", 0.5)],
)
def test_unknown_codes_are_rejected_in_every_number_type(dtype, code):
    pytest.importorskip("xarray")
    mask = _mask_array().astype("float64")
    mask = mask.where(mask >= 0, 0).astype(dtype)
    assert len(resolve_water_input(mask).extent) == mask.sizes["time"]
    mask.values[0, 0, 0] = code
    with pytest.raises(ValueError, match="canonical values"):
        resolve_water_input(mask)
    with pytest.raises(ValueError, match="Canonical water mask"):
        _prepare_mask(mask, start_date="2020-01-01", end_date="2020-03-01")


def test_a_store_is_counted_by_its_own_time_chunks(tmp_path, monkeypatch):
    """One month at a time, a chunk of twelve months would be unpacked twelve times."""
    xr = pytest.importorskip("xarray")
    pytest.importorskip("zarr")
    import numpy as np

    from hydroseason import _workflow_input
    from hydroseason.hydro_year import monthly_water_extent

    codes = np.random.default_rng(1).integers(-2, 2, (30, 5, 7)).astype(np.int8)
    mask = xr.DataArray(codes, dims=("time", "y", "x"), name="water_mask",
                        coords=dict(time=pd.date_range("2020-01-01", periods=30, freq="MS"), y=np.arange(5.0), x=np.arange(7.0)))
    mask.to_dataset().to_zarr(tmp_path / "w.zarr", encoding={"water_mask": {"chunks": (12, 5, 7)}})
    blocks = []

    def counted(m, time_block=1):
        blocks.append(time_block)
        return monthly_water_extent(m, time_block=time_block)

    monkeypatch.setattr(_workflow_input, "monthly_water_extent", counted)
    extent = resolve_water_input(tmp_path / "w.zarr").extent
    assert blocks == [12]
    pd.testing.assert_frame_equal(extent, monthly_water_extent(mask), check_freq=False)


def test_a_large_chunk_is_counted_twelve_months_at_a_time(monkeypatch):
    """Counting a file saved as one block all at once needs four times that block in memory."""
    xr = pytest.importorskip("xarray")
    import numpy as np

    from hydroseason import _workflow_input

    mask = xr.DataArray(np.zeros((36, 1000, 1000), np.int8), dims=("time", "y", "x"),
                        coords={"time": pd.date_range("2020-01-01", periods=36, freq="MS")}).chunk()
    blocks = []
    monkeypatch.setattr(_workflow_input, "monthly_water_extent", lambda m, time_block: blocks.append(time_block))
    resolve_water_input(mask)
    assert blocks == [12]


@pytest.mark.parametrize("chunk, side, block", [(1, 10, 12), (5, 10, 10), (1, 2000, 8), (1, 6000, 1)])
def test_short_time_chunks_are_counted_together_up_to_a_year_or_32_mb(monkeypatch, chunk, side, block):
    xr = pytest.importorskip("xarray")
    da = pytest.importorskip("dask.array")

    from hydroseason import _workflow_input

    codes = da.zeros((24, side, side), chunks=(chunk, side, side), dtype="int8")
    mask = xr.DataArray(codes, dims=("time", "y", "x"), coords={"time": pd.date_range("2020-01-01", periods=24, freq="MS")})
    blocks = []
    monkeypatch.setattr(_workflow_input, "monthly_water_extent", lambda m, time_block: blocks.append(time_block))
    resolve_water_input(mask)
    assert blocks == [block]


def test_mask_rejects_duplicate_month_timestamps():
    duplicate = _mask_array().assign_coords(
        time=["2020-01-01", "2020-01-20", "2020-03-01"]
    )
    with pytest.raises(ValueError, match="Duplicate month timestamps.*2020-01"):
        resolve_water_input(duplicate)


def test_local_date_bounds_subset_and_complete_months():
    mask = _mask_array().isel(time=[0, 2])
    resolved = resolve_water_input(
        mask, start_date="2020-01-01", end_date="2020-03-01"
    )
    assert resolved.extent.index.tolist() == list(
        pd.date_range("2020-01-01", "2020-03-01", freq="MS")
    )
    assert resolved.extent.loc["2020-02-01", "invalid_pct"] == 100.0


def test_dea_branch_forwards_progress_to_the_per_year_loader(monkeypatch):
    """load_wofs_monthly_extent already ticks a tqdm bar once per calendar
    year. resolve_water_input is the only thing standing between that bar and
    the public API."""
    calls = {}

    def fake_loader(
        stac_url, collection, aoi, start_date, end_date, *,
        cache_dir, statistics_stac_url, progress, progress_desc, on_warning,
    ):
        calls.update(progress=progress, progress_desc=progress_desc)
        return _extent_frame()

    monkeypatch.setattr(
        "hydroseason._workflow_input.load_wofs_monthly_extent", fake_loader
    )
    resolve_water_input(
        None,
        aoi="aoi.geojson",
        start_date="2020-01-01",
        end_date="2020-03-01",
        progress=True,
        progress_desc="[1/5] resolve water input",
    )

    assert calls["progress"] is True
    assert calls["progress_desc"] == "[1/5] resolve water input"


def test_progress_defaults_off_so_existing_callers_are_unchanged(monkeypatch):
    calls = {}

    def fake_loader(
        stac_url, collection, aoi, start_date, end_date, *,
        cache_dir, statistics_stac_url, progress, progress_desc, on_warning,
    ):
        calls.update(progress=progress, progress_desc=progress_desc)
        return _extent_frame()

    monkeypatch.setattr(
        "hydroseason._workflow_input.load_wofs_monthly_extent", fake_loader
    )
    resolve_water_input(
        None, aoi="aoi.geojson", start_date="2020-01-01", end_date="2020-03-01"
    )

    assert calls["progress"] is False
    assert calls["progress_desc"] is None


def test_supplied_source_accepts_progress_and_ignores_it(tmp_path):
    """A CSV read has no year loop; passing progress must not raise."""
    frame = _extent_frame()
    csv_path = tmp_path / "extent.csv"
    frame.rename_axis("date").reset_index().to_csv(csv_path, index=False)

    resolved = resolve_water_input(csv_path, progress=True)

    assert resolved.source_kind == "extent_csv"


def test_resolved_water_input_carries_loader_warnings(monkeypatch):
    """load_wofs_monthly_extent has nowhere to send a non-fatal coverage-gap
    notice today. resolve_water_input must collect whatever it reports via
    on_warning onto ResolvedWaterInput.warnings for run_hydroseason to see."""
    def fake_loader(
        stac_url, collection, aoi, start_date, end_date, *,
        cache_dir, statistics_stac_url, progress, progress_desc, on_warning,
    ):
        on_warning("probe warning")
        return _extent_frame()

    monkeypatch.setattr(
        "hydroseason._workflow_input.load_wofs_monthly_extent", fake_loader
    )
    resolved = resolve_water_input(
        None,
        aoi="aoi.geojson",
        start_date="2020-01-01",
        end_date="2020-03-01",
    )

    assert resolved.warnings == ("probe warning",)


def test_non_dea_paths_have_empty_warnings():
    resolved = resolve_water_input(_extent_frame())

    assert resolved.warnings == ()

import numpy as np
import pandas as pd
import pytest

from hydroseason._catchment import analyze_catchment
from hydroseason._report_export import (
    build_events_export,
    build_hydro_years_export,
    build_monthly_export,
    build_user_events_export,
    build_user_low_spells_export,
    build_user_monthly_export,
    safe_stem,
    write_report_csvs,
)


@pytest.fixture
def seasonal_extent():
    dates = pd.date_range("2000-01-01", periods=12 * 12, freq="MS")
    values = 20.0 + 15.0 * np.cos(2 * np.pi * (dates.month - 2) / 12)
    return pd.DataFrame({"extent_pct": values, "invalid_pct": 0.0}, index=dates)


@pytest.fixture
def aseasonal_extent():
    years = 10
    rng = np.random.default_rng(3)
    dates = pd.date_range("2010-01-01", periods=12 * years, freq="MS")
    values = np.abs(rng.normal(0.15, 0.12, 12 * years))
    return pd.DataFrame({"extent_pct": values, "invalid_pct": 0.0}, index=dates)


@pytest.fixture
def rainfall_df():
    dates = pd.date_range("2010-01-01", "2015-12-01", freq="MS")
    records = []
    for date in dates:
        records.append({"rainfall_mm": 50.0 + 20.0 * np.sin(2 * np.pi * date.month / 12)})
    return pd.DataFrame(records, index=dates)


def test_safe_stem():
    assert safe_stem("Fitzroy / Station 1 (QLD)") == "fitzroy-station-1-qld"


def test_safe_stem_gives_every_area_name_usable_files():
    names = ["CON", "console", "αβγ", "δεζ", "!!!", "x" * 300 + "1", "x" * 300 + "2"]
    stems = [safe_stem(name) for name in names]

    assert stems[:2] == ["con-area", "console"]  # Windows keeps "con" for itself
    assert all(stem.startswith("catchment-") for stem in stems[2:5])
    assert len(set(stems)) == len(stems)
    assert max(map(len, stems)) == 80
    assert [safe_stem(stem) for stem in stems] == stems


def test_a_file_held_by_another_program_is_never_half_written(tmp_path, monkeypatch):
    from hydroseason import _fsutil
    from hydroseason._report_export import _write_text_atomic

    def held(*args, **kwargs):
        raise PermissionError("held")

    target = tmp_path / "table.csv"
    target.write_text("old", encoding="utf-8")
    monkeypatch.setattr(_fsutil.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(_fsutil.os, "replace", held)
    with pytest.raises(PermissionError):
        _write_text_atomic(target, "new")
    assert target.read_text(encoding="utf-8") == "old"
    assert list(tmp_path.iterdir()) == [target]


def test_monthly_export_preserves_every_source_month(seasonal_extent):
    analysis = analyze_catchment(seasonal_extent, phase_scheme="two_phase", n_bootstrap=40)
    out = build_monthly_export(seasonal_extent, analysis=analysis)
    assert len(out) == len(seasonal_extent)
    assert out["date"].is_monotonic_increasing
    assert {
        "extent_pct",
        "invalid_pct",
        "usable_month",
        "reference_median_pct",
        "anomaly_pct",
        "condition_percentile",
        "quality_state",
        "hy_year",
        "phase",
        "is_hy_peak",
        "is_hy_trough",
        "in_wet_event",
        "wet_event_id",
        "in_low_spell",
        "low_spell_id",
        "regime",
        "route",
    } <= set(out.columns)


def test_flagged_analysis_exports_partial_quality_months_as_usable():
    dates = pd.date_range("2010-01-01", periods=24, freq="MS")
    extent = pd.DataFrame(
        {
            "extent_pct": np.linspace(1.0, 12.0, len(dates)),
            "invalid_pct": [0.0, 90.0] * (len(dates) // 2),
        },
        index=dates,
    )
    analysis = analyze_catchment(extent, quality_policy="flag")
    out = build_monthly_export(extent, analysis=analysis)

    assert out["usable_month"].all()
    assert out.loc[out["invalid_pct"] == 90.0, "quality_state"].eq("low").all()


def test_aseasonal_export_has_no_hy_or_phase_claims(aseasonal_extent):
    analysis = analyze_catchment(aseasonal_extent, phase_scheme="two_phase", n_bootstrap=40)
    monthly = build_monthly_export(aseasonal_extent, analysis=analysis)
    years = build_hydro_years_export(analysis, name="Dryland")
    assert years.empty
    assert monthly["hy_year"].isna().all()
    assert monthly["phase"].eq("unspecified").all()
    assert not monthly["is_hy_peak"].any()
    assert not monthly["is_hy_trough"].any()


def test_monthly_export_aligns_optional_rainfall_by_month(seasonal_extent, rainfall_df):
    analysis = analyze_catchment(seasonal_extent, n_bootstrap=40)
    out = build_monthly_export(seasonal_extent, analysis=analysis, rainfall=rainfall_df)
    assert {"rainfall_mm", "rain_anomaly_mm"} <= set(out.columns)
    assert out["date"].is_unique

    with pytest.raises(ValueError, match="duplicate months: .'2010-01'"):
        build_monthly_export(
            seasonal_extent, analysis=analysis, rainfall=pd.concat([rainfall_df, rainfall_df.iloc[:1]])
        )


def test_build_hydro_years_export(seasonal_extent):
    analysis = analyze_catchment(
        seasonal_extent,
        phase_scheme="two_phase",
        n_bootstrap=40,
    )
    years = build_hydro_years_export(analysis, name="Test Catchment")
    assert not years.empty
    assert "catchment" in years.columns
    assert (years["catchment"] == "Test Catchment").all()


def test_build_events_export(seasonal_extent):
    analysis = analyze_catchment(seasonal_extent, n_bootstrap=40)
    events_df, low_spells_df = build_events_export(analysis)
    assert isinstance(events_df, pd.DataFrame)
    assert isinstance(low_spells_df, pd.DataFrame)


def test_user_csv_exports_include_quality_threshold_and_event_baseline(seasonal_extent):
    analysis = analyze_catchment(seasonal_extent, phase_scheme="two_phase", n_bootstrap=40)
    monthly = build_monthly_export(seasonal_extent, analysis=analysis)
    events, low_spells = build_events_export(analysis)
    baseline = analysis.events.summary["baseline_pct"]

    user_monthly = build_user_monthly_export(monthly, analysis=analysis)
    user_events = build_user_events_export(events, baseline_extent_pct=baseline)
    user_low_spells = build_user_low_spells_export(
        low_spells, baseline_extent_pct=baseline
    )

    assert user_monthly["max_invalid_pct"].eq(analysis.max_invalid_pct).all()
    assert user_monthly["baseline_extent_pct"].eq(baseline).all()
    assert user_events["baseline_extent_pct"].eq(baseline).all()
    assert user_low_spells["baseline_extent_pct"].eq(baseline).all()


def test_write_report_csvs(tmp_path, seasonal_extent):
    analysis = analyze_catchment(seasonal_extent, phase_scheme="two_phase", n_bootstrap=40)
    monthly = build_monthly_export(seasonal_extent, analysis=analysis)
    years = build_hydro_years_export(analysis, name="Test Catchment")
    events, low_spells = build_events_export(analysis)
    paths = write_report_csvs(
        tmp_path,
        stem="test-catchment",
        monthly=monthly,
        hydro_years=years,
        events=events,
        low_spells=low_spells,
    )

    assert set(paths.keys()) == {"monthly", "hydro_years", "wet_event", "low_spells"}
    assert paths["wet_event"].name == "test-catchment_wet_event.csv"
    for p in paths.values():
        assert p.exists()


def test_write_report_csvs_raises_when_a_csv_cannot_be_replaced(tmp_path):
    # A directory in the target's place fails both the atomic replace and the direct write.
    (tmp_path / "locked_monthly.csv").mkdir()
    frame = pd.DataFrame({"a": [1]})
    with pytest.raises(OSError):
        write_report_csvs(
            tmp_path, stem="locked", monthly=frame, hydro_years=frame, events=frame, low_spells=frame
        )


def test_hydro_years_csv_carries_timing_identifiability_columns(seasonal_extent):
    from hydroseason._report_export import build_user_hydro_years_export

    analysis = analyze_catchment(seasonal_extent, phase_scheme="two_phase", n_bootstrap=40)
    user_hy = build_user_hydro_years_export(analysis.hydro_years)
    timing_columns = [
        "timing_status",
        "peak_timing_status",
        "peak_interval_start_date",
        "peak_interval_end_date",
        "trough_timing_status",
        "trough_interval_start_date",
        "trough_interval_end_date",
        "detectability_floor_pp",
        "amplitude_to_floor_ratio",
    ]
    for column in timing_columns:
        assert column in user_hy.columns
    # 0.2.0 ended at amplitude_to_floor_ratio (column 32); later columns are appended.
    assert list(user_hy.columns).index("amplitude_to_floor_ratio") == 31


def test_hydro_years_csv_explains_provisional_boundaries_and_baseline(seasonal_extent):
    from hydroseason._report_export import build_user_hydro_years_export

    analysis = analyze_catchment(seasonal_extent, phase_scheme="two_phase", n_bootstrap=40)
    internal = analysis.hydro_years.reset_index(drop=True)
    user_hy = build_user_hydro_years_export(analysis.hydro_years)

    passthrough = [
        "status_reason",
        "trough_refinement_status",
        "trough_refinement_reason",
        "baseline_eligible",
        "baseline_n",
    ]
    assert list(user_hy.columns[-len(passthrough):]) == passthrough
    for column in passthrough:
        pd.testing.assert_series_equal(
            user_hy[column], internal[column], check_names=False, check_dtype=False,
        )
    eligible = user_hy["baseline_eligible"].astype(bool)
    assert eligible.equals(
        user_hy["status"].eq("complete")
        & user_hy["boundary_status"].eq("confirmed")
        & user_hy["timing_status"].eq("point")
        & user_hy["peak_quality"].ne("anomalous")
    )


def test_hydro_years_csv_diagnostics_are_blank_for_frames_without_them():
    from hydroseason._report_export import build_user_hydro_years_export

    out = build_user_hydro_years_export(_hy_frame())

    for column in ("status_reason", "trough_refinement_reason", "baseline_n"):
        assert out[column].isna().all()


def test_public_extremum_date_is_blank_unless_timing_status_is_point():
    from hydroseason._report_export import build_user_hydro_years_export

    hydro_years = pd.DataFrame([
        {
            "hy_year": 2020, "peak_month": pd.Timestamp("2020-02-01"),
            "trough_month": pd.Timestamp("2020-09-01"),
            "peak_timing_status": "point", "trough_timing_status": "interval",
            "trough_interval_start": pd.Timestamp("2020-08-01"),
            "trough_interval_end": pd.Timestamp("2020-10-01"),
        },
        {
            "hy_year": 2021, "peak_month": pd.Timestamp("2021-02-01"),
            "trough_month": pd.Timestamp("2021-09-01"),
            "peak_timing_status": "unresolved", "trough_timing_status": "point",
        },
    ])
    out = build_user_hydro_years_export(hydro_years)
    row_2020 = out.loc[out["hy_year"] == 2020].iloc[0]
    row_2021 = out.loc[out["hy_year"] == 2021].iloc[0]

    assert row_2020["peak_date"] == pd.Timestamp("2020-02-01")
    assert pd.isna(row_2020["trough_date"])
    assert row_2020["trough_interval_start_date"] == pd.Timestamp("2020-08-01")
    assert row_2020["trough_interval_end_date"] == pd.Timestamp("2020-10-01")

    assert pd.isna(row_2021["peak_date"])
    assert row_2021["trough_date"] == pd.Timestamp("2021-09-01")


def test_monthly_and_hydro_years_user_export_fields(seasonal_extent):
    from hydroseason._report_export import build_user_hydro_years_export

    analysis = analyze_catchment(seasonal_extent, phase_scheme="two_phase", n_bootstrap=40)
    monthly = build_monthly_export(seasonal_extent, analysis=analysis)
    user_monthly = build_user_monthly_export(monthly, analysis=analysis, hydro_years=analysis.hydro_years)

    assert "confidence" in user_monthly.columns
    assert user_monthly["confidence"].dropna().isin({"high", "medium", "low"}).all()

    user_hy = build_user_hydro_years_export(analysis.hydro_years)
    assert "mid_dry_invalid_pct" in user_hy.columns
    assert user_hy["mid_dry_invalid_pct"].notna().all()
    assert (user_hy["mid_dry_invalid_pct"] == 0.0).all()
    assert "annual_condition" in user_hy.columns
    assert user_hy["annual_condition"].notna().all()


def _hy_frame():
    """Minimal dynamic-detector frame: one point, one broad, one unresolved.

    The broad row's `trough_month` deliberately differs from its
    `trough_interval_end` -- a refined operational boundary can legitimately
    sit strictly inside its own support interval (see
    test_trough_boundary_date_is_the_operational_date_not_the_window_end),
    so this fixture exercises that the two are kept genuinely independent
    rather than one silently standing in for the other.
    """
    return pd.DataFrame(
        {
            "hy_year": [2020, 2021, 2022],
            "trough_month": pd.to_datetime(["2020-10-01", "2021-08-01", "2022-09-01"]),
            "trough_interval_start": pd.to_datetime(["2020-10-01", "2021-08-01", "2022-01-01"]),
            "trough_interval_end": pd.to_datetime(["2020-10-01", "2021-11-01", "2022-12-01"]),
            "trough_timing_status": ["point", "broad", "unresolved"],
            "peak_timing_status": ["point", "point", "point"],
        }
    )


def test_trough_boundary_date_is_the_operational_date_not_the_window_end():
    """`trough_boundary_date` is the operational `trough_month`, always --
    even for a localised (interval/broad) window whose support interval
    extends past it. A refined boundary can sit strictly inside its own
    support set; the displayed uncertainty window (`trough_interval_end`)
    must not silently substitute for the actual cycle-membership date.
    """
    from hydroseason._report_export import build_user_hydro_years_export
    out = build_user_hydro_years_export(_hy_frame())
    # Point row: window start == end == trough_month.
    assert out.loc[0, "trough_boundary_date"] == pd.Timestamp("2020-10-01")
    # Broad row: trough_month (2021-08-01) differs from trough_interval_end
    # (2021-11-01); the boundary must stay at trough_month.
    assert out.loc[1, "trough_boundary_date"] == pd.Timestamp("2021-08-01")


def test_trough_boundary_date_falls_back_to_trough_month_when_unresolved():
    from hydroseason._report_export import build_user_hydro_years_export
    out = build_user_hydro_years_export(_hy_frame())
    assert out.loc[2, "trough_boundary_date"] == pd.Timestamp("2022-09-01")


def test_trough_boundary_date_is_populated_when_a_trough_was_detected():
    """Every row in `_hy_frame` has a known timing status (point/broad/
    unresolved), i.e. a trough opportunity was found -- so the boundary is
    populated on all of them. This does NOT hold for a blank cycle with no
    detected trough at all; see
    test_trough_boundary_date_is_nat_for_a_blank_cycle for that case.
    """
    from hydroseason._report_export import build_user_hydro_years_export
    out = build_user_hydro_years_export(_hy_frame())
    assert out["trough_boundary_date"].notna().all()


def test_trough_boundary_date_is_nat_for_a_blank_cycle():
    """A `_blank_cycle` row -- a hydrological year where no trough
    opportunity was found at all -- carries `trough_timing_status` as float
    NaN (not the string "unresolved") and `trough_month` as NaT. There is no
    boundary to report for it, so `trough_boundary_date` must stay NaT rather
    than inventing a value.
    """
    from hydroseason._report_export import build_user_hydro_years_export
    frame = pd.DataFrame(
        {
            "hy_year": [2004],
            "trough_month": pd.to_datetime([pd.NaT]),
            "trough_interval_start": pd.to_datetime([pd.NaT]),
            "trough_interval_end": pd.to_datetime([pd.NaT]),
            "trough_timing_status": [np.nan],
            "peak_timing_status": ["point"],
        }
    )
    out = build_user_hydro_years_export(frame)
    assert pd.isna(out.loc[0, "trough_boundary_date"])


def test_trough_date_keeps_its_point_only_meaning():
    from hydroseason._report_export import build_user_hydro_years_export
    out = build_user_hydro_years_export(_hy_frame())
    assert out.loc[0, "trough_date"] == pd.Timestamp("2020-10-01")
    assert pd.isna(out.loc[1, "trough_date"])
    assert pd.isna(out.loc[2, "trough_date"])



# --- trough refinement candidate evidence ---------------------------------


def _refinement_hy_frame():
    """One cycle per refinement outcome the export must distinguish.

    2020 applied+confirmed, 2021 challenger ran but pass 1 won (provisional),
    2022 the policy never ran (unavailable), 2023 it ran and resolved nothing
    (unresolved). `unavailable` and `unresolved` are different claims and the
    export must not collapse them.
    """
    return pd.DataFrame(
        {
            "hy_year": [2020, 2021, 2022, 2023],
            "trough_month": pd.to_datetime(
                ["2020-10-01", "2021-08-01", "2022-09-01", "2023-07-01"]
            ),
            "trough_interval_start": pd.to_datetime(
                ["2020-09-01", "2021-08-01", "2022-09-01", "2023-01-01"]
            ),
            "trough_interval_end": pd.to_datetime(
                ["2020-10-01", "2021-08-01", "2022-09-01", "2023-12-01"]
            ),
            "trough_timing_status": ["interval", "point", "point", "unresolved"],
            "peak_timing_status": ["point"] * 4,
            "pass1_trough_month": pd.to_datetime(
                ["2020-09-01", "2021-08-01", "2022-09-01", "2023-07-01"]
            ),
            "trough_challenger_month": pd.to_datetime(
                ["2020-10-01", "2021-11-01", [pd.NaT][0], [pd.NaT][0]]
            ),
            "trough_refinement_status": [
                "confirmed", "provisional", "unavailable", "unresolved",
            ],
            "trough_refinement_reason": [
                "", "low_quality_peak", "not_requested", "recovery_crosses_gap",
            ],
            "trough_refinement_applied": [True, False, False, False],
            "trough_pulse_months": [
                "2020-06-01", "", "", "",
            ],
            "trough_refinement_policy_version": [
                "trough_refinement_candidate_0_1"] * 4,
        }
    )


def test_hydro_years_export_carries_refinement_evidence_columns(seasonal_extent):
    analysis = analyze_catchment(seasonal_extent)
    out = build_hydro_years_export(analysis, name="demo")
    for column in (
        "trough_refinement_status",
        "trough_refinement_reason",
        "trough_refinement_applied",
        "trough_refinement_policy_version",
    ):
        assert column in out.columns


def test_refinement_evidence_stays_out_of_the_stable_compact_bundle():
    """The policy is a candidate, so the compact CSV contract cannot move."""
    from hydroseason._report_export import STABLE_HY_COLUMNS

    for column in (
        "trough_refinement_status",
        "trough_refinement_applied",
        "trough_challenger_month",
        "pass1_trough_month",
    ):
        assert column not in STABLE_HY_COLUMNS


def test_unavailable_and_unresolved_refinement_are_not_collapsed():
    frame = _refinement_hy_frame()
    statuses = set(frame["trough_refinement_status"])
    assert {"unavailable", "unresolved"} <= statuses
    unavailable = frame.loc[frame["trough_refinement_status"] == "unavailable"]
    unresolved = frame.loc[frame["trough_refinement_status"] == "unresolved"]
    assert unavailable["trough_refinement_reason"].iloc[0] == "not_requested"
    assert unresolved["trough_refinement_reason"].iloc[0] != "not_requested"


def test_challenger_evidence_is_retained_when_pass_one_wins():
    """A rejected challenger is evidence, not noise -- it must survive export."""
    frame = _refinement_hy_frame()
    row = frame.loc[frame["hy_year"] == 2021].iloc[0]
    assert row["trough_refinement_applied"] is False or not row["trough_refinement_applied"]
    assert pd.notna(row["trough_challenger_month"])
    assert row["trough_refinement_reason"] == "low_quality_peak"


def test_interval_status_still_blanks_the_point_only_trough_date():
    from hydroseason._report_export import build_user_hydro_years_export

    out = build_user_hydro_years_export(_refinement_hy_frame())
    assert pd.isna(out.loc[0, "trough_date"])          # interval
    assert out.loc[1, "trough_date"] == pd.Timestamp("2021-08-01")  # point
    assert pd.isna(out.loc[3, "trough_date"])          # unresolved


def test_operational_boundary_is_the_interval_end_not_the_interval_start():
    from hydroseason._report_export import build_user_hydro_years_export

    out = build_user_hydro_years_export(_refinement_hy_frame())
    assert out.loc[0, "trough_boundary_date"] == pd.Timestamp("2020-10-01")

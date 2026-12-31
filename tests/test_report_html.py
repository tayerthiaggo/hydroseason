import pandas as pd

from hydroseason._report_html import _browser_rows, _year_cards, render_report_html


def _monthly(start="2005-01-01", periods=24):
    index = pd.date_range(start, periods=periods, freq="MS")
    return pd.DataFrame(
        {
            "date": index,
            "extent_pct": 1.0,
            "invalid_pct": 0.0,
            "phase": "wet",
        }
    )


def test_report_places_optional_aoi_map_after_the_summary_region():
    """Removing the AOI context section would hide a supplied report map."""
    html = render_report_html(
        name="Test AOI",
        title="Test AOI",
        subtitle=None,
        quality_note=None,
        verdict="Seasonal",
        kpis=[{"value": "1", "label": "KPI", "detail": "detail"}],
        monthly=pd.DataFrame(),
        hydro_years=pd.DataFrame(),
        events=pd.DataFrame(),
        low_spells=pd.DataFrame(),
        timeline_figure={"data": [], "layout": {}, "config": {}},
        secondary_figure={"data": [], "layout": {}, "config": {}},
        aoi_map_html='<div id="aoi-map-report">AOI map</div>',
    )

    assert '<section id="aoi-context">' in html
    assert html.index('class="kpis"') < html.index('id="aoi-context"')
    assert html.index('id="aoi-context"') < html.index('id="timeline"')
    assert 'id="aoi-map-report"' in html


def test_report_omits_aoi_context_section_without_a_map():
    """An absent AOI context must not leave an empty report section behind."""
    html = render_report_html(
        name="Test AOI",
        title="Test AOI",
        subtitle=None,
        quality_note=None,
        verdict="Seasonal",
        kpis=[],
        monthly=pd.DataFrame(),
        hydro_years=pd.DataFrame(),
        events=pd.DataFrame(),
        low_spells=pd.DataFrame(),
        timeline_figure={"data": [], "layout": {}, "config": {}},
        secondary_figure={"data": [], "layout": {}, "config": {}},
    )

    assert 'id="aoi-context"' not in html


def test_year_cards_render_one_card_per_hydrological_year():
    monthly = _monthly()
    hydro_years = pd.DataFrame(
        [
            {
                "hy_year": 2006,
                "hy_start": pd.Timestamp("2005-11-01"),
                "hy_end": pd.Timestamp("2006-10-01"),
                "peak_month": pd.Timestamp("2006-01-01"),
                "trough_month": pd.Timestamp("2006-10-01"),
                "cycle_months": 12.0,
                "drawdown_pct": 0.68,
                "confidence": "medium",
                "status": "partial",
                "status_reason": "peak_quality_anomalous",
            }
        ]
    )

    html = _year_cards(monthly, hydro_years)

    assert html.count("<details class=") == 1
    assert "HY 2006" in html


def test_year_cards_report_years_without_resolved_boundaries():
    """A year with no start/end must still appear, not vanish silently.

    Dropping it makes the rendered card count disagree with the
    hydrological-year total reported in the summary cards.
    """
    monthly = _monthly()
    hydro_years = pd.DataFrame(
        [
            {
                "hy_year": 2006,
                "hy_start": pd.Timestamp("2005-11-01"),
                "hy_end": pd.Timestamp("2006-10-01"),
                "peak_month": pd.Timestamp("2006-01-01"),
                "trough_month": pd.Timestamp("2006-10-01"),
                "cycle_months": 12.0,
                "drawdown_pct": 0.68,
                "confidence": "medium",
                "status": "complete",
                "status_reason": "ok",
            },
            {
                "hy_year": 2005,
                "hy_start": pd.NaT,
                "hy_end": pd.NaT,
                "peak_month": pd.NaT,
                "trough_month": pd.Timestamp("2005-10-01"),
                "trough_extent_pct": 0.024872,
                "cycle_months": float("nan"),
                "drawdown_pct": float("nan"),
                "confidence": "low",
                "status": "partial",
                "status_reason": "no_previous_boundary",
            },
        ]
    )

    html = _year_cards(monthly, hydro_years)

    assert html.count("<details class=") == 2
    assert "HY 2005" in html
    assert "Cycle boundaries not resolved" in html
    assert "No preceding hydrological-year boundary" in html
    # The observed trough is still worth showing even without a full cycle.
    assert "0.02%" in html


def test_year_cards_unbounded_year_reports_unmapped_reason_verbatim():
    monthly = _monthly()
    hydro_years = pd.DataFrame(
        [
            {
                "hy_year": 2005,
                "hy_start": pd.NaT,
                "hy_end": pd.NaT,
                "confidence": "low",
                "status": "partial",
                "status_reason": "some_new_reason",
            }
        ]
    )

    html = _year_cards(monthly, hydro_years)

    assert "Some new reason" in html


def test_year_cards_flag_record_start_boundary_years_as_inferred():
    """A year starting at the record's edge renders as a normal bounded
    card, but must say its start is inferred -- a manager comparing it
    against other years needs to know its left edge is not independently
    verified.
    """
    monthly = _monthly()
    hydro_years = pd.DataFrame(
        [
            {
                "hy_year": 2005,
                "hy_start": pd.Timestamp("2005-01-01"),
                "hy_end": pd.Timestamp("2005-10-01"),
                "peak_month": pd.Timestamp("2005-03-01"),
                "trough_month": pd.Timestamp("2005-10-01"),
                "cycle_months": 10.0,
                "drawdown_pct": 0.0945,
                "confidence": "medium",
                "status": "partial",
                "status_reason": "record_start_boundary",
            }
        ]
    )

    html = _year_cards(monthly, hydro_years)

    assert html.count("<details class=") == 1
    assert "HY 2005" in html
    assert "year-card-unbounded" not in html
    assert "inferred from the record" in html.lower()


def test_year_cards_explain_insufficient_cycle_coverage_on_bounded_card():
    """A too-short opening cycle (e.g. only 3 months of data before the first
    trough) now gets non-null hy_start/hy_end, so it takes the bounded-card
    path instead of _unbounded_year_card. It must not silently lose its
    explanatory text just because it has real dates -- the card shows a LOW
    confidence badge and N/A metrics, and a manager needs to know why.
    """
    monthly = _monthly()
    hydro_years = pd.DataFrame(
        [
            {
                "hy_year": 2005,
                "hy_start": pd.Timestamp("2005-08-01"),
                "hy_end": pd.Timestamp("2005-10-01"),
                "peak_month": pd.NaT,
                "trough_month": pd.Timestamp("2005-10-01"),
                "cycle_months": float("nan"),
                "drawdown_pct": float("nan"),
                "confidence": "low",
                "status": "partial",
                "status_reason": "insufficient_cycle_coverage",
            }
        ]
    )

    html = _year_cards(monthly, hydro_years)

    assert html.count("<details class=") == 1
    assert "HY 2005" in html
    assert "year-card-unbounded" not in html
    assert "enough usable months" in html.lower()


def test_year_cards_show_interval_range_instead_of_a_fabricated_exact_date():
    monthly = _monthly()
    hydro_years = pd.DataFrame(
        [
            {
                "hy_year": 2006,
                "hy_start": pd.Timestamp("2005-11-01"),
                "hy_end": pd.Timestamp("2006-10-01"),
                "peak_month": pd.Timestamp("2006-01-01"),
                "trough_month": pd.Timestamp("2006-09-01"),
                "cycle_months": 12.0,
                "drawdown_pct": 0.68,
                "confidence": "low",
                "status": "partial",
                "status_reason": "unresolved_timing",
                "peak_timing_status": "point",
                "trough_timing_status": "interval",
                "trough_interval_start": pd.Timestamp("2006-08-01"),
                "trough_interval_end": pd.Timestamp("2006-10-01"),
            }
        ]
    )

    html = _year_cards(monthly, hydro_years)

    assert "August 2006 – October 2006" in html
    assert "Trough (interval)" in html
    assert "September 2006</span>" not in html


def test_year_cards_show_broad_trough_as_a_bounded_range_not_unresolved():
    monthly = _monthly()
    hydro_years = pd.DataFrame(
        [
            {
                "hy_year": 2006,
                "hy_start": pd.Timestamp("2005-11-01"),
                "hy_end": pd.Timestamp("2006-10-01"),
                "peak_month": pd.Timestamp("2006-01-01"),
                "trough_month": pd.Timestamp("2006-09-01"),
                "cycle_months": 12.0,
                "drawdown_pct": 0.68,
                "confidence": "low",
                "status": "partial",
                "status_reason": "unresolved_timing",
                "peak_timing_status": "point",
                "trough_timing_status": "broad",
                "trough_interval_start": pd.Timestamp("2006-07-01"),
                "trough_interval_end": pd.Timestamp("2006-10-01"),
            }
        ]
    )

    html = _year_cards(monthly, hydro_years)

    assert "July 2006 – October 2006" in html
    assert "Trough (broad)" in html
    assert "Unresolved" not in html


def test_year_cards_report_unresolved_timing_explicitly():
    monthly = _monthly()
    hydro_years = pd.DataFrame(
        [
            {
                "hy_year": 2006,
                "hy_start": pd.Timestamp("2005-11-01"),
                "hy_end": pd.Timestamp("2006-10-01"),
                "peak_month": pd.Timestamp("2006-01-01"),
                "trough_month": pd.Timestamp("2006-09-01"),
                "cycle_months": 12.0,
                "drawdown_pct": 0.68,
                "confidence": "low",
                "status": "partial",
                "status_reason": "unresolved_timing",
                "peak_timing_status": "unresolved",
                "trough_timing_status": "point",
            }
        ]
    )

    html = _year_cards(monthly, hydro_years)

    assert "Unresolved" in html


def test_year_cards_point_timing_status_shows_exact_date_as_before():
    monthly = _monthly()
    hydro_years = pd.DataFrame(
        [
            {
                "hy_year": 2006,
                "hy_start": pd.Timestamp("2005-11-01"),
                "hy_end": pd.Timestamp("2006-10-01"),
                "peak_month": pd.Timestamp("2006-01-01"),
                "trough_month": pd.Timestamp("2006-10-01"),
                "cycle_months": 12.0,
                "drawdown_pct": 0.68,
                "confidence": "high",
                "status": "complete",
                "status_reason": "ok",
                "peak_timing_status": "point",
                "trough_timing_status": "point",
            }
        ]
    )

    html = _year_cards(monthly, hydro_years)

    assert "January 2006</span>" in html
    assert "October 2006</span>" in html
    assert "(interval)" not in html
    assert "(unresolved)" not in html


def test_year_cards_render_confidence_title_in_note_and_drawdown_stat():
    monthly = _monthly()
    hydro_years = pd.DataFrame(
        [
            {
                "hy_year": 2025,
                "hy_start": pd.Timestamp("2024-10-01"),
                "hy_end": pd.Timestamp("2025-12-01"),
                "peak_month": pd.Timestamp("2025-02-01"),
                "trough_month": pd.Timestamp("2025-12-01"),
                "cycle_months": 15.0,
                "drawdown_pct": 0.32559,
                "amplitude_pct": 0.45,
                "annual_condition": "typical_or_mixed",
                "confidence": "medium",
                "status": "partial",
                "status_reason": "boundary_provisional",
            }
        ]
    )

    html = _year_cards(monthly, hydro_years)

    # The annual condition label was dropped from the year cards: it is a
    # separate condition-model verdict, not a property of the cycle's
    # timing, and it crowded the stats row it shared with cycle length,
    # amplitude and drawdown.
    assert "Condition:" not in html
    assert "Typical / Mixed" not in html
    assert "Medium confidence: Boundary is provisional and was not confirmed." in html
    assert "Cycle: <strong>15.0 mos</strong>" in html
    assert "Amplitude: <strong>0.45%</strong>" in html
    assert "Drawdown" not in html
    assert "MEDIUM CONFIDENCE" in html


def test_year_cards_render_interval_months_in_key_events():
    monthly = pd.DataFrame(
        {
            "date": pd.date_range("2020-01-01", "2020-12-01", freq="MS"),
            "extent_pct": 1.0,
            "invalid_pct": 0.0,
            "phase": "receding",
        }
    )
    hydro_years = pd.DataFrame(
        [
            {
                "hy_year": 2020,
                "hy_start": pd.Timestamp("2020-01-01"),
                "hy_end": pd.Timestamp("2020-12-01"),
                "peak_month": pd.Timestamp("2020-02-01"),
                "peak_timing_status": "interval",
                "peak_interval_start": pd.Timestamp("2020-01-01"),
                "peak_interval_end": pd.Timestamp("2020-03-01"),
                "temporal_mid_dry_month": pd.Timestamp("2020-06-01"),
                "trough_month": pd.Timestamp("2020-10-01"),
                "trough_timing_status": "interval",
                "trough_interval_start": pd.Timestamp("2020-09-01"),
                "trough_interval_end": pd.Timestamp("2020-11-01"),
                "confidence": "high",
                "status": "complete",
                "status_reason": "ok",
            }
        ]
    )

    html = _year_cards(monthly, hydro_years)

    # Peak: Feb is Wet Peak (interval), Jan and Mar are Wet Interval
    assert '<span class="cell-marker marker-wet">Wet Peak (interval)</span>' in html
    assert '<span class="cell-marker marker-wet-interval">Wet Interval</span>' in html

    # Mid dry: Jun is Mid Dry
    assert '<span class="cell-marker marker-mid">Mid Dry</span>' in html

    # Trough: Oct is Trough (interval), Sep and Nov are Trough Interval
    assert '<span class="cell-marker marker-dry">Trough (interval)</span>' in html
    assert '<span class="cell-marker marker-dry-interval">Trough Interval</span>' in html




def test_report_legend_toggles_event_and_low_spell_shading():
    """The timeline's wet-event and low-spell legend entries must hide their shading."""
    from hydroseason._report_plotly import EVENT_SHADE_COLORS

    html = render_report_html(
        name="Test events",
        title="Test events",
        subtitle=None,
        quality_note=None,
        verdict="Aseasonal",
        kpis=[{"value": "1", "label": "KPI", "detail": "detail"}],
        monthly=pd.DataFrame(),
        hydro_years=pd.DataFrame(),
        events=pd.DataFrame(),
        low_spells=pd.DataFrame(),
        timeline_figure={"data": [], "layout": {}, "config": {}},
        secondary_figure={"data": [], "layout": {}, "config": {}},
    )

    assert "const eventShading = trace.meta.event_shading;" in html
    assert "if (timingInterval || eventShading) {" in html
    # Shape names are "<kind>:<key>"; the handler matches that prefix.
    assert ': eventShading + ":";' in html
    assert set(EVENT_SHADE_COLORS) == {"event", "low_spell"}


def test_browser_rows_flag_months_inside_events_and_low_spells():
    month = pd.Timestamp
    events = pd.DataFrame({"start": [month("2005-02-01"), month("2005-06-01")], "end": [month("2005-03-01"), pd.NaT]})
    low_spells = pd.DataFrame({"start": [month("2005-05-01")], "end": [month("2005-05-01")]})
    rows = _browser_rows(_monthly(periods=6), events, low_spells)
    assert [row["wet_event"] for row in rows] == ["No", "Yes", "Yes", "No", "No", "No"]
    assert [row["low_extent_spell"] for row in rows] == ["No", "No", "No", "No", "Yes", "No"]
    assert rows[0]["display_date"] == "Jan 2005" and rows[0]["year"] == 2005

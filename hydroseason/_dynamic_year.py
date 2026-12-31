from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from ._boundary import (
    BoundarySelection,
    RobustBoundaryConfig,
    month_of_year_invalid_climatology,
    peak_quality_verdict,
    robust_scale,
    select_boundary_sequence,
    select_cycle_peak,
    select_window_minimum,
)
from ._dry_run import DryRun, find_dry_run
from ._phase_scheme import (
    PHASE_SCHEME_UNSET,
    PhaseScheme,
    UnsetPhaseScheme,
    resolve_phase_scheme,
)
from ._recurrence_identifiability import RecurrencePolicy
from ._scientific_defaults import TIMING_IDENTIFIABILITY_DEFAULTS
from ._seasonality import SeasonalPatternResult, classify_seasonal_pattern
from ._state_input import QualityPolicy, prepare_monthly_extent
from ._timing_identifiability import (
    PixelSupportStatus,
    TimingIdentifiabilityThresholds,
    TimingStatus,
    WindowTimingEvidence,
    _window_status,
    assess_window_timing,
)
from ._trough_refinement import (
    PeakBoundary,
    TroughRefinementPolicy,
    TroughRefinementResult,
    refine_trough_span,
)
from ._trough_refinement_defaults import TROUGH_REFINEMENT_POLICY

_TIMING_STATUS_RANK: dict[TimingStatus, int] = {
    "unresolved": 0,
    "broad": 1,
    "interval": 2,
    "point": 3,
}

# Default adaptive geometry.  These are the shipped values and the defaults for
# the matching ``DynamicHydroYearConfig`` fields.  They are inherited from the
# first dynamic-year implementation and have not been selected against truth.
_ADAPTIVE_TROUGH_SEARCH_RADIUS_MONTHS = 5
_ADAPTIVE_MIN_USABLE_MONTHS_PER_CYCLE = 6

# Fidelity band of the boundary sequence: 0.0 keeps only candidates equal to their year's minimum value.
RAW_MINIMUM_REL_TOLERANCE = 0.0


class _UnsetAdaptiveMinUsableMonths:
    """Sentinel distinguishing "not supplied" from an explicit equal value.

    A literal default of ``_ADAPTIVE_MIN_USABLE_MONTHS_PER_CYCLE`` would be
    indistinguishable from a caller who explicitly passed that exact value,
    so ``__post_init__`` could not tell whether to derive a fallback for a
    below-6 ``min_usable_months_per_cycle`` or to apply strict validation.
    Mirrors ``UnsetPhaseScheme``/``PHASE_SCHEME_UNSET`` in ``_phase_scheme.py``.
    """


_ADAPTIVE_MIN_USABLE_MONTHS_UNSET = _UnsetAdaptiveMinUsableMonths()

# The outside-window audit span never widens the search.  It reaches at most
# the radius the adaptive retry can already use, so a diagnostic can never name
# a month the shipped detector was structurally incapable of selecting.
_DIAGNOSTIC_AUDIT_RADIUS_MONTHS = 5


@dataclass(frozen=True)
class DynamicHydroYearConfig:
    """Search settings for :func:`detect_dynamic_hydrological_years`.

    ``expected_trough_month`` (1-12) centres each year's trough search; it is
    not a fixed year boundary. ``trough_search_radius_months`` sets how far the
    search reaches either side of it, widened up to
    ``adaptive_trough_search_radius_months`` on an adaptive retry.
    ``max_invalid_pct``, ``allow_unknown_quality`` and ``quality_policy`` set
    which months count as usable; ``min_baseline_cycles``, ``low_percentile``
    and ``high_percentile`` set the annual condition baseline;
    ``phase_scheme`` selects the monthly phase labels.
    """

    expected_trough_month: int
    expected_peak_month: int | None = None
    trough_search_radius_months: int = 3
    max_invalid_pct: float = 20.0
    allow_unknown_quality: bool = False
    quality_policy: QualityPolicy = "flag"
    min_usable_months_per_cycle: int = 8
    adaptive_trough_search_radius_months: int = _ADAPTIVE_TROUGH_SEARCH_RADIUS_MONTHS
    adaptive_min_usable_months_per_cycle: int | _UnsetAdaptiveMinUsableMonths = (
        _ADAPTIVE_MIN_USABLE_MONTHS_UNSET
    )
    min_usable_trough_candidates: int = 2
    min_baseline_cycles: int = 5
    low_percentile: float = 20.0
    high_percentile: float = 80.0
    measurement_tolerance_pct: float = 0.0
    timing_identifiability_thresholds: TimingIdentifiabilityThresholds = (
        TIMING_IDENTIFIABILITY_DEFAULTS
    )
    recurrence_policy: RecurrencePolicy | None = None
    detector: Literal["robust_extrema"] = "robust_extrema"
    phase_scheme: PhaseScheme | UnsetPhaseScheme = PHASE_SCHEME_UNSET

    def __post_init__(self) -> None:
        canonical = resolve_phase_scheme(phase_scheme=self.phase_scheme)
        object.__setattr__(self, "phase_scheme", canonical)

        if self.expected_trough_month not in range(1, 13):
            raise ValueError("expected_trough_month must be in 1..12.")
        if self.expected_peak_month is not None and self.expected_peak_month not in range(1, 13):
            raise ValueError("expected_peak_month must be in 1..12.")
        if not 0 <= self.trough_search_radius_months <= 5:
            raise ValueError("trough_search_radius_months must be in 0..5.")
        if not 0 <= self.adaptive_trough_search_radius_months <= 5:
            raise ValueError("adaptive_trough_search_radius_months must be in 0..5.")
        if self.adaptive_trough_search_radius_months < self.trough_search_radius_months:
            raise ValueError(
                "adaptive_trough_search_radius_months must not be smaller than "
                "trough_search_radius_months; the retry never narrows the search."
            )
        if self.adaptive_min_usable_months_per_cycle is _ADAPTIVE_MIN_USABLE_MONTHS_UNSET:
            object.__setattr__(
                self,
                "adaptive_min_usable_months_per_cycle",
                min(_ADAPTIVE_MIN_USABLE_MONTHS_PER_CYCLE, self.min_usable_months_per_cycle),
            )
        elif not 1 <= self.adaptive_min_usable_months_per_cycle <= self.min_usable_months_per_cycle:
            raise ValueError(
                "adaptive_min_usable_months_per_cycle must be in "
                "1..min_usable_months_per_cycle; the relaxation never tightens the base."
            )
        if not 0 <= self.max_invalid_pct <= 100:
            raise ValueError("max_invalid_pct must be between 0 and 100.")
        if self.quality_policy not in {"exclude", "flag"}:
            raise ValueError("quality_policy must be 'exclude' or 'flag'.")
        if not 0 <= self.low_percentile < self.high_percentile <= 100:
            raise ValueError("condition percentiles must satisfy 0 <= low < high <= 100.")
        if self.measurement_tolerance_pct < 0:
            raise ValueError("measurement_tolerance_pct must be non-negative.")
        if self.detector != "robust_extrema":
            raise ValueError("detector must be 'robust_extrema'.")


def suggest_dynamic_hydro_year_config(extent, *, pattern: SeasonalPatternResult | None = None, **overrides) -> DynamicHydroYearConfig:
    """Build a :class:`DynamicHydroYearConfig` from the record's seasonal pattern.

    Uses the pattern's expected trough and peak months (``pattern`` is
    computed with :func:`classify_seasonal_pattern` when omitted);
    ``overrides`` are passed to the config as given. Raises ``ValueError``
    when the pattern is ``weak_or_irregular``, ``low_variability`` or
    ``insufficient_record`` and ``expected_trough_month`` is not supplied.
    """
    result = pattern or classify_seasonal_pattern(extent)
    user_supplied_trough = "expected_trough_month" in overrides
    expected_trough = overrides.pop("expected_trough_month", result.expected_trough_month)
    if expected_trough is None or result.pattern in {"weak_or_irregular", "low_variability", "insufficient_record"} and not user_supplied_trough:
        raise ValueError("No stable trough phase; supply expected_trough_month explicitly.")
    fields = {
        "expected_trough_month": expected_trough,
        "expected_peak_month": result.expected_peak_month,
    }
    fields.update(overrides)
    return DynamicHydroYearConfig(**fields)


def _month_delta(actual: pd.Timestamp, expected: pd.Timestamp) -> int:
    return (actual.year - expected.year) * 12 + actual.month - expected.month


def _search_edge_diagnostics(
    frame: pd.DataFrame,
    *,
    expected: pd.Timestamp,
    radius: int,
    selected: pd.Timestamp,
) -> dict[str, object]:
    """Describe a selected boundary's position relative to its own window.

    Report-only.  ``outside_window_lower`` states that a strictly lower *raw
    observed* extent exists in the audit span.  The comparison excludes any
    outer month whose ``invalid_pct`` is 100 -- a fully invalid month has no
    valid pixels behind its ``extent_pct``, so it is not an observation at
    all -- matching the rule ``_adaptive_edge_retry_years`` uses.  A
    partially invalid month still counts: its value is a genuine (if noisy)
    observation.  ``outside_window_lower`` does not state that the outside
    month is the correct boundary: a wider search can select a competing
    event or damage cycle geometry.  It is a challenge count, never an error
    rate.
    """
    shift = _month_delta(selected, expected)
    at_edge = abs(shift) == radius
    side = "none" if not at_edge else ("left" if shift < 0 else "right")
    diagnostics: dict[str, object] = {
        "boundary_at_search_edge": at_edge,
        "boundary_search_edge_side": side,
        "outside_window_observed": False,
        "outside_window_lower": False,
    }
    if radius >= _DIAGNOSTIC_AUDIT_RADIUS_MONTHS:
        return diagnostics

    outer = [
        expected + pd.DateOffset(months=offset)
        for offset in range(-_DIAGNOSTIC_AUDIT_RADIUS_MONTHS, _DIAGNOSTIC_AUDIT_RADIUS_MONTHS + 1)
        if abs(offset) > radius
    ]
    present = [month for month in outer if month in frame.index]
    if len(present) != len(outer):
        return diagnostics
    values = frame.loc[present, "extent_pct"].dropna()
    if values.empty:
        return diagnostics
    diagnostics["outside_window_observed"] = True
    comparable = values.loc[~frame.loc[values.index, "invalid_pct"].ge(100.0)]
    if comparable.empty:
        return diagnostics
    diagnostics["outside_window_lower"] = bool(
        float(comparable.min()) < float(frame.loc[selected, "extent_pct"])
    )
    return diagnostics


# Diagnostic columns carried straight from each robust trough opportunity into
# the annual output for every year (resolved or unresolved), so the raw observed
# minimum and the evidence behind the selected boundary are always auditable.
_TROUGH_DIAGNOSTIC_COLUMNS = (
    "raw_trough_month", "raw_trough_extent_pct",
    "low_run_start_month", "low_run_end_month",
    "window_status", "selection_status", "selection_support", "selection_quality",
    "window_n_expected", "window_n_usable", "phase_shift_months",
    "trough_search_radius_used", "boundary_at_search_edge",
    "boundary_search_edge_side", "outside_window_observed", "outside_window_lower",
)

def _find_robust_trough_opportunities(
    frame: pd.DataFrame,
    config: DynamicHydroYearConfig,
    *,
    radius_by_year: dict[int, int] | None = None,
    fixed_trough_months: dict[int, pd.Timestamp] | None = None,
    not_later_than: dict[int, pd.Timestamp] | None = None,
    fallback_trough_months: dict[int, pd.Timestamp] | None = None,
) -> pd.DataFrame:
    amplitude_pp, noise_pp = robust_scale(frame)
    boundary_config = RobustBoundaryConfig(min_usable_candidates=config.min_usable_trough_candidates)
    radius_by_year = radius_by_year or {}
    fixed_trough_months = fixed_trough_months or {}
    not_later_than = not_later_than or {}
    fallback_trough_months = fallback_trough_months or {}

    years = list(range(int(frame.index.min().year), int(frame.index.max().year) + 1))
    selections = []
    expecteds = []
    radii = []
    sequence_input: list[dict] = []
    for year in years:
        radius = radius_by_year.get(year, config.trough_search_radius_months)
        expected_count = 2 * radius + 1
        expected = pd.Timestamp(year, config.expected_trough_month, 1)
        start = expected - pd.DateOffset(months=radius)
        end = expected + pd.DateOffset(months=radius)
        window = frame.loc[start:end]
        selection = select_window_minimum(
            window, expected=expected, expected_count=expected_count,
            noise_pp=noise_pp, amplitude_pp=amplitude_pp, config=boundary_config,
        )
        selections.append(selection)
        expecteds.append(expected)
        radii.append(radius)
        if selection.run_start is not None and selection.run_end is not None:
            run = frame.loc[selection.run_start:selection.run_end]
            if selection.selection_status == "quality_adjusted":
                run = run.loc[run["quality_state"].isin(["usable", "unknown"]) & run["extent_pct"].notna()]
                if run.empty and selection.selected_month is not None:
                    candidates = [(pd.Timestamp(selection.selected_month), float(selection.selected_extent_pct))]
                else:
                    candidates = [(pd.Timestamp(month), float(value)) for month, value in run["extent_pct"].items()]
            else:
                candidates = [(pd.Timestamp(month), float(value)) for month, value in run["extent_pct"].dropna().items()]
        else:
            candidates = []
        upper_bound = not_later_than.get(year)
        if upper_bound is not None:
            upper_bound = pd.Timestamp(upper_bound)
            candidates = [candidate for candidate in candidates if candidate[0] <= upper_bound]
            if not candidates:
                fallback = fallback_trough_months.get(year)
                if fallback is not None and pd.Timestamp(fallback) in frame.index:
                    value = frame.loc[pd.Timestamp(fallback), "extent_pct"]
                    if pd.notna(value):
                        candidates = [(pd.Timestamp(fallback), float(value))]
        # The adaptive pass must not let a newly widened target year pull a
        # neighbouring, already classified year onto another candidate.
        fixed = fixed_trough_months.get(year)
        if fixed is not None:
            fixed = pd.Timestamp(fixed)
            fixed_candidates = [candidate for candidate in candidates if candidate[0] == fixed]
            if fixed_candidates:
                candidates = fixed_candidates
        sequence_input.append({"year": year, "expected": expected, "candidates": candidates})

    selected_dates = select_boundary_sequence(
        sequence_input, raw_minimum_rel_tolerance=RAW_MINIMUM_REL_TOLERANCE
    )

    rows = []
    for year, expected, radius, selection, selected in zip(
        years, expecteds, radii, selections, selected_dates
    ):
        selection_status = selection.selection_status
        if (
            selected is not None
            and selection.selected_month is not None
            and pd.Timestamp(selected) != pd.Timestamp(selection.selected_month)
            and selection_status not in ("low_quality", "quality_adjusted")
        ):
            selection_status = "coherence_adjusted"
        row = {
            "hy_year": year,
            "status": "unresolved",
            "status_reason": "insufficient_trough_candidates",
            "trough_month": pd.NaT,
            "trough_extent_pct": np.nan,
            "trough_invalid_pct": np.nan,
            "boundary_status": "provisional",
            "phase_shift_months": np.nan,
            "raw_trough_month": selection.raw_month if selection.raw_month is not None else pd.NaT,
            "raw_trough_extent_pct": selection.raw_extent_pct,
            "low_run_start_month": selection.run_start if selection.run_start is not None else pd.NaT,
            "low_run_end_month": selection.run_end if selection.run_end is not None else pd.NaT,
            "window_status": selection.window_status,
            "selection_status": selection_status,
            "selection_support": selection.support,
            "selection_quality": selection.support,
            "window_n_expected": selection.n_expected,
            "window_n_usable": selection.n_usable,
            "trough_search_radius_used": radius,
            "boundary_at_search_edge": False,
            "boundary_search_edge_side": "none",
            "outside_window_observed": False,
            "outside_window_lower": False,
        }
        if selected is None:
            rows.append(row)
            continue
        selected = pd.Timestamp(selected)
        observed = frame.loc[selected]
        confirmed = (
            selection.window_status == "full"
            and selection_status in ("raw", "quality_adjusted")
            and selection.support >= boundary_config.support_threshold
        )
        row.update(
            status="complete" if confirmed else "partial",
            status_reason="ok" if confirmed else "boundary_provisional",
            trough_month=selected,
            trough_extent_pct=float(observed["extent_pct"]),
            trough_invalid_pct=float(observed["invalid_pct"]) if pd.notna(observed["invalid_pct"]) else np.nan,
            boundary_status="confirmed" if confirmed else "provisional",
            phase_shift_months=_month_delta(selected, expected),
        )
        row.update(
            _search_edge_diagnostics(
                frame, expected=expected, radius=radius, selected=selected
            )
        )
        rows.append(row)
    return pd.DataFrame(rows)


ANNUAL_COLUMNS = [
    "hy_year", "status", "status_reason", "hy_start", "hy_end", "cycle_months",
    "peak_month", "peak_extent_pct", "peak_invalid_pct",
    "temporal_mid_dry_month", "temporal_mid_dry_extent_pct",
    "temporal_mid_dry_invalid_pct", "mid_dry_invalid_pct",
    "half_loss_month", "half_loss_extent_pct", "half_loss_target_pct",
    "trough_month", "trough_extent_pct", "trough_invalid_pct", "boundary_status",
    "drawdown_pct", "persistence_ratio", "recession_months", "half_loss_months",
    "n_rewetting_pulses", "n_usable_months", "confidence",
    "secondary_peak_month", "secondary_peak_extent_pct",
    "secondary_trough_month", "secondary_trough_extent_pct",
    "raw_trough_month", "raw_trough_extent_pct",
    "low_run_start_month", "low_run_end_month",
    "window_status", "selection_status", "selection_support", "selection_quality",
    "window_n_expected", "window_n_usable", "phase_shift_months",
    "raw_peak_month", "raw_peak_extent_pct",
    "peak_selection_status", "peak_selection_support", "peak_quality",
    "detectability_floor_pp", "amplitude_to_floor_ratio", "peak_n_water",
    "peak_timing_status", "peak_interval_start", "peak_interval_end",
    "trough_timing_status", "trough_interval_start", "trough_interval_end",
    "timing_status",
    "trough_search_radius_used", "boundary_at_search_edge",
    "boundary_search_edge_side", "outside_window_observed",
    "outside_window_lower", "retry_outcome",
    "pass1_trough_month", "pass1_trough_interval_start",
    "pass1_trough_interval_end", "pass1_trough_timing_status",
    "trough_challenger_month", "trough_challenger_interval_start",
    "trough_challenger_interval_end", "trough_challenger_timing_status",
    "trough_challenger_low_state_start", "trough_challenger_low_state_end",
    "trough_refinement_status", "trough_refinement_reason",
    "trough_refinement_applied", "recovery_start_month",
    "trough_local_scale_pp", "trough_profile_best_loss",
    "trough_profile_cutoff", "trough_effective_support",
    "trough_pulse_months", "trough_refinement_policy_version", "trough_loss_basis",
    "dry_run_start_month", "dry_run_end_month", "rewetting_month", "dry_run_months",
    "dry_end_status", "trough_label_basis",
]


def _nearest_month(index: pd.DatetimeIndex, start: pd.Timestamp, end: pd.Timestamp) -> pd.Timestamp:
    target = start + (end - start) / 2
    return pd.Timestamp(index[int(np.argmin(np.abs(index - target)))])


def _position_of(index: pd.DatetimeIndex, month: pd.Timestamp) -> int:
    position = int(index.searchsorted(month))
    return min(position, len(index) - 1) if len(index) else 0


def _secondary_extrema(series: pd.Series, peak: pd.Timestamp, trough: pd.Timestamp) -> tuple[pd.Timestamp | None, float, pd.Timestamp | None, float]:
    values = series.to_numpy(float)
    peak_position = _position_of(series.index, peak)
    trough_position = _position_of(series.index, trough)
    peaks = [i for i in range(1, len(values) - 1) if values[i] > values[i - 1] and values[i] >= values[i + 1] and abs(i - peak_position) >= 2]
    troughs = [i for i in range(1, len(values) - 1) if values[i] < values[i - 1] and values[i] <= values[i + 1] and abs(i - trough_position) >= 2]
    secondary_peak = max(peaks, key=lambda i: values[i]) if peaks else None
    secondary_trough = min(troughs, key=lambda i: values[i]) if troughs else None
    return (
        pd.Timestamp(series.index[secondary_peak]) if secondary_peak is not None else None,
        float(values[secondary_peak]) if secondary_peak is not None else np.nan,
        pd.Timestamp(series.index[secondary_trough]) if secondary_trough is not None else None,
        float(values[secondary_trough]) if secondary_trough is not None else np.nan,
    )


def _confidence(cycle: pd.DataFrame, boundary_status: str) -> str:
    usable_fraction = float(cycle["candidate_usable"].mean())
    observed = cycle.loc[cycle["candidate_usable"], "observed_fraction"]
    quality = float(observed.mean()) if observed.notna().any() else 0.5
    score = usable_fraction * quality * (0.75 if boundary_status == "provisional" else 1.0)
    if (cycle["quality_state"] == "unknown").any():
        score = min(score, 0.59)
    return "high" if score >= 0.80 else "medium" if score >= 0.60 else "low"


def _rewetting_pulses(recession: pd.DataFrame, noise_pp: float) -> int:
    """Number of separate rises above the noise, between usable months that follow each other."""
    usable = recession["candidate_usable"].to_numpy(bool)
    month_number = recession.index.year * 12 + recession.index.month
    rise = (
        usable[1:]
        & usable[:-1]
        & (np.diff(month_number) == 1)
        & (np.diff(recession["extent_pct"].to_numpy(float)) > noise_pp)
    )
    return int(np.count_nonzero(np.diff(rise.astype(int), prepend=0) == 1))


def _blank_cycle(opportunity: pd.Series) -> dict:
    row = {column: np.nan for column in ANNUAL_COLUMNS}
    row.update(
        hy_year=int(opportunity["hy_year"]), status=opportunity["status"],
        status_reason=opportunity["status_reason"], trough_month=opportunity["trough_month"],
        trough_extent_pct=opportunity["trough_extent_pct"], trough_invalid_pct=opportunity["trough_invalid_pct"],
        boundary_status=opportunity["boundary_status"], confidence="low",
    )
    for column in _TROUGH_DIAGNOSTIC_COLUMNS:
        row[column] = opportunity[column]
    return row


def detect_dynamic_hydrological_years(extent, *, config: DynamicHydroYearConfig, value_col: str = "extent_pct", date_col: str | None = None, pattern: SeasonalPatternResult | None = None) -> pd.DataFrame:
    """Detect data-driven trough-to-trough hydrological years.

    Each year's boundary is the observed low found in a search window centred
    on ``config.expected_trough_month``; the boundaries are then made
    consistent across years and refined. Short interior cycles, and interior
    years whose window clipped a lower trough, are retried with a wider
    window. Each cycle reports its peak, temporal mid-dry, half-loss and
    trough extents, timing labels, quality and status columns, and the dry
    run of its trough boundary.

    Parameters
    ----------
    extent : pandas.DataFrame or pandas.Series
        Monthly water extent (``value_col``, optionally ``invalid_pct`` and
        pixel counts), indexed by month or with a ``date_col`` column.
    config : DynamicHydroYearConfig
        Search settings.
    value_col : str
        Extent column name.
    date_col : str, optional
        Date column, when the dates are not the index.
    pattern : SeasonalPatternResult, optional
        Seasonal pattern of the record; secondary extrema of the fitted curve
        are added only when it is ``bimodal_or_complex``. Trough refinement
        may still report the strongest re-wetting pulse as
        ``secondary_peak_month``.

    Returns
    -------
    pandas.DataFrame
        One row per hydrological year; see the report columns reference.
    """
    frame = prepare_monthly_extent(
        extent, value_col=value_col, date_col=date_col,
        max_invalid_pct=config.max_invalid_pct,
        allow_unknown_quality=config.allow_unknown_quality,
        quality_policy=config.quality_policy,
    )
    opportunities = _find_robust_trough_opportunities(frame, config)
    base_opportunities = opportunities.copy()
    # Most retries leave most boundaries where they were: the peak and timing
    # evidence of a pair of boundaries is worked out once.
    evidence: _CycleEvidence = {}
    result = _assemble_dynamic_years(frame, opportunities, config, pattern, evidence)

    # Iterate only over short, interior cycles.  A missing/poor boundary is
    # not enough evidence to invent one across a data gap; the base boundary
    # must already exist and have classified neighbours on both sides.
    relaxed_years: set[int] = set()
    retry_attempted: set[int] = set()
    retry_applied: set[int] = set()
    base_boundaries = {
        int(row["hy_year"]): pd.Timestamp(row["trough_month"])
        for _, row in result.iterrows()
        if pd.notna(row["trough_month"])
    }
    max_passes = max(1, len(result))
    for _ in range(max_passes):
        candidates = _adaptive_retry_years(result) | _adaptive_edge_retry_years(
            frame, result, config
        )
        new_years = candidates - relaxed_years
        if not new_years:
            break
        relaxed_years.update(new_years)
        retry_attempted.update(new_years)
        radius = config.adaptive_trough_search_radius_months
        relaxed_radius = {year: radius for year in relaxed_years}
        fixed = {
            year: month for year, month in base_boundaries.items()
            if year not in relaxed_years
        }
        not_later_than = {
            year: base_boundaries[year] for year in relaxed_years
            if year in base_boundaries
        }
        opportunities = _find_robust_trough_opportunities(
            frame,
            config,
            radius_by_year=relaxed_radius,
            fixed_trough_months=fixed,
            not_later_than=not_later_than,
            fallback_trough_months=base_boundaries,
        )
        effective_relaxed_years = {
            int(row["hy_year"])
            for _, row in opportunities.iterrows()
            if int(row["hy_year"]) in relaxed_years
            and int(row["hy_year"]) in base_boundaries
            and pd.notna(row["trough_month"])
            and pd.Timestamp(row["trough_month"]) < base_boundaries[int(row["hy_year"])]
        }
        for year in relaxed_years - effective_relaxed_years:
            base_rows = base_opportunities.loc[base_opportunities["hy_year"] == year]
            if not base_rows.empty:
                row_index = opportunities.index[opportunities["hy_year"] == year]
                opportunities.loc[row_index, base_opportunities.columns] = base_rows.iloc[0].to_numpy()
        result = _assemble_dynamic_years(
            frame,
            opportunities,
            config,
            pattern,
            evidence,
            min_usable_months_by_year={
                year: config.adaptive_min_usable_months_per_cycle
                for year in effective_relaxed_years
            },
        )
        successful_relaxed_years = {
            int(row["hy_year"])
            for _, row in result.iterrows()
            if int(row["hy_year"]) in effective_relaxed_years
            and pd.notna(row["peak_month"])
            and row["status_reason"] != "insufficient_cycle_coverage"
        }
        retry_applied = set(successful_relaxed_years)
        failed_relaxed_years = effective_relaxed_years - successful_relaxed_years
        if failed_relaxed_years:
            for year in failed_relaxed_years:
                base_rows = base_opportunities.loc[base_opportunities["hy_year"] == year]
                if not base_rows.empty:
                    row_index = opportunities.index[opportunities["hy_year"] == year]
                    opportunities.loc[row_index, base_opportunities.columns] = base_rows.iloc[0].to_numpy()
            result = _assemble_dynamic_years(
                frame,
                opportunities,
                config,
                pattern,
                evidence,
                min_usable_months_by_year={
                    year: config.adaptive_min_usable_months_per_cycle
                    for year in successful_relaxed_years
                },
            )
    result["retry_outcome"] = "not_attempted"
    if retry_attempted:
        years_index = result["hy_year"].astype(int)
        result.loc[years_index.isin(retry_attempted), "retry_outcome"] = "rolled_back"
        result.loc[years_index.isin(retry_applied), "retry_outcome"] = "applied"
    result = _initialise_trough_refinement_evidence(
        result, policy=TROUGH_REFINEMENT_POLICY
    )
    result = _apply_trough_refinement(
        frame,
        opportunities,
        result,
        config,
        pattern,
        evidence,
    )
    result = _reconcile_trough_labels(result, config.timing_identifiability_thresholds)
    return _report_dry_runs(frame, result, config)


def _adaptive_retry_years(result: pd.DataFrame) -> set[int]:
    """Return short-cycle years safe to retry between existing boundaries."""
    retryable: set[int] = set()
    for position, (_, row) in enumerate(result.iterrows()):
        if row["status"] == "complete" or pd.isna(row["trough_month"]):
            continue
        if row["status_reason"] != "insufficient_cycle_coverage":
            continue
        if position == 0 or position == len(result) - 1:
            continue
        previous = result.iloc[position - 1]["trough_month"]
        following = result.iloc[position + 1]["trough_month"]
        if pd.notna(previous) and pd.notna(following):
            retryable.add(int(row["hy_year"]))
    return retryable


def _adaptive_edge_retry_years(
    frame: pd.DataFrame, result: pd.DataFrame, config: DynamicHydroYearConfig
) -> set[int]:
    """Return interior years whose base window clipped a lower trough.

    The released radius remains the default.  This retry is deliberately
    evidence-gated: the base trough must be exactly at the left edge of its
    window, both neighbouring years must have boundaries, and every month in
    the extra look-back span must be observed.  The comparison uses the raw
    observed extent, preserving the existing rule that partially invalid
    observations can still identify a trough.
    """
    expanded_radius = config.adaptive_trough_search_radius_months
    if expanded_radius <= config.trough_search_radius_months:
        return set()

    retryable: set[int] = set()
    for position, (_, row) in enumerate(result.iterrows()):
        if position == 0 or position == len(result) - 1:
            continue
        if pd.isna(row["trough_month"]):
            continue
        previous = result.iloc[position - 1]["trough_month"]
        following = result.iloc[position + 1]["trough_month"]
        if pd.isna(previous) or pd.isna(following):
            continue

        year = int(row["hy_year"])
        expected = pd.Timestamp(year, config.expected_trough_month, 1)
        base_start = expected - pd.DateOffset(months=config.trough_search_radius_months)
        if pd.Timestamp(row["trough_month"]) != base_start:
            continue

        expanded_start = expected - pd.DateOffset(months=expanded_radius)
        extra_index = pd.date_range(
            expanded_start,
            base_start - pd.DateOffset(months=1),
            freq="MS",
        )
        extra = frame.reindex(extra_index)
        observed = extra["extent_pct"].notna() & ~extra["invalid_pct"].ge(100.0)
        if not observed.all():
            continue
        selected_value = frame.loc[base_start, "extent_pct"]
        if pd.notna(selected_value) and (extra.loc[observed, "extent_pct"] < selected_value).any():
            retryable.add(year)
    return retryable


_COUNT_COLUMNS = {"n_water", "n_valid", "n_invalid", "n_aoi"}


def _pixel_support_status(frame: pd.DataFrame) -> PixelSupportStatus:
    return "available" if _COUNT_COLUMNS.issubset(frame.columns) else "unavailable"


def _cycle_timing_evidence(
    cycle: pd.DataFrame,
    usable: pd.Series,
    *,
    config: DynamicHydroYearConfig,
    noise_pp: float,
    pixel_support_status: PixelSupportStatus,
) -> WindowTimingEvidence:
    rows = cycle.loc[usable.index]
    return assess_window_timing(
        usable, rows,
        thresholds=config.timing_identifiability_thresholds,
        measurement_tolerance_pct=config.measurement_tolerance_pct,
        noise_pp=noise_pp,
        pixel_support_status=pixel_support_status,
        recurrence_policy=config.recurrence_policy,
        window_start=pd.Timestamp(cycle.index[0]),
        window_end=pd.Timestamp(cycle.index[-1]),
        trough_search="post_peak",
    )


def _aggregate_timing_status(
    peak_status: TimingStatus, trough_status: TimingStatus
) -> TimingStatus:
    return min(
        (peak_status, trough_status), key=lambda status: _TIMING_STATUS_RANK[status]
    )


# Trough-label rule of hydroseason-v0.3.0, recorded in the method policy manifest.
TROUGH_LABEL_RULE = "covers_trough_boundary"
TROUGH_LABEL_RULE_VERSION = 1


def _reconcile_trough_labels(
    rows: pd.DataFrame, thresholds: TimingIdentifiabilityThresholds
) -> pd.DataFrame:
    """Make every dated trough label cover the cycle's reported trough boundary.

    The boundary and the label are decided separately. The boundary
    (``trough_month``) is the lowest clear month in its search window. The
    label compares every usable month from the cycle's peak to the boundary,
    cloudy months included, so it can single out an earlier month the cloud
    screen removed or one outside the search window. A ``point`` label would
    then vouch for a month it did not single out.

    When a dated label's interval misses the boundary month, the interval is
    widened to cover both and graded with the usual width rule: ``point`` for
    a single month, ``interval`` up to ``max_boundary_interval_months`` apart,
    ``broad`` up to ``max_broad_interval_months``, and ``unresolved`` beyond.
    The aggregate ``timing_status`` follows. This runs after every boundary is
    final, so no boundary, date, peak or cycle status moves.
    """
    out = rows.copy()
    for position in range(len(out)):
        row = out.iloc[position]
        status = row["trough_timing_status"]
        if status not in _TIMING_STATUS_RANK or status == "unresolved":
            continue
        start, end = row["trough_interval_start"], row["trough_interval_end"]
        if pd.isna(row["trough_month"]) or pd.isna(start) or pd.isna(end):
            continue
        boundary = pd.Timestamp(row["trough_month"])
        start, end = pd.Timestamp(start), pd.Timestamp(end)
        if start <= boundary <= end:
            continue
        start, end = min(start, boundary), max(end, boundary)
        trough_status = _window_status((start, end), thresholds, allow_broad=True)
        peak_status = row["peak_timing_status"]
        if peak_status not in _TIMING_STATUS_RANK:
            peak_status = "unresolved"
        label = out.index[position]
        out.at[label, "trough_interval_start"] = start
        out.at[label, "trough_interval_end"] = end
        out.at[label, "trough_timing_status"] = trough_status
        out.at[label, "timing_status"] = _aggregate_timing_status(peak_status, trough_status)
    return out


# Peak and timing evidence by (previous trough, trough), for one frame and one config.
_CycleEvidence = dict[
    tuple[pd.Timestamp, pd.Timestamp], tuple[BoundarySelection, WindowTimingEvidence | None]
]


def _assemble_dynamic_cycle(
    frame: pd.DataFrame,
    previous: pd.Series,
    opportunity: pd.Series,
    config: DynamicHydroYearConfig,
    pattern: SeasonalPatternResult | None,
    evidence: _CycleEvidence,
    *,
    min_usable_months: int,
    used_record_start: bool,
    amplitude_pp: float,
    noise_pp: float,
    peak_invalid_climatology: pd.Series,
    pixel_support_status: PixelSupportStatus,
) -> dict:
    """Assemble one cycle from two explicit boundaries without shared mutation."""
    row = _blank_cycle(opportunity)
    start = pd.Timestamp(previous["trough_month"]) + pd.DateOffset(months=1)
    end = pd.Timestamp(opportunity["trough_month"])
    cycle = frame.loc[start:end]
    usable = cycle.loc[cycle["candidate_usable"], "extent_pct"]
    if len(usable) < min_usable_months:
        row.update(
            status="partial",
            status_reason="insufficient_cycle_coverage",
            hy_start=start,
            hy_end=end,
            cycle_months=len(cycle),
            n_usable_months=len(usable),
        )
        return row

    previous_trough = pd.Timestamp(previous["trough_month"])
    if (previous_trough, end) not in evidence:
        peak_selection = select_cycle_peak(
            cycle,
            start=previous_trough,
            end=end,
            noise_pp=noise_pp,
            amplitude_pp=amplitude_pp,
        )
        evidence[previous_trough, end] = peak_selection, (
            None
            if peak_selection.selected_month is None
            else _cycle_timing_evidence(
                cycle,
                usable,
                config=config,
                noise_pp=noise_pp,
                pixel_support_status=pixel_support_status,
            )
        )
    peak_selection, timing = evidence[previous_trough, end]
    if timing is None:
        row.update(
            status="partial",
            status_reason="insufficient_cycle_coverage",
            hy_start=start,
            hy_end=end,
            cycle_months=len(cycle),
            n_usable_months=len(usable),
        )
        return row

    peak = pd.Timestamp(peak_selection.selected_month)
    post_peak = usable.loc[peak:end]
    trough = end
    peak_value = float(frame.loc[peak, "extent_pct"])
    trough_value = float(frame.loc[trough, "extent_pct"])
    target = (peak_value + trough_value) / 2.0
    half_candidates = post_peak.loc[post_peak <= target]
    half = pd.Timestamp(half_candidates.index[0]) if len(half_candidates) else pd.NaT
    midpoint = _nearest_month(post_peak.index, peak, trough)
    pulses = _rewetting_pulses(cycle.loc[peak:end], noise_pp)
    secondary = (
        _secondary_extrema(usable, peak, trough)
        if pattern is not None and pattern.pattern == "bimodal_or_complex"
        else (None, np.nan, None, np.nan)
    )
    peak_invalid = frame.loc[peak, "invalid_pct"]
    # Peak cloud is judged against its own month because monsoonal maxima often
    # coincide with the cloudiest season. Only anomalous obscuration weakens it.
    peak_quality = peak_quality_verdict(
        peak_invalid,
        int(peak.month),
        peak_invalid_climatology,
        floor_pct=config.max_invalid_pct,
    )
    peak_anomalous = peak_quality == "anomalous"
    timing_status = _aggregate_timing_status(timing.peak_status, timing.trough_status)
    boundary_status = (
        "provisional"
        if peak_anomalous
        or used_record_start
        or opportunity["boundary_status"] != "confirmed"
        or timing_status == "unresolved"
        else "confirmed"
    )
    status_reason = (
        "record_start_boundary"
        if used_record_start
        else "peak_quality_anomalous"
        if peak_anomalous
        else "unresolved_timing"
        if timing_status == "unresolved"
        else "ok"
        if boundary_status == "confirmed"
        else "boundary_provisional"
    )
    confidence = _confidence(cycle, boundary_status)
    if timing_status == "unresolved":
        confidence = "low"
    midpoint_invalid = frame.loc[midpoint, "invalid_pct"]
    row.update(
        status="complete" if boundary_status == "confirmed" else "partial",
        status_reason=status_reason,
        hy_start=start,
        hy_end=end,
        cycle_months=len(cycle),
        peak_month=peak,
        peak_extent_pct=peak_value,
        peak_invalid_pct=float(peak_invalid) if pd.notna(peak_invalid) else np.nan,
        temporal_mid_dry_month=midpoint,
        temporal_mid_dry_extent_pct=float(frame.loc[midpoint, "extent_pct"]),
        temporal_mid_dry_invalid_pct=(
            float(midpoint_invalid) if pd.notna(midpoint_invalid) else np.nan
        ),
        mid_dry_invalid_pct=(
            float(midpoint_invalid) if pd.notna(midpoint_invalid) else np.nan
        ),
        half_loss_month=half,
        half_loss_extent_pct=(
            float(frame.loc[half, "extent_pct"]) if pd.notna(half) else np.nan
        ),
        half_loss_target_pct=target,
        trough_month=trough,
        trough_extent_pct=trough_value,
        trough_invalid_pct=opportunity["trough_invalid_pct"],
        boundary_status=boundary_status,
        drawdown_pct=peak_value - trough_value,
        persistence_ratio=trough_value / peak_value if peak_value > 0 else np.nan,
        recession_months=_month_delta(trough, peak),
        half_loss_months=_month_delta(half, peak) if pd.notna(half) else np.nan,
        n_rewetting_pulses=pulses,
        n_usable_months=len(usable),
        confidence=confidence,
        secondary_peak_month=secondary[0],
        secondary_peak_extent_pct=secondary[1],
        secondary_trough_month=secondary[2],
        secondary_trough_extent_pct=secondary[3],
        raw_peak_month=(
            peak_selection.raw_month
            if peak_selection.raw_month is not None
            else pd.NaT
        ),
        raw_peak_extent_pct=peak_selection.raw_extent_pct,
        peak_selection_status=peak_selection.selection_status,
        peak_selection_support=peak_selection.support,
        peak_quality=peak_quality,
        detectability_floor_pp=timing.detectability_floor_pp,
        amplitude_to_floor_ratio=timing.amplitude_to_floor_ratio,
        peak_n_water=(timing.peak_n_water if timing.peak_n_water is not None else np.nan),
        peak_timing_status=timing.peak_status,
        peak_interval_start=timing.peak_dates[0] if timing.peak_dates else pd.NaT,
        peak_interval_end=timing.peak_dates[-1] if timing.peak_dates else pd.NaT,
        trough_timing_status=timing.trough_status,
        trough_interval_start=timing.trough_dates[0] if timing.trough_dates else pd.NaT,
        trough_interval_end=timing.trough_dates[-1] if timing.trough_dates else pd.NaT,
        timing_status=timing_status,
    )
    return row


def _assemble_dynamic_years(
    frame: pd.DataFrame,
    opportunities: pd.DataFrame,
    config: DynamicHydroYearConfig,
    pattern: SeasonalPatternResult | None,
    evidence: _CycleEvidence,
    *,
    min_usable_months_by_year: dict[int, int] | None = None,
) -> pd.DataFrame:
    amplitude_pp, noise_pp = robust_scale(frame)
    peak_invalid_climatology = month_of_year_invalid_climatology(
        frame, fallback_pct=config.max_invalid_pct
    )
    pixel_support_status = _pixel_support_status(frame)
    rows = []
    previous = None
    for position, (_, opportunity) in enumerate(opportunities.iterrows()):
        row = _blank_cycle(opportunity)
        if pd.isna(opportunity["trough_month"]):
            previous = None
            rows.append(row)
            continue

        used_record_start = False
        if previous is None:
            if position:
                row.update(status="partial", status_reason="no_previous_boundary")
                previous = opportunity
                rows.append(row)
                continue
            previous = opportunity.copy()
            previous["trough_month"] = frame.index.min() - pd.DateOffset(months=1)
            used_record_start = True

        row = _assemble_dynamic_cycle(
            frame,
            previous,
            opportunity,
            config,
            pattern,
            evidence,
            min_usable_months=(min_usable_months_by_year or {}).get(
                int(opportunity["hy_year"]), config.min_usable_months_per_cycle
            ),
            used_record_start=used_record_start,
            amplitude_pp=amplitude_pp,
            noise_pp=noise_pp,
            peak_invalid_climatology=peak_invalid_climatology,
            pixel_support_status=pixel_support_status,
        )
        previous = opportunity
        rows.append(row)
    return pd.DataFrame(rows, columns=ANNUAL_COLUMNS)


_REFINEMENT_EVIDENCE_COLUMNS = (
    "trough_challenger_month",
    "trough_challenger_interval_start",
    "trough_challenger_interval_end",
    "trough_challenger_timing_status",
    "trough_challenger_low_state_start",
    "trough_challenger_low_state_end",
    "trough_refinement_status",
    "trough_refinement_reason",
    "trough_refinement_applied",
    "recovery_start_month",
    "trough_local_scale_pp",
    "trough_profile_best_loss",
    "trough_profile_cutoff",
    "trough_effective_support",
    "trough_pulse_months",
    "trough_refinement_policy_version",
    "trough_loss_basis",
)

_FROZEN_PEAK_COLUMNS = (
    "peak_month",
    "peak_extent_pct",
    "peak_invalid_pct",
    "raw_peak_month",
    "raw_peak_extent_pct",
    "peak_selection_status",
    "peak_selection_support",
    "peak_quality",
    "peak_timing_status",
    "peak_interval_start",
    "peak_interval_end",
)


def _initialise_trough_refinement_evidence(
    result: pd.DataFrame,
    *,
    policy: TroughRefinementPolicy | None,
) -> pd.DataFrame:
    output = result.copy()
    output["pass1_trough_month"] = output["trough_month"]
    output["pass1_trough_interval_start"] = output["trough_interval_start"]
    output["pass1_trough_interval_end"] = output["trough_interval_end"]
    output["pass1_trough_timing_status"] = output["trough_timing_status"]
    for column in _REFINEMENT_EVIDENCE_COLUMNS:
        output[column] = pd.Series(
            [None] * len(output), index=output.index, dtype=object
        )
    output["trough_refinement_status"] = "unavailable"
    output["trough_refinement_reason"] = "not_requested"
    output["trough_refinement_applied"] = False
    if policy is not None:
        output["trough_profile_cutoff"] = policy.profile_loss_cutoff
        output["trough_refinement_policy_version"] = policy.version
    return output.loc[:, ANNUAL_COLUMNS]


def _row_peak_boundary(row: pd.Series) -> PeakBoundary:
    if pd.isna(row["peak_month"]):
        return PeakBoundary.missing()
    selected = pd.Timestamp(row["peak_month"])
    timing_status = row["peak_timing_status"]
    if timing_status not in _TIMING_STATUS_RANK:
        timing_status = "unresolved"
    if timing_status == "point":
        candidates = (selected,)
    elif pd.notna(row["peak_interval_start"]) and pd.notna(row["peak_interval_end"]):
        candidates = tuple(
            pd.date_range(
                pd.Timestamp(row["peak_interval_start"]),
                pd.Timestamp(row["peak_interval_end"]),
                freq="MS",
            )
        )
    else:
        candidates = ()
    quality = "normal" if row["peak_quality"] == "normal" else "low"
    return PeakBoundary(
        selected=selected,
        candidates=candidates,
        timing_status=timing_status,
        quality=quality,
    )


def _record_trough_challenger(
    rows: pd.DataFrame,
    position: int,
    refinement: TroughRefinementResult,
    config: DynamicHydroYearConfig,
) -> None:
    candidates = refinement.boundary_candidates
    timing_status = _window_status(
        candidates, config.timing_identifiability_thresholds, allow_broad=True
    )
    values: dict[str, object] = {
        "trough_challenger_month": refinement.boundary or pd.NaT,
        "trough_challenger_interval_start": candidates[0] if candidates else pd.NaT,
        "trough_challenger_interval_end": candidates[-1] if candidates else pd.NaT,
        "trough_challenger_timing_status": timing_status,
        "trough_challenger_low_state_start": refinement.low_state_start or pd.NaT,
        "trough_challenger_low_state_end": refinement.low_state_end or pd.NaT,
        "trough_refinement_status": refinement.status,
        "trough_refinement_reason": refinement.reason,
        "trough_refinement_applied": False,
        "recovery_start_month": refinement.recovery_start or pd.NaT,
        "trough_local_scale_pp": refinement.local_scale_pp,
        "trough_profile_best_loss": refinement.best_loss,
        "trough_effective_support": refinement.effective_support,
        "trough_pulse_months": refinement.pulse_months,
        "trough_refinement_policy_version": refinement.policy_version,
        "trough_loss_basis": refinement.loss_basis,
    }
    for column, value in values.items():
        rows.at[position, column] = value


def _scalar_equal(left: object, right: object) -> bool:
    if pd.isna(left) and pd.isna(right):
        return True
    return bool(left == right)


def _peak_evidence_unchanged(candidate: dict, frozen: pd.Series) -> bool:
    return all(
        _scalar_equal(candidate[column], frozen[column])
        for column in _FROZEN_PEAK_COLUMNS
    )


def _pass1_cycle_admissible(row: pd.Series, minimum_usable: int) -> bool:
    return bool(
        pd.notna(row["trough_month"])
        and pd.notna(row["peak_month"])
        and row["peak_timing_status"] != "unresolved"
        and row["trough_timing_status"] != "unresolved"
        and int(row["n_usable_months"]) >= minimum_usable
        and row["status_reason"]
        not in {"insufficient_cycle_coverage", "no_previous_boundary"}
    )


def _minimum_usable_for_row(row: pd.Series, config: DynamicHydroYearConfig) -> int:
    if row["retry_outcome"] == "applied":
        return int(config.adaptive_min_usable_months_per_cycle)
    return config.min_usable_months_per_cycle


def _mark_pass1_fallback(rows: pd.DataFrame, position: int) -> None:
    rows.at[position, "boundary_status"] = "provisional"
    if rows.at[position, "status"] == "complete":
        rows.at[position, "status"] = "partial"
        rows.at[position, "status_reason"] = "trough_refinement_fallback"
    rows.at[position, "confidence"] = "low"


def _strictly_ordered_boundaries(
    opportunities: pd.DataFrame,
    *,
    position: int,
    boundary: pd.Timestamp,
) -> bool:
    dates: list[pd.Timestamp] = []
    for candidate_position, value in enumerate(opportunities["trough_month"]):
        if candidate_position == position:
            value = boundary
        if pd.notna(value):
            dates.append(pd.Timestamp(value))
    return len(dates) == len(set(dates)) and all(
        left < right for left, right in zip(dates, dates[1:], strict=False)
    )


def _candidate_opportunity(
    opportunity: pd.Series,
    refinement: TroughRefinementResult,
    frame: pd.DataFrame,
    config: DynamicHydroYearConfig,
) -> pd.Series:
    candidate = opportunity.copy()
    boundary = pd.Timestamp(refinement.boundary)
    observed = frame.loc[boundary]
    candidate["trough_month"] = boundary
    candidate["trough_extent_pct"] = float(observed["extent_pct"])
    candidate["trough_invalid_pct"] = (
        float(observed["invalid_pct"])
        if pd.notna(observed["invalid_pct"])
        else np.nan
    )
    candidate["low_run_start_month"] = refinement.low_state_start or pd.NaT
    candidate["low_run_end_month"] = refinement.low_state_end or pd.NaT
    candidate["boundary_status"] = (
        "confirmed" if refinement.status == "confirmed" else "provisional"
    )
    candidate["status"] = (
        "complete" if refinement.status == "confirmed" else "partial"
    )
    candidate["status_reason"] = (
        "ok" if refinement.status == "confirmed" else "boundary_provisional"
    )
    expected = pd.Timestamp(int(candidate["hy_year"]), config.expected_trough_month, 1)
    candidate["phase_shift_months"] = _month_delta(boundary, expected)
    return candidate


def _preserve_refinement_columns(candidate: dict, previous: pd.Series) -> None:
    for column in (
        "pass1_trough_month",
        "pass1_trough_interval_start",
        "pass1_trough_interval_end",
        "pass1_trough_timing_status",
        *_REFINEMENT_EVIDENCE_COLUMNS,
    ):
        candidate[column] = previous[column]
    candidate["retry_outcome"] = previous["retry_outcome"]


def _apply_trough_refinement(
    frame: pd.DataFrame,
    opportunities: pd.DataFrame,
    pass1_rows: pd.DataFrame,
    config: DynamicHydroYearConfig,
    pattern: SeasonalPatternResult | None,
    evidence: _CycleEvidence,
) -> pd.DataFrame:
    """Apply each shared boundary only after atomic two-cycle recomputation."""
    policy = TROUGH_REFINEMENT_POLICY

    frozen_rows = pass1_rows.copy(deep=True).reset_index(drop=True)
    rows = pass1_rows.copy(deep=True).reset_index(drop=True)
    working_opportunities = opportunities.copy(deep=True).reset_index(drop=True)
    amplitude_pp, noise_pp = robust_scale(frame)
    peak_invalid_climatology = month_of_year_invalid_climatology(
        frame, fallback_pct=config.max_invalid_pct
    )
    pixel_support_status = _pixel_support_status(frame)

    for position in range(len(rows)):
        left_peak = _row_peak_boundary(frozen_rows.iloc[position])
        right_peak = (
            _row_peak_boundary(frozen_rows.iloc[position + 1])
            if position + 1 < len(rows)
            else None
        )
        refinement = refine_trough_span(
            frame,
            left_peak=left_peak,
            right_peak=right_peak,
            policy=policy,
            measurement_tolerance_pp=config.measurement_tolerance_pct,
        )
        _record_trough_challenger(rows, position, refinement, config)

        if refinement.status not in {"confirmed", "provisional"}:
            minimum = _minimum_usable_for_row(rows.iloc[position], config)
            adjacent_ok = _pass1_cycle_admissible(rows.iloc[position], minimum)
            if position + 1 < len(rows) and refinement.status != "awaiting_next_peak":
                following = rows.iloc[position + 1]
                adjacent_ok = adjacent_ok and _pass1_cycle_admissible(
                    following, _minimum_usable_for_row(following, config)
                )
            if adjacent_ok:
                _mark_pass1_fallback(rows, position)
            continue

        boundary = pd.Timestamp(refinement.boundary)
        if (
            left_peak.selected is None
            or right_peak is None
            or right_peak.selected is None
            or not left_peak.selected < boundary < right_peak.selected
            or not _strictly_ordered_boundaries(
                working_opportunities, position=position, boundary=boundary
            )
        ):
            rows.at[position, "trough_refinement_reason"] = "atomic_rollback_ordering"
            _mark_pass1_fallback(rows, position)
            continue

        changed_opportunity = _candidate_opportunity(
            working_opportunities.iloc[position], refinement, frame, config
        )
        if position == 0:
            previous_opportunity = changed_opportunity.copy()
            previous_opportunity["trough_month"] = (
                frame.index.min() - pd.DateOffset(months=1)
            )
            used_record_start = True
        else:
            previous_opportunity = working_opportunities.iloc[position - 1]
            used_record_start = False
        if pd.isna(previous_opportunity["trough_month"]):
            rows.at[position, "trough_refinement_reason"] = "atomic_rollback_barrier"
            _mark_pass1_fallback(rows, position)
            continue

        current_minimum = _minimum_usable_for_row(rows.iloc[position], config)
        following_minimum = _minimum_usable_for_row(rows.iloc[position + 1], config)
        current_candidate = _assemble_dynamic_cycle(
            frame,
            previous_opportunity,
            changed_opportunity,
            config,
            pattern,
            evidence,
            min_usable_months=current_minimum,
            used_record_start=used_record_start,
            amplitude_pp=amplitude_pp,
            noise_pp=noise_pp,
            peak_invalid_climatology=peak_invalid_climatology,
            pixel_support_status=pixel_support_status,
        )
        following_candidate = _assemble_dynamic_cycle(
            frame,
            changed_opportunity,
            working_opportunities.iloc[position + 1],
            config,
            pattern,
            evidence,
            min_usable_months=following_minimum,
            used_record_start=False,
            amplitude_pp=amplitude_pp,
            noise_pp=noise_pp,
            peak_invalid_climatology=peak_invalid_climatology,
            pixel_support_status=pixel_support_status,
        )
        candidates = (current_candidate, following_candidate)
        frozen = (frozen_rows.iloc[position], frozen_rows.iloc[position + 1])
        minimums = (current_minimum, following_minimum)
        acceptable = all(
            pd.notna(candidate["peak_month"])
            and candidate["peak_timing_status"] != "unresolved"
            and int(candidate["n_usable_months"]) >= minimum
            and candidate["status_reason"]
            not in {"insufficient_cycle_coverage", "no_previous_boundary"}
            and _peak_evidence_unchanged(candidate, frozen_row)
            for candidate, frozen_row, minimum in zip(
                candidates, frozen, minimums, strict=True
            )
        )
        if not acceptable:
            rows.at[position, "trough_refinement_reason"] = "atomic_rollback_cycle"
            _mark_pass1_fallback(rows, position)
            continue

        _preserve_refinement_columns(current_candidate, rows.iloc[position])
        _preserve_refinement_columns(following_candidate, rows.iloc[position + 1])
        # The adopted interval must never claim a month past the adopted
        # boundary: a later month in `boundary_candidates` can be a
        # genuinely plausible (but not the near-exact-tied) endpoint --
        # that is what makes it a candidate at all -- but once that month
        # belongs to the *next* cycle everywhere else in the report (peaks,
        # phase, wet-season classification), reporting it as still part of
        # this cycle's uncertainty interval contradicts the rest of the
        # export for the same calendar month. Clip to the adopted boundary;
        # the full, unclipped cluster remains available via
        # `trough_challenger_interval_end` for audit.
        adopted_candidates = tuple(
            date for date in refinement.boundary_candidates if date <= refinement.boundary
        )
        current_candidate["trough_interval_start"] = adopted_candidates[0]
        current_candidate["trough_interval_end"] = adopted_candidates[-1]
        current_candidate["trough_timing_status"] = _window_status(
            adopted_candidates, config.timing_identifiability_thresholds, allow_broad=True
        )
        current_candidate["timing_status"] = _aggregate_timing_status(
            current_candidate["peak_timing_status"],
            current_candidate["trough_timing_status"],
        )
        if (
            current_candidate.get("boundary_status") == "confirmed"
            and refinement.status != "confirmed"
        ):
            current_candidate["boundary_status"] = "provisional"
            current_candidate["status"] = "partial"
            if current_candidate.get("status_reason") == "ok":
                current_candidate["status_reason"] = "boundary_provisional"
        current_candidate["n_rewetting_pulses"] = len(refinement.pulse_months)
        if refinement.pulse_months:
            strongest = max(
                refinement.pulse_months,
                key=lambda month: float(frame.loc[month, "extent_pct"]),
            )
            current_candidate["secondary_peak_month"] = strongest
            current_candidate["secondary_peak_extent_pct"] = float(
                frame.loc[strongest, "extent_pct"]
            )
        current_candidate["trough_refinement_applied"] = True

        # Per-cell assignment, widening a column to object first only if it
        # cannot already hold a Timestamp: a column that was all-`np.nan` in
        # `rows` up to this point (e.g. every cycle so far had no secondary
        # peak) is float64-typed, and pandas' strict dtype checking refuses
        # to write a real Timestamp into a float64 cell/column rather than
        # silently upcasting it. A `datetime64` column already holds
        # Timestamps natively and must NOT be widened -- doing so turns
        # every date in that column into an object-dtype value that renders
        # as a full ISO timestamp instead of a plain date downstream.
        for position_, candidate in (
            (position, current_candidate), (position + 1, following_candidate)
        ):
            for column, value in candidate.items():
                if isinstance(value, pd.Timestamp) and not (
                    pd.api.types.is_datetime64_any_dtype(rows[column])
                    or rows[column].dtype == object
                ):
                    rows[column] = rows[column].astype(object)
                rows.at[position_, column] = value
        working_opportunities.iloc[position] = changed_opportunity

    return rows.loc[:, ANNUAL_COLUMNS]


def _is_zero_extent(frame: pd.DataFrame, month: pd.Timestamp, run: DryRun, config: DynamicHydroYearConfig) -> bool:
    """Whether a dry run sits at zero extent: at or below the measurement floor.

    The floor is the caller's measurement tolerance or one pixel of the
    valid area, whichever is larger, as the trough refinement uses.
    """
    floor = float(config.measurement_tolerance_pct)
    if "n_valid" in frame.columns and pd.notna(frame.at[month, "n_valid"]) and frame.at[month, "n_valid"] > 0:
        floor = max(floor, 100.0 / float(frame.at[month, "n_valid"]))
    return run.level_pct is not None and run.level_pct <= floor


def _report_dry_runs(frame: pd.DataFrame, rows: pd.DataFrame, config: DynamicHydroYearConfig) -> pd.DataFrame:
    """Report the dry run of each cycle's trough boundary (rule ``report_dry_run``).

    The run moves no boundary, date or peak. It may continue past the
    next boundary when a year has no wet season, and it stops at a cloudy
    reported peak of the next cycle (see ``find_dry_run``). Rule
    ``zero_low_end_status`` then re-dates the trough label of a boundary at
    the end of a dry low.
    """
    rows = rows.copy(deep=True).reset_index(drop=True)
    amplitude_pp, noise_pp = robust_scale(frame)
    runs: list[DryRun] = []
    for position in range(len(rows)):
        own = rows.at[position, "peak_month"]
        next_peak = None
        for later in range(position + 1, len(rows)):
            if pd.notna(rows.at[later, "peak_month"]):
                next_peak = pd.Timestamp(rows.at[later, "peak_month"])
                break
        trough = rows.at[position, "trough_month"]
        runs.append(
            find_dry_run(
                frame,
                None if pd.isna(trough) else pd.Timestamp(trough),
                noise_pp=noise_pp,
                amplitude_pp=amplitude_pp,
                previous_peak=pd.Timestamp(own) if pd.notna(own) else None,
                next_peak=next_peak,
            )
        )
    # Rule zero_low_end_status: a boundary at the end of a dry (zero-extent) low is
    # dated by where the low ends, not by how distinct its lowest month is:
    # every month of a dry run ties as the minimum, but the month before
    # water returns is identifiable.
    rows["trough_label_basis"] = pd.Series(
        ["lowest_month" if pd.notna(t) else None for t in rows["trough_month"]],
        index=rows.index, dtype=object,
    )
    for position, run in enumerate(runs):
        trough = rows.at[position, "trough_month"]
        if (
            run.end_status != "interval"
            or pd.isna(trough)
            or pd.Timestamp(trough) != run.end
            or run.start is None
            or run.start >= run.end
            or rows.at[position, "trough_timing_status"] not in ("broad", "unresolved")
            or not _is_zero_extent(frame, pd.Timestamp(trough), run, config)
        ):
            continue
        # The dry season ends somewhere from the last dry month of the run to
        # the month before the next peak: a noisy dry month can end the run
        # early, so the re-wetting month alone is not a safe upper bound. The
        # label is graded by that span and is never `point`.
        following_peak = (
            rows.at[position + 1, "peak_month"] if position + 1 < len(rows) else pd.NaT
        )
        last = (
            pd.Timestamp(following_peak) - pd.DateOffset(months=1)
            if pd.notna(following_peak) and pd.Timestamp(following_peak) > run.end
            else run.rewetting - pd.DateOffset(months=1)
        )
        status = _window_status((run.end, last), config.timing_identifiability_thresholds, allow_broad=True)
        if status == "unresolved":
            continue
        status = "interval" if status == "point" else status
        rows.at[position, "trough_label_basis"] = "end_of_dry_run"
        for column, value in (("trough_interval_start", run.end), ("trough_interval_end", last)):
            if not (pd.api.types.is_datetime64_any_dtype(rows[column]) or rows[column].dtype == object):
                rows[column] = rows[column].astype(object)
            rows.at[position, column] = value
        rows.at[position, "trough_timing_status"] = status
        peak = rows.at[position, "peak_timing_status"]
        rows.at[position, "timing_status"] = _aggregate_timing_status(
            peak if peak in _TIMING_STATUS_RANK else "unresolved", status
        )
    rows["dry_run_start_month"] = pd.to_datetime([r.start for r in runs])
    rows["dry_run_end_month"] = pd.to_datetime([r.end for r in runs])
    rows["rewetting_month"] = pd.to_datetime([r.rewetting for r in runs])
    rows["dry_run_months"] = pd.array([r.months for r in runs], dtype="Int64")
    rows["dry_end_status"] = [r.end_status for r in runs]
    return rows.loc[:, ANNUAL_COLUMNS]

"""Build docs/assets/example.svg, the animated example in the README and docs.

Runs HydroSeason on the committed Fitzroy and Lachlan records and draws what
it returned, so rebuild the picture after any change that moves results:

    python scripts/build_example_animation.py
"""
from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from hydroseason import run_hydroseason  # noqa: E402

EXTENT = REPO_ROOT / "case_studies" / "data" / "extent"
TARGET = REPO_ROOT / "docs" / "assets" / "example.svg"

LAND, SAND, WATER, LINE, PALE = "#24332c", "#dcc48c", "#3a97f2", "#7dbdfb", "#eef3ee"
WIDTH, PLOT_HEIGHT, PAD = 860, 150, 26
PLOT_WIDTH = WIDTH - 2 * PAD
FIRST_YEAR, N_MONTHS = 2005, 252
MONTH = PLOT_WIDTH / N_MONTHS

# The cover slides off the plot to reveal it: unlike an animated clip path,
# this works in every browser and in an <img>.
CSS = f"""
text{{font-family:"Atkinson Hyperlegible Next","Segoe UI",system-ui,-apple-system,sans-serif;fill:{PALE}}}
.name{{font-size:23px;font-weight:700}}.small{{font-size:16px;fill:#c9d4cb}}
.verdict{{font-size:20px;font-weight:700;fill:{SAND};animation:show 14s linear infinite}}
.cover{{animation:slide 14s linear infinite}}
@keyframes slide{{0%{{transform:translateX(0)}}42%,100%{{transform:translateX({PLOT_WIDTH + 4}px)}}}}
@keyframes show{{0%,40%{{opacity:0}}45%,97%{{opacity:1}}100%{{opacity:0}}}}
@media (prefers-reduced-motion:reduce){{.cover{{animation:none;transform:translateX({PLOT_WIDTH + 4}px)}}.verdict{{animation:none}}}}
"""


def _x(date: pd.Timestamp) -> float:
    """Left edge of a month on the plot."""
    return ((date.year - FIRST_YEAR) * 12 + date.month - 1) * MONTH


def _span(row) -> tuple[float, float]:
    """Left edge and width of the closed month interval ``start_date``..``end_date``."""
    left = _x(row.start_date)
    return left, _x(row.end_date) + MONTH - left


def _run(slug: str, name: str) -> dict[str, pd.DataFrame]:
    with tempfile.TemporaryDirectory() as folder:
        files = run_hydroseason(EXTENT / f"{slug}_30m.csv", output_dir=folder, aoi_name=name).artifacts
        tables = {
            "monthly": pd.read_csv(files.monthly_csv),
            "years": pd.read_csv(files.hydro_years_csv),
            "events": pd.read_csv(files.wet_event_csv),
            "spells": pd.read_csv(files.low_spells_csv),
        }
    for table in tables.values():
        for column in table.columns:
            if column == "date" or column in ("start_date", "end_date", "peak_date"):
                table[column] = pd.to_datetime(table[column])
    return tables


def _panel(tables: dict[str, pd.DataFrame], top: int) -> str:
    monthly = tables["monthly"].dropna(subset=["extent_pct"])
    scale = PLOT_HEIGHT / (math.sqrt(monthly["extent_pct"].max()) * 1.06)

    def y(extent: float) -> float:
        return PLOT_HEIGHT - math.sqrt(max(extent, 0)) * scale

    behind, front = [], []
    for i, year in enumerate(tables["years"].itertuples()):
        left, width = _span(year)
        if i % 2:
            behind.append(f'<rect x="{left:.1f}" width="{width:.1f}" height="{PLOT_HEIGHT}" fill="{PALE}" opacity=".07"/>')
        dash = "" if year.boundary_status == "confirmed" else ' stroke-dasharray="5 5" opacity=".75"'
        behind.append(f'<path d="M{left + width:.1f} 0V{PLOT_HEIGHT}" stroke="{SAND}" stroke-width="1.8"{dash}/>')
        if pd.notna(year.peak_date):
            front.append(f'<circle cx="{_x(year.peak_date) + MONTH / 2:.1f}" cy="{y(year.peak_extent_pct):.1f}" r="3.6" fill="{PALE}"/>')
    if tables["years"].empty:
        for event in tables["events"].itertuples():
            left, width = _span(event)
            behind.append(f'<rect x="{left:.1f}" width="{width:.1f}" height="{PLOT_HEIGHT}" fill="{PALE}" opacity=".2"/>')
        for spell in tables["spells"].itertuples():
            left, width = _span(spell)
            front.append(f'<rect x="{left:.1f}" y="{PLOT_HEIGHT - 9}" width="{width:.1f}" height="9" fill="{SAND}"/>')

    points = [(_x(m.date) + MONTH / 2, y(m.extent_pct)) for m in monthly.itertuples()]
    line = " ".join(f"{a:.1f},{b:.1f}" for a, b in points)
    water = (
        f'<polygon points="{points[0][0]:.1f},{PLOT_HEIGHT} {line} {points[-1][0]:.1f},{PLOT_HEIGHT}" fill="{WATER}" opacity=".38"/>'
        f'<polyline points="{line}" fill="none" stroke="{LINE}" stroke-width="2" stroke-linejoin="round"/>'
    )
    cover = (
        f'<g class="cover"><rect width="{PLOT_WIDTH + 4}" height="{PLOT_HEIGHT}" fill="{LAND}"/>'
        f'<path d="M0 0V{PLOT_HEIGHT}" stroke="{PALE}" stroke-width="2"/></g>'
    )
    base = top + PLOT_HEIGHT
    ticks = "".join(
        f'<text x="{PAD + _x(pd.Timestamp(year, 1, 1)):.1f}" y="{base + 21}" class="small">{year}</text>'
        for year in (2005, 2010, 2015, 2020, 2025)
    )
    return (
        f'<svg x="{PAD}" y="{top}" width="{PLOT_WIDTH}" height="{PLOT_HEIGHT}" overflow="hidden">'
        f'{"".join(behind)}{water}{"".join(front)}{cover}</svg>'
        f'<path d="M{PAD} {base}H{WIDTH - PAD}" stroke="{PALE}" opacity=".5"/>{ticks}'
    )


def build() -> str:
    fitzroy = _run("fitzroy_river_wa", "Fitzroy River (WA)")
    lachlan = _run("lachlan_river_nsw", "Lachlan River (NSW)")
    if fitzroy["years"].empty or not lachlan["years"].empty:
        raise SystemExit("The records no longer give one seasonal and one aseasonal result; choose new examples.")

    n_years = len(fitzroy["years"])
    confirmed = int((fitzroy["years"]["boundary_status"] == "confirmed").sum())
    seasonal = f"Seasonal: {n_years} water years, each with its own start and end"
    lines = f"Lines: where each year ends. Solid, confirmed ({confirmed}). Dashed, provisional ({n_years - confirmed})."
    aseasonal = (
        f"No reliable season: {len(lachlan['events'])} wet events, "
        f"longest low spell {lachlan['spells']['duration_months'].max()} months"
    )
    label = f"Two 21-year satellite records. Fitzroy River, WA. {seasonal}. Lachlan River, NSW. {aseasonal}."
    text = f'<text x="{PAD}" y="{{y}}" class="{{kind}}">{{words}}</text>'
    height = 628
    return "".join((
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" role="img" aria-label="{label}">',
        f"<style>{CSS}</style>",
        f'<rect width="{WIDTH}" height="{height}" rx="14" fill="{LAND}"/>',
        text.format(y=44, kind="name", words="Fitzroy River, WA"),
        text.format(y=73, kind="verdict", words=seasonal),
        _panel(fitzroy, 90),
        text.format(y=288, kind="small", words=lines),
        text.format(y=346, kind="name", words="Lachlan River, NSW"),
        text.format(y=375, kind="verdict", words=aseasonal),
        _panel(lachlan, 392),
        text.format(y=590, kind="small", words="Pale bands: wet events. Sand bars: low spells."),
        "</svg>\n",
    ))


if __name__ == "__main__":
    TARGET.write_text(build(), encoding="utf-8", newline="\n")
    print(f"Wrote {TARGET} ({TARGET.stat().st_size} bytes)")

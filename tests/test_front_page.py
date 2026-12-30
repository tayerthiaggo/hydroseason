"""The README, home page and animated example state what the committed results say."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

README = Path("README.md")
HOME = Path("docs/index.md")
ANIMATION = Path("docs/assets/example.svg")
YEARS = Path("docs/examples/fitzroy-river-wa/fitzroy-river-wa_hydro_years.csv")
SUMMARY = Path("tests/fixtures/v020/case_studies/main_summary.csv")
RAW = "https://raw.githubusercontent.com/tayerthiaggo/hydroseason/main/"


def test_example_numbers_match_the_committed_results():
    years = pd.read_csv(YEARS)
    confirmed = int((years["boundary_status"] == "confirmed").sum())
    provisional = len(years) - confirmed
    lachlan = pd.read_csv(SUMMARY).set_index("key").loc["lachlan_river_nsw"]
    events, spell = int(lachlan["n_events"]), int(lachlan["longest_low_spell_months"])

    svg = ANIMATION.read_text(encoding="utf-8")
    assert f"Seasonal: {len(years)} water years" in svg
    assert f"Solid, confirmed ({confirmed}). Dashed, provisional ({provisional})." in svg
    assert f"No reliable season: {events} wet events, longest low spell {spell} months" in svg
    for page in (README, HOME):
        text = page.read_text(encoding="utf-8")
        assert f"{len(years)} water years, {confirmed} with a confirmed end and {provisional} provisional" in text
        assert f"{events} wet events and a longest low spell of {spell} months" in text


def test_readme_year_end_range_matches_the_confirmed_years():
    years = pd.read_csv(YEARS, parse_dates=["end_date"])
    ends = years.loc[years["boundary_status"] == "confirmed", "end_date"]
    assert set(ends.dt.month) == {11, 12, 1}
    assert "fall anywhere from November to January" in " ".join(README.read_text(encoding="utf-8").split())


def test_readme_works_away_from_github():
    """PyPI shows this README too, where relative links and pictures break."""
    text = README.read_text(encoding="utf-8")
    targets = re.findall(r'(?:src|srcset|href)="([^"]+)"', text) + re.findall(r"\]\(([^)]+)\)", text)
    assert [t for t in targets if not t.startswith(("https://", "#"))] == []
    files = [t.removeprefix(RAW) for t in targets if t.startswith(RAW)]
    assert files and all(Path(f).is_file() for f in files)


def test_first_example_uses_a_committed_record():
    for page in (README, Path("docs/get-started.md")):
        parts = re.search(r'url = \("([^"]+)"\s+"([^"]+)"\)', page.read_text(encoding="utf-8"))
        url = "".join(parts.groups())
        assert url.startswith(RAW) and Path(url.removeprefix(RAW)).is_file(), page


def test_old_guide_links_still_lead_to_the_moved_sections():
    """These sections left the Usage Guide; links to them from outside must keep working."""
    moved = {
        "choosing-the-area-to-analyse",
        "dates-around-the-dry-season-low",
        "scientific-uncertainty-and-calibration-semantics",
        "post-selection-held-out-skill-seasonal_cv_skill",
        "benchmark-recoverability-vs-real-world-validation",
        "comparing-with-02x-outputs",
        "advanced-calling-the-building-blocks-directly",
        "extent-csv-core-install",
        "rasters-or-local-zarr",
        "dea-wofs-via-stac",
        "report-bundle",
        "advanced-dea-acquisition-internals",
        "canonical-mask-shape",
        "aoi-and-input-requirements",
        "1-fixed-historical-water-mask",
        "2-conservative-planning-footprint-wetplanningfootprint",
        "3-mask-cache-integrity-dual-composite-bundles",
    }
    table = Path("docs/guide.md").read_text(encoding="utf-8").split("## More detail")[1]
    assert sorted(re.findall(r'<span id="([^"]+)"></span>', table)) == sorted(moved)
    for page, anchor in re.findall(r"\]\(([\w-]+\.md)#([^)]+)\)", table):
        headings = re.findall(r"^#+ (.+)$", Path("docs", page).read_text(encoding="utf-8"), re.M)
        # Same rule the site uses to turn a heading into an anchor.
        slugs = {re.sub(r"[-\s]+", "-", re.sub(r"[^\w\s-]", "", h).strip().lower()) for h in headings}
        assert anchor in slugs, f"{page}#{anchor}"

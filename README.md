<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/tayerthiaggo/hydroseason/main/docs/assets/logo-dark.svg">
    <img src="https://raw.githubusercontent.com/tayerthiaggo/hydroseason/main/docs/assets/logo.svg" alt="hydroSeason" height="80">
  </picture>
</p>

<p align="center"><b>Find where each water year starts and ends, from satellite water maps.</b></p>

<p align="center">
  <a href="https://github.com/tayerthiaggo/hydroseason/actions/workflows/test.yml"><img src="https://github.com/tayerthiaggo/hydroseason/actions/workflows/test.yml/badge.svg" alt="Tests"></a>
  <a href="https://pypi.org/project/hydroseason/"><img src="https://img.shields.io/pypi/v/hydroseason?color=1b64be" alt="PyPI version"></a>
  <a href="https://pypi.org/project/hydroseason/"><img src="https://img.shields.io/badge/python-3.10%20to%203.13-1b64be" alt="Python 3.10 to 3.13"></a>
  <a href="https://github.com/tayerthiaggo/hydroseason/blob/main/LICENSE"><img src="https://img.shields.io/badge/licence-MIT-338ced" alt="Licence: MIT"></a>
  <a href="https://doi.org/10.5281/zenodo.21866898"><img src="https://zenodo.org/badge/DOI/10.5281/zenodo.21866898.svg" alt="DOI: 10.5281/zenodo.21866898"></a>
</p>

<p align="center">
  <a href="#try-it">Try it</a> &nbsp;&nbsp;
  <a href="https://tayerthiaggo.github.io/hydroseason/examples/fitzroy-river-wa.html">See a report</a> &nbsp;&nbsp;
  <a href="https://tayerthiaggo.github.io/hydroseason/">Documentation</a> &nbsp;&nbsp;
  <a href="#citing-and-licence">Cite</a>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/tayerthiaggo/hydroseason/main/docs/assets/example.svg" alt="Two 21-year satellite records drawn month by month. Fitzroy River, WA: seasonal, 21 water years, 7 with a confirmed end and 14 provisional. Lachlan River, NSW: no reliable season, 5 wet events and a longest low spell of 55 months." width="860">
</p>

<p align="center"><sub>Two real records, 2005 to 2025, as hydroSeason reads them. Height is the share of the mapped area under water, on a square-root scale.<br>Data: <a href="https://doi.org/10.26186/146257">DEA Water Observations</a>, Geoscience Australia, CC BY 4.0.</sub></p>

A water year is often cut on a fixed calendar date. The water does not keep to it: on the Fitzroy River, the confirmed year ends
fall anywhere from November to January. hydroSeason reads the dates from the water itself:

- **Is there a season?** It tests whether the water peaks and falls low in the same months, year after year.
- **If so, when does each year start and end?** Every year gets its own dates, and a mark that says how firm they are.
- **If not, what happened?** You get the wet events and the low spells. No calendar is forced on the river.

It is for hydrologists, ecologists and water managers. You get a report that opens in any browser, and tables for your own analysis.

## Try it

No data needed. This runs a real 21-year record in about ten seconds.

```bash
pip install hydroseason
```

```python
import pandas as pd
from hydroseason import run_hydroseason

url = ("https://raw.githubusercontent.com/tayerthiaggo/hydroseason/"
       "main/case_studies/data/extent/fitzroy_river_wa_30m.csv")

result = run_hydroseason(pd.read_csv(url), output_dir="fitzroy",
                         aoi_name="Fitzroy River (WA)")

print(result.analysis.regime.regime)   # seasonal
print(result.artifacts.html)           # open this file in a browser
```

Or look first, with nothing to install:
[Fitzroy River](https://tayerthiaggo.github.io/hydroseason/examples/fitzroy-river-wa.html) (seasonal),
[Lachlan River](https://tayerthiaggo.github.io/hydroseason/examples/lachlan-river-nsw.html) (no season) and
[Fitzroy River with rainfall](https://tayerthiaggo.github.io/hydroseason/examples/fitzroy-river-wa-rainfall.html).

## Use it on your river

| You have | Install | Pass to `run_hydroseason` |
|---|---|---|
| A monthly table of water extent | `pip install hydroseason` | The CSV file (`date`, `extent_pct`, optional `invalid_pct`) or a DataFrame |
| Monthly water maps (NetCDF or Zarr) | `pip install "hydroseason[raster]"` | The file, or an xarray object |
| Only an outline of your area, in Australia | `pip install "hydroseason[stac]"` | The polygon and two dates; it downloads DEA Water Observations |

The last one also runs from the command line:

```bash
hydroseason run --aoi catchment.geojson --aoi-name "My catchment" \
  --start-date 2005-01-01 --end-date 2025-12-01 \
  --output-dir output/report --cache-dir cache
```

A large area can take hours to download the first time. The cache keeps what is done, so a stopped run picks up again.
`hydroseason doctor` tells you which inputs your installation supports.

Each run writes the report, four CSV files (months, water years, wet events and low spells) and a run manifest that records the
method version and the checksums of your data. To go further:
[many areas at once](https://tayerthiaggo.github.io/hydroseason/guide/#many-aois-one-row-one-analysis),
[added rainfall](https://tayerthiaggo.github.io/hydroseason/guide/#4-add-rainfall-context-optional) and the
[notebooks](https://github.com/tayerthiaggo/hydroseason/tree/main/notebooks/).

## How it works

1. **Check the area.** Before a download, one quick read of the all-time water statistics checks that the area holds water often enough.
2. **Test for a season.** Circular Kuiper tests ask whether the yearly peaks *and* the yearly lows come back in the same calendar months.
3. **Date the years, or describe the events.** A seasonal record with at least seven resolved cycles gets a start and end for each year.
   Any other record gets wet events and low spells.
4. **Report.** Rainfall can be added for context. It never changes the answer, which comes from the water alone.

Every run uses one frozen method, `hydroseason-v0.3.0`. The [methods page](https://tayerthiaggo.github.io/hydroseason/methods/) gives
the exact rules and how they were tested, and the [case studies](https://tayerthiaggo.github.io/hydroseason/case-studies/) apply them to
five Australian catchments.

## What it cannot tell you

- **Flow, depth, volume or groundwater.** It sees the extent of surface water only.
- **An exact day.** The maps are monthly, and a date can be off by a month or more. A provisional year needs a closer look:
  [how far to trust the dates](https://tayerthiaggo.github.io/hydroseason/trusting-dates/).
- **How well it works outside Australia.** Your own data can come from anywhere, but the method has been tested on Australian rivers only.

## Questions and contributing

Questions, faults and ideas are welcome: [open an issue](https://github.com/tayerthiaggo/hydroseason/issues/new/choose).
To work on the code, start with
[CONTRIBUTING.md](https://github.com/tayerthiaggo/hydroseason/blob/main/CONTRIBUTING.md).

## Citing and licence

If hydroSeason helps your work, please cite it:

```bibtex
@software{tayer_hydroseason,
  author  = {Tayer, Thiaggo C.},
  title   = {HydroSeason: Remote-sensing-first hydrological year and season detection},
  year    = {2026},
  url     = {https://github.com/tayerthiaggo/hydroseason},
  doi     = {10.5281/zenodo.21866898}
}
```

This DOI covers all versions. To cite the exact one you used, see
[Citation](https://tayerthiaggo.github.io/hydroseason/citation/).

hydroSeason is free to use, change and share under the
[MIT licence](https://github.com/tayerthiaggo/hydroseason/blob/main/LICENSE). The example records keep their own licence, CC BY 4.0.

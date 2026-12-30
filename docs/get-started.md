# Get started

You need Python 3.10 to 3.13 and an internet connection. You do not need any
data: this page uses a real 21-year record of the Fitzroy River in Western
Australia.

## 1. Install

```bash
pip install hydroseason
```

## 2. Run it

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

It takes about ten seconds and writes everything to the folder `fitzroy`.

## 3. Read the report

Open the HTML file in a browser. It works offline, apart from the background
of the map when a report has one.

[![Top of the Fitzroy River report: the verdict, the key figures, a map and the timeline of water extent](assets/report-preview.png)](examples/fitzroy-river-wa.html)

- **The first box is the answer.** Here, the peaks and the lows come back in
  the same months, so the river is seasonal and each year gets its own dates.
- **The timeline shows each year.** A dashed line is where one water year ends
  and the next begins. Open markers mean that several months fit equally well.
- **Provisional years need a closer look.** Cloud, a gap or a weak season can
  make a date uncertain. See [How far to trust the dates](trusting-dates.md).

Compare it with the [Lachlan River](examples/lachlan-river-nsw.html), which has
no reliable season: its report shows wet events and low spells instead.

## 4. Use the tables

The same folder holds four CSV files. The water years are in
`fitzroy-river-wa_hydro_years.csv`:

```python
years = pd.read_csv(result.artifacts.hydro_years_csv)
print(years[["hy_year", "start_date", "end_date", "boundary_status"]].tail(3))
```

```text
    hy_year  start_date    end_date boundary_status
18     2023  2022-12-01  2024-01-01       confirmed
19     2024  2024-02-01  2024-11-01     provisional
20     2025  2024-12-01  2025-11-01     provisional
```

Dates are the first day of each month: this 2023 water year runs to the end of
January 2024. [Output files](report-columns.md) explains every column.

## 5. Use your own river

| You have | Install | Next |
|---|---|---|
| A monthly table of water extent | nothing more | [From a CSV](guide.md#1-from-a-csv-you-already-have) |
| Monthly water maps (NetCDF or Zarr) | `pip install "hydroseason[raster]"` | [From rasters](guide.md#2-from-rasters-netcdf-or-zarr) |
| Only an outline of your area, in Australia | `pip install "hydroseason[stac]"` | [Fetch DEA data](guide.md#3-fetch-dea-wofs-for-an-aoi) |

`pip install "hydroseason[all]"` installs everything. Run `hydroseason doctor`
to see which inputs your installation supports.

Not sure what outline to draw? Read
[Choosing the area to analyse](choosing-area.md) first.

# Choosing the area to analyse

HydroSeason reports on all the surface water inside the area you give it, so
the area decides what the dates mean. Choose it for the question you are
asking: a reach, a refuge, a planning zone, a subbasin or a whole catchment.

A study on the five case-study catchments compared 1,278 areas built from the
same 30 m pixels: whole catchments, HydroBASINS subbasins (Lehner and Grill
2013, [10.1002/hyp.9740](https://doi.org/10.1002/hyp.9740)) of about 4,800,
1,700 and 480 km², and square grid tiles of the same three sizes. Its
decision rules were fixed before any result was read.

**Grid tiles work as well as subbasins of the same size.** At matched size,
tiles and subbasins routed to per-year detection at the same rate (difference
−1.2 percentage points, 95% interval −5.1 to +2.5) and confirmed the same
share of cycle boundaries (+0.9 points, −0.6 to +2.5). You do not need to
redraw areas along drainage divides for the method to behave.

**Small areas detect the season but date it less consistently.** In the three
seasonal catchments, more than 92% of areas routed seasonal even when they
held very little water. Areas with fewer than about 100 water pixels in a typical month (about
0.09 km² of open water at 30 m) had a trough within one month of their
catchment's in only 38–45% of cases, against 80% or more for larger areas, and
fewer of their cycle boundaries were confirmed. This comparison was
exploratory, and part of the difference may be real local timing. Treat dates
from areas that small as indicative, and compare them with a larger area that
contains them.

**A whole catchment can hide seasonal parts.** The Lachlan routes aseasonal as
a whole, yet 16 of its 36 level-7 subbasins (about 1,700 km² each) route
seasonal, mostly in the upper catchment, with winter–spring peaks and summer
troughs. The subbasins that stay aseasonal hold about four times as much
water, so they dominate the catchment total. If a large catchment routes
aseasonal, run its subbasins before concluding it has no season; a catchment
that is aseasonal throughout (the Moonie: none of its 7 subbasins) stays
aseasonal when split.

**A catchment's dates describe most of its parts, not all.** In the seasonal
catchments, a quarter of level-7 subbasins (24.7%) had a typical trough month
more than one month from their catchment's. When the timing at a particular
reach or refuge matters, analyse that area as well.

**Borrow peaks more readily than troughs, and from the nearest larger area.**
A second study compared the dates year by year: each subbasin against the
subbasin one level up that contains it, and against its whole catchment.
- **Agreement within one month.** A subbasin's peak agreed with the subbasin
  containing it in 87% of cycles and with its catchment in 84%. Its trough
  boundary agreed in 81% and 73%.
- **Above about 100 water pixels a month.** The containing subbasin's peak
  and trough dates both agreed in at least 89% of cycles.
- **The whole catchment's trough boundary** fell below 80% agreement even for
  the largest subbasins.

If you need a place's dry-season boundary, run that place or the subbasin
just above it rather than borrowing the catchment's.

In practice:

- Prefer areas with at least a few hundred water pixels in a typical month
  when you need dates, not only a seasonal or aseasonal call.
- For a large catchment, also run its subbasins and compare. HydroBASINS
  level 7 is a convenient, citable set; `run_hydroseason_many` takes one row
  per subbasin.
- When you combine areas, sum their pixel counts rather than averaging
  percentages (see [How years are dated](hydrological-state.md)).

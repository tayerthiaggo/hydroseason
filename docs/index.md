---
title: Hydrological-year detection from satellite surface-water extent
hide:
  - navigation
  - toc
---

<div class="hero" markdown>

# Find where each water year starts and ends, from satellite water maps

HydroSeason reads the dates from the water itself, year by year. When a river
has no reliable season, it says so and gives you the wet events and low spells
instead.

[Try it in a minute](get-started.md){ .md-button .md-button--primary }
[See a real report](examples/fitzroy-river-wa.html){ .md-button }

</div>

![Two 21-year satellite records drawn month by month. Fitzroy River, WA: seasonal, 21 water years, 7 with a confirmed end and 14 provisional. Lachlan River, NSW: no reliable season, 5 wet events and a longest low spell of 55 months.](assets/example.svg){ .example width="860" height="628" }

<p class="caption" markdown>Two real records, 2005 to 2025, as HydroSeason reads them. Height is the share of the mapped area under water, on a square-root scale. Data: [DEA Water Observations](https://doi.org/10.26186/146257), Geoscience Australia, CC BY 4.0.</p>

<div class="doors" markdown>
<div markdown>

## Start

[Get started](get-started.md) runs a real record in about ten seconds.
The [Usage Guide](guide.md) then shows how to use your own table, your own
maps, or only an outline of your area.

</div>
<div markdown>

## Understand the results

See [how years are dated](hydrological-state.md),
[how far to trust the dates](trusting-dates.md), and what each
[output file](report-columns.md) holds.

</div>
<div markdown>

## Check the method

One frozen method, [written out in full](methods.md) with its tests, and
[case studies](case-studies/index.md) on five Australian catchments that you
can rebuild.

</div>
</div>

!!! note "What it measures"
    HydroSeason measures surface-water **extent**. It does not estimate
    discharge, depth, volume, or groundwater, and it has been tested on
    Australian rivers only.

Using it in your work? [Cite the software](citation.md). Stuck, or missing
something? [Open an issue](https://github.com/tayerthiaggo/hydroseason/issues/new/choose).

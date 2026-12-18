# India Data Finder

A search page for public datasets on India's economy and society. Type a topic (health,
agriculture, employment...) and see the datasets about it: **national datasets first, then
state-level sources**. Each entry gives the dataset's name, publisher, what it covers,
geographic level, years, how often it is updated, how to get it (free download, free with
registration, by application, or paid), its licence, and a link to the official page.

Live at https://jditommaso1.github.io/india-data-finder/ (once published).

It shares its look with [Policy Lab](https://jditommaso1.github.io/policy-lab/): the dark
"Cyan HUD" theme, frosted panels and the animated hexagon backdrop.

## What is in it

- **63 national datasets**: MoSPI's surveys and accounts (PLFS, HCES, ASI, ASUSE, NSS rounds,
  Time Use, national accounts, CPI, IIP), health and population (NFHS, Census, SRS, CRS, HMIS,
  LASI, IHDS), money, prices and budgets (RBI, Union Budget, Economic Survey, WPI, Labour
  Bureau, trade), sectors (agriculture, livestock, weather, forests, power, education, crime,
  elections, MGNREGA) and research compilations (SHRUG, ICRISAT district database, NDAP).
  Paid sources (CMIE, EPWRF, Indiastat, DGCI&S detail) are included and marked.
- **43 state-level sources** covering all 28 states and 8 union territories: each state's
  Directorate of Economics and Statistics, and its Economic Survey where that is published on a
  separate official site.

Every entry was checked against its official page, or the publisher's own release, in
December 2026. Several Indian government websites are slow or do not open from outside India;
the links are still their official addresses.

## Adding or correcting a dataset

The catalogue is plain text in `catalogue/`:

| File | What it holds |
| --- | --- |
| `national.yaml` | National datasets (the fields are explained at the top of the file) |
| `states.yaml` | State-level sources, each with its `state` |
| `topics.yaml` | The topics people can search for, and the words that find each one |
| `licenses.yaml` | The licence wording shown on the site |

Edit a file, then rebuild and test (needs [uv](https://docs.astral.sh/uv/)):

```
uv run python pipeline/build.py
uv run pytest
```

`build.py` checks every entry (all fields present, known topics and licences, a valid access
type, every state covered) and stops with a list of problems if anything is wrong. It then
writes `site/data/catalogue.json`, the backdrop and a version stamp into `site/index.html`.

To look at the site locally:

```
uv run python -m http.server 8010 --bind 127.0.0.1 -d site
```

then open http://127.0.0.1:8010/.

## Compare data

`site/compare.html` charts series from the Reserve Bank of India's two statistical handbooks
(*Handbook of Statistics on Indian States* and *Handbook of Statistics on the Indian Economy*,
2025-26 editions): find a table, pick up to 8 states or series, and switch between the values,
the % change from the year before and an index. The chart can be downloaded as CSV and shared
as a link. Every chart links to the RBI's own table and shows the notes printed under it, in the
RBI's words; the CSV carries them too. Monthly consumer prices from the statistics ministry
(MoSPI) are there as well.

The RBI's tables are read from the handbooks' PDFs by `pipeline/rbi_tables.py`:

1. Download the two whole-book PDFs from the RBI's publication pages in a browser (the RBI's
   server answers scripts with a bot check, so this step is by hand) and save them in `raw/rbi/`
   (not committed).
2. Run `uv run python pipeline/rbi_tables.py` (the first run reads every page, which takes about
   ten minutes; the pages are then kept next to the PDF), then `uv run python pipeline/build.py`.

A table is published only if every number in it reads cleanly: a row or column of years,
numbers (or a "no data" mark) in every cell, state names it recognises, and no figure that
appears twice with two values. Every other table on the RBI's list is given with the reason in
`data/rbi-tables-report.md`. Where the base year changes, both bases are kept and the chart
marks the break rather than joining them. Numbers printed in brackets are
refused, because the handbooks use brackets for small samples and alternative definitions. `pipeline/tests/test_compare.py` also checks a
handful of figures typed in by hand from the printed pages.

The monthly consumer prices come from MoSPI's open data service (`https://mcp.mospi.gov.in`, no
account needed) through `pipeline/mospi.py`:

    uv run python pipeline/mospi.py      # about 3 minutes
    uv run python pipeline/stamp.py

MoSPI publishes a new month around the 12th. Nothing is written unless every check passes: no
missing or repeated records, no missing month, and MoSPI's inflation rates equal to the change in its own
index. The tests also work out 216 of the RBI's yearly state inflation figures again from MoSPI's
monthly index.

GitHub does this by itself (`.github/workflows/update-mospi.yml`): it looks for new figures on the
12th to the 16th and the 24th of each month, runs the checks and the tests, and publishes only if
they all pass and a figure changed. It can commit nothing but the price tables and the version
stamp. It stops, and changes nothing, if a published figure has vanished, if more than 5% of them
changed, or if the newest month is incomplete; after looking into it, run the script by hand with
`--accept`. Run `git pull` before working on the site, because GitHub may have added a commit.

### District income

`pipeline/district_income.py` merges the district income (district domestic product) figures that
15 states and Puducherry publish separately, as PDFs and spreadsheets, into one set:
`site/data/compare/district-income.csv`, and the tables the Compare page draws.

1. Each state's file goes in `raw/ddp/` (not committed). `pipeline/district_sources.py` has the
   address of every file, the notes on each state, and the states still missing.
2. `uv run python pipeline/district_income.py` reads them (`--check` reads and checks only), then
   `uv run python pipeline/stamp.py`.

`pipeline/district_readers.py` has one reader per state. It stops if a row has the wrong number
of figures, a district is missing or a heading is not the expected one. Nothing is written unless
every table's districts add up to the total the state prints. The state totals are also compared
with the RBI's, and the page shows the differences. Odd figures are kept as printed, and noted.
Odisha and West Bengal only publish an older series (base 2004-05), so they are in separate tables.


A static site: `site/index.html`, `site/style.css` and `site/app.js`, no libraries. The search
runs in the browser: a query is matched to topics (through the words in `topics.yaml`), to
dataset names, keywords, publishers and descriptions. Naming a state (or picking it in the
State menu) shows that state's own sources first, then the national datasets that give figures
for each state: "Kerala health" lists Kerala's sources that cover health, then national health
datasets with state figures (NFHS, HMIS...). The search, state and access filter
are kept in the address bar, so a search can be shared as a link.

Pushing to `main` publishes `site/` to GitHub Pages (`.github/workflows/pages.yml`).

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

## How it works

A static site: `site/index.html`, `site/style.css` and `site/app.js`, no libraries. The search
runs in the browser: a query is matched to topics (through the words in `topics.yaml`), to
dataset names, keywords, publishers and descriptions. Naming a state (or picking it in the
State menu) shows that state's own sources first, then the national datasets that give figures
for each state: "Kerala health" lists Kerala's sources that cover health, then national health
datasets with state figures (NFHS, HMIS...). The search, state and access filter
are kept in the address bar, so a search can be shared as a link.

Pushing to `main` publishes `site/` to GitHub Pages (`.github/workflows/pages.yml`).

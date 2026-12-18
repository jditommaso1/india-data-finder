"""Checks on the RBI table reader and on the tables the Compare page loads."""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from build import STATES, UNION_TERRITORIES  # noqa: E402
from common import ROOT, SITE_DATA  # noqa: E402
from rbi_tables import BOOKS, STATE_NAMES, footnotes_of, Table, check, number, period, read_page, state_key  # noqa: E402

COMPARE = SITE_DATA / "compare"


def tables():
    index = json.loads((COMPARE / "index.json").read_text(encoding="utf-8"))
    return index, [json.loads((COMPARE / f"{t['id']}.json").read_text(encoding="utf-8")) for t in index["tables"]]


def test_periods_are_read_strictly():
    assert period("2004") == ("2004", "")
    assert period("2004-05") == ("2004-05", "")
    assert period("2023-24 (RE)") == ("2023-24", "RE")
    assert period("2024-25 BE") == ("2024-25", "BE")
    assert period("1999-2000") == ("1999-00", "")
    assert period("2004-06") is None           # not one year
    assert period("Item/Year") is None
    assert period("13554") is None             # a number, not a year


def test_numbers_and_no_data_marks():
    assert number("1,23,456") == 123456
    assert number("-370307") == -370307
    assert number("17.4*") == 17.4
    for mark in [".", "-", "–", "NA", ""]:
        assert number(mark) is None
    assert number("see note") == "see note"   # text is reported, never read as a number


def test_handbook_spellings_map_to_site_names():
    site = set(STATES) | set(UNION_TERRITORIES)
    for spelling in ["Andaman & Nicobar Islands", "Jammu & Kashmir", "Orissa", "Pondicherry", "NCT of Delhi", "Uttaranchal"]:
        assert STATE_NAMES[state_key(spelling)] in site
    assert STATE_NAMES[state_key("ALL INDIA")] == "All India"
    # every place the site lists can be recognised
    assert all(state_key(n) in STATE_NAMES for n in site)


def test_reader_rejects_what_it_cannot_read():
    t = Table("states", 99)
    read_page([["State", "2020", "2021"], ["Kerala", "1.0", "see note"]], t, 1)
    assert any("not a number" in p for p in check(t))
    t = Table("states", 98)
    read_page([["State", "Rural", "Urban"], ["Kerala", "1", "2"]], t, 1)
    assert any("neither a row nor a column of years" in p for p in check(t))


def test_reader_keeps_both_bases_where_the_base_year_changes():
    t = Table("economy", 1)
    read_page([
        ["Item/Year", "2021-22", "2022-23", "2022-23", "2023-24"],
        ["", "1", "2", "3", "4"],
        ["", "(Base Year: 2011-12)", "", "(Base Year: 2022-23)", ""],
        ["Gross Domestic Product", "23597399", "26890473", "26117627", "28983909"],
    ], t, 1)
    assert not check(t)
    assert t.columns == [("2021-22", "2011-12"), ("2022-23", "2011-12"), ("2022-23", "2022-23"), ("2023-24", "2022-23")]
    assert t.rows["Gross Domestic Product"][("2022-23", "2022-23")] == 26117627


def test_index_lists_every_table_file():
    index, data = tables()
    assert index["tables"], "no tables: run pipeline/rbi_tables.py"
    files = {p.stem for p in COMPARE.glob("*.json")} - {"index"}
    assert files == {t["id"] for t in index["tables"]}
    for entry, t in zip(index["tables"], data):
        assert entry["title"] == t["title"] and entry["rows"] == len(t["rows"])


def test_every_table_is_well_formed():
    site = set(STATES) | set(UNION_TERRITORIES) | {"All India", "All States and UTs", "All States", "Dadra and Nagar Haveli", "Daman and Diu"}
    _, data = tables()
    for t in data:
        n = len(t["periods"])
        assert n >= 2, t["id"]
        # In order on each base, and overall; a few years can be on both the old base and the new.
        keys = list(zip(t["periods"], t["bases"] or [""] * n))
        assert len(keys) == len(set(keys)), f"{t['id']}: a year appears twice on one base"
        for years in [list(dict.fromkeys(t["periods"]))] + [[p for p, b in keys if b == base] for _, base in keys]:
            assert years == sorted(years), t["id"]
        names = [r["name"] for r in t["rows"]]
        assert len(names) == len(set(names)), f"{t['id']}: a row name appears twice"
        for r in t["rows"]:
            assert len(r["values"]) == n, f"{t['id']} {r['name']}"
            assert all(v is None or (isinstance(v, (int, float)) and math.isfinite(v)) for v in r["values"])
        for p in range(n if not t.get("freq") else 0):     # months nobody published stay, as gaps in the line
            assert any(r["values"][p] is not None for r in t["rows"]), f"{t['id']}: {t['periods'][p]} has no figures"
        if t["kind"] == "states":
            assert set(names) <= site, f"{t['id']}: {set(names) - site}"
        if t["bases"]:
            assert len(t["bases"]) == n
        if t["kind"] == "districts":
            continue                                       # its sources are tested in test_districts.py
        assert t["source"]["table"].startswith("https://www.mospi.gov.in/" if t["book"] == "mospi" else "https://rbidocs.rbi.org.in/"), t["id"]


@pytest.mark.parametrize("name, year, value", [("All India", "2023", 18.4), ("Kerala", "2004", 15.2), ("Bihar", "2012", 27.7)])
def test_birth_rate_matches_the_rbi_table(name, year, value):
    """Spot checks typed in by hand from the RBI's Table 2 (State-wise Birth Rate, 2025-26 edition)."""
    _, data = tables()
    t = next((t for t in data if t["book"] == "states" and t["number"] == 2), None)
    if t is None:
        pytest.skip("States Table 2 is not published")
    row = next(r for r in t["rows"] if r["name"] == name)
    assert row["values"][t["periods"].index(year)] == value


# Figures checked by eye against the printed pages of the 2025-26 editions.
SPOT = [
    ("states", 21, "Andhra Pradesh", "2011-12", "", 37940203),     # GSDP, current prices, Rs lakh
    ("states", 21, "Kerala", "2018-19", "", 78828558),
    ("states", 21, "Uttar Pradesh", "2015-16", "", 117223005),
    ("states", 160, "Bihar", "2014-15", "", 11178),                # gross fiscal deficit, Rs crore
    ("states", 160, "West Bengal", "2009-10", "", 24955),
    ("economy", 5, "Andhra Pradesh", "1999-00", "1993-94", 112966),  # NSDP, both bases of 1999-00
    ("economy", 5, "Andhra Pradesh", "1999-00", "1999-00", 116360),
    ("economy", 5, "Bihar", "2004-05", "2004-05", 70167),
    ("states", 18, "Bihar", "2019-20", "", 8477),                  # pages without cell borders
    ("states", 18, "Telangana", "2012-13", "", None),
    ("states", 104, "Rajasthan", "2022", "", 26),
    ("states", 105, "Jharkhand", "2022-23", "", -147),
    ("states", 105, "Kerala", "2025-26", "", 51030.0),
    ("states", 134, "Daman and Diu", "2021-22", "", 5522.4),
    ("states", 134, "Daman and Diu", "2022-23", "", None),
    ("economy", 26, "Electricity", "2012-13", "2004-05", 155.2),   # headings change partway down
    ("economy", 26, "Electricity", "2012-13", "2011-12", 104.0),
    ("economy", 26, "Water Supply, Sewerage & Waste Management", "2025-26", "2022-23", 140.2),
    ("economy", 29, "Finished Steel", "2004-05", "1993-94", 263.5),
    ("economy", 29, "Steel", "2005-06", "2004-05", 107.0),
    ("economy", 29, "Fertilisers", "2025-26", "2011-12", 133.4),
    ("economy", 181, "Jul", "2022-23", "", 4989),                  # three tables on one page
    ("economy", 182, "Apr", "2018-19", "", 10472.93),
    ("economy", 185, "Total", "2024-25", "", 28127848),
    ("economy", 229, "Consumer Non-Durables", "2024-25", "2011-12", -1.5),
    ("economy", 16, "Cereals: Rice", "1968-69", "", 397.6),        # foodgrains, lakh tonnes
    ("economy", 16, "Total Foodgrains (5+6)", "2025-26", "", 3765.6),
]


@pytest.mark.parametrize("book, number, name, year, base, value", SPOT)
def test_figures_match_the_printed_page(book, number, name, year, base, value):
    _, data = tables()
    t = next((t for t in data if t["book"] == book and t["number"] == number), None)
    if t is None:
        pytest.skip(f"{book} table {number} is not published")
    row = next(r for r in t["rows"] if r["name"] == name)
    bases = t["bases"] or [""] * len(t["periods"])
    i = next(i for i, (p, b) in enumerate(zip(t["periods"], bases)) if p == year and b == base)
    assert row["values"][i] == value


def test_every_table_on_the_rbi_list_is_published_or_explained():
    index, _ = tables()
    report = (ROOT / "data" / "rbi-tables-report.md").read_text(encoding="utf-8")
    for book, total in (("states", 178), ("economy", 245)):
        part = report.split(f"## {BOOKS[book]['title']}\n")[1].split("\n## ")[0]
        refused = [int(n) for n in re.findall(r"^\| (\d+) \|", part, re.M)]
        published = [t["number"] for t in index["tables"] if t["book"] == book]
        assert sorted(refused + published) == list(range(1, total + 1))


def test_bracketed_figures_are_refused():
    assert number("(53.7)") == "(53.7)"        # a small survey sample, not minus 53.7
    assert number("-53.7") == -53.7


def test_footnotes_are_split_and_joined():
    notes, source, back = footnotes_of([
        "TABLE 1: X", "(Days)", "Year A B", "2004 1 2", "2005 3 4", "-: Not Available.",
        "Notes: 1. Figures for 2014 include", "2015 as well.", "2. A second note.", "Also see Notes on Tables.",
        "Source: Ministry of X,", "Government of India.", "62"])
    assert notes == ["-: Not Available.", "Figures for 2014 include 2015 as well.", "A second note."]
    assert source == "Ministry of X, Government of India."
    assert back


@pytest.mark.parametrize("book, number, text", [
    ("states", 18, "Andhra Pradesh and Telangana are reported separately from 2014–15 onwards"),
    ("economy", 132, "The exchange rate for Japanese Yen is in ₹ per 100 Yen."),
    ("economy", 132, "The Euro replaced the Deutsche Mark (D.M.) w.e.f. January 1, 1999."),
    ("economy", 181, "The data relate to investment in equities only."),
])
def test_footnotes_match_the_printed_page(book, number, text):
    _, data = tables()
    t = next(t for t in data if t["book"] == book and t["number"] == number)
    assert any(text in n for n in t["footnotes"])

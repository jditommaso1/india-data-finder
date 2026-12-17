"""Checks on the RBI table reader and on the tables the Compare page loads."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from build import STATES, UNION_TERRITORIES  # noqa: E402
from common import SITE_DATA  # noqa: E402
from rbi_tables import STATE_NAMES, Table, check, number, period, read_page, state_key  # noqa: E402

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
    assert number("(12.5)") == -12.5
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
        starts = [int(p[:4]) for p in t["periods"]]
        assert starts == sorted(starts), t["id"]
        names = [r["name"] for r in t["rows"]]
        assert len(names) == len(set(names)), f"{t['id']}: a row name appears twice"
        for r in t["rows"]:
            assert len(r["values"]) == n, f"{t['id']} {r['name']}"
            assert all(v is None or (isinstance(v, (int, float)) and math.isfinite(v)) for v in r["values"])
        for p in range(n):
            assert any(r["values"][p] is not None for r in t["rows"]), f"{t['id']}: {t['periods'][p]} has no figures"
        if t["kind"] == "states":
            assert set(names) <= site, f"{t['id']}: {set(names) - site}"
        if t["bases"]:
            assert len(t["bases"]) == n
        assert t["source"]["table"].startswith("https://rbidocs.rbi.org.in/"), t["id"]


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

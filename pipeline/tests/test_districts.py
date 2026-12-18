"""District income: the reading helpers, and the published files against figures looked up by hand
in the states' own publications. None of this needs the downloaded files."""
import csv
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import COMPARE  # noqa: E402
from district_income import ORDER, rbi_words, year_list  # noqa: E402
from district_readers import READERS, squash  # noqa: E402
from district_sources import MISSING, NOTES, SOURCES  # noqa: E402


@pytest.fixture(scope="module")
def tables():
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in COMPARE.glob("ddp-*.json")}


@pytest.fixture(scope="module")
def records():
    with open(COMPARE / "district-income.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def test_words_for_years_and_gaps():
    assert year_list(["2016-17", "2011-12", "2012-13"]) == "2011-12 to 2012-13, 2016-17"
    assert rbi_words([]) == "No RBI figure to check against"
    assert rbi_words([("2011-12", 0.0), ("2012-13", 0.0004)]) == "Same in every year"
    assert rbi_words([("2011-12", 0.0), ("2012-13", -0.05)]) == "Same in 1 of 2 years; widest gap −5.0% (2012-13)"
    assert squash("U S Nagar") == squash("U.S. Nagar")


def test_every_state_is_there_with_its_source(tables, records):
    assert {r["state"] for r in records} == set(READERS)
    assert not set(READERS) & {s for group in MISSING.values() for s in group}
    assert set(NOTES) <= set(READERS)
    assert all(url.startswith("https://") and title for title, url in SOURCES.values())
    known = {url for _, url in SOURCES.values()}
    assert all(set(r["source"].split(" | ")) <= known for r in records)
    for t in tables.values():
        states = {r["state"] for r in t["rows"]}
        assert states == set(t["sources"]) == set(t["stateNotes"]) == {c["state"] for c in t["coverage"]}
        for r in t["rows"]:
            assert r["name"] == f"{r['state']} (whole state)" if r.get("total") else r["name"].endswith(f" ({r['state']})")
            assert any(v is not None for v in r["values"]), r["name"]
            assert all(v is None or v > 0 for v in r["values"]), r["name"]


def test_old_and_new_base_years_are_never_mixed(tables, records):
    for r in records:
        assert r["base_year"] == ("2004-05" if r["state"] in ("Odisha", "West Bengal") else "2011-12")
    for name, t in tables.items():
        old = {r["state"] for r in t["rows"]} & {"Odisha", "West Bengal"}
        assert bool(old) == name.endswith("-2004")


def test_districts_add_up_to_the_state(tables):
    for name, t in tables.items():
        if "-pc-" in name:
            continue
        for state in t["sources"]:
            whole = next(r for r in t["rows"] if r.get("total") and r["state"] == state)
            for i, total in enumerate(whole["values"]):
                parts = [r["values"][i] for r in t["rows"] if r["state"] == state and not r.get("total")]
                if total is None:
                    assert not any(v is not None for v in parts)
                else:
                    assert abs(sum(v or 0 for v in parts) / total - 1) < 0.0025, f"{name} {state} {t['periods'][i]}"


def test_download_and_tables_agree(tables, records):
    """The one big file holds the same figures as the tables the page draws."""
    from_tables = sum(v is not None for t in tables.values() for r in t["rows"] if not r.get("total") for v in r["values"])
    columns = [c for c in records[0] if c.endswith(("_rs", "_crore"))]
    assert len(columns) == len(ORDER)
    assert from_tables == sum(r[c] != "" for r in records for c in columns)


def test_population_behind_per_capita_income_is_steady(records):
    """Net product divided by per capita income is a population. A misread figure would make it jump."""
    people = {}
    for r in records:
        for p in ("current", "constant"):
            net, each = r[f"nddp_{p}_rs_crore"], r[f"per_capita_income_{p}_rs"]
            if net and each:
                people[r["state"], r["district"], r["year"], p] = float(net) * 1e7 / float(each)
    assert len(people) > 6000
    for (s, d, y, p), n in people.items():
        before = people.get((s, d, f"{int(y[:4]) - 1}-{int(y[2:4]):02d}", p))
        assert before is None or 0.94 < n / before < 1.06, f"{s} {d} {y}"


@pytest.mark.parametrize("state, district, year, column, value", [
    ("Telangana", "Khammam", "2022-23", "gddp_current_rs_crore", 40802.66),           # Outlook 2024, Annexure 15
    ("Telangana", "Nizamabad", "2021-22", "gddp_constant_rs_crore", 19047.45),
    ("Maharashtra", "Latur", "2021-22", "gddp_constant_rs_crore", 30564),             # Economic Survey 2025-26, Annexure 3.9
    ("Maharashtra", "Nagpur", "2024-25", "per_capita_income_current_rs", 367805),
    ("Rajasthan", "Kota", "2015-16", "gddp_current_rs_crore", 21166.26),              # Table 1
    ("Punjab", "Patiala", "2016-17", "gddp_current_rs_crore", 29388.30),              # Table 6
    ("Uttarakhand", "Dehradun", "2020-21", "nddp_constant_rs_crore", 28990),          # Tables C and D, printed sideways
    ("Uttarakhand", "U S Nagar", "2019-20", "nddp_constant_rs_crore", 19503),         # odd, but this is what is printed
])
def test_figures_match_the_printed_page(records, state, district, year, column, value):
    hits = [float(r[column]) for r in records if (r["state"], r["district"], r["year"]) == (state, district, year)]
    assert hits == [pytest.approx(value, abs=0.006)]

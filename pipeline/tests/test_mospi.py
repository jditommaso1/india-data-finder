"""Checks on the monthly price tables downloaded from the statistics ministry (MoSPI)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import COMPARE  # noqa: E402
from mospi import check, compare, months_between, tidy  # noqa: E402


def load(name: str) -> dict:
    return json.loads((COMPARE / f"{name}.json").read_text(encoding="utf-8"))


def series(name: str, row: str, base: str) -> dict[str, float]:
    t = load(name)
    values = next(r["values"] for r in t["rows"] if r["name"] == row)
    return {p: v for p, b, v in zip(t["periods"], t["bases"] or [base] * len(values), values) if b == base and v is not None}


def test_months_run_without_a_break():
    assert months_between("2024-11", "2025-02") == ["2024-11", "2024-12", "2025-01", "2025-02"]
    for path in COMPARE.glob("mospi-*.json"):
        t = json.loads(path.read_text(encoding="utf-8"))
        bases = t["bases"] or [""] * len(t["periods"])
        for base in set(bases):
            mine = [p for p, b in zip(t["periods"], bases) if b == base]
            assert mine == months_between(mine[0], mine[-1]), t["id"]


def test_state_inflation_agrees_with_the_rbi():
    """The RBI's yearly state inflation (States Table 108) worked out again from MoSPI's monthly index:
    two sources that reached this site separately, one by PDF and one by download."""
    rbi = load("hsis-t108")
    compared = 0
    for row in rbi["rows"]:
        index = series("mospi-cpi-index-combined", row["name"], "2012")
        for p, value in zip(rbi["periods"], row["values"]):
            year = int(p[:4])
            if value is None or year > 2020:          # from 2021 the RBI uses part-years; see its footnotes
                continue
            def mean(y):
                got = [index[m] for m in months_between(f"{y}-04", f"{y + 1}-03") if m in index]
                return sum(got) / len(got)
            assert abs((mean(year) / mean(year - 1) - 1) * 100 - value) <= 0.0501, (row["name"], p)
            compared += 1
    assert compared == 216


def record(month="2026-01", index="104.0", inflation="4.00", **more):
    y, m = month.split("-")
    names = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
    return tidy({"base_year": "2024", "series": "Current", "year": y, "month": names[int(m) - 1], "state": "Kerala",
                 "sector": "Rural", "index": index, "inflation": inflation, **more})


def test_records_are_put_in_one_shape():
    assert record(state="NCT of Delhi")["state"] == "Delhi"
    assert record(state="The Dadra And Nagar Haveli And Daman And Diu")["state"] == "Dadra and Nagar Haveli and Daman and Diu"
    assert record()["month"] == "2026-01"
    assert record(index="0.0")["index"] is None       # a blank, not a price
    with pytest.raises(KeyError):
        record(state="Atlantis")


def test_lost_or_widely_changed_figures_stop_an_update():
    t = load("mospi-cpi-index-combined")
    edited = lambda f: {**t, "rows": [{**r, "values": [f(i, v) for i, v in enumerate(r["values"])]} for r in t["rows"]]}
    last = len(t["periods"]) - 1
    assert compare(t, t) == ([], 0, 0)
    problems, revised, added = compare(t, edited(lambda i, v: v + 1 if v and i == last else v))
    assert not problems and revised > 30 and added == 0              # the latest month revised: fine
    assert compare(t, edited(lambda i, v: None if i == last else v))[0]
    assert compare(t, edited(lambda i, v: v and v + 1))[0]
    assert compare(edited(lambda i, v: None if i == last else v), t)[2] > 30


def test_a_month_still_being_loaded_is_caught():
    rows = [record("2026-01"), record("2026-01", sector="Urban"), record("2026-02")]
    assert any("2026-02 lacks" in p for p in check(rows))
    assert not any("lacks" in p for p in check(rows + [record("2026-02", sector="Urban")]))


def test_bad_records_are_caught():
    before = record("2025-01", "100.0", None)
    ours = lambda rows: [p for p in check(rows) if "Kerala" in p]
    assert not ours([before, record()])
    assert any("inflation" in p for p in ours([before, record(inflation="5.00")]))
    assert any("twice" in p for p in ours([before, before]))
    assert any("out of range" in p for p in ours([record(index="1040")]))

"""Join every state's district income tables into one dataset, check it, and write it to the site.

    uv run python pipeline/district_income.py            read, check, write
    uv run python pipeline/district_income.py --check    read and check only

Checks, all reported and shown on the site:
  1. the districts add up to the state total printed in the same table;
  2. that total against the RBI's figure for the state and year (the RBI's are later revisions);
  3. gross product is never below net product;
  4. no district jumps in a way that suggests a misread or misplaced row.
A table that fails 1 or 3 stops the run. Differences under 2 and jumps under 4 are listed, because
states do revise and print odd figures.
"""
from __future__ import annotations

import csv
import json
import sys
from dataclasses import dataclass

from common import COMPARE, update_index
from district_readers import READERS, RUPEES, Table, read_state, squash
from district_sources import MISSING, NOTES, SOURCES

RBI = {"gddp-current": "hsis-t021", "gddp-constant": "hsis-t022", "nddp-current": "hsis-t023", "nddp-constant": "hsis-t024",
       "pc-current": "hsis-t019", "pc-constant": "hsis-t020"}


@dataclass
class Cell:
    value: float
    mark: str
    file: str
    page: int | str


def is_money(measure: str) -> bool:
    return not measure.startswith("pc")


def merge(tables: list[Table]) -> tuple[dict, dict]:
    """{(base, measure, year): {district: Cell}} and the same for state totals. A later edition
    replaces an earlier one for the whole year, never district by district."""
    cells: dict = {}
    totals: dict = {}
    for t in tables:
        for i, year in enumerate(t.years):
            key = (t.base, t.measure, year)
            mark = t.marks[i] if t.marks else ""
            cells[key] = {d: Cell(round(v[i] * t.unit, 2), mark, t.file, t.page) for d, v in t.rows.items()}
            totals[key] = Cell(round(t.total[i] * t.unit, 2), mark, t.file, t.page) if t.total else None
    return cells, totals


def sum_gap(t: Table, i: int) -> float | None:
    """How far the districts are from the printed total, as a share of it (None if none is printed)."""
    if not t.total or t.unit == RUPEES and not is_money(t.measure):
        return None
    return sum(v[i] for v in t.rows.values()) / t.total[i] - 1


def rbi_figures() -> dict:
    out = {}
    for measure, tid in RBI.items():
        t = json.loads((COMPARE / f"{tid}.json").read_text(encoding="utf-8"))
        for row in t["rows"]:
            for p, v in zip(t["periods"], row["values"]):
                if v is not None:
                    out[row["name"], measure, p] = v / 100 if is_money(measure) else v
    return out


def check(state: str, tables: list[Table], rbi: dict) -> dict:
    """Every check for one state: {"errors": [...], "sums": [...], "rbi": [...], "jumps": [...]}"""
    out = {"errors": [], "sums": [], "rbi": [], "jumps": []}
    for t in tables:
        for i, y in enumerate(t.years):
            gap = sum_gap(t, i)
            if gap is not None:
                out["sums"].append((t.base, t.measure, y, gap, t.file, t.page))
    cells, totals = merge(tables)
    for (base, measure, year), row in cells.items():
        total = totals[base, measure, year]
        value = total.value if total else sum(c.value for c in row.values()) if is_money(measure) else None
        ref = rbi.get((state, measure, year))
        if base == "2011-12" and value and ref:
            out["rbi"].append((measure, year, value / ref - 1))
        if measure.startswith("gddp"):
            net = cells.get((base, "n" + measure[1:], year), {})
            for d, c in row.items():
                if d in net and net[d].value > c.value and net[d].file == c.file:
                    out["errors"].append((state, d, year, measure))
        y = int(year[:4])
        before = cells.get((base, measure, f"{y - 1}-{y % 100:02d}"), {})
        shifts = sorted((c.value / before[d].value for d, c in row.items() if d in before))
        if shifts:
            mid = shifts[len(shifts) // 2]
            for d, c in row.items():
                if d in before and not 0.75 < c.value / before[d].value / mid < 1.33:
                    out["jumps"].append((d, measure, year, before[d].value, c.value))
    return out


# Printed figures that fail a check in the state's own book: looked up by hand and kept as printed.
KNOWN = {("Kerala", "Pathanamthitta", "2020-21", "gddp-constant"), ("Kerala", "Alappuzha", "2020-21", "gddp-constant")}
SUM_LIMIT = 0.0025            # Puducherry's two regions fall 0.2% short of its printed total; the rest add up

TITLES = {"gddp-current": "Gross District Domestic Product (Current Prices)", "gddp-constant": "Gross District Domestic Product (Constant Prices)",
          "nddp-current": "Net District Domestic Product (Current Prices)", "nddp-constant": "Net District Domestic Product (Constant Prices)",
          "pc-current": "Per Capita District Income (Current Prices)", "pc-constant": "Per Capita District Income (Constant Prices)"}
ORDER = ["pc-current", "pc-constant", "gddp-current", "gddp-constant", "nddp-current", "nddp-constant"]
MARKS = {"P": "provisional", "Q": "quick estimate", "A": "advance estimate", "FRE": "first revised estimate", "SRE": "second revised estimate",
         "TRE": "third revised estimate"}
GENERAL = [
    "Read by a program from each state’s own publications, then checked: every table’s districts add up to the total the state prints (Puducherry’s fall 0.2% short in two years; Uttarakhand and Maharashtra’s survey print no total).",
    "Compare districts within a state first. States share most district figures out using indicators such as workers and population, and not all do it the same way.",
    "District income is what is produced in a district, not what its residents earn. People who commute count where they work.",
]


def district_names(tables: list[Table]) -> dict[str, str]:
    """One spelling per district: the latest file's."""
    names: dict[str, str] = {}
    for t in tables:
        for d in t.rows:
            names[squash(d)] = d
    return names


def year_list(years: list[str]) -> str:
    """["2011-12", "2012-13", "2016-17"] -> "2011-12 to 2012-13, 2016-17" """
    runs: list[list[str]] = []
    for y in sorted(set(years)):
        if runs and int(y[:4]) == int(runs[-1][-1][:4]) + 1:
            runs[-1].append(y)
        else:
            runs.append([y])
    return ", ".join(r[0] if len(r) == 1 else f"{r[0]} to {r[-1]}" for r in runs)


def build(data: dict[str, list[Table]]) -> tuple[list[dict], list[dict]]:
    """The Compare tables, and one flat record per district and year for the download."""
    rbi = rbi_figures()
    out, flat = [], {}
    number = 0
    for base in ("2011-12", "2004-05"):
        for measure in ORDER:
            years = sorted({k[2] for ts in data.values() for k in merge(ts)[0] if k[:2] == (base, measure)})
            if not years:
                continue
            periods = [f"{y}-{(y + 1) % 100:02d}" for y in range(int(years[0][:4]), int(years[-1][:4]) + 1)]
            rows, notes, sources, coverage = [], {}, {}, []
            for state, tables in data.items():
                cells, totals = merge(tables)
                mine = {y: cells[base, measure, y] for y in periods if (base, measure, y) in cells}
                if not mine:
                    continue
                total = {y: totals[base, measure, y].value if totals[base, measure, y] else sum(c.value for c in mine[y].values()) if is_money(measure) else None
                         for y in mine}
                if any(v is not None for v in total.values()):
                    rows.append({"name": f"{state} (whole state)", "state": state, "total": True,
                                 "values": [None if total.get(y) is None else round(total[y], 2) for y in periods]})
                names = district_names(tables)
                by_key = {y: {squash(d): c for d, c in row.items()} for y, row in mine.items()}
                for key in sorted({k for row in by_key.values() for k in row}, key=lambda k: names[k]):
                    rows.append({"name": f"{names[key]} ({state})", "state": state,
                                 "values": [by_key[y][key].value if y in by_key and key in by_key[y] else None for y in periods]})
                    for y in by_key:
                        if key in by_key[y]:
                            c = by_key[y][key]
                            rec = flat.setdefault((state, names[key], y, base), {"status": set(), "sources": {}})
                            rec[measure] = c.value
                            if c.mark:
                                rec["status"].add(MARKS[c.mark])
                            rec["sources"][SOURCES[c.file][1]] = None
                result = check(state, tables, rbi)
                mine_rbi = [(y, d) for m, y, d in result["rbi"] if m == measure] if base == "2011-12" else []
                sources[state] = source_list(mine)
                notes[state] = state_notes(state, mine, mine_rbi, [j for j in result["jumps"] if j[1] == measure])
                coverage.append({"state": state, "years": year_list(list(mine)), "districts": max(len(r) for r in mine.values()),
                                 "rbi": rbi_words(mine_rbi)})
            number += 1
            old = base == "2004-05"
            title = TITLES[measure] + (": older series for " + " and ".join(c["state"] for c in coverage) if old else "")
            out.append({"id": f"ddp-{measure}{'-2004' if old else ''}", "book": "districts", "number": number, "title": title,
                        "unit": "₹ Crore" if is_money(measure) else "₹", "kind": "districts", "periods": periods, "bases": None, "marks": None, "rows": rows,
                        "notes": None, "footnotes": ([f"Constant prices are in {base} rupees."] if measure.endswith("constant") else []) + GENERAL,
                        "stateNotes": notes, "sources": sources, "coverage": coverage, "missing": None if old else MISSING,
                        "original": None, "backNotes": None, "source": {"table": "data/compare/district-income.csv"}})
    records = [{"state": s, "district": d, "year": y, "base_year": b, **{m: r.get(m) for m in ORDER}, "status": "; ".join(sorted(r["status"])),
                "source": " | ".join(r["sources"])} for (s, d, y, b), r in sorted(flat.items())]
    return out, records


def source_list(mine: dict[str, dict[str, Cell]]) -> list[dict]:
    """Each file used for a state, with the page and years taken from it."""
    used: dict = {}
    for y, row in mine.items():
        c = next(iter(row.values()))
        used.setdefault(c.file, []).append((y, c.page))
    return [{"title": SOURCES[f][0], "url": SOURCES[f][1], "years": year_list([y for y, _ in yp]),
             "pages": sorted({p for _, p in yp}) if all(isinstance(p, int) for _, p in yp) else None} for f, yp in used.items()]


def rbi_words(gaps: list[tuple[str, float]]) -> str:
    if not gaps:
        return "No RBI figure to check against"
    y, worst = max(gaps, key=lambda g: abs(g[1]))
    same = sum(abs(d) < 0.001 for _, d in gaps)
    if same == len(gaps):
        return "Same in every year"
    return f"Same in {same} of {len(gaps)} years; widest gap {worst * 100:+.1f}% ({y})".replace("-", "−", 1 if worst < 0 else 0)


def state_notes(state: str, mine: dict[str, dict[str, Cell]], gaps: list[tuple[str, float]], jumps: list[tuple]) -> list[str]:
    out = list(NOTES.get(state, []))
    marks: dict[str, list[str]] = {}
    for y, row in mine.items():
        m = next(iter(row.values())).mark
        if m:
            marks.setdefault(MARKS[m], []).append(y)
    if marks:
        out.append("Not yet final when published: " + ", ".join(f"{year_list(ys)} ({m})" for m, ys in marks.items()) + ".")
    off = [(y, d) for y, d in gaps if abs(d) >= 0.01]
    if off:
        out.append("The state total differs from the RBI’s later figure by 1% or more in " + ", ".join(f"{y} ({'+' if d > 0 else '−'}{abs(d) * 100:.1f}%)" for y, d in sorted(off))
                   + ". State estimates are revised for several years after they first appear.")
    if jumps:
        shown = sorted(jumps, key=lambda j: -abs(j[4] / j[3] - 1))[:6]
        out.append("Unusually large one-year changes, as printed by the state: " + ", ".join(f"{d} {y} ({'+' if b > a else '−'}{abs(b / a - 1) * 100:.0f}%)" for d, _, y, a, b in shown)
                   + ("." if len(shown) == len(jumps) else f", and {len(jumps) - len(shown)} more."))
    return out


def write(tables: list[dict], records: list[dict]) -> None:
    listed = []
    for t in tables:
        (COMPARE / f"{t['id']}.json").write_text(json.dumps(t, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
        places = " ".join(dict.fromkeys(r["name"].rsplit(" (", 1)[0] for r in t["rows"] if not r.get("total")))
        listed.append({"id": t["id"], "book": "districts", "number": t["number"], "title": t["title"], "unit": t["unit"], "kind": "districts", "from": t["periods"][0],
                       "to": t["periods"][-1], "rows": len(t["rows"]), "states": [c["state"] for c in t["coverage"]],
                       "alias": "gdp ddp gddp income" if "gddp" in t["id"] else "ddp nddp income" if "nddp" in t["id"] else "income gdp", "words": "districts " + places})
    n = len({r["state"] for r in records})                                      # Puducherry is one, and not a state
    update_index({"districts": {"title": "District income, merged from the states’ own publications", "short": "District income", "page": "",
                                "catalogue": None, "notes": None, "who": "the state", "publisher": "State governments’ statistics departments",
                                "states": n - 1, "districts": len({(r["state"], r["district"]) for r in records}), "figures": sum(r[m] is not None for r in records for m in ORDER)}}, listed)
    with open(COMPARE / "district-income.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["state", "district", "year", "base_year", "per_capita_income_current_rs", "per_capita_income_constant_rs", "gddp_current_rs_crore",
                    "gddp_constant_rs_crore", "nddp_current_rs_crore", "nddp_constant_rs_crore", "status", "source"])
        for r in records:
            w.writerow([r["state"], r["district"], r["year"], r["base_year"], *["" if r[m] is None else int(r[m]) if r[m] == int(r[m]) else r[m] for m in ORDER], r["status"], r["source"]])


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    rbi = rbi_figures()
    data, stop = {}, []
    for state in READERS:
        tables = data[state] = read_state(state)
        r = check(state, tables, rbi)
        stop += [f"{state} {m} {y}: districts are {g * 100:+.2f}% from the printed total ({f} p{p})" for _, m, y, g, f, p in r["sums"] if abs(g) > SUM_LIMIT]
        stop += [" ".join(e) + ": net is above gross" for e in r["errors"] if e not in KNOWN]
        print(f"{state}: {len(r['sums'])} printed totals add up; RBI " + (rbi_words([(f'{m} {y}', d) for m, y, d in r["rbi"]])))
    if stop:
        raise SystemExit("These need looking at before anything is written:\n  " + "\n  ".join(stop))
    tables, records = build(data)
    if "--check" in sys.argv:
        return
    write(tables, records)
    print(f"wrote {len(tables)} tables and {len(records)} district-years")


if __name__ == "__main__":
    main()

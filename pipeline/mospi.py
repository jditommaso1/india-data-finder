"""Download consumer prices from the statistics ministry (MoSPI) for the Compare page.

Reads MoSPI's open data service (https://mcp.mospi.gov.in), which needs no account, and writes
monthly tables next to the RBI's: site/data/compare/mospi-cpi-*.json and their index entries.

    uv run python pipeline/mospi.py            # download, check, write (about 3 minutes)
    uv run python pipeline/mospi.py --check    # download and check only, write nothing
    uv run python pipeline/mospi.py --saved    # rebuild from the last download
    uv run python pipeline/mospi.py --touch    # also record today's download date if no figure changed

Run pipeline/stamp.py afterwards. Nothing is written unless every check passes. GitHub runs this
every month and publishes the result (.github/workflows/update-mospi.yml).
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date

from common import COMPARE, ROOT, update_index
from rbi_tables import STATE_NAMES, state_key

SERVICE = "https://mcp.mospi.gov.in/"
SAVED = ROOT / "raw" / "mospi" / "cpi.json"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]
SECTORS = {"Combined": "rural and urban combined", "Rural": "rural", "Urban": "urban"}

BOOK = {
    "title": "Consumer Price Index (CPI)", "short": "MoSPI consumer prices",
    "page": "https://www.mospi.gov.in/cpi", "catalogue": "cpi", "notes": None, "who": "MoSPI",
    "publisher": "National Statistics Office, Ministry of Statistics and Programme Implementation (MoSPI)",
}


# ---------- the service ----------
class Service:
    """The few calls needed from MoSPI's service (the Model Context Protocol over HTTP)."""

    def __init__(self) -> None:
        self.session = None
        self._post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "data-client", "version": "1"}}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _post(self, body: dict) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "User-Agent": "Mozilla/5.0"}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        with urllib.request.urlopen(urllib.request.Request(SERVICE, json.dumps(body).encode(), headers), timeout=60) as r:
            self.session = r.headers.get("Mcp-Session-Id") or self.session
            raw = r.read().decode("utf-8")
        if raw.lstrip().startswith("{"):
            return json.loads(raw)
        answers = [json.loads(line[5:]) for line in raw.splitlines() if line.startswith("data:")]
        return next((a for a in answers if "id" in a), {})

    def page(self, filters: dict) -> dict:
        """One page of CPI records; a request that fails is tried again a few times."""
        problem = ""
        for wait in (0, 2, 5, 15):
            time.sleep(wait)
            try:
                answer = self._post({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                    "name": "get_data", "arguments": {"dataset": "CPI", "filters": filters}}})
                data = json.loads("".join(c.get("text", "") for c in answer["result"]["content"]))
                if "data" in data and "meta_data" in data:
                    return data
                problem = str(data)[:300]
            except (urllib.error.URLError, TimeoutError, ConnectionError, KeyError, ValueError) as e:
                problem = repr(e)
        raise SystemExit(f"MoSPI's service did not answer {filters}: {problem}")

    def records(self, **filters) -> list[dict]:
        rows, n = [], 1
        while True:
            got = self.page({**filters, "page": n})
            rows += got["data"]
            if n >= got["meta_data"]["totalPages"]:
                break
            n += 1
            time.sleep(0.2)
        if len(rows) != got["meta_data"]["totalRecords"]:
            raise SystemExit(f"{filters}: got {len(rows)} of {got['meta_data']['totalRecords']} records")
        return rows


def download() -> dict:
    service = Service()
    new = {"base_year": "2024", "division_code": 0, "limit": 100}         # division 0 is the overall index
    rows = service.records(base_year="2012", series="Current", subgroup_code="0.99", limit=200)
    for year in range(2025, date.today().year + 1):                       # this series is asked for by year
        rows += service.records(**new, series="Current", year=year)
    rows += service.records(**new, series="Back", state_code=1)           # All India, 2013 to 2024
    return {"fetched": date.today().isoformat(), "rows": [tidy(r) for r in rows]}


def tidy(r: dict) -> dict:
    """One record in the same shape whichever base it is on."""
    key = re.sub(r"^the ", "", state_key(r["state"]))
    number = lambda v: None if v in (None, "") else float(v)
    index = number(r["index"]) or None                # a price index of 0 is a blank (Arunachal Pradesh, March 2020)
    return {"base": r.get("baseyear") or r["base_year"], "series": r.get("series", "Current"),
            "month": f"{int(r['year'])}-{MONTHS.index(r['month']) + 1:02d}", "state": STATE_NAMES[key],
            "sector": r["sector"], "index": index, "inflation": number(r["inflation"])}


# ---------- checks ----------
def check(rows: list[dict]) -> list[str]:
    problems = []
    at = {}
    for r in rows:
        k = (r["base"], r["state"], r["sector"], r["month"])
        if k in at:
            problems.append(f"{k} appears twice")
        at[k] = r
    if {r["sector"] for r in rows} != set(SECTORS):
        problems.append("the sectors are not Rural, Urban and Combined")
    for base in ("2012", "2024"):
        mine = [r for r in rows if r["base"] == base]
        months = sorted({r["month"] for r in mine})
        if not mine or months != months_between(months[0], months[-1]):
            problems.append(f"base {base}: a month is missing altogether")
            continue
        if len({r["state"] for r in mine}) < 36:
            problems.append(f"base {base}: fewer states than expected")
        # A month still being loaded at MoSPI's end has some states but not others.
        last = [{(r["state"], r["sector"]) for r in mine if r["month"] == m and r["index"] is not None} for m in months[-2:]]
        if len(last) == 2 and last[0] - last[1]:
            problems.append(f"base {base}: {months[-1]} lacks figures {months[-2]} has, such as {sorted(last[0] - last[1])[0]}")
    for k, r in at.items():
        if r["index"] is not None and not 50 < r["index"] < 500:
            problems.append(f"{k}: index {r['index']} is out of range")
        # MoSPI's inflation rate should be the change in its own index over 12 months.
        before = at.get((*k[:3], f"{int(k[3][:4]) - 1}{k[3][4:]}"))
        if before and before["index"] and r["index"] and r["inflation"] is not None:
            change = (r["index"] / before["index"] - 1) * 100
            # The index is published rounded (one decimal in the back series, two in the new one) but
            # the rate is worked out before rounding: allow exactly what that rounding could do.
            half = 0.05 if r["series"] == "Back" else 0.005
            rounding = 100 * half * (1 + r["index"] / before["index"]) / before["index"]
            if abs(change - r["inflation"]) > rounding + 0.0051:
                problems.append(f"{k}: inflation {r['inflation']} but the index rose {change:.2f}%")
    return problems


def compare(old: dict, new: dict) -> tuple[list[str], int, int]:
    """What changed from the published table: figures that vanished, how many were revised, how
    many are new. MoSPI revises the latest months; a wide change means something else is wrong."""
    def figures(t: dict) -> dict:
        bases = t["bases"] or [""] * len(t["periods"])
        return {(r["name"], p, b): v for r in t["rows"] for p, b, v in zip(t["periods"], bases, r["values"]) if v is not None}
    was, now = figures(old), figures(new)
    gone = sorted(k for k in was if k not in now)
    revised = sum(1 for k, v in was.items() if k in now and now[k] != v)
    problems = [f"{new['id']}: {len(gone)} published figures are gone, such as {gone[0]}"] if gone else []
    if revised > len(was) * 0.05:
        problems.append(f"{new['id']}: {revised} of {len(was)} published figures changed")
    return problems, revised, len(now) - len(was) + len(gone)


def months_between(first: str, last: str) -> list[str]:
    a, b = (int(m[:4]) * 12 + int(m[5:]) - 1 for m in (first, last))
    return [f"{n // 12}-{n % 12 + 1:02d}" for n in range(a, b + 1)]


# ---------- the tables ----------
GAP = ("No state figures were published for April and May 2020, at the start of the COVID-19 lockdown "
       "(Manipur, Nagaland and Puducherry also lack June 2020), so lines break there.")
GAP_RATE = (GAP[:-1] + ", and again a year later, when there was nothing to compare with.")
LADAKH = "On base 2012, Jammu and Kashmir includes Ladakh; on base 2024 they are separate."


def table(number: int, slug: str, title: str, unit: str, kind: str, columns: list[tuple[str, str]],
          rows: list[dict], notes: list[str], fetched: str) -> dict:
    two = len({b for _, b in columns}) > 1
    return {"id": f"mospi-cpi-{slug}", "book": "mospi", "number": number, "title": title, "unit": unit,
            "kind": kind, "freq": "month", "periods": [m for m, _ in columns],
            "bases": [b for _, b in columns] if two else None, "marks": None, "rows": rows, "notes": None,
            "footnotes": notes, "original": None, "backNotes": None, "fetched": fetched,
            "source": {"book": BOOK["title"], "page": BOOK["page"], "catalogue": BOOK["catalogue"], "table": BOOK["page"]}}


def build(data: dict) -> list[dict]:
    rows, fetched = data["rows"], data["fetched"]
    now = [r for r in rows if r["series"] == "Current"]
    out = []
    for field, unit in (("index", "Index"), ("inflation", "% change from a year earlier")):
        for sector, words in SECTORS.items():
            at = {(r["state"], r["month"], r["base"]): r[field] for r in now if r["sector"] == sector}
            columns = []
            for base in ("2012", "2024"):
                months = sorted({m for (_, m, b), v in at.items() if b == base and v is not None})
                columns += [(m, base) for m in months_between(months[0], months[-1])]
            names = sorted({s for (s, _, _), v in at.items() if v is not None}, key=lambda s: (s != "All India", s))
            shown = [{"name": s, "values": [at.get((s, m, b)) for m, b in columns]} for s in names]
            if field == "index":
                title = f"Consumer Price Index by state, monthly ({words})"
                notes = ["The index is 100 on average in its base year, 2012 or 2024. The two are separate series and are "
                         "not joined here; 2025 is on both."]
            else:
                title = f"Inflation (CPI) by state, monthly ({words})"
                notes = ["Inflation is the change in the index from the same month a year earlier, as published by MoSPI: on "
                         "base 2012 to December 2025, then on base 2024, which uses a newer basket of goods and services."]
            notes += [GAP if field == "index" else GAP_RATE, LADAKH]
            out.append(table(len(out) + 1, f"{field}-{sector.lower()}", title, unit, "states", columns, shown, notes, fetched))
    india = {(r["sector"], r["month"]): r["index"] for r in rows if r["base"] == "2024" and r["state"] == "All India"}
    months = sorted({m for _, m in india})
    out.append(table(len(out) + 1, "india", "Consumer Price Index, All India: rural and urban, monthly", "Index, 2024 = 100",
                     "items", [(m, "2024") for m in months],
                     [{"name": s, "values": [india.get((s, m)) for m in months]} for s in SECTORS],
                     ["One base throughout: the figures before 2025 are MoSPI's back series on base 2024.",
                      "Choose “% change” to see inflation. Figures before 2025 are rounded to one decimal, so a rate worked out "
                      "from them can differ by up to about 0.2 from the one MoSPI published."], fetched))
    return out


def main(args: list[str]) -> None:
    started = time.time()
    if "--saved" in args:
        data = json.loads(SAVED.read_text(encoding="utf-8"))
    else:
        data = download()
        SAVED.parent.mkdir(parents=True, exist_ok=True)
        SAVED.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    problems = check(data["rows"])
    if problems:
        raise SystemExit("Nothing written:\n  " + "\n  ".join(problems[:20]))
    latest = max(r["month"] for r in data["rows"])
    print(f"{len(data['rows'])} records, latest month {latest}, all checks passed, {time.time() - started:.0f} seconds")
    if "--check" in args:
        return
    tables, entries, problems = build(data), [], []
    for i, t in enumerate(tables):
        path = COMPARE / f"{t['id']}.json"
        if not path.exists():
            continue
        old = json.loads(path.read_text(encoding="utf-8"))
        found, revised, added = compare(old, t)
        problems += found
        if revised or added:
            print(f"{t['id']}: {added} new figures, {revised} revised")
        if {**old, "fetched": ""} == {**t, "fetched": ""} and "--touch" not in args:
            tables[i] = old                           # nothing changed: keep the old date
    if problems and "--accept" not in args:
        raise SystemExit("Nothing written (run with --accept if these changes are right):\n  " + "\n  ".join(problems))
    for t in tables:
        path = COMPARE / f"{t['id']}.json"
        path.write_text(json.dumps(t, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        entries.append({"id": t["id"], "book": "mospi", "number": t["number"], "title": t["title"], "unit": t["unit"],
                        "kind": t["kind"], "freq": "month", "from": t["periods"][0], "to": max(t["periods"]),
                        "rows": len(t["rows"]), "alias": "cpi prices", "words": "mospi nso inflation cost of living retail month"})
    update_index({"mospi": BOOK}, entries)
    print(f"wrote {len(entries)} tables")


if __name__ == "__main__":
    main(sys.argv[1:])

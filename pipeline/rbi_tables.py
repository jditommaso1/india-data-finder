"""Read the RBI handbook tables out of their PDFs, check them, and write them for the Compare page.

The RBI's two statistical handbooks are the first source of the Compare page:
  - Handbook of Statistics on Indian States       (whole-book PDF named 0HSIS..., tables nT_HSI...)
  - Handbook of Statistics on the Indian Economy  (whole-book PDF named 0HSIE..., tables nT_HBIE...)

The RBI's server will not hand these files to a script (it answers with a bot check), so a
person downloads them in a browser and saves them into raw/rbi/ (ignored by git). Then:

    uv run python pipeline/rbi_tables.py            # reads raw/rbi/*.pdf
    uv run python pipeline/build.py                 # restamps the site

Each table is read page by page and its pages joined. A table is published only if every check
passes (see `check`): a header row of years, numbers in every cell (or a known "no data" mark),
and, for state tables, only state and union territory names we recognise. Everything else is
listed with the reason in data/rbi-tables-report.md, so nothing is dropped silently.

Writes site/data/compare/index.json (the list of tables) and site/data/compare/<id>.json.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from common import ROOT, SITE_DATA

RAW = ROOT / "raw" / "rbi"
OUT = SITE_DATA / "compare"
REPORT = ROOT / "data" / "rbi-tables-report.md"

BOOKS = {
    "states": {
        "title": "Handbook of Statistics on Indian States",
        "short": "RBI States handbook",
        "page": "https://www.rbi.org.in/Scripts/AnnualPublications.aspx?head=Handbook%20of%20Statistics%20on%20Indian%20States",
        "catalogue": "rbi-states-handbook",
        "prefix": "hsis",
    },
    "economy": {
        "title": "Handbook of Statistics on the Indian Economy",
        "short": "RBI Indian Economy handbook",
        "page": "https://www.rbi.org.in/Scripts/AnnualPublications.aspx?head=Handbook%20of%20Statistics%20on%20Indian%20Economy",
        "catalogue": "rbi-economy-handbook",
        "prefix": "hsie",
    },
}

# Spellings the handbooks use -> the names the site uses. Units that no longer exist keep their
# own names (Dadra & Nagar Haveli and Daman & Diu merged in 2020; tables differ in how they show it).
STATE_NAMES = {
    "andaman and nicobar islands": "Andaman and Nicobar Islands", "andhra pradesh": "Andhra Pradesh",
    "arunachal pradesh": "Arunachal Pradesh", "assam": "Assam", "bihar": "Bihar",
    "chandigarh": "Chandigarh", "chhattisgarh": "Chhattisgarh", "delhi": "Delhi", "nct of delhi": "Delhi",
    "goa": "Goa", "gujarat": "Gujarat", "haryana": "Haryana", "himachal pradesh": "Himachal Pradesh",
    "jammu and kashmir": "Jammu and Kashmir", "jharkhand": "Jharkhand", "karnataka": "Karnataka",
    "kerala": "Kerala", "ladakh": "Ladakh", "lakshadweep": "Lakshadweep", "madhya pradesh": "Madhya Pradesh",
    "maharashtra": "Maharashtra", "manipur": "Manipur", "meghalaya": "Meghalaya", "mizoram": "Mizoram",
    "nagaland": "Nagaland", "odisha": "Odisha", "orissa": "Odisha", "puducherry": "Puducherry",
    "pondicherry": "Puducherry", "punjab": "Punjab", "rajasthan": "Rajasthan", "sikkim": "Sikkim",
    "tamil nadu": "Tamil Nadu", "telangana": "Telangana", "tripura": "Tripura",
    "uttar pradesh": "Uttar Pradesh", "uttarakhand": "Uttarakhand", "uttaranchal": "Uttarakhand",
    "west bengal": "West Bengal",
    "dadra and nagar haveli and daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
    "dadra and nagar haveli": "Dadra and Nagar Haveli",
    "daman and diu": "Daman and Diu",
    "all india": "All India", "india": "All India",
    "nct delhi": "Delhi", "chattisgarh": "Chhattisgarh", "arunanchal pradesh": "Arunachal Pradesh",
    "dadar and nagar haveli and daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
    "daman and diu and dadra and nagar haveli": "Dadra and Nagar Haveli and Daman and Diu",
    "dadar and nagar haveli": "Dadra and Nagar Haveli",
    "jammu and kashmir ut": "Jammu and Kashmir",
    "all states and uts": "All States and UTs", "all states": "All States",
}
# Rows in state tables that group states (regions, zones, sub-totals). They are left out, and
# the report says so; the table's own All India row is kept.
GROUP_ROW = re.compile(r"\b(region|zone|sub[- ]?total|total|north[- ]east(ern)?[- ]?(i+|states)?|special category|general category|union territories|states)\b", re.I)
MISSING = {"", ".", "..", "-", "–", "—", "na", "n.a.", "n.a", "@", "*", "#"}
TITLE = re.compile(r"^\s*TABLE\s*(\d+)\s*[:.\-]?\s*(.*)$", re.I)
CONT = re.compile(r"\((?:contd|concld|continued|concluded)\.?\)\s*$", re.I)
# 2004 | 2004-05 | 2004-2005, optionally followed by a mark such as (P), RE, BE or *.
PERIOD = re.compile(r"^((?:19|20)\d\d)(?:\s*[-–]\s*((?:19|20)?\d\d))?\s*(\(?[A-Za-z*#@]{1,4}\)?\s*)?$")
BASE = re.compile(r"base\s*(?:year)?\s*[:\-]?\s*((?:19|20)\d\d(?:\s*-\s*(?:19|20)?\d\d)?)", re.I)


def clean(cell) -> str:
    return re.sub(r"\s+", " ", str(cell or "")).strip()


def label(name: str) -> str:
    """Join words the PDF broke across lines ('Chhattis- garh' -> 'Chhattisgarh')."""
    return re.sub(r"(?<=[a-z])- (?=[a-z])", "", clean(name)).replace("`", "₹")


def state_key(name: str) -> str:
    n = label(name).lower().replace("&", " and ").replace("*", "").replace("#", "")
    n = re.sub(r"\(.*?\)", " ", n)
    n = re.sub(r"[^a-z ]", " ", n)
    return re.sub(r"\s+", " ", n).strip()


def period(label: str) -> tuple[str, str] | None:
    """'2004-05 (RE)' -> ('2004-05', 'RE'); None if the label isn't a year."""
    m = PERIOD.match(clean(label))
    if not m:
        return None
    start, end, mark = m.group(1), m.group(2), (m.group(3) or "").strip(" ()")
    if end:
        end = end[-2:]
        if (int(start[-2:]) + 1) % 100 != int(end):
            return None
        return f"{start}-{end}", mark
    return start, mark


def number(cell: str) -> float | None | str:
    """A number, None for a 'no data' mark, or the original text if it is neither."""
    s = clean(cell).replace(",", "")
    s = re.sub(r"(?<=\d)\s*[*#@^]+$", "", s)          # footnote marks after a number
    if s.lower() in MISSING:
        return None
    if re.fullmatch(r"\(-?\d+(\.\d+)?\)", s):         # (12.3) is used for negatives
        s = "-" + s.strip("()").lstrip("-")
    try:
        return float(s)
    except ValueError:
        return clean(cell)


@dataclass
class Table:
    book: str
    number: int
    title: str = ""
    unit: str = ""
    pages: list[int] = field(default_factory=list)
    columns: list[tuple[str, str]] = field(default_factory=list)   # (period, base) in order
    marks: dict[tuple[str, str], str] = field(default_factory=dict)
    rows: dict[str, dict[tuple[str, str], float | None]] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    abbreviations: dict[str, str] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"{BOOKS[self.book]['prefix']}-t{self.number:03d}"


def is_numbering(row: list[str]) -> bool:
    """The row of column numbers (1, 2, 3, ...) printed under many headers."""
    filled = [c for c in row if c]
    return len(filled) >= 2 and all(re.fullmatch(r"\(?\d{1,2}\)?", c) for c in filled)


def base_of(row: list[str]) -> list[str] | None:
    """For a row such as '(Base Year: 2011-12)' over some columns and '(Base Year: 2022-23)'
    over the rest, the base of each column (a base carries to the right, as merged cells come out
    as one filled cell and empty ones). None if the row names no base."""
    if not any(BASE.search(c) for c in row):
        return None
    bases, current = [], ""
    for c in row:
        m = BASE.search(c)
        if m:
            current = re.sub(r"\s", "", m.group(1))
            current = (period(current) or (current, ""))[0]
        bases.append(current)
    return bases


def put(table: Table, name: str, key: tuple[str, str], cell: str, page_no: int) -> None:
    v = number(cell)
    if isinstance(v, str):
        table.problems.append(f"page {page_no}: '{v}' in '{name}' is not a number")
        return
    values = table.rows.setdefault(name, {})
    if name not in table.order:
        table.order.append(name)
    if key in values and values[key] != v:
        table.problems.append(f"page {page_no}: '{name}' has two different figures for {key[0]} (it appears twice)")
    values[key] = v


def preamble(table: Table, rows: list[list[str]]) -> None:
    for r in rows:
        text = " ".join(c for c in r if c)
        if not text or TITLE.match(text) or CONT.search(text):
            continue
        if text.startswith("(") and text.endswith(")") and not BASE.search(text) and not table.unit \
                and UNIT_WORDS.search(text):
            table.unit = label(text.strip("() "))


def read_across(rows: list[list[str]], at: int, table: Table, page_no: int) -> None:
    """Years across the top, one row per state or item."""
    preamble(table, rows[:at])
    header = rows[at]
    bases = [""] * len(header)
    body = rows[at + 1:]
    while body and (is_numbering(body[0]) or base_of(body[0])):
        bases = base_of(body[0]) or bases
        body = body[1:]
    cols = []
    for j, c in enumerate(header[1:], start=1):
        if not c:
            cols.append(None)
            continue
        p, mark = period(c)
        key = (p, bases[j] if j < len(bases) else "")
        cols.append(key)
        if key not in table.columns:
            table.columns.append(key)
        if mark:
            table.marks[key] = mark
    for r in body:
        name = label(r[0])
        cells = r[1:]
        if not name:
            if any(cells):
                table.problems.append(f"page {page_no}: a row of numbers without a name")
            continue
        if re.match(r"^(notes?|source|also see|\d+\.)\b", name, re.I):
            break
        if not any(cells):
            continue                                  # a sub-heading inside the table
        for key, cell in zip(cols, cells):
            if key is None:
                if cell:
                    table.problems.append(f"page {page_no}: a number under a column without a year")
                continue
            put(table, name, key, cell, page_no)


def read_down(rows: list[list[str]], at: int, table: Table, page_no: int, raw: list[list] | None = None) -> None:
    """Years down the side, one column per state or item; the column names may take several
    header rows ('Primary articles' over 'of which: Food articles')."""
    head = rows[:at]
    raw = raw or rows
    keep, keep_raw = [], []
    bases = None
    for r, rr in zip(head, raw[:at]):
        text = " ".join(c for c in r if c)
        if TITLE.match(text) or is_numbering(r):
            continue
        if base_of(r) and not any(c and not BASE.search(c) for c in r):
            bases = base_of(r)
            continue
        if sum(1 for c in r if c) == 1 and r[0] == "" and text.startswith("(") or (r[0] and not any(r[1:]) and text.startswith("(")):
            preamble(table, [r])
            continue
        keep.append(r)
        keep_raw.append(rr)
    # A heading merged across several columns comes out as its text in the first cell and None in
    # the others: carry it to the right. A None under a filled cell is a heading merged downward
    # instead, and stays empty.
    for k, (r, rr) in enumerate(zip(keep, keep_raw)):
        for j in range(1, len(r)):
            if j < len(rr) and rr[j] is None and not r[j]:
                above = keep[k - 1][j] if k and j < len(keep[k - 1]) else ""
                if not above:
                    r[j] = r[j - 1]
    width = max(len(r) for r in rows)
    names = []
    for j in range(1, width):
        parts = []
        for r in keep:
            c = r[j] if j < len(r) else ""
            if c and c.lower() not in {"of which", "of which:"} and c not in parts:
                parts.append(c)
        names.append(label(": ".join(parts)))
    base = (bases or [""])[-1] if bases else ""
    left_out = set()
    for r in rows[at:]:
        first = r[0]
        b = base_of(r)
        if b and not period(first):
            base = next((x for x in b if x), base)
            continue
        if is_numbering(r):
            continue
        cells = r[1:]
        found = period(first) if first else None
        if not found:
            if any(number(c) not in (None,) and not isinstance(number(c), str) for c in cells):
                left_out.add(first or "(no label)")
            if re.match(r"^(notes?|source|also see)\b", first, re.I):
                break
            continue
        p, mark = found
        key = (p, base)
        if key not in table.columns:
            table.columns.append(key)
        if mark:
            table.marks[key] = mark
        for j, cell in enumerate(cells):
            name = names[j] if j < len(names) else ""
            if not name:
                if cell:
                    table.problems.append(f"page {page_no}: a column of numbers without a name")
                continue
            put(table, name, key, cell, page_no)
    if left_out:
        table.notes.append(f"page {page_no}: rows that are not years were left out ({', '.join(sorted(left_out)[:4])})")


def read_page(grid: list[list], table: Table, page_no: int) -> None:
    """Add one page's grid of cells to `table`, noting anything that doesn't fit the pattern."""
    raw = [r for r in grid if any(clean(c) for c in r)]
    rows = [[clean(c) for c in r] for r in raw]
    for i, r in enumerate(rows):
        found = [period(c) for c in r[1:] if c]
        if len(found) >= 2 and all(found):
            return read_across(rows, i, table, page_no)
    years_down = [i for i, r in enumerate(rows) if r and period(r[0])]
    if len(years_down) >= 2:
        return read_down(rows, years_down[0], table, page_no, raw)
    table.problems.append(f"page {page_no}: neither a row nor a column of years (a layout the reader doesn't handle)")


def drop_empty_columns(t: Table) -> None:
    """A year the RBI has a heading for but no figures yet (e.g. the latest year) is left out."""
    t.columns = [c for c in t.columns if any(r.get(c) is not None for r in t.rows.values())]


def check(t: Table) -> list[str]:
    """Why the table can't be published (empty if it can)."""
    out = list(dict.fromkeys(t.problems))
    if not t.rows:
        out.append("no rows of data")
    if t.columns:
        starts = [int(p[:4]) for p, _ in t.columns]
        if starts != sorted(starts):
            out.append("the years are not in order")
    known = [state_key(n) in STATE_NAMES for n in t.order]
    if sum(known) >= 20:
        odd = [n for n, k in zip(t.order, known) if not k and not GROUP_ROW.search(n)]
        if odd:
            out.append("unrecognised state names: " + ", ".join(odd[:5]))
        mapped = [STATE_NAMES[state_key(n)] for n, k in zip(t.order, known) if k]
        twice = sorted({m for m in mapped if mapped.count(m) > 1})
        if twice:
            out.append("a state appears twice: " + ", ".join(twice[:3]))
    else:
        short = [n for n in t.order if re.fullmatch(r"[A-Z&]{1,4}", n) and n not in t.abbreviations]
        if short:
            out.append("column names are abbreviations the page doesn't explain: " + ", ".join(short[:5]))
        if any(len(n) > 90 for n in t.order):
            out.append("a series name runs together several headings")
        if any(re.match(r"^year\b", n, re.I) for n in t.order):
            out.append("the page prints the table twice side by side (a column of years is read as a series)")
        parents = [n for n in t.order if any(o.startswith(n + ": ") for o in t.order)]
        if parents:
            out.append("a heading is used both on its own and over other columns: " + ", ".join(parents[:3]))
    if not any(v is not None for r in t.rows.values() for v in r.values()):
        out.append("no numbers at all")
    return out


def to_json(t: Table, links: dict) -> dict:
    is_states = sum(state_key(n) in STATE_NAMES for n in t.order) >= 20
    book = BOOKS[t.book]
    rows = []
    for name in t.order:
        if is_states and state_key(name) not in STATE_NAMES:
            continue                                  # a region or sub-total (see GROUP_ROW)
        shown = STATE_NAMES[state_key(name)] if is_states else t.abbreviations.get(name, name)
        rows.append({"name": shown, "values": [t.rows[name].get(c) for c in t.columns]})
    if not is_states:
        tidy = [re.sub(r":\s*\d+(\.\d+)?$", "", re.sub(r"^(?:(?:[A-Z]\d?|\d{1,2}|[IVX]{1,4})[.)]|\d{1,2})\s+(?=\S)", "", r["name"])) for r in rows]
        if len(set(tidy)) == len(tidy) and all(tidy):
            for r, n in zip(rows, tidy):
                r["name"] = n
    if is_states:                                     # states alphabetically, All India first
        totals = ["All India", "All States and UTs", "All States"]
        rows.sort(key=lambda r: (totals.index(r["name"]) if r["name"] in totals else len(totals), r["name"]))
    return {
        "id": t.id, "book": t.book, "number": t.number, "title": t.title, "unit": t.unit,
        "kind": "states" if is_states else "items",
        "periods": [p for p, _ in t.columns],
        "bases": [b for _, b in t.columns] if any(b for _, b in t.columns) else None,
        "marks": [t.marks.get(c, "") for c in t.columns] if t.marks else None,
        "rows": rows,
        "notes": t.notes or None,
        "source": {"book": book["title"], "page": book["page"], "catalogue": book["catalogue"],
                   "table": links.get("pdf") or links.get("xlsx") or book["page"], "pages": t.pages},
    }


def listing(book: str) -> dict[int, dict]:
    """Each table's title and official links, from the handbook's page on the RBI site.

    The page itself downloads fine (only the files behind it are guarded); a copy is kept in
    raw/rbi/<book>-listing.html.
    """
    import html as htmllib
    from urllib.request import Request, urlopen

    path = RAW / f"{book}-listing.html"
    if not path.exists():
        req = Request(BOOKS[book]["page"], headers={"User-Agent": "Mozilla/5.0"})
        path.write_bytes(urlopen(req, timeout=60).read())
    page = path.read_text(encoding="utf-8", errors="replace")
    out = {}
    for tr in re.split(r"<tr>", page):
        m = re.search(r">\s*(?:<a[^>]*>)?\s*Table\s*(\d+)\s*:?\s*([^<]+?)\s*(?:</a>)?\s*</td>", tr)
        if not m:
            continue
        links = dict((ext.lower(), url) for url, ext in re.findall(r"href='(https://rbidocs[^']+\.(PDF|XLSX))'", tr, re.I))
        title = re.sub(r"\s+", " ", htmllib.unescape(m.group(2)).replace("\xa0", " ")).strip()
        out[int(m.group(1))] = {"title": title, **links}
    if not out:
        raise SystemExit(f"Found no tables on the RBI page for the {book} handbook; delete {path.name} and retry")
    return out


def book_of(pdf_path: Path, first_text: str) -> str:
    name = pdf_path.name.upper()
    if "HSIS" in name or re.match(r"\d+T_HSI", name) or "INDIAN STATES" in first_text.upper():
        return "states"
    if "HSIE" in name or "HBIE" in name or "INDIAN ECONOMY" in first_text.upper():
        return "economy"
    raise SystemExit(f"{pdf_path.name}: can't tell which handbook this is")


def pages_of(path: Path) -> list[dict]:
    """Each page's first lines and its grids of cells. Reading a 450-page book takes several
    minutes, so the result is kept next to the PDF (raw/rbi/<name>.pages.json) and reused while
    the PDF is unchanged."""
    import pdfplumber

    cache = path.with_suffix(".pages2.json")
    stamp = f"{path.stat().st_size}:{int(path.stat().st_mtime)}"
    if cache.exists():
        data = json.loads(cache.read_text(encoding="utf-8"))
        if data.get("stamp") == stamp:
            return data["pages"]
    pages = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            # None marks a cell merged into the one on its left; '' is a cell that is really empty.
            grids = [[[None if c is None else clean(c) for c in row] for row in g] for g in page.extract_tables() if g and len(g) > 2]
            pages.append({"head": text.splitlines()[:8], "text": text, "grids": grids})
    cache.write_text(json.dumps({"stamp": stamp, "pages": pages}, ensure_ascii=False), encoding="utf-8")
    return pages


ABBR = re.compile(r"(?:^|[;,]\s*|\s{2,}|:\s+)([A-Z][A-Za-z&]{0,4})\s*[:=]\s*([A-Z][A-Za-z ,&'()/-]{2,70}?)(?=\s*(?:[;.]|$|,?\s+[A-Z][A-Za-z&]{0,4}\s*[:=]))", re.M)


def abbreviations(text: str) -> dict[str, str]:
    """Footnote keys such as 'AC: All Commodities; PA: Primary Articles'."""
    out = {}
    for line in text.splitlines():
        for m in ABBR.finditer(line):
            key, value = m.group(1), m.group(2).strip(" ,")
            if key.isupper() and len(value) > len(key) + 2:
                out.setdefault(key, value)
    return out


UNIT_WORDS = re.compile(r"₹|`|\$|crore|lakh|million|billion|thousand|tonne|hectare|per |per cent|percent|%|number|kms?\b|kg|kilometre|millimet|bales|nos\.?|index|ratio|days|years|metre|kwh|mw\b|gw\b", re.I)
QUALIFIER = re.compile(r"prices|as at|outstanding|end-|base", re.I)


def unit_from(head: list[str]) -> str:
    """The unit printed in brackets under a table's title, e.g. '(₹ Lakh)'; a qualifier such as
    '(As at end-March)' is added after it."""
    unit, extra = "", []
    for line in head[1:6]:
        for m in re.finditer(r"\(([^()]{2,60})\)", line):
            text = label(m.group(1)).strip()
            if UNIT_WORDS.search(text) and not unit:
                unit = text
            elif QUALIFIER.search(text) and not re.search(r"current prices|constant prices|base", text, re.I):
                extra.append(text)
    return " · ".join([u for u in [unit] + extra if u])


def read_pdf(path: Path) -> list[Table]:
    pages = pages_of(path)
    book = book_of(path, " ".join(" ".join(p["head"]) for p in pages[:3]))
    tables: dict[int, Table] = {}
    current: Table | None = None
    for i, page in enumerate(pages, start=1):
        m = next((TITLE.match(line) for line in page["head"][:6] if TITLE.match(line)), None)
        if not page["grids"]:
            continue
        if m:
            n = int(m.group(1))
            current = tables.setdefault(n, Table(book, n))
            title = CONT.sub("", m.group(2)).strip(" :")
            if title and not current.title:
                current.title = title
            if not current.pages:
                current.unit = unit_from(page["head"])
        if current is None:
            continue
        current.pages.append(i)
        for g in page["grids"]:
            read_page(g, current, i)
        current.abbreviations.update(abbreviations(page.get("text", "")))
    return list(tables.values())


# Short forms people search with, added to a table's search words when its title or series use
# the long form.
SHORT_FORMS = {
    "gross state domestic product": "gsdp gdp", "net state domestic product": "nsdp income",
    "gross domestic product": "gdp", "net domestic product": "ndp", "gross state value added": "gsva gva",
    "gross value added": "gva", "consumer price index": "cpi inflation prices", "wholesale price index": "wpi inflation prices",
    "industrial production": "iip industry", "balance of payments": "bop", "per capita": "income",
    "non-performing": "npa", "fiscal deficit": "gfd deficit", "foreign direct investment": "fdi",
    "foodgrains": "food grains", "exchange rate": "rupee dollar forex", "foreign exchange": "forex",
    "credit-deposit": "cd ratio", "inflation": "cpi prices",
}


def search_words(title: str, names: list[str]) -> str:
    text = " ".join([title] + names).lower()
    extra = {v for k, v in SHORT_FORMS.items() if k in text}
    return " ".join(sorted(extra))


def main(paths: list[Path]) -> None:
    if not paths:
        paths = sorted(p for p in RAW.glob("*") if p.suffix.lower() == ".pdf")
    if not paths:
        raise SystemExit(f"No PDFs found. Save the handbooks into {RAW}")
    published, rejected = [], []
    links = {}
    for path in paths:
        for t in read_pdf(path):
            if t.book not in links:
                links[t.book] = listing(t.book)
            info = links[t.book].get(t.number)
            if info:
                t.title = info["title"]
            else:
                t.problems.append("not on the RBI's list of tables for this edition")
            drop_empty_columns(t)
            (rejected if check(t) else published).append(t)
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    index = []
    for t in sorted(published, key=lambda t: (t.book, t.number)):
        data = to_json(t, links[t.book].get(t.number, {}))
        (OUT / f"{t.id}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        first = next((p for p in data["periods"]), "")
        names = [r["name"] for r in data["rows"]] if data["kind"] == "items" else []
        index.append({"id": t.id, "book": t.book, "number": t.number, "title": t.title, "unit": t.unit,
                      "kind": data["kind"], "from": first, "to": data["periods"][-1], "rows": len(data["rows"]),
                      "alias": search_words(t.title, []),
                      "words": " ".join(filter(None, [search_words("", names), " ".join(names)[:600]]))})
    (OUT / "index.json").write_text(json.dumps({"books": {k: {kk: v[kk] for kk in ("title", "short", "page", "catalogue")}
                                                          for k, v in BOOKS.items()},
                                                "tables": index}, ensure_ascii=False, indent=1), encoding="utf-8")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# RBI handbook tables: what the Compare page uses", "",
             "Written by `pipeline/rbi_tables.py`. A table is published only if every check passes.", ""]
    for book in BOOKS:
        ok = [t for t in published if t.book == book]
        bad = [t for t in rejected if t.book == book]
        if not ok and not bad:
            continue
        lines += [f"## {BOOKS[book]['title']}", "", f"{len(ok)} tables published, {len(bad)} not published.", ""]
        noted = [t for t in ok if t.notes]
        if noted:
            lines += ["Published, with parts left out:", ""]
            for t in sorted(noted, key=lambda t: t.number):
                lines.append(f"- Table {t.number} ({t.title}): {'; '.join(t.notes[:2])}")
            lines.append("")
        if bad:
            lines += ["| Table | Title | Why not |", "|---|---|---|"]
            for t in sorted(bad, key=lambda t: t.number):
                lines.append(f"| {t.number} | {t.title} | {'; '.join(check(t)[:2])} |")
            lines.append("")
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"published {len(published)} tables, left out {len(rejected)} (see {REPORT.relative_to(ROOT)})")


if __name__ == "__main__":
    main([Path(a) for a in sys.argv[1:]])

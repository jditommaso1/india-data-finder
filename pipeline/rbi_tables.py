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
listed with the reason in data/rbi-tables-report.md, and so is any table on the RBI's own list
that was not found in the PDF, so nothing is dropped silently.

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
TITLE_LINE = re.compile(r"^\s*TABLE\s*(\d+)\s*[:.]\s*(\S.*)$", re.I)   # a title, not 'Table 5 shows'
CONT = re.compile(r"\((?:contd|concld|continued|concluded)\.?\)\s*$", re.I)
# 2004 | 2004-05 | 2004-2005, optionally followed by a mark such as (P), RE, BE or *.
PERIOD = re.compile(r"^((?:19|20)\d\d)(?:\s*[-–]\s*((?:19|20)?\d\d))?\s*(\(?[A-Za-z*#@]{1,4}\)?\s*)?$")
BASE = re.compile(r"base\s*(?:year)?\s*[:\-]?\s*((?:19|20)\d\d(?:\s*-\s*(?:19|20)?\d\d)?)", re.I)


def clean(cell) -> str:
    return re.sub(r"\s+", " ", str(cell or "")).strip()


def label(name: str) -> str:
    """Join words the PDF broke across lines ('Chhattis- garh' -> 'Chhattisgarh', 'Non- Durables' ->
    'Non-Durables'), and print months alike ('Jun.' and '. Jun' -> 'Jun')."""
    name = re.sub(r"(?<=[a-z])- (?=[a-z])", "", clean(name)).replace("`", "₹").replace("Non- ", "Non-")
    return re.sub(r"^(?:\. )?(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?$", r"\1", name)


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
    # (12.3) stays text, so the table is refused: the handbooks use brackets for small survey
    # samples and for figures on another definition, and print negatives with a minus sign.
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
    footnotes: list[str] = field(default_factory=list)             # the RBI's own, as printed
    original: str = ""                                             # where the RBI says it got the data
    back_notes: bool = False                                       # 'Also see Notes on Tables'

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
        if TITLE.match(text) or is_numbering(r) or r[0].lower() == "weight":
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
        if is_numbering(r) or first.lower() == "weight":
            continue
        cells = r[1:]
        found = period(first) if first else None
        if not found:
            if sum(isinstance(number(c), str) and not c.startswith("(") for c in cells) >= 2:
                table.problems.append(f"page {page_no}: the headings change partway down the page ('{' | '.join(c for c in cells if c)[:60]}')")
            if any(isinstance(number(c.strip("()")), float) for c in cells):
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


def is_states(t: Table) -> bool:
    """A table with a row per state. Some cover only part of the country (heat waves: 19 states)."""
    known = sum(state_key(n) in STATE_NAMES for n in t.order)
    return known >= 20 or (known >= 10 and known >= 0.9 * len(t.order))


def check(t: Table) -> list[str]:
    """Why the table can't be published (empty if it can)."""
    out = list(dict.fromkeys(t.problems))
    if not t.rows:
        out.append("no rows of data")
    if t.columns:
        # Each base in order, and each new base carrying on from the last (some years may be on both).
        runs = [[int(p[:4]) for p, b in t.columns if b == base] for base in dict.fromkeys(b for _, b in t.columns)]
        runs.append([int(p[:4]) for p in dict.fromkeys(p for p, _ in t.columns)])
        if any(r != sorted(r) for r in runs):
            out.append("the years are not in order")
    known = [state_key(n) in STATE_NAMES for n in t.order]
    if is_states(t):
        odd = [n for n, k in zip(t.order, known) if not k and not GROUP_ROW.search(n)]
        if odd:
            out.append("unrecognised state names: " + ", ".join(odd[:5]))
        mapped = [STATE_NAMES[state_key(n)] for n, k in zip(t.order, known) if k]
        twice = sorted({m for m in mapped if mapped.count(m) > 1})
        if twice:
            out.append("a state appears twice: " + ", ".join(twice[:3]))
    else:
        short = [n for n in t.order if any(re.fullmatch(r"[A-Z&]{1,4}", part) and part not in t.abbreviations
                                           and part not in KNOWN_SHORT and f"({part})" not in t.title for part in n.split(": "))]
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
    elif not any(v for r in t.rows.values() for v in r.values()):
        out.append("every figure is zero")
    return out


def to_json(t: Table, links: dict) -> dict:
    by_state = is_states(t)
    book = BOOKS[t.book]
    rows = []
    for name in t.order:
        if by_state and state_key(name) not in STATE_NAMES:
            continue                                  # a region or sub-total (see GROUP_ROW)
        shown = STATE_NAMES[state_key(name)] if by_state else ": ".join(t.abbreviations.get(part, part) for part in name.split(": "))
        rows.append({"name": shown, "values": [t.rows[name].get(c) for c in t.columns]})
    if not by_state:
        tidy = [re.sub(r":\s*\d+(\.\d+)?$", "", re.sub(r"^(?:(?:[A-Z]\d?|\d{1,2}|[IVX]{1,4})[.)]|\d{1,2})\s+(?=\S)", "", r["name"])) for r in rows]
        if len(set(tidy)) == len(tidy) and all(tidy):
            for r, n in zip(rows, tidy):
                r["name"] = n
    if by_state:                                     # states alphabetically, All India first
        totals = ["All India", "All States and UTs", "All States"]
        rows.sort(key=lambda r: (totals.index(r["name"]) if r["name"] in totals else len(totals), r["name"]))
    return {
        "id": t.id, "book": t.book, "number": t.number, "title": t.title, "unit": t.unit,
        "kind": "states" if by_state else "items",
        "periods": [p for p, _ in t.columns],
        "bases": [b for _, b in t.columns] if any(b for _, b in t.columns) else None,
        "marks": [t.marks.get(c, "") for c in t.columns] if t.marks else None,
        "rows": rows,
        "notes": t.notes or None,
        "footnotes": t.footnotes or None,
        "original": t.original or None,
        "backNotes": t.back_notes or None,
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


def notes_link(book: str) -> str:
    """The official PDF of the handbook's explanatory 'Notes on Tables'."""
    page = (RAW / f"{book}-listing.html").read_text(encoding="utf-8", errors="replace")
    row = next((tr for tr in re.split(r"<tr>", page) if re.search(r">\s*Notes on Tables\s*<", tr)), "")
    m = re.search(r"href='(https://rbidocs[^']+NOTES[^']+\.PDF)'", row, re.I)
    if not m:
        raise SystemExit(f"Found no 'Notes on Tables' link on the RBI page for the {book} handbook")
    return m.group(1)


def book_of(pdf_path: Path, first_text: str) -> str:
    name = pdf_path.name.upper()
    if "HSIS" in name or re.match(r"\d+T_HSI", name) or "INDIAN STATES" in first_text.upper():
        return "states"
    if "HSIE" in name or "HBIE" in name or "INDIAN ECONOMY" in first_text.upper():
        return "economy"
    raise SystemExit(f"{pdf_path.name}: can't tell which handbook this is")


def lines_of(words: list[dict]) -> list[list[dict]]:
    """Words grouped into printed lines, top to bottom, each line left to right."""
    lines: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if lines and abs(w["top"] - lines[-1][0]["top"]) <= 3:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(line, key=lambda w: w["x0"]) for line in lines]


def pages_of(path: Path) -> list[dict]:
    """Each page's text, its grids of cells and its words with their positions. Reading a
    450-page book takes several minutes, so the result is kept next to the PDF
    (raw/rbi/<name>.pages3.json) and reused while the PDF is unchanged."""
    import pdfplumber

    cache = path.with_suffix(".pages3.json")
    stamp = f"{path.stat().st_size}:{int(path.stat().st_mtime)}"
    if cache.exists():
        data = json.loads(cache.read_text(encoding="utf-8"))
        if data.get("stamp") == stamp:
            return data["pages"]
    pages = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            grids, tops = [], []
            for found in page.find_tables():
                g = found.extract()
                if g and len(g) > 2:
                    # None marks a cell merged into the one on its left; '' is a cell that is really empty.
                    grids.append([[None if c is None else clean(c) for c in row] for row in g])
                    tops.append(round(found.bbox[1], 1))
            words = [{"text": w["text"], "x0": round(w["x0"], 1), "x1": round(w["x1"], 1), "top": round(w["top"], 1)}
                     for w in page.extract_words()]
            pages.append({"text": page.extract_text() or "", "grids": grids, "tops": tops, "words": words})
            page.close()
    cache.write_text(json.dumps({"stamp": stamp, "pages": pages}, ensure_ascii=False), encoding="utf-8")
    return pages


NUMERIC = re.compile(r"^(?:\(?-?[\d,]*\.?\d+\)?[*#@^]*|-|–|—|\.\.?|n\.?a\.?)$", re.I)


def phrases(line: list[dict]) -> list[dict]:
    """Neighbouring words joined when only a space apart ('Finished Steel')."""
    out: list[dict] = []
    for w in line:
        if out and w["x0"] - out[-1]["x1"] <= 4:
            out[-1] = {**out[-1], "text": out[-1]["text"] + " " + w["text"], "x1": w["x1"]}
        else:
            out.append(dict(w))
    return out


def grids_from_words(lines: list[list[dict]]) -> list[list[list[str]]]:
    """One grid, or several where the headings are printed again partway down (a new base year
    often brings new columns): each row of column numbers starts a section, whose headings are the
    lines above it back to the last row of figures."""
    texts = [[w["text"] for w in line] for line in lines]
    numbered = [i for i, t in enumerate(texts) if len(t) >= 3 and t == [str(k) for k in range(1, len(t) + 1)]]
    starts = [0]
    for i in numbered[1:]:
        while i > 0 and (BASE.search(" ".join(texts[i - 1])) or not NUMERIC.match(texts[i - 1][-1])):
            i -= 1
        starts.append(i)
    grids = [grid_from_words(lines[a:b]) for a, b in zip(starts, starts[1:] + [len(lines)])]
    return grids if all(grids) else []


def grid_from_words(lines: list[list[dict]]) -> list[list[str]] | None:
    """A grid for a table printed without the vertical rules pdfplumber needs, built from where the
    words sit on the page. Only plain layouts are attempted: one heading per column, taken from a
    row of years or from the row of column numbers. None if there is neither."""
    joined = [" ".join(w["text"] for w in line) for line in lines]
    top = anchors = None
    for i, line in enumerate(lines):
        years = [w for w in line if period(w["text"])]
        if len(years) >= 2 and all(period(w["text"]) for w in line[line.index(years[0]):]) and line[0] is not years[0]:
            name = " ".join(w["text"] for w in line[:line.index(years[0])])
            if i and all(period(w["text"]) for w in lines[i - 1]):      # some years set slightly higher
                years = sorted(years + lines[i - 1], key=lambda w: w["x0"])
            marks = lines[i + 1] if i + 1 < len(lines) and all(re.fullmatch(r"\([A-Z]{1,3}\)", w["text"]) for w in lines[i + 1]) else []
            cells = [" ".join([y["text"]] + [w["text"] for w in marks if y["x0"] - 5 <= (w["x0"] + w["x1"]) / 2 <= y["x1"] + 5]) for y in years]
            top, anchors, head = i + bool(marks), years, [[name] + cells]
            break
        if len(line) >= 3 and [w["text"] for w in line] == [str(k) for k in range(1, len(line) + 1)]:
            top, anchors, head = i, line[1:], []
            break
    if anchors is None:
        return None
    centre = lambda w: (w["x0"] + w["x1"]) / 2
    gap = min(b["x1"] - a["x1"] for a, b in zip(anchors, anchors[1:])) if len(anchors) > 1 else 60

    def column(w: dict) -> int | None:
        """The column a word sits under: by its right edge or its middle, whichever is closer."""
        far = [min(abs(w["x1"] - a["x1"]), abs(centre(w) - centre(a))) for a in anchors]
        best = min(range(len(far)), key=far.__getitem__)
        return best if far[best] < gap / 2 else None

    if not head:                                     # names printed above the column numbers
        for line, text in zip(lines[:top], joined[:top]):
            if text.startswith("(") and text.endswith(")") or BASE.search(text):
                head.append([text] + [""] * len(anchors))
                continue
            row = [""] * (len(anchors) + 1)
            for ph in phrases(line):
                j = column(ph)
                if j is None and not row[0] and ph["x1"] < anchors[0]["x0"]:
                    row[0] = ph["text"]
                elif j is None or row[j + 1]:
                    return None                       # a heading over several columns
                else:
                    row[j + 1] = ph["text"]
            if not any(not BASE.search(r[0]) and not r[0].startswith("(") for r in head) and not all(row[1:]):
                return None                           # the first heading line must name every column
            head.append(row)
        names = [r for r in head if any(r[1:])]
        head = [r for r in head if not any(r[1:])]
        if not names:
            return None
        head.append([" ".join(filter(None, column)) for column in zip(*names)])
    grid = head
    pending = ""
    for line, text in zip(lines[top + 1:], joined[top + 1:]):
        if re.match(r"^(notes?|source|also see|\(?(contd|concld|continued|concluded))\b", text, re.I):
            break
        if BASE.search(text):
            grid.append([text] + [""] * len(anchors))
            continue
        k = len(line)
        while k and NUMERIC.match(line[k - 1]["text"]):
            k -= 1
        if line and k == 0 and period(line[0]["text"]):
            k = 1                                     # '2004-05' or '1997' is the row's label
        name, cells = " ".join(w["text"] for w in line[:k]), line[k:]
        if not cells:
            # A name that runs over two lines: the rest of it is on the next line or the last one.
            if grid and state_key(grid[-1][0]) not in STATE_NAMES and state_key(grid[-1][0] + " " + name) in STATE_NAMES:
                grid[-1][0] += " " + name
            else:
                pending = name
            continue
        if pending and state_key(pending + " " + name) in STATE_NAMES:
            name = (pending + " " + name).strip()
        pending = ""
        row = [name] + [""] * len(anchors)
        spots = [column(w) for w in cells]
        if None in spots or len(set(spots)) != len(spots) or spots != sorted(spots):
            row[1:] = ["(unclear)"] * len(anchors)    # refused later as 'not a number'
        else:
            for j, w in zip(spots, cells):
                row[j + 1] = w["text"]
        grid.append(row)
    return grid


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


# Short forms left as they are: economics terms a reader will know, and institutions known by them.
KNOWN_SHORT = {"IDBI", "IFCI", "IIBI", "SFCs", "SIDCs", "LIC", "GIC", "UTI", "EXIM", "IVCF", "TFCI", "NHB",
               "GDP", "GNP", "GNI", "GVA", "NNI", "NDP", "SDR", "SDRs", "USD", "IMF", "CRR", "SLR", "RBI", "SBI", "BSE", "NSE"}
UNIT_WORDS = re.compile(r"₹|`|\$|crore|lakh|million|billion|thousand|tonne|hectare|per |per cent|percent|%|number|kilowatt|megawatt|kms?\b|kg|kilometre|millimet|bales|nos\.?|index|ratio|days|years|metre|kwh|mw\b|gw\b", re.I)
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


FOOT_START = re.compile(r"^\s*(?:notes?\s*:|sources?\s*:|also see notes|see notes on|[-–.*#@$^]+\s*:|[*#@$^]+\s*[A-Z]|[A-Z]{1,3}\s*:\s*[A-Z][a-z])", re.I)
FOOT_KEY = re.compile(r"^(?:[A-Z][A-Za-z0-9&]{0,6}|[*#@$^]+|[-–.])\s?:\s|^[*#@$^]+\s*(?=[A-Z])")
BACK_NOTES = re.compile(r"\s*(?:also\s+)?see\s+notes\s+on\s+tables?\s*\.?\s*", re.I)


def footnotes_of(texts: list[str]) -> tuple[list[str], str, bool]:
    """The notes printed under a table, one string each and in the RBI's words; the source it
    names; and whether it points to the explanatory notes at the back of the book."""
    start = next((k for k, t in enumerate(texts) if k > 3 and FOOT_START.match(t)), None)
    if start is None:
        return [], "", False
    notes: list[str] = []
    source: list[str] = []
    into, expected, back = notes, 1, False
    for line in texts[start:]:
        line = clean(line)
        if re.fullmatch(r"\d{1,3}|\(?(?:contd|concld|continued|concluded)\.?\)?", line, re.I):
            continue                                  # the page number, or '(Continued)'
        if BACK_NOTES.search(line):
            back = True
            line = clean(BACK_NOTES.sub(" ", line))
            if re.fullmatch(r"(?:notes?\s*:?)?\s*(?:\d+\.)?", line, re.I):
                into, expected = notes, expected + bool(re.search(r"\d", line))
                continue
        m = re.match(r"^sources?\s*:\s*", line, re.I)
        if m:
            into = source
            line = line[m.end():]
            if line:
                source.append(line)
            continue
        m = re.match(r"^notes?\s*:\s*", line, re.I)
        fresh = bool(m)
        if m:
            into, line, expected = notes, line[m.end():], 1
        m = re.match(r"^(\d{1,2})\s?\.\s+(?=\S)|^(\d{1,2})\.(?=[A-Z])", line)
        if m and int(m.group(1) or m.group(2)) == expected:
            into, line, fresh, expected = notes, line[m.end():], True, expected + 1
        elif FOOT_KEY.match(line):
            into, fresh = notes, True
        if not line:
            continue
        if fresh or not into:
            into.append(line)
        else:
            into[-1] += " " + line
    return [label(n) for n in notes], label(" ".join(source)), back


def tables_on(page: dict) -> list[tuple[int, str, list[str], list[list[list]]]]:
    """The tables printed on a page: (number, title, its lines of text, its grids). Short tables
    share a page, so each grid goes to the title printed above it."""
    lines = lines_of(page["words"])
    texts = [" ".join(w["text"] for w in line) for line in lines]
    starts = [k for k, t in enumerate(texts) if TITLE_LINE.match(t)]
    out = []
    for k, end in zip(starts, starts[1:] + [len(lines)]):
        m = TITLE_LINE.match(texts[k])
        above, below = lines[k][0]["top"], lines[end][0]["top"] if end < len(lines) else float("inf")
        # A grid may begin just above its own title, when the title is printed inside it.
        grids = [g for g, top in zip(page["grids"], page["tops"]) if above - 12 <= top < below - 12]
        if not grids:
            grids = grids_from_words(lines[k + 1:end])
        out.append((int(m.group(1)), m.group(2), texts[k:end], grids))
    return out


def read_pdf(path: Path) -> list[Table]:
    pages = pages_of(path)
    book = book_of(path, " ".join(p["text"][:400] for p in pages[:3]))
    tables: dict[int, Table] = {}
    for i, page in enumerate(pages, start=1):
        # Every page of a table repeats its title; a page without one is a divider or front matter.
        for n, title, texts, grids in tables_on(page):
            if n in tables and tables[n].pages[-1] < i - 1:
                continue                              # the notes at the back, which go by table number
            t = tables.setdefault(n, Table(book, n))
            if not t.pages:
                t.title = CONT.sub("", title).strip(" :")
                t.unit = unit_from(texts[:8])
            if i not in t.pages:
                t.pages.append(i)
            if not grids:
                t.problems.append(f"page {i}: headings over several columns, or no row of years (no cell borders to read it by)")
            for g in grids:
                read_page(g, t, i)
            t.abbreviations.update(abbreviations("\n".join(texts)))
            notes, original, back = footnotes_of(texts)
            t.footnotes += [x for x in notes if x not in t.footnotes]   # repeated on every page
            t.original = t.original or original
            t.back_notes = t.back_notes or back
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
        found = read_pdf(path)
        book = found[0].book
        links[book] = listing(book)
        for n in sorted(set(links[book]) - {t.number for t in found}):
            found.append(Table(book, n, problems=["on the RBI's list, but no page with this title was found in the PDF"]))
        for t in found:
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
    (OUT / "index.json").write_text(json.dumps({"books": {k: {**{kk: v[kk] for kk in ("title", "short", "page", "catalogue")}, "notes": notes_link(k)}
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

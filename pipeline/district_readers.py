"""One reader for each state's district income tables.

Every state prints its district domestic product in its own way: districts down the side or across
the top, sideways pages, one year a page or ten, old Hindi fonts. Each function here reads one
layout and yields `Table`s. No figure is typed in by hand: what is written down below is only where
to look (file, page, column) and how a state's districts are spelled.

`district_income.py` checks the tables and joins them.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import openpyxl
import pdfplumber
import xlrd
from pdfplumber.utils import extract_text

from common import ROOT

RAW = ROOT / "raw" / "ddp"

# The six measures. Money is kept in rupees crore, per capita figures in rupees.
MEASURES = ("gddp-current", "gddp-constant", "nddp-current", "nddp-constant", "pc-current", "pc-constant")
LAKH, CRORE, RUPEES = 0.01, 1.0, 1.0


@dataclass
class Table:
    """One printed table: values by district for one measure and one or more years."""
    state: str
    measure: str
    years: list[str]
    rows: dict[str, list[float | None]]      # district as printed (tidied) -> one value per year
    file: str
    page: int | str                          # page of the file, or sheet name
    unit: float = LAKH                       # multiply by this to get crore (or rupees)
    total: list[float | None] | None = None  # the state row, when printed
    marks: list[str] = field(default_factory=list)   # provisional, quick, ... per year
    base: str = "2011-12"


# ---------- text helpers ----------
def squash(name: str) -> str:
    """Letters only, so "West Kameng", "WestKameng" and "West-Kameng" are the same key."""
    return re.sub(r"[^a-z]", "", name.lower().replace("&", "and"))


def squash_digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def number(text: str) -> float | None:
    t = text.replace(",", "").rstrip("*")
    try:
        return float(t)
    except ValueError:
        return None


NUM = re.compile(r"^-?\d[\d,]*(\.\d+)?\*?$")


def split_row(line: str) -> tuple[str, list[float]]:
    """"12 West Kameng 1,234 5.6" -> ("12 West Kameng", [1234, 5.6]). Numbers are the trailing run."""
    words = line.split()
    i = len(words)
    while i and NUM.match(words[i - 1]):
        i -= 1
    if i == 0 and words:                     # a row whose name went to another line: keep its serial number
        i = 1
    return " ".join(words[:i]), [number(w) for w in words[i:]]


@lru_cache(maxsize=80)
def pdf(file: str) -> pdfplumber.PDF:
    return pdfplumber.open(RAW / file)


def lines(file: str, page: int, tol: float = 3, sideways: bool = False) -> list[str]:
    """The page's lines. Space characters are dropped first and gaps measured instead: several
    states' files hold stray spaces inside numbers ("1 2,345")."""
    p = pdf(file).pages[page - 1]
    chars = [c for c in p.chars if c["text"].strip()]
    if sideways:
        turned = []
        for c in chars:
            a, b, *_ = c["matrix"]
            if abs(a) < 1e-6 and b > 0:
                turned.append({**c, "x0": p.height - c["bottom"], "x1": p.height - c["top"], "top": c["x0"],
                               "bottom": c["x1"], "doctop": c["x0"], "upright": True})
        chars = turned
    return extract_text(chars, x_tolerance=tol).splitlines()


def named(prefix: str, names: list[str]) -> str | None:
    """The district a row's label stands for: the known name the label ends with (or is)."""
    key = squash(prefix)
    hits = [n for n in names if key.endswith(squash(n))]
    return max(hits, key=len) if hits else None


def grid(file: str, page: int, names: list[str], want: int, take: list[int] | None = None, total: str = "State",
         spellings: dict[str, str] | None = None, **kw) -> tuple[dict[str, list[float]], list[float] | None]:
    """Rows of a table with districts down the side. `want` is how many numbers a row holds, `take`
    which of them to keep. A row with another count is an error, never a guess."""
    spellings = spellings or {}
    rows: dict[str, list[float]] = {}
    tot = None
    for line in lines(file, page, **kw):
        label, vals = split_row(line)
        if not label:
            continue
        is_total = squash(label).endswith(squash(total)) and len(vals) >= want
        name = None if is_total else named(label, names + list(spellings))
        if not is_total and name is None:
            continue
        if len(vals) != want:
            if len(vals) <= 1:               # a heading or a sentence that mentions a district
                continue
            raise ValueError(f"{file} p{page}: {label!r} has {len(vals)} numbers, expected {want}")
        kept = [vals[i] for i in take] if take else vals
        if is_total:
            tot = kept
        else:
            name = spellings.get(name, name)
            if name in rows:
                raise ValueError(f"{file} p{page}: {name} read twice")
            rows[name] = kept
    missing = [n for n in names if n not in rows]
    if missing:
        raise ValueError(f"{file} p{page}: no row read for {missing}")
    return rows, tot


def joined(parts: list[tuple[dict, list | None]]) -> tuple[dict, list | None]:
    """Put the pages of one table side by side."""
    rows = {n: sum((p[0][n] for p in parts), []) for n in parts[0][0]}
    total = sum((p[1] for p in parts), []) if all(p[1] for p in parts) else None
    return rows, total


def span(first: int, last: int) -> list[str]:
    return [f"{y}-{(y + 1) % 100:02d}" for y in range(first, last + 1)]


def says(file: str, page: int, *needles: str, **kw) -> None:
    """Stop unless the page's heading says what the reader expects to find there."""
    head = squash(" ".join(lines(file, page, **kw)[:8]))
    for n in needles:
        if squash(n) not in head:
            raise ValueError(f"{file} p{page}: heading does not say {n!r}: {head[:160]}")


# ---------- Kerala: one page a year, districts across the top ----------
KERALA = {"TVM": "Thiruvananthapuram", "KLM": "Kollam", "PTA": "Pathanamthitta", "ALP": "Alappuzha", "KTM": "Kottayam",
          "IDK": "Idukki", "EKM": "Ernakulam", "TSR": "Thrissur", "PLK": "Palakkad", "MLP": "Malappuram",
          "KKD": "Kozhikode", "WYD": "Wayanad", "KNR": "Kannur", "KSD": "Kasaragod"}


def kerala() -> Iterator[Table]:
    file = "kerala-1778.pdf"
    for page in range(1, 53):
        ls = lines(file, page)
        head = " ".join(ls[:5])
        net = "NETDISTRICT" in head
        basis = "constant" if "CONSTANTPRICES" in head else "current"
        year, mark = re.search(r"\(G?N?DVA\)-(\d{4}-\d{2})(?:\((\w+)\))?", head).groups()
        order = next(ln for ln in ls if ln.startswith("Industry")).split()[1:]
        if order != [*KERALA, "Total"]:
            raise ValueError(f"{file} p{page}: district columns are {order}")
        money = next(ln for ln in ls if re.match(r"(\d+\.)?(Gross|Net)DistrictDomesticProduct", ln.replace(" ", "")) and len(split_row(ln)[1]) == 15)
        heads = [ln for ln in ls if "PerCapita" in ln.replace(" ", "") and len(split_row(ln)[1]) == 15]
        for line, measure, unit in ((money, f"{'nddp' if net else 'gddp'}-{basis}", LAKH),
                                    *([(heads[-1], f"pc-{basis}", RUPEES)] if net else [])):
            vals = split_row(line)[1]
            yield Table("Kerala", measure, [year], {d: [v] for d, v in zip(KERALA.values(), vals)}, file, page, unit, [vals[14]], [mark or ""])


# ---------- Rajasthan and Punjab: districts down the side, years across ----------
RAJASTHAN = ["Ajmer", "Alwar", "Banswara", "Baran", "Barmer", "Bharatpur", "Bhilwara", "Bikaner", "Bundi", "Chittorgarh", "Churu", "Dausa",
             "Dholpur", "Dungarpur", "Ganganagar", "Hanumangarh", "Jaipur", "Jaisalmer", "Jalore", "Jhalawar", "Jhunjhunu", "Jodhpur", "Karauli",
             "Kota", "Nagaur", "Pali", "Pratapgarh", "Rajsamand", "Sawai Madhopur", "Sikar", "Sirohi", "Tonk", "Udaipur"]


def rajasthan() -> Iterator[Table]:
    file = "rajasthan-2020-21.pdf"
    for i, measure in enumerate(("gddp-current", "gddp-constant", "nddp-current", "nddp-constant", "pc-current", "pc-constant")):
        a = 2 * i + 1
        says(file, a, "current" if measure.endswith("current") else "constant")
        rows, total = joined([grid(file, p, RAJASTHAN, 5, spellings={"S. Madhopur": "Sawai Madhopur"}) for p in (a, a + 1)])
        yield Table("Rajasthan", measure, span(2011, 2020), rows, file, a, RUPEES if measure.startswith("pc") else LAKH, total,
                    [""] * 5 + ["P"] * 4 + ["A"])


PUNJAB = ["Gurdaspur", "Amritsar", "Kapurthala", "Jalandhar", "Hoshiarpur", "SBS Nagar", "Roopnagar", "SAS Nagar", "Ludhiana", "Ferozepur", "Faridkot",
          "Muktsar", "Moga", "Bathinda", "Mansa", "Sangrur", "Barnala", "Patiala", "Fatehgarh Sahib", "Taran Tarn", "Pathankot", "Fazilka"]


def punjab() -> Iterator[Table]:
    file = "punjab-2011-17.pdf"
    for page, measure, words in ((6, "pc-current", "per capita net district domestic product at current"),
                                 (7, "pc-constant", "per capita net district domestic product at constant"),
                                 (8, "gddp-current", "gross district domestic product (GDDP) at current"),
                                 (9, "gddp-constant", "gross district domestic product (GDDP) at constant"),
                                 (10, "nddp-current", "net district domestic product (NDDP) at current"),
                                 (11, "nddp-constant", "net district domestic product (NDDP) at constant")):
        says(file, page, words)
        rows, total = grid(file, page, PUNJAB, 6, total="Punjab", spellings={"Firozepur": "Ferozepur"})
        yield Table("Punjab", measure, span(2011, 2016), rows, file, page, RUPEES if measure.startswith("pc") else LAKH, total)


# ---------- Madhya Pradesh: two pages a table, Hindi in an old font beside the English ----------
MADHYA_PRADESH = ["Sheopur", "Morena", "Bhind", "Gwalior", "Datia", "Shivpuri", "Guna", "Ashoknagar", "Tikamgarh", "Chhatarpur", "Panna", "Sagar",
                  "Damoh", "Satna", "Rewa", "Umaria", "Shahdol", "Anuppur", "Sidhi", "Singrauli", "Neemuch", "Mandsaur", "Ratlam", "Ujjain", "Shajapur",
                  "Dewas", "Jhabua", "Alirajpur", "Dhar", "Indore", "Khargone", "Barwani", "Khandwa", "Burhanpur", "Rajgarh", "Vidisha", "Bhopal",
                  "Sehore", "Raisen", "Betul", "Harda", "Hoshangabad", "Katni", "Jabalpur", "Narsinghpur", "Dindori", "Mandla", "Chhindwara", "Seoni",
                  "Balaghat"]


def madhya_pradesh() -> Iterator[Table]:
    file = "mp-2020-21.pdf"
    for i, (measure, words) in enumerate((("gddp-current", "Gross District Domestic Product At Current"),
                                          ("gddp-constant", "Gross District Domestic Product At Constant"),
                                          ("nddp-current", "Net District Domestic Product At Current"),
                                          ("nddp-constant", "Net District Domestic Product At Constant"),
                                          ("pc-current", "Per Capita Income of District At Current"),
                                          ("pc-constant", "Per Capita Income of District At Constant"))):
        a = 30 + 2 * i
        says(file, a, words)
        says(file, a + 1, words)
        rows, total = joined([grid(file, p, MADHYA_PRADESH, 5, total="M.P.", spellings={"Narsimhapur": "Narsinghpur"}) for p in (a, a + 1)])
        yield Table("Madhya Pradesh", measure, span(2011, 2020), rows, file, a, RUPEES if measure.startswith("pc") else LAKH, total,
                    [""] * 8 + ["P", "Q"])


# ---------- Bihar: one page a year, all measures side by side ----------
BIHAR = ["Patna", "Nalanda", "Bhojpur", "Buxar", "Rohtas", "Kaimur", "Gaya", "Jehanabad", "Arwal", "Nawada", "Aurangabad", "Saran", "Siwan",
         "Gopalganj", "Muzaffarpur", "E. Champaran", "W. Champaran", "Sitamarhi", "Sheohar", "Vaishali", "Darbhanga", "Madhubani", "Samastipur",
         "Begusarai", "Munger", "Sheikhpura", "Lakhisarai", "Jamui", "Khagaria", "Bhagalpur", "Banka", "Saharsa", "Supaul", "Madhepura", "Purnea",
         "Kishanganj", "Araria", "Katihar"]


def bihar() -> Iterator[Table]:
    for year in span(2011, 2023):
        file = f"bihar-{year}.pdf"
        says(file, 1, "District Domestic Product at a Glance")
        if year not in " ".join(lines(file, 1)[:3]):
            raise ValueError(f"{file}: heading is not for {year}")
        rows, total = grid(file, 1, BIHAR, 8, total="Total")
        for col, measure in ((0, "gddp-current"), (1, "nddp-current"), (3, "pc-current"), (4, "gddp-constant"), (5, "nddp-constant"), (7, "pc-constant")):
            yield Table("Bihar", measure, [year], {n: [v[col]] for n, v in rows.items()}, file, 1,
                        RUPEES if measure.startswith("pc") else LAKH, [total[col]])


# ---------- Karnataka: one file a year, sectors across two pages; and the Economic Survey annexes ----------
KARNATAKA = ["Bagalkote", "Bangalore Urban", "Bangalore Rural", "Belagavi", "Ballari", "Bidar", "Vijayapura", "Chamarajanagar", "Chikkaballapur",
             "Chikkamagaluru", "Chitradurga", "Dakshina Kannada", "Davanagere", "Dharwad", "Gadag", "Kalaburagi", "Hassan", "Haveri", "Kodagu", "Kolar",
             "Koppal", "Mandya", "Mysuru", "Raichur", "Ramanagara", "Shivamogga", "Tumakuru", "Udupi", "Uttara Kannada", "Yadagiri"]


def karnataka_year(file: str, year: str, first: int, english: bool = True) -> Iterator[Table]:
    """Second page of each pair: real estate, public administration, other, GDVA, taxes, subsidies,
    product, population, per capita, then five sector totals."""
    for i, measure in enumerate(("gddp-current", "gddp-constant", "nddp-current", "nddp-constant")):
        page = first + 2 * i
        if english:
            says(file, page, year, "Net" if measure.startswith("n") else "Gross")
            rows, total = {}, None
            for line in lines(file, page):
                label, vals = split_row(line)
                if len(vals) == 14 and label.split()[0].isdigit():
                    rows[KARNATAKA[int(label.split()[0]) - 1]] = vals
                elif len(vals) == 14 and label.startswith("State"):
                    total = vals
        else:                                # the Kannada edition: districts by serial number, in the same order
            rows, total = {}, None
            for line in lines(file, page):
                label, vals = split_row(line)
                if len(vals) != 14:
                    continue
                if re.match(r"\d+\b", label):
                    rows[KARNATAKA[int(re.match(r"\d+", label).group()) - 1]] = vals
                else:
                    total = vals
        if len(rows) != 30 or not total:
            raise ValueError(f"{file} p{page}: read {len(rows)} districts")
        for k, v in rows.items():
            if abs(v[3] + v[4] - v[5] - v[6]) > 3:
                raise ValueError(f"{file} p{page}: {k}: value added + taxes - subsidies is not the product")
        yield Table("Karnataka", measure, [year], {k: [v[6]] for k, v in rows.items()}, file, page, LAKH, [total[6]])
        if measure.startswith("nddp"):
            yield Table("Karnataka", "pc-" + measure[5:], [year], {k: [v[8]] for k, v in rows.items()}, file, page, RUPEES, [total[8]])


def karnataka() -> Iterator[Table]:
    yield from karnataka_year("karnataka-2014-15.pdf", "2014-15", 2, english=False)
    yield from karnataka_year("karnataka-2016-17.pdf", "2016-17", 10)
    yield from karnataka_year("karnataka-2018-19.pdf", "2018-19", 2)
    yield from karnataka_year("karnataka-2021-22.pdf", "2021-22", 2)
    # Years with no file of their own: the Economic Survey's summary table, one row a district.
    for file, page, year, unit, want in (("karnataka-es-2019-20.pdf", 891, "2017-18", CRORE, 5), ("karnataka-es-2021-22.pdf", 53, "2019-20", LAKH, 6)):
        if year.replace("-", "") not in squash_digits(" ".join(lines(file, page)[:4])):
            raise ValueError(f"{file} p{page}: not for {year}")
        rows, total = {}, None
        for line in (lines(file, page - 1) if year == "2019-20" else []) + lines(file, page):   # 2019-20 starts on the page before
            label, vals = split_row(line)
            m = re.match(r"(\d{1,2})\b", label)
            if m and len(vals) == want:
                name = KARNATAKA[int(m.group(1)) - 1]
                if squash(label).replace("ck", "kk")[:4] not in (squash(name)[:4], "beng", "ramn", ""):
                    raise ValueError(f"{file} p{page}: row {label!r} is not {name}")
                rows[name] = vals
            elif len(vals) == want and squash(label) in ("state", "karnataka"):
                total = vals
        if len(rows) != 30 or not total:
            raise ValueError(f"{file} p{page}: read {len(rows)} districts")
        for k, measure in enumerate(("gddp-current", "gddp-constant", "nddp-current", "nddp-constant", "pc-current", "pc-constant")[:want]):
            yield Table("Karnataka", measure, [year], {n: [v[k]] for n, v in rows.items()}, file, page, RUPEES if k > 3 else unit, [total[k]], ["P"])


# ---------- Telangana: an annexure each for product and per capita income ----------
# In 2021 Warangal Urban became Hanumakonda and Warangal Rural became Warangal, with some land moved
# between them, so the old pair and the new pair are kept as separate districts.
TELANGANA = ["Adilabad", "Kumuram Bheem", "Mancherial", "Nirmal", "Nizamabad", "Jagtial", "Peddapalli", "Jayashankar", "Bhadradri Kothagudem",
             "Mahabubabad", "Warangal", "Hanumakonda", "Karimnagar", "Rajanna Sircilla", "Kamareddy", "Sangareddy", "Medak", "Siddipet", "Jangaon",
             "Yadadri Bhuvanagiri", "Medchal-Malkajgiri", "Hyderabad", "Rangareddy", "Vikarabad", "Mahabubnagar", "Jogulamba Gadwal", "Wanaparthy",
             "Nagarkurnool", "Nalgonda", "Suryapet", "Khammam", "Mulugu", "Narayanpet"]


TELANGANA_2018 = [{"Warangal": "Warangal Rural", "Hanumakonda": "Warangal Urban"}.get(n, n) for n in TELANGANA]


def telangana() -> Iterator[Table]:
    for file, page, first, names in (("telangana-outlook-2023.pdf", 270, 2018, TELANGANA_2018), ("telangana-outlook-2024.pdf", 276, 2020, TELANGANA)):
        for p, kind, unit, total_name in ((page, "gddp", LAKH, "GDDP"), (page + 1, "pc", RUPEES, "GDDP" if first == 2018 else "PCI")):
            rows, total = {}, None
            for line in lines(file, p):
                label, vals = split_row(line)
                if len(vals) != 6:
                    continue
                m = re.match(r"(\d\d)", label)
                if m:
                    name = names[int(m.group(1)) - 1]
                    if name == "Jagtial" and "(cid:" in label:          # "ti" is one unreadable letter in this font
                        label = label.replace("(cid:415)", "ti")
                    if squash(name)[:9] != squash(label)[:9]:
                        raise ValueError(f"{file} p{p}: row {label!r} is not {name}")
                    rows[name] = vals
                elif squash(label) == squash(total_name):
                    total = vals
            if len(rows) != 33:
                raise ValueError(f"{file} p{p}: read {len(rows)} districts")
            for basis, k in (("current", 0), ("constant", 3)):
                yield Table("Telangana", f"{kind}-{basis}", span(first, first + 2), {n: v[k:k + 3] for n, v in rows.items()}, file, p, unit,
                            total[k:k + 3], ["TRE", "SRE", "FRE"])


# ---------- Uttarakhand and Himachal Pradesh: sideways pages ----------
UTTARAKHAND = ["Uttarkashi", "Chamoli", "Rudraprayag", "Tehri Garhwal", "Dehradun", "Pauri Garhwal", "Haridwar", "Pithoragarh", "Bageshwar", "Almora",
               "Champawat", "Nainital", "U S Nagar"]


def uttarakhand() -> Iterator[Table]:
    file = "uttarakhand-2011-22.pdf"
    for page, measures in ((56, ("gddp-current", "gddp-constant")), (58, ("nddp-current", "nddp-constant")), (62, ("pc-current", "pc-constant"))):
        found: list[dict] = []
        for line in lines(file, page, sideways=True):
            label, vals = split_row(line)
            name = named(label, UTTARAKHAND)
            if name is None or len(vals) != 11:
                continue
            if name == UTTARAKHAND[0]:
                found.append({})
            found[-1][name] = vals
        for measure, rows in zip(measures, found):
            if len(rows) != 13:
                raise ValueError(f"{file} p{page}: read {len(rows)} districts for {measure}")
            yield Table("Uttarakhand", measure, span(2011, 2021), rows, file, page, RUPEES if measure.startswith("pc") else CRORE, None,
                        [""] * 9 + ["P", "P"])


HIMACHAL = ["Bilaspur", "Chamba", "Hamirpur", "Kangra", "Kinnaur", "Kullu", "Lahaul & Spiti", "Mandi", "Shimla", "Sirmaur", "Solan", "Una"]


def himachal() -> Iterator[Table]:
    file, page = "himachal-2015-16.pdf", 51
    measures = iter((("gddp-current", LAKH), ("nddp-current", LAKH), ("pc-current", RUPEES)))
    got: list[list[float]] = []
    for line in lines(file, page, sideways=True):
        if squash(line).startswith("districtsitemsbilaspur") and squash(line) != "districtsitemsbilaspurchambahamirpurkangrakinnaurkullulandsmandishimlasirmaursolanunahp":
            raise ValueError(f"{file}: district columns are not as expected: {line}")
        m = re.match(r"([1-5]) (20\d\d-\d\d) (.+)", line)
        if not m:
            continue
        vals = [number(w) for w in m.group(3).split()]
        if len(vals) != 13:
            raise ValueError(f"{file} p{page}: {line!r} has {len(vals)} numbers")
        got.append(vals)
        if len(got) == 5:
            measure, unit = next(measures)
            yield Table("Himachal Pradesh", measure, span(2011, 2015), {d: [y[i] for y in got] for i, d in enumerate(HIMACHAL)}, file, page, unit,
                        [y[12] for y in got])
            got = []


# ---------- Arunachal Pradesh: some districts are given together ----------
ARUNACHAL = ["Tawang", "West Kameng", "East Kameng", "Papum Pare", "Lower Subansiri, Kurung Kumey & Kra Daadi", "Upper Subansiri", "West Siang",
             "East Siang", "Upper Siang", "Dibang Valley & Lower Dibang Valley", "Lohit, Anjaw & Namsai", "Changlang", "Tirap & Longding"]


def arunachal() -> Iterator[Table]:
    file = "arunachal-2022.pdf"
    for start, year, mark in ((9, "2019-20", ""), (18, "2020-21", "P"), (27, "2021-22", "Q"), (36, "2022-23", "A")):
        for i, measure in enumerate(("gddp-current", "gddp-constant", "nddp-current", "nddp-constant")):
            page = start + 2 * i
            says(file, page, "net district" if measure.startswith("n") else "gross district", measure[5:])
            if year[:4] not in " ".join(lines(file, page)[:4]):
                raise ValueError(f"{file} p{page}: not for {year}")
            rows, total = {}, None
            for line in lines(file, page):
                label, vals = split_row(line)
                if len(vals) != 11:
                    continue
                m = re.match(r"(\d+)\b", label)
                if m:
                    rows[ARUNACHAL[int(m.group(1)) - 1]] = vals
                elif "Pradesh" in label:
                    total = vals
            if len(rows) != 13 or not total:
                raise ValueError(f"{file} p{page}: read {len(rows)} rows, total {bool(total)}")
            yield Table("Arunachal Pradesh", measure, [year], {k: [v[3]] for k, v in rows.items()}, file, page, LAKH, [total[3]], [mark])
            if measure.startswith("nddp"):
                yield Table("Arunachal Pradesh", "pc-" + measure[5:], [year], {k: [v[5]] for k, v in rows.items()}, file, page, RUPEES, [total[5]], [mark])


# ---------- Puducherry: one page a region ----------
def puducherry() -> Iterator[Table]:
    file = "puducherry.pdf"
    rows, total = {}, None
    for page, name in ((17, None), (18, "Puducherry (with Mahe and Yanam)"), (19, "Karaikal")):
        ls = lines(file, page)
        year_line = next(ln for ln in ls if ln.startswith("S.No."))
        if year_line.split()[2:] != span(2011, 2019):
            raise ValueError(f"{file} p{page}: years are {year_line}")
        vals = split_row(next(ln for ln in ls if ln.startswith("15.")))[1]
        if len(vals) != 9:
            raise ValueError(f"{file} p{page}: {len(vals)} years")
        if name:
            rows[name] = vals
        else:
            total = vals
    yield Table("Puducherry", "gddp-current", span(2011, 2019), rows, file, 18, LAKH, total)


# ---------- Tamil Nadu: net product only ----------
TAMIL_NADU = ["Chennai", "Kancheepuram", "Thiruvallur", "Vellore", "Tiruvannamalai", "Cuddalore", "Viluppuram", "Thanjavur", "Nagapattinam",
              "Thiruvarur", "Salem", "Namakkal", "Dharmapuri", "Krishnagiri", "The Nilgiris", "Tiruchirappalli", "Karur", "Perambalur", "Ariyalur",
              "Pudukkottai", "Coimbatore", "Thiruppur", "Erode", "Madurai", "Theni", "Dindigul", "Ramanathapuram", "Sivagangai", "Virudhunagar",
              "Tirunelveli", "Thoothukudi", "Kanniyakumari"]


def tamil_nadu() -> Iterator[Table]:
    file = "tn-stateincome.pdf"
    for a, basis in ((10, "current"), (12, "constant")):
        says(file, a, "net district domestic product at " + basis)
        says(file, a + 1, "net district domestic product at " + basis)
        rows, total = joined([grid(file, p, TAMIL_NADU, 4, total="STATE", spellings={"Tiruchirapalli": "Tiruchirappalli"}) for p in (a, a + 1)])
        yield Table("Tamil Nadu", f"nddp-{basis}", span(2012, 2019), rows, file, a, LAKH, total, [""] * 7 + ["P"])


# ---------- Maharashtra: two facing pages a table, and the Economic Survey for later years ----------
MAHARASHTRA = ["Mumbai (City and Suburban)", "Thane (with Palghar)", "Raigad", "Ratnagiri", "Sindhudurg", "Nashik", "Dhule", "Nandurbar", "Jalgaon",
               "Ahilyanagar", "Pune", "Satara", "Sangli", "Solapur", "Kolhapur", "Chhatrapati Sambhajinagar", "Jalna", "Parbhani", "Hingoli", "Beed",
               "Nanded", "Dharashiv", "Latur", "Buldhana", "Akola", "Washim", "Amravati", "Yavatmal", "Wardha", "Nagpur", "Bhandara", "Gondia",
               "Chandrapur", "Gadchiroli"]


def maharashtra_rows(file: str, page: int, want: int) -> dict[int, list[float]]:
    rows = {}
    for line in lines(file, page):
        label, vals = split_row(line)
        m = re.match(r"(\d{1,2}) ?[A-Za-z]", label)
        if m and len(vals) == want:
            rows[int(m.group(1))] = vals
    if sorted(rows) != list(range(1, 35)):
        raise ValueError(f"{file} p{page}: read serial numbers {sorted(rows)}")
    return rows


def maharashtra() -> Iterator[Table]:
    file = "maharashtra-ddp-2022-23.pdf"
    for page in range(42, 138, 2):
        head = squash(" ".join(lines(file, page)[:5]))
        raw = " ".join(lines(file, page)[:5]).replace(" ", "")
        year = re.search(r"-(20\d\d-\d\d)", raw).group(1)
        net = "netdistrictdomesticproduct" in head
        basis = "constant" if "atconstant" in head else "current"
        rows = maharashtra_rows(file, page + 1, 16)
        total = next(split_row(ln)[1] for ln in lines(file, page + 1) if ln.startswith("MAHARASHTRA"))
        names = {i: MAHARASHTRA[i - 1] for i in rows}
        mark = {"2020-21": "TRE", "2021-22": "SRE", "2022-23": "FRE"}.get(year, "")
        yield Table("Maharashtra", f"{'nddp' if net else 'gddp'}-{basis}", [year], {names[i]: [v[13]] for i, v in rows.items()}, file, page, CRORE, [total[13]], [mark])
        if net:
            yield Table("Maharashtra", f"pc-{basis}", [year], {names[i]: [v[15]] for i, v in rows.items()}, file, page, RUPEES, [total[15]], [mark])
    file, page = "maharashtra-es-2025-26.pdf", 60
    says(file, page, "nominal gross district domestic product")
    rows = maharashtra_rows(file, page, 12)
    for k, (measure, unit) in enumerate((("gddp-current", CRORE), ("gddp-constant", CRORE), ("pc-current", RUPEES))):
        yield Table("Maharashtra", measure, span(2021, 2024), {MAHARASHTRA[i - 1]: v[4 * k:4 * k + 4] for i, v in rows.items()}, file, page, unit, None,
                    ["", "", "SRE", "FRE"])


# ---------- Uttar Pradesh: spreadsheets, and a book in an old Hindi font ----------
def up_sheet(file: str) -> tuple[dict[str, float], float, dict[str, float], float]:
    """(product by district, state product, per capita by district, state per capita)"""
    ws = openpyxl.load_workbook(RAW / file, data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    names = rows[1]
    product = next(r for r in rows if "DISTRICT DOMESTIC PRODUCT" in str(r[1]).upper() and isinstance(r[2], (int, float)))
    per = next((r for r in rows if "PER CAPITA" in str(r[1]).upper()), None)
    out, pc, total, pc_total = {}, {}, None, None
    for i, n in enumerate(names):
        if i < 2 or not n:
            continue
        n = re.sub(r"\s+", " ", str(n)).strip()
        n = {"Allahabad": "Prayagraj", "Faizabad": "Ayodhya"}.get(n, n)        # renamed in 2018
        if squash(n) == "uttarpradesh":
            total, pc_total = product[i], per[i] if per else None
        elif "region" not in n.lower():
            out[n] = product[i]
            if per:
                pc[n] = per[i]
    if len(out) != 75 or total is None:
        raise ValueError(f"{file}: read {len(out)} districts")
    return out, total, pc, pc_total


def up_book(file: str, page: int, want: int, take: list[int]) -> tuple[dict[str, list[float]], list[float]]:
    """A table from the Hindi book, keyed by the old-font spelling of the district."""
    rows, total = {}, None
    for p in (page, page + 1):
        for line in lines(file, p, tol=2):
            m = re.match(r"(\d{1,2}|[A-D]) (.+)", line)
            words = line.split()
            vals = [number(w) for w in words[-want:]] if len(words) > want and all(NUM.match(w) for w in words[-want:]) else None
            if not vals:
                continue
            label = " ".join(words[:-want])
            if label.replace(" ", "").isdigit():             # the row of column numbers
                continue
            if m and m.group(1).isdigit():
                rows[re.sub(r"^\d+ ", "", label).replace(" ", "")] = [vals[i] for i in take]
            elif not re.match(r"[A-D] .*laHkkx", label):
                total = [vals[i] for i in take]
    if len(rows) != 75 or not total:
        raise ValueError(f"{file} p{page}: read {len(rows)} districts, total {total}")
    return rows, total


# Names the older book types differently from the newer one (the rest differ, if at all, only in the
# order the old font's letters were typed).
UP_OLD_SPELLINGS = {"cnk;¡w": "cnk;Ww", "cnk;w¡": "cnk;Ww", "'kkgtgk¡iqj": "'kkgtgkWaaiaaqj", ">k¡lh": ">kalh", "ehjtkiqj": "fetkZiqj",
                    "gkiqM+": "gkiqM", "vEcsMdjuxj": "vEcsndjuxj"}


def uttar_pradesh() -> Iterator[Table]:
    sheets = {}
    for tag, year, mark in (("2012-13", "2012-13", ""), ("2016-17", "2016-17", ""), ("2018_19", "2018-19", ""), ("2019_20-revised", "2019-20", ""), ("2020_21", "2020-21", ""), ("2021_22", "2021-22", "")):
        for f in sorted(RAW.glob(f"up-{tag}-*.xlsx")):
            up = f.stem.upper()
            measure = f"{'nddp' if 'NDDP' in up else 'gddp'}-{'constant' if 'CONSTANT' in up else 'current'}"
            out, total, pc, pc_total = up_sheet(f.name)
            sheets[year, measure] = out
            yield Table("Uttar Pradesh", measure, [year], {n: [v] for n, v in out.items()}, f.name, "Sheet1", CRORE, [total], [mark])
            if measure.startswith("nddp") and pc:
                yield Table("Uttar Pradesh", "pc-" + measure[5:], [year], {n: [v] for n, v in pc.items()}, f.name, "Sheet1", RUPEES, [pc_total], [mark])
    # 2017-18 comes from a book whose district names are in an old Hindi font. Each is matched to
    # English by its 2018-19 figure, which the book shares with that year's spreadsheet.
    new, old = "up-book-2019-20.pdf", "up-book-report.pdf"
    english = {}
    book, _ = up_book(new, 21, 6, [0, 2, 4])
    known = sheets["2018-19", "gddp-current"]
    for hindi, v in book.items():
        hits = [n for n, x in known.items() if abs(x - v[1]) < 0.006]
        if len(hits) != 1:
            raise ValueError(f"{new}: {hindi} {v[1]} matches {hits}")
        english[hindi] = hits[0]
    loose = {"".join(sorted(h)): n for h, n in english.items()}

    def to_english(rows: dict[str, list[float]]) -> dict[str, list[float]]:
        out = {loose["".join(sorted(UP_OLD_SPELLINGS.get(h, h)))]: v for h, v in rows.items()}
        if len(out) != 75:
            raise ValueError("Uttar Pradesh: names do not match one to one")
        return out

    # A test of those names on figures that had no part in the matching: an older book in the same
    # font must give, district by district, the 2016-17 spreadsheets' figures.
    before = to_english(up_book(old, 25, 6, [0])[0])
    for n, x in sheets["2016-17", "gddp-current"].items():
        if abs(before[n][0] - x) > 0.01:
            raise ValueError(f"Uttar Pradesh: {n} is {before[n][0]} in the book and {x} in the spreadsheet for 2016-17")
    for i, measure in enumerate(("gddp-current", "gddp-constant", "nddp-current", "nddp-constant", "pc-current")):
        rows, total = up_book(new, 21 + 2 * i, 6, [0])
        yield Table("Uttar Pradesh", measure, ["2017-18"], to_english(rows), new, 21 + 2 * i, RUPEES if measure.startswith("pc") else CRORE, total)


# ---------- The older series (base 2004-05): West Bengal and Odisha ----------
WEST_BENGAL = ["Burdwan", "Birbhum", "Bankura", "Midnapore East", "Midnapore West", "Howrah", "Hooghly", "24-Parganas (N)", "24-Parganas (S)",
               "Kolkata", "Nadia", "Murshidabad", "Uttar Dinajpur", "Dakshin Dinajpur", "Malda", "Jalpaiguri", "Darjeeling", "Cooch Behar", "Purulia"]


def west_bengal() -> Iterator[Table]:
    file = "wb-2014-15.pdf"
    for page, measure, words in ((43, "gddp-current", "gross district domestic product of west bengal at current"),
                                 (44, "gddp-constant", "gross district domestic product of west bengal at constant"),
                                 (45, "nddp-current", "net district domestic product of west bengal at current"),
                                 (46, "nddp-constant", "net district domestic product of west bengal at constant")):
        says(file, page, words)
        rows, total = grid(file, page, WEST_BENGAL, 10, total="West Bengal")
        yield Table("West Bengal", measure, span(2004, 2013), rows, file, page, CRORE, total, [""] * 7 + ["P", "P", "Q"], base="2004-05")


def odisha() -> Iterator[Table]:
    file = "odisha-2004-05.xls"
    book = xlrd.open_workbook(RAW / file)
    for sheet, measure in (("gddp curr 2004-05", "gddp-current"), ("gddp con 2004-05", "gddp-constant"), ("nddp curr 2004-05", "nddp-current"),
                           ("nddp con 2004-05", "nddp-constant")):
        s = book.sheet_by_name(sheet)
        year, rows, pc, head = None, {}, {}, []
        for i in range(s.nrows):
            r = s.row_values(i)
            m = re.search(r"FOR THE YEAR (\d{4}-\d\d)", str(r[0]))
            if m:
                year, rows, pc = m.group(1), {}, {}
            elif str(r[0]).startswith("Sl."):
                head = [squash(str(c)) for c in r]
                col = next(k for k, h in enumerate(head) if h in ("totalgddp", "totalnddp"))
                pcol = next((k for k, h in enumerate(head) if h.startswith("percapita")), None)
            elif isinstance(r[0], float) and r[1]:
                name = re.sub(r"\s+", " ", r[1]).strip()
                rows[name] = [r[col]]
                if pcol:
                    pc[name] = [r[pcol]]
            elif str(r[0]).strip() in ("ORISSA", "ODISHA"):
                if len(rows) != 30:
                    raise ValueError(f"{file} {sheet} {year}: read {len(rows)} districts")
                yield Table("Odisha", measure, [year], rows, file, sheet, LAKH, [r[col]], base="2004-05")
                if pcol:
                    yield Table("Odisha", "pc-" + measure[5:], [year], pc, file, sheet, RUPEES, [r[pcol]], base="2004-05")


READERS = {
    "Arunachal Pradesh": arunachal, "Bihar": bihar, "Himachal Pradesh": himachal, "Karnataka": karnataka, "Kerala": kerala,
    "Madhya Pradesh": madhya_pradesh, "Maharashtra": maharashtra, "Odisha": odisha, "Puducherry": puducherry, "Punjab": punjab,
    "Rajasthan": rajasthan, "Tamil Nadu": tamil_nadu, "Telangana": telangana, "Uttar Pradesh": uttar_pradesh, "Uttarakhand": uttarakhand,
    "West Bengal": west_bengal,
}


def read_state(state: str) -> list[Table]:
    return list(READERS[state]())


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for name in sys.argv[1:] or READERS:
        try:
            tables = read_state(name)
            print(f"{name}: {len(tables)} tables, {len(tables[0].rows)} districts, {min(min(t.years) for t in tables)} to {max(max(t.years) for t in tables)}")
        except Exception as e:                                                    # show every state's first problem in one go
            print(f"{name}: PROBLEM {type(e).__name__}: {e}")

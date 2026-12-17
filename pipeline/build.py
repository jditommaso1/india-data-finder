"""Check the dataset catalogue and write it to the site.

Reads catalogue/national.yaml, catalogue/states.yaml, catalogue/topics.yaml and
catalogue/licenses.yaml, checks every entry (see `problems`), writes
site/data/catalogue.json, then refreshes the backdrop and the version stamp in index.html.

    uv run python pipeline/build.py

Stops with a list of problems, and writes nothing, if any entry is incomplete.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlparse

import yaml

from build_backdrop import write_backdrop
from common import CATALOGUE, SITE_DATA
from stamp import stamp

ACCESS = {
    "free": "Free download",
    "registration": "Free with registration",
    "application": "By application",
    "paid": "Paid / subscription",
}
REQUIRED = ["id", "name", "publisher", "topics", "covers", "years", "updates", "access", "license", "url"]
OPTIONAL = ["breakdowns", "access_note", "keywords", "state", "featured"]

# The 28 states and 8 union territories, as the site spells them.
STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat",
    "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh",
    "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan",
    "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
]
UNION_TERRITORIES = [
    "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi",
    "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry",
]


def load_yaml(name: str):
    with open(CATALOGUE / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load() -> dict:
    national = load_yaml("national.yaml")
    states = load_yaml("states.yaml")
    for d in national:
        d["level"] = "national"
    for d in states:
        d["level"] = "state"
    return {
        "topics": load_yaml("topics.yaml"),
        "licenses": load_yaml("licenses.yaml"),
        "datasets": national + states,
    }


def problems(cat: dict) -> list[str]:
    """Everything wrong with the catalogue, as readable sentences (empty when all is well)."""
    out: list[str] = []
    topics, licenses = cat["topics"], cat["licenses"]
    seen: set[str] = set()
    for i, d in enumerate(cat["datasets"]):
        where = f"{d.get('id') or f'entry {i + 1}'} ({d['level']})"
        for f in REQUIRED:
            if d.get(f) in (None, "", []):
                out.append(f"{where}: missing `{f}`")
        for f in d:
            if f not in REQUIRED + OPTIONAL + ["level"]:
                out.append(f"{where}: unknown field `{f}` (typo?)")
        if d.get("id"):
            if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", d["id"]):
                out.append(f"{where}: id must be lowercase words joined by hyphens")
            if d["id"] in seen:
                out.append(f"{where}: duplicate id")
            seen.add(d["id"])
        for t in d.get("topics") or []:
            if t not in topics:
                out.append(f"{where}: topic `{t}` is not in topics.yaml")
        if d.get("access") and d["access"] not in ACCESS:
            out.append(f"{where}: access must be one of {', '.join(ACCESS)}")
        if d.get("license") and d["license"] not in licenses:
            out.append(f"{where}: license `{d['license']}` is not in licenses.yaml")
        url = urlparse(str(d.get("url") or ""))
        if d.get("url") and (url.scheme not in ("http", "https") or not url.netloc):
            out.append(f"{where}: url must be a full web address")
        for f in ("breakdowns", "keywords"):
            if f in d and not isinstance(d[f], list):
                out.append(f"{where}: `{f}` must be a list")
        if d["level"] == "state":
            if d.get("state") not in STATES + UNION_TERRITORIES:
                out.append(f"{where}: state `{d.get('state')}` is not a state or union territory name")
        elif "state" in d:
            out.append(f"{where}: national datasets have no `state` (list it under breakdowns)")
    covered = {d.get("state") for d in cat["datasets"] if d["level"] == "state"}
    for s in STATES + UNION_TERRITORIES:
        if s not in covered:
            out.append(f"states.yaml has no entry for {s}")
    return out


def build() -> dict:
    cat = load()
    errs = problems(cat)
    if errs:
        raise SystemExit("The catalogue has problems:\n  " + "\n  ".join(errs))
    cat["access"] = ACCESS
    cat["states"] = STATES
    cat["union_territories"] = UNION_TERRITORIES
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    out = SITE_DATA / "catalogue.json"
    out.write_text(json.dumps(cat, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
    return cat


if __name__ == "__main__":
    cat = build()
    n = sum(d["level"] == "national" for d in cat["datasets"])
    print(f"wrote site/data/catalogue.json: {n} national datasets, {len(cat['datasets']) - n} state sources")
    write_backdrop()
    print("site version", stamp())

"""Checks on the dataset catalogue and on what the pipeline wrote to site/.

    uv run python pipeline/build.py
    uv run pytest
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from build import ACCESS, STATES, UNION_TERRITORIES, load, problems  # noqa: E402
from build_backdrop import END, START, build_scene  # noqa: E402
from common import SITE, SITE_DATA  # noqa: E402
from stamp import PAGES, site_version  # noqa: E402

# The publishers' own domains. A link elsewhere (a news story, a mirror) is a mistake.
OFFICIAL = (
    ".gov.in", ".nic.in", "rbi.org.in", "rchiips.org", "iipsindia.ac.in", "ihds.umd.edu",
    "cmie.com", "epwrfits.in", "indiastat.com", "prsindia.org", "icrisat.org", "asercentre.org",
    "ashoka.edu.in", "devdatalab.org",
)


@pytest.fixture(scope="module")
def cat():
    return load()


@pytest.fixture(scope="module")
def site_cat():
    return json.loads((SITE_DATA / "catalogue.json").read_text(encoding="utf-8"))


def test_catalogue_has_no_problems(cat):
    assert problems(cat) == []


def test_every_link_is_an_official_site(cat):
    for d in cat["datasets"]:
        host = urlparse(d["url"]).netloc.lower()
        assert host.endswith(OFFICIAL) or host in {o.lstrip(".") for o in OFFICIAL}, f"{d['id']}: {host}"


def test_every_state_and_ut_is_covered(cat):
    covered = {d["state"] for d in cat["datasets"] if d["level"] == "state"}
    assert covered == set(STATES) | set(UNION_TERRITORIES)
    assert len(STATES) == 28 and len(UNION_TERRITORIES) == 8


def test_every_topic_is_used_and_every_access_type_appears(cat):
    used = {t for d in cat["datasets"] for t in d["topics"]}
    assert set(cat["topics"]) == used, f"topics no dataset uses: {set(cat['topics']) - used}"
    assert {d["access"] for d in cat["datasets"]} == set(ACCESS)


def test_paid_and_restricted_data_say_how_to_get_it(cat):
    for d in cat["datasets"]:
        if d["access"] in ("application", "paid"):
            assert d.get("access_note") or d["license"] == "subscription", d["id"]


def test_problems_catches_mistakes(cat):
    bad = {**cat, "datasets": [dict(d) for d in cat["datasets"]]}
    bad["datasets"][0]["topics"] = ["no such topic"]
    del bad["datasets"][1]["years"]
    bad["datasets"][2]["access"] = "maybe"
    bad["datasets"].append(dict(bad["datasets"][3]))
    found = "\n".join(problems(bad))
    for expected in ("not in topics.yaml", "missing `years`", "access must be", "duplicate id"):
        assert expected in found


def test_site_matches_catalogue(cat, site_cat):
    assert [d["id"] for d in site_cat["datasets"]] == [d["id"] for d in cat["datasets"]], \
        "site/data/catalogue.json is out of date: run pipeline/build.py"
    national = [d["level"] for d in site_cat["datasets"]]
    assert national == sorted(national), "national datasets must come before state sources"


@pytest.mark.parametrize("page", sorted(PAGES))
def test_site_is_stamped_and_has_the_backdrop(page):
    html = (SITE / page).read_text(encoding="utf-8")
    v = site_version()
    assert f'<meta name="version" content="{v}">' in html, "run pipeline/build.py to restamp"
    for asset in PAGES[page]:
        assert f'"{asset}?v={v}"' in html, f"{asset} in {page}"
    assert html.count(START) == 1 and html.count(END) == 1
    assert build_scene() in html

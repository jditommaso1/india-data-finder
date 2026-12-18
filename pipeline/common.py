"""Shared paths for the pipeline."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOGUE = ROOT / "catalogue"
SITE = ROOT / "site"
SITE_DATA = SITE / "data"
COMPARE = SITE_DATA / "compare"


def update_index(books: dict, tables: list[dict]) -> None:
    """Put one source's books and tables into the Compare page's list, keeping other sources'."""
    path = COMPARE / "index.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"books": {}, "tables": []}
    merged = {"books": {**{k: v for k, v in old["books"].items() if k not in books}, **books},
              "tables": [t for t in old["tables"] if t["book"] not in books] + tables}
    merged["books"] = dict(sorted(merged["books"].items()))
    merged["tables"].sort(key=lambda t: (t["book"], t["number"]))
    path.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")

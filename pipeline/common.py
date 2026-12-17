"""Shared paths for the pipeline."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOGUE = ROOT / "catalogue"
SITE = ROOT / "site"
SITE_DATA = SITE / "data"

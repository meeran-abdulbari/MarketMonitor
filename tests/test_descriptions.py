"""Signal-bands table descriptions — every row self-explanatory.

Descriptions live in the indicator registry (indicators.py) and ride the
band_status rows into the static export and the Streamlit table. Sources:
Barchart page titles for the FD/TW/FI/TH breadth family (FD=5, TW=20,
FI=50, TH=200 — verified 2026-11-19), StockCharts for $NAA200R / $SPXA50R /
$USHL / T2108 / Bullish %, vendor pages for the rest. $MMFI's universe is
the user's own correction (2026-11-19): % of NYSE stocks above their
50-day SMA — Barchart's title states no universe.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from market_monitor import dashboard_data as dd
from market_monitor.indicators import INDICATORS

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "market_monitor.db"


@pytest.fixture(scope="module")
def obs():
    conn = dd.connect(DB)
    o = dd.observations(conn)
    conn.close()
    return o


BAND_CODES = [
    "fear_greed", "naaim", "t2108", "naa200r", "nasdaq_bullish_pct",
    "spxa50r", "mmfi", "ndth", "ncth", "s5th", "r2th",
    "composite_bullish_pct", "ndfd", "ndtw", "ndfi", "ncfd", "nctw",
    "ncfi", "s5fd", "s5tw", "s5fi", "r2fd", "r2tw", "r2fi",
    "sp_bull_pct", "ushl", "bull_bear_ratio",
    "aaii_spread", "bull_bear", "cpc",
]


def test_all_band_rows_have_descriptions(obs):
    bands = dd.band_status(obs)
    assert len(bands) == 30
    assert set(bands["indicator"]) == set(BAND_CODES)
    assert bands["description"].notna().all()
    assert (bands["description"].str.strip() != "").all()
    # One description per indicator — no copy-paste duplicates.
    assert bands["description"].is_unique


def test_description_spot_checks():
    assert INDICATORS["ndfd"]["description"] == "Nasdaq 100 Stocks Above 5-Day Average"
    assert INDICATORS["ndtw"]["description"] == "Nasdaq 100 Stocks Above 20-Day Average"
    assert INDICATORS["ndfi"]["description"] == "Nasdaq 100 Stocks Above 50-Day Average"
    assert INDICATORS["ndth"]["description"] == "Nasdaq 100 Stocks Above 200-Day Average"
    # $MMFI universe is the user's correction (2026-11-19), not Barchart's
    # title, which states no universe.
    assert INDICATORS["mmfi"]["description"] == (
        "Percent of NYSE Stocks Above 50-Day Simple Moving Average")
    # $USHL covers NYSE + Nasdaq net new highs, not NYSE alone.
    assert "NYSE + Nasdaq" in INDICATORS["ushl"]["description"]
    assert INDICATORS["t2108"]["description"] == (
        "% of NYSE stocks above their 40-day moving average")


def test_static_export_band_descriptions(obs):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_static

    out = build_static.main()
    d = json.loads(out.read_text())
    rows = {r["code"]: r for r in d["band_status"]}
    assert len(rows) == 30
    for code in BAND_CODES:
        assert rows[code]["description"] == INDICATORS[code]["description"]

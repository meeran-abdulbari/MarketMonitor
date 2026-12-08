"""$NAHL (Nasdaq Net New Highs) tests.

$NAHL = Nasdaq new 52-week highs minus new lows, daily close read from
its StockCharts page by the refresh cron's live browser (source=
'stockcharts') — NOT a workbook column. Seed history (2026-11-05..
2026-11-19) was supplied by the user from StockCharts; the two latest
values were verified against the page (Nov 18 prev close -584, Nov 19
last -744). 9-day WMA, linear weights 9..1, divisor 45.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from market_monitor import dashboard_data as dd
from market_monitor.calcs import wma

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "market_monitor.db"

# User-supplied seed closes, oldest-first.
SEED = [-619, -319, -91, -212, -96, -266, -376, -600, -742, -584, -744]


@pytest.fixture(scope="module")
def obs():
    conn = dd.connect(DB)
    o = dd.observations(conn)
    conn.close()
    return o


def test_wma_math():
    # Hand-computed: Nov 19 WMA(9) over Nov 19..Nov 9 closes.
    # (-744*9 -584*8 -742*7 -600*6 -376*5 -266*4 -96*3 -212*2 -91*1)/45
    # = -23909/45.
    assert wma(SEED, 9) == pytest.approx(-23909 / 45, abs=0.01)
    # Nov 18 WMA(9) over Nov 18..Nov 6 = -20499/45.
    assert wma(SEED[:-1], 9) == pytest.approx(-20499 / 45, abs=0.01)
    # Fewer than 9 values: no partial-window average, ever.
    assert wma(SEED[:8], 9) is None
    assert wma([], 9) is None


def test_nahl_nov19_seed_from_db(obs):
    # Settled history: the user-supplied seed day, pinned exactly.
    # Slice the pivot to that date so later days never move this test.
    nl = dd.nahl_latest(obs.loc[: pd.Timestamp("2026-11-19")])
    assert nl["date"] == pd.Timestamp("2026-11-19")
    assert nl["close"] == pytest.approx(-744.0)
    assert nl["wma9"] == pytest.approx(-23909 / 45, abs=0.01)
    assert nl["n"] == 11
    assert nl["bullish"] is False  # close -744 below WMA -531.31
    # No fresh cross: Nov 18 close (-584) was also below its WMA (-455.53).
    assert nl["fresh_cross"] is None
    assert nl["building_history"] is False
    assert nl["nearest"] == {"value": -905, "label": "Tariff lows",
                             "distance": pytest.approx(161.0)}
    by_label = {e["label"]: e["distance"] for e in nl["extremes"]}
    assert by_label["Covid lows"] == pytest.approx(296.0)
    assert by_label["Bear Market lows"] == pytest.approx(296.0)
    assert by_label["Tariff lows"] == pytest.approx(161.0)


def test_nahl_latest_from_db(obs):
    # Moving target: the newest stored close moves every evening, so the
    # latest day is checked structurally — date/value/WMA recomputed
    # from the stored series, never pinned to a calendar date.
    s = obs["nahl"].dropna().sort_index()
    nl = dd.nahl_latest(obs)
    assert nl["date"] == s.index[-1]
    assert nl["close"] == pytest.approx(float(s.iloc[-1]))
    assert nl["wma9"] == pytest.approx(wma(s.values, 9), abs=0.01)
    assert nl["n"] == len(s)
    assert nl["bullish"] is (float(s.iloc[-1]) > wma(s.values, 9))
    assert nl["building_history"] is False
    nearest = min(dd.NAHL_EXTREMES,
                  key=lambda e: abs(float(s.iloc[-1]) - e["value"]))
    assert nl["nearest"]["label"] == nearest["label"]
    assert nl["nearest"]["distance"] == pytest.approx(
        float(s.iloc[-1]) - nearest["value"])


def _obs_from_closes(closes, start="2026-11-05"):
    idx = pd.bdate_range(start, periods=len(closes))
    return pd.DataFrame({"nahl": closes}, index=idx)


def test_nahl_building_history():
    nl = dd.nahl_latest(_obs_from_closes(SEED[:8]))
    assert nl["wma9"] is None
    assert nl["bullish"] is None
    assert nl["building_history"] is True
    assert nl["n"] == 8


def test_nahl_fresh_cross():
    # Flat at 0, then a jump: yesterday's close (0) sat on its WMA (0),
    # today's close (100) is above its WMA (20) — a fresh cross up.
    nl = dd.nahl_latest(_obs_from_closes([0] * 9 + [100]))
    assert nl["bullish"] is True
    assert nl["fresh_cross"] is True
    # And the reverse: a jump down stays bearish with no cross flag.
    nl = dd.nahl_latest(_obs_from_closes([0] * 9 + [-100]))
    assert nl["bullish"] is False
    assert nl["fresh_cross"] is None


def test_nahl_no_rows():
    nl = dd.nahl_latest(pd.DataFrame(columns=["nahl"]))
    assert nl["close"] is None
    assert nl["building_history"] is True
    assert nl["nearest"] is None


def test_static_export_nahl(obs):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_static

    out = build_static.main()
    d = json.loads(out.read_text())
    nahl = d["nahl"]
    # Latest day derived from the stored series, never pinned.
    s = obs["nahl"].dropna().sort_index()
    assert nahl["latest"]["date"] == str(s.index[-1].date())
    assert nahl["latest"]["close"] == pytest.approx(float(s.iloc[-1]))
    assert nahl["latest"]["wma9"] == pytest.approx(wma(s.values, 9),
                                                   abs=0.01)
    assert nahl["latest"]["n"] == len(s)
    assert nahl["latest"]["bullish"] is (float(s.iloc[-1])
                                         > wma(s.values, 9))
    assert nahl["latest"]["building_history"] is False
    nearest = min(dd.NAHL_EXTREMES,
                  key=lambda e: abs(float(s.iloc[-1]) - e["value"]))
    assert nahl["nearest"]["label"] == nearest["label"]
    assert nahl["nearest"]["distance"] == pytest.approx(
        float(s.iloc[-1]) - nearest["value"])
    assert len(nahl["extremes"]) == 3

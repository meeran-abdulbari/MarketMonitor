"""$BPNYA (NYSE Bullish Percent Index) tests.

$BPNYA = % of NYSE stocks on point-and-figure buy signals, daily close
read from its StockCharts page by the refresh cron's live browser
(source='stockcharts') — NOT a workbook column. Signal (user's rule,
corrected 2026-11-19): armed when the close is below 31, bullish when
the close rises at least 6% RELATIVE above the low since arming
(low * 1.06) — the trigger can fire while the close is still below 31.
This is NOT the ChartSchool 6-point / 3-box reading (low + 6).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from market_monitor import dashboard_data as dd
from market_monitor.calcs import bpnya_signal

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "market_monitor.db"


@pytest.fixture(scope="module")
def obs():
    conn = dd.connect(DB)
    o = dd.observations(conn)
    conn.close()
    return o


def test_bpnya_signal_never_below_31():
    sig = bpnya_signal([(1, 45.0), (2, 40.0), (3, 35.0)])
    assert sig == {"state": "neutral", "low": None, "trigger": None,
                   "armed_since": None, "triggered_today": False}


def test_bpnya_signal_triggers_below_31():
    # Arm at 28, low 25, close 26.5 = low * 1.06 exactly -> BULLISH,
    # while still below 31. This is the user's correction: the trigger
    # need not cross above 31.
    sig = bpnya_signal([(1, 45.0), (2, 28.0), (3, 25.0), (4, 26.5)])
    assert sig["state"] == "bullish"
    assert sig["low"] == pytest.approx(25.0)
    assert sig["trigger"] == pytest.approx(26.5)
    assert sig["armed_since"] == 2
    assert sig["triggered_today"] is True


def test_bpnya_signal_is_relative_not_points():
    # Low 25, close 30: relative trigger is 26.5 -> BULLISH. The old
    # 6-points reading (low + 6 = 31) would NOT have fired at 30.
    sig = bpnya_signal([(1, 45.0), (2, 28.0), (3, 25.0), (4, 30.0)])
    assert sig["state"] == "bullish"
    assert sig["trigger"] == pytest.approx(26.5)


def test_bpnya_signal_not_yet():
    # Low 25, close 26.0 < 26.5 -> still armed, no trigger.
    sig = bpnya_signal([(1, 45.0), (2, 28.0), (3, 25.0), (4, 26.0)])
    assert sig["state"] == "armed"
    assert sig["low"] == pytest.approx(25.0)
    assert sig["trigger"] == pytest.approx(26.5)
    assert sig["triggered_today"] is False


def test_bpnya_signal_rearm_and_stays_bullish():
    # Trigger on day 4, then a fall below 31 on day 5 re-arms.
    sig = bpnya_signal([(1, 45.0), (2, 28.0), (3, 25.0), (4, 26.5),
                        (5, 24.0)])
    assert sig["state"] == "armed"
    assert sig["low"] == pytest.approx(24.0)
    assert sig["trigger"] == pytest.approx(24.0 * 1.06)
    assert sig["triggered_today"] is False
    # Trigger on day 4, then a rise above 31 on day 5 stays bullish
    # (trigger was day 4, so triggered_today is False on day 5).
    sig = bpnya_signal([(1, 45.0), (2, 28.0), (3, 25.0), (4, 26.5),
                        (5, 35.0)])
    assert sig["state"] == "bullish"
    assert sig["low"] == pytest.approx(25.0)
    assert sig["triggered_today"] is False


def test_bpnya_nov19_seed_from_db(obs):
    # Settled history: the two seeded closes, pinned exactly. Slice the
    # pivot to that date so later days never move this test.
    bl = dd.bpnya_latest(obs.loc[: pd.Timestamp("2026-11-19")])
    assert bl["date"] == pd.Timestamp("2026-11-19")
    assert bl["close"] == pytest.approx(40.04)
    assert bl["state"] == "neutral"  # both seeded closes above 31
    assert bl["low"] is None
    assert bl["trigger"] is None
    assert bl["triggered_today"] is False
    assert bl["pct_above_low"] is None


def test_bpnya_latest_from_db(obs):
    # Moving target: the newest stored close moves every evening, so the
    # latest day is checked against the signal recomputed from the
    # stored series, never pinned to a calendar date.
    s = obs["bpnya"].dropna().sort_index()
    bl = dd.bpnya_latest(obs)
    sig = bpnya_signal(s)
    assert bl["date"] == s.index[-1]
    assert bl["close"] == pytest.approx(float(s.iloc[-1]))
    assert bl["state"] == sig["state"]
    assert bl["low"] == sig["low"]
    assert bl["trigger"] == sig["trigger"]
    assert bl["triggered_today"] is sig["triggered_today"]
    expected_pct = (None if sig["low"] is None
                    else (float(s.iloc[-1]) / sig["low"] - 1) * 100)
    assert bl["pct_above_low"] == expected_pct


def test_bpnya_no_rows():
    bl = dd.bpnya_latest(pd.DataFrame(columns=["bpnya"]))
    assert bl["close"] is None
    assert bl["state"] == "neutral"


def test_static_export_bpnya(obs):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_static

    out = build_static.main()
    d = json.loads(out.read_text())
    bpnya = d["bpnya"]["latest"]
    # Latest day derived from the stored series, never pinned.
    s = obs["bpnya"].dropna().sort_index()
    sig = bpnya_signal(s)
    assert bpnya["date"] == str(s.index[-1].date())
    assert bpnya["close"] == pytest.approx(float(s.iloc[-1]))
    assert bpnya["state"] == sig["state"]
    assert bpnya["low"] == sig["low"]
    assert bpnya["trigger"] == sig["trigger"]

"""Bear Catcher (BCC) tests — Shrewd'm Mechanical Investing board.

BCC = SMA slope (bit 1) + Nasdaq NH/NL 9-day WMA (bit 2) + DBE
99-day high (bit 4). Definitions approved 2026-11-22 and verified
against the board's published 2026-11-20 table (Signal 5, SMA Bull,
NH/NL Bear, DBE Bull). SMA: SPY 200-day SMA today vs 10 trading
days ago. NH/NL: 9-day WMA of $NAHL closes, bullish above zero.
DBE: 1 when SPY closed at a new 99-day high at least once in the
last 99 trading days (close-based, NOT intraday highs).

Test-durability rule (see daily_pipeline_test_maintenance): settled
days (Nov 17-20, all BCC 5) are pinned exactly against series sliced
to each date, so later days never move them; the latest day is
derived from the DB, never hardcoded as a calendar date.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from market_monitor import dashboard_data as dd
from market_monitor.calcs import (BCC_INTERPRETATIONS, bcc_interpretation,
                                  bcc_value, dbe_flag, nhnl_bit,
                                  sma_slope_bit, wma)

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "market_monitor.db"


@pytest.fixture(scope="module")
def obs():
    conn = dd.connect(DB)
    o = dd.observations(conn)
    conn.close()
    return o


@pytest.fixture(scope="module")
def spy():
    conn = dd.connect(DB)
    s = dd.yf_closes(conn)["spy_close"]
    conn.close()
    return s


def test_sma_slope_bit():
    # Rising closes 1..300: SMA200 today = mean(101..300) = 200.5,
    # 10 trading days ago = mean(91..290) = 190.5 -> bit 1.
    rising = pd.Series(range(1, 301))
    bit = sma_slope_bit(rising)
    assert bit["bit"] == 1
    assert bit["sma_today"] == pytest.approx(200.5)
    assert bit["sma_lag"] == pytest.approx(190.5)
    # Falling closes -> bit 0; flat closes -> 0 (not strictly greater).
    assert sma_slope_bit(pd.Series(range(300, 0, -1)))["bit"] == 0
    assert sma_slope_bit(pd.Series([100.0] * 300))["bit"] == 0
    # Fewer than 210 closes -> unknown.
    assert sma_slope_bit(pd.Series(range(1, 201)))["bit"] is None
    assert sma_slope_bit(pd.Series(dtype=float))["bit"] is None


def test_dbe_flag():
    # Flat 100 for 150 days, then a rise to 119: the last 19 days
    # are new 99-day highs, the latest close is one -> bit 1,
    # 0 days since, 19 in the window.
    rising = pd.Series([100.0] * 150 + list(range(100, 120)))
    flag = dbe_flag(rising)
    assert flag["bit"] == 1
    assert flag["days_since"] == 0
    assert flag["count_in_window"] == 19
    # Rise to 200, then flat for 150 days: the last new high is the
    # day the flat starts, 149 trading days before the end — outside
    # the 99-day window -> bit 0, no high in the window.
    stale = pd.Series(list(range(100, 200)) + [200.0] * 150)
    flag = dbe_flag(stale)
    assert flag["bit"] == 0
    assert flag["count_in_window"] == 0
    assert flag["last_new_high"] is None
    assert flag["days_since"] is None
    # Fewer than 100 closes -> cannot evaluate even one day.
    assert dbe_flag(pd.Series([100.0] * 50))["bit"] is None


def test_nhnl_bit():
    assert nhnl_bit(1.5) == 1
    assert nhnl_bit(-0.1) == 0
    assert nhnl_bit(0.0) == 0  # strictly above zero to be bullish
    assert nhnl_bit(None) is None


def test_bcc_value_and_interpretations():
    expected = {
        0: "All three bearish",
        1: "Only SMA bullish",
        2: "Only NHNL bullish",
        3: "SMA and NHNL bullish",
        4: "Only DBE bullish",
        5: "SMA and DBE bullish",
        6: "NHNL and DBE bullish",
        7: "All three bullish",
    }
    assert BCC_INTERPRETATIONS == expected
    for sma in (0, 1):
        for nh in (0, 1):
            for dbe in (0, 1):
                v = bcc_value(sma, nh, dbe)
                assert v == sma + 2 * nh + 4 * dbe
                assert bcc_interpretation(v) == expected[v]
    assert bcc_value(None, 0, 1) is None
    assert bcc_value(1, None, 1) is None
    assert bcc_value(1, 0, None) is None
    assert bcc_interpretation(None) is None


def test_bcc_history_nov17_20_settled(spy, obs):
    # Settled history: slice both series to 2026-11-20 so later days
    # never move this test. BCC starts 2026-11-17 (first day with 9
    # $NAHL closes); Nov 17-20 are all 5 with bits (1, 0, 1) — the
    # Nov 20 row matches the board's published table exactly.
    cutoff = pd.Timestamp("2026-11-20")
    hist = dd.bcc_history(spy.loc[:cutoff], obs.loc[:cutoff])
    assert len(hist) == 4
    assert hist.index.tolist() == [pd.Timestamp(d) for d in
                                   ("2026-11-17", "2026-11-18",
                                    "2026-11-19", "2026-11-20")]
    assert hist["bcc"].tolist() == [5, 5, 5, 5]
    assert hist["sma"].tolist() == [1, 1, 1, 1]
    assert hist["nhnl"].tolist() == [0, 0, 0, 0]
    assert hist["dbe"].tolist() == [1, 1, 1, 1]


def test_bcc_latest_nov17_20_settled(spy, obs):
    # Settled detail per day, each read from the series sliced to
    # that date: SMA200 and $NAHL WMA9 pinned exactly.
    expected = {
        "2026-11-17": {"sma200": 732.34, "wma9": -412.53},
        "2026-11-18": {"sma200": 732.55, "wma9": -455.53},
        "2026-11-19": {"sma200": 732.69, "wma9": -531.31},
        # Nov 20 WMA9 is -699.04, not -690.84: StockCharts revised
        # the Nov 20 $NAHL close from -1210 to -1251 (its Prev Close
        # field, read 2026-11-23 19:09 EST); the stored close was
        # corrected the same evening.
        "2026-11-20": {"sma200": 732.76, "wma9": -699.04},
    }
    for date, exp in expected.items():
        d = pd.Timestamp(date)
        late = dd.bcc_latest(spy.loc[:d], obs.loc[:d])
        assert late["date"] == d
        assert late["bcc"] == 5
        assert late["interpretation"] == "SMA and DBE bullish"
        assert (late["sma"], late["nhnl"], late["dbe"]) == (1, 0, 1)
        assert late["sma200_today"] == pytest.approx(exp["sma200"], abs=0.01)
        assert late["nahl_wma9"] == pytest.approx(exp["wma9"], abs=0.01)
    # Nov 20 detail: SMA10-days-ago (Nov 6) and the DBE window.
    late = dd.bcc_latest(spy.loc[:pd.Timestamp("2026-11-20")],
                         obs.loc[:pd.Timestamp("2026-11-20")])
    assert late["sma200_lag"] == pytest.approx(730.38, abs=0.01)
    assert late["sma200_lag_date"] == pd.Timestamp("2026-11-06")
    assert late["last_new_high"] == pd.Timestamp("2026-10-06")
    assert late["days_since_new_high"] == 33
    assert late["new_highs_in_window"] == 4


def test_bcc_latest_from_db(spy, obs):
    # Moving target: the newest BCC day moves every evening, so the
    # latest reading is checked against the history derived from the
    # same stored series, never pinned to a calendar date.
    late = dd.bcc_latest(spy, obs)
    hist = dd.bcc_history(spy, obs)
    assert late["date"] == hist.index[-1]
    assert late["bcc"] == int(hist.iloc[-1]["bcc"])
    assert (late["sma"], late["nhnl"], late["dbe"]) == tuple(
        int(hist.iloc[-1][c]) for c in ("sma", "nhnl", "dbe"))
    assert late["interpretation"] == BCC_INTERPRETATIONS[late["bcc"]]
    assert late["building_history"] is False
    assert late["n_days"] == len(hist)
    # Underlying numbers recomputed from the stored series on the BCC date.
    s = spy.dropna().sort_index()
    sma = s.rolling(200).mean()
    assert late["sma200_today"] == pytest.approx(float(sma.loc[late["date"]]), abs=0.01)
    nahl = obs["nahl"].dropna().sort_index()
    assert late["nahl_wma9"] == pytest.approx(wma(nahl.values, 9), abs=0.01)


def test_bcc_no_rows():
    late = dd.bcc_latest(pd.Series(dtype=float),
                         pd.DataFrame(columns=["nahl"]))
    assert late["bcc"] is None
    assert late["building_history"] is True
    assert late["n_nahl"] == 0
    assert dd.bcc_history(pd.Series(dtype=float),
                          pd.DataFrame(columns=["nahl"])).empty


def test_bcc_building_history(spy):
    # Only 5 $NAHL closes: the WMA needs 9, so no BCC day exists yet.
    few = pd.DataFrame(
        {"nahl": [-100.0, -200.0, -150.0, -300.0, -250.0]},
        index=pd.bdate_range("2026-11-05", periods=5))
    late = dd.bcc_latest(spy, few)
    assert late["bcc"] is None
    assert late["building_history"] is True
    assert late["n_nahl"] == 5
    assert dd.bcc_history(spy, few).empty


def test_static_export_bcc(spy, obs):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_static

    out = build_static.main()
    d = json.loads(out.read_text())
    bcc = d["bcc"]
    # Latest block matches the data layer's own replay, never pinned.
    late = dd.bcc_latest(spy, obs)
    assert bcc["latest"]["date"] == str(late["date"].date())
    assert bcc["latest"]["bcc"] == late["bcc"]
    assert bcc["latest"]["interpretation"] == late["interpretation"]
    assert (bcc["latest"]["sma"], bcc["latest"]["nhnl"],
            bcc["latest"]["dbe"]) == (late["sma"], late["nhnl"], late["dbe"])
    assert bcc["latest"]["sma200_today"] == pytest.approx(
        late["sma200_today"], abs=0.01)
    assert bcc["latest"]["nahl_wma9"] == pytest.approx(
        late["nahl_wma9"], abs=0.01)
    assert bcc["latest"]["last_new_high"] == str(
        late["last_new_high"].date())
    assert bcc["latest"]["days_since_new_high"] == late["days_since_new_high"]
    # History matches, and the interpretation table is the approved one.
    hist = dd.bcc_history(spy, obs)
    assert [r["date"] for r in bcc["history"]] == [
        str(d.date()) for d in hist.index]
    assert [r["bcc"] for r in bcc["history"]] == [
        int(v) for v in hist["bcc"]]
    assert bcc["interpretations"] == {
        str(k): v for k, v in BCC_INTERPRETATIONS.items()}
    # BCC is a composite: never in band_status.
    assert len(d["band_status"]) == 30
    assert all(r["code"] != "bcc" for r in d["band_status"])

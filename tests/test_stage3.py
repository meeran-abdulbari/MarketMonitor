"""Stage 3 tests — dashboard data layer (no Streamlit runtime needed).

The app itself is verified by a headless smoke run (see STAGE3_REPORT.md):
`streamlit run app.py` serves HTTP 200 on all pages.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from market_monitor import dashboard_data as dd
from market_monitor.calcs import sma_workbook, sma_workbook_series

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "market_monitor.db"


@pytest.fixture(scope="module")
def obs():
    conn = dd.connect(DB)
    o = dd.observations(conn)
    conn.close()
    return o


def test_observations_shape(obs):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    today = datetime.now(ZoneInfo("America/New_York")).date()
    assert obs.shape[1] == 58  # 43 workbook/live-sheet + 4 ESBD (wsj-diary) + $NAHL + $BPNYA + 5 McC + 4 SUMM backfill (nyse_advances, nyse_declines, mcc_summ, mcc_summ_prior) (VIX lives in vix_history, not the pivot)
    assert obs.shape[0] >= 482  # 481 workbook days + live-sheet partial rows
    # Latest date with data: never the future, at least Nov 16 (last verified).
    assert pd.Timestamp("2026-11-16") <= dd.latest_date(obs) <= pd.Timestamp(today)


def test_band_status_full_row_nov13(obs):
    # 2026-11-13 is now a FULL row: the live sheet completed it after the
    # .xlsx export (fills, source='live-sheet') — Fear & Greed 39, T2108
    # 46.94, $USHL -680, $NCFD 33.46. No reading only for CPC (discontinued
    # in 2026) and Bull-Bear / Bull-Bear Ratio (blank in 2026).
    bands = dd.band_status(obs, pd.Timestamp("2026-11-13"))
    assert len(bands) == 30  # 27 banded + AAII spread, Bull-Bear, CPC (unbanded)
    assert (bands["band"] == "No reading").sum() == 3
    by_code = bands.set_index("indicator")
    assert by_code.at["fear_greed", "value"] == pytest.approx(39.0)
    assert by_code.at["fear_greed", "band"] == "Fear"
    assert by_code.at["t2108", "value"] == pytest.approx(46.94)
    assert by_code.at["t2108", "band"] == "Neutral"
    assert by_code.at["ushl", "value"] == pytest.approx(-680.0)
    assert by_code.at["ushl", "band"] == "Neutral"
    assert by_code.at["ncfd", "value"] == pytest.approx(33.46)
    assert by_code.at["ncfd", "band"] == "Neutral"
    assert by_code.at["naaim", "band"] == "High"
    assert by_code.at["naaim", "value"] == pytest.approx(72.9)
    # $NDFD on 2026-11-13 is the live-sheet correction (80.19 -> 49.5):
    # 49.5 sits in the breadth family's unbanded middle, so Neutral.
    assert by_code.at["ndfd", "value"] == pytest.approx(49.5)
    assert by_code.at["ndfd", "band"] == "Neutral"
    # AAII spread has a value but the workbook has no CF rule for it.
    assert by_code.at["aaii_spread", "value"] == pytest.approx(-20.6)
    assert by_code.at["aaii_spread", "band"] == "No band in workbook"
    # A missing reading is not "Neutral".
    assert "Neutral" not in bands[bands["value"].isna()]["band"].values


def test_band_status_partial_nov16(obs):
    # 2026-11-16 was a partial live-sheet row when first imported and has
    # been revised since ($NCFD 26.35 -> 24.14, $R2FD 24.23 -> 21.83, and
    # the row filled out further), so values are NOT pinned: every band
    # must agree with classify_band for the stored value, and a missing
    # reading must be "No reading", never "Neutral". Same check for the
    # current partial day, 2026-11-17.
    from market_monitor.calcs import classify_band
    from market_monitor.dashboard_data import load_bands

    bands, indicator_bands = load_bands()
    for date in ("2026-11-16", "2026-11-17"):
        b = dd.band_status(obs, pd.Timestamp(date))
        assert len(b) == 30
        for _, r in b.iterrows():
            if pd.isna(r["value"]):
                assert r["band"] == "No reading"
            elif r["indicator"] in ("aaii_spread", "bull_bear", "cpc"):
                assert r["band"] == "No band in workbook"
            else:
                band = classify_band(float(r["value"]),
                                     bands[indicator_bands[r["indicator"]]])
                assert r["band"] == (band["label"] if band else "Neutral")
    by_code = dd.band_status(obs, pd.Timestamp("2026-11-16")).set_index("indicator")
    assert by_code.at["naaim", "value"] == pytest.approx(72.9)
    assert by_code.at["naaim", "band"] == "High"


def test_band_status_full_day(obs):
    # 2026-11-12 is a full row: Fear & Greed 40 is the top of the "Fear" band
    # (25.1-40, inclusive); $USHL -468 and T2108 46.8 are in unbanded gaps.
    bands = dd.band_status(obs, pd.Timestamp("2026-11-12"))
    by_code = bands.set_index("indicator")
    assert by_code.at["fear_greed", "value"] == pytest.approx(40.0)
    assert by_code.at["fear_greed", "band"] == "Fear"
    assert by_code.at["ushl", "value"] == pytest.approx(-469.0)
    # (live-sheet correction: workbook cached -468, live sheet says -469)
    assert by_code.at["ushl", "band"] == "Neutral"
    assert by_code.at["t2108", "value"] == pytest.approx(46.8)
    assert by_code.at["t2108", "band"] == "Neutral"
    # 2025-12-22: Fear & Greed 57 sits in the genuinely unbanded 40-65 gap.
    bands2 = dd.band_status(obs, pd.Timestamp("2025-12-22"))
    assert bands2.set_index("indicator").at["fear_greed", "band"] == "Neutral"


def test_sma_workbook_series_matches_point_formula(obs):
    conn = dd.connect(DB)
    closes = dd.yf_closes(conn)["qqq_close"].dropna()
    conn.close()
    series = sma_workbook_series(closes, 50)
    # Series value at a date uses that date as its own as-of. Pinned at the
    # Nov 13 close (the workbook snapshot's last day); the last value is
    # checked against the point formula instead of a hardcoded number, so a
    # refresh that adds closes cannot break this test.
    assert series.loc["2026-11-13"] == pytest.approx(717.01, abs=0.01)
    assert series.iloc[-1] == pytest.approx(
        sma_workbook(closes, closes.index[-1], 50), abs=1e-9)
    # ...while the workbook snapshot used TODAY()=2026-11-15 as as-of.
    assert sma_workbook(closes, pd.Timestamp("2026-11-15"), 50) == pytest.approx(
        715.53, abs=0.01)


def test_ma_frame_and_status(obs):
    conn = dd.connect(DB)
    ma = dd.ma_frame(conn, "QQQ")
    closes = dd.yf_closes(conn)["qqq_close"].dropna()
    conn.close()
    # Last close is whatever yfinance has latest — never hardcoded, so the
    # test survives the next refresh.
    assert ma["close"].iloc[-1] == pytest.approx(closes.iloc[-1], abs=0.01)
    # EMA50 on 2026-11-13 is pinned (Stage 2 value); the status rows must
    # agree with the sign of (average - close) on the last day.
    assert ma.loc["2026-11-13", "ema50"] == pytest.approx(708.07, abs=0.05)
    status = dd.ma_status(ma)
    assert set(status["average"]) == {"SMA 50", "SMA 20", "SMA 10",
                                      "EMA 50", "EMA 20", "EMA 8"}
    close = ma["close"].iloc[-1]
    for _, r in status.iterrows():
        assert r["vs_price"] == ("below" if r["value"] > close else "above")
        # distance_pct = (close/value - 1)*100: negative when price is below
        # the average.
        assert (r["distance_pct"] < 0) == (close < r["value"])


def test_extremes_and_notes():
    conn = dd.connect(DB)
    extr = dd.extremes(conn)
    assert len(extr) == 19
    row = extr.set_index("indicator").loc["ndfi"]
    assert row["min_value"] == pytest.approx(2.94)
    assert row["max_value"] == pytest.approx(93.0)
    assert dd.notes(conn, "events").shape[0] >= 369  # 368 workbook + Nov 16 live
    # Thinking notes accumulate: 43 workbook rows plus live-sheet
    # Thinking notes as they arrive (44 after the Nov 23 fill).
    assert dd.notes(conn, "thinking").shape[0] >= 43
    assert len(dd.tqqq_log(conn)) == 263
    conn.close()


def test_staleness(obs):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    today = datetime.now(ZoneInfo("America/New_York")).date()
    s = dd.staleness(obs)
    assert pd.Timestamp("2026-11-16") <= s["last_data_date"] <= pd.Timestamp(today)
    assert s["discontinued"]["bull_bear"] == pd.Timestamp("2025-11-05")
    assert s["discontinued"]["cpc"] == pd.Timestamp("2025-11-20")
    # calendar_days_old counts ET days, not UTC days: the VM runs on
    # UTC, so a UTC count flips 0 -> 1 at 19:00 ET and the export
    # content hash moves on a quiet night (2026-11-24), forcing a
    # needless rebuild by the 10pm run.
    assert s["calendar_days_old"] == (
        today - s["last_data_date"].date()).days


def test_store_prices_skips_vix_on_non_trading_days(tmp_path):
    # Regression: Yahoo prints ^VIX bars on equity holidays
    # (Thanksgiving 2026-11-26) when QQQ did not trade. A ^VIX row
    # stored for such a day made the export's prices block show a
    # VIX from a day the market was closed (26.80 on Nov 26) while
    # the VIX card correctly showed Nov 25 (28.29). store_prices
    # now stores a ^VIX close only on a date where QQQ has a close
    # in the same frame — the same QQQ-traded guard the VIX nightly
    # updater already applies.
    from market_monitor import prices as pr, store

    db = tmp_path / "prices_vix.db"
    conn = store.connect(db)
    idx = pd.to_datetime(["2026-11-25", "2026-11-26"])
    closes = pd.DataFrame(
        {"qqq_close": [633.93, float("nan")],
         "vix_close": [28.29, 26.80]}, index=idx)
    n = pr.store_prices(conn, closes)
    assert n == 2
    rows = conn.execute(
        "SELECT date, close FROM prices WHERE ticker='^VIX'"
        " ORDER BY date").fetchall()
    assert rows == [("2026-11-25", 28.29)]
    conn.close()


def test_static_export_matches_db(obs):
    """scripts/build_static.py export: precomputed values the hosted page
    embeds verbatim — spot-check against the verified DB numbers. Dates and
    prices are derived from the DB, never hardcoded, so the test survives
    the next refresh; the pinned values are the Nov 13 snapshot checks."""
    import json
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_static

    out = build_static.main()
    d = json.loads(out.read_text())
    # Strict JSON: the export must contain no bare NaN/Infinity tokens.
    # Python's json.dumps emits them by default for missing floats, and the
    # artifact page's JSON.parse then throws on load and renders nothing
    # (Nov 17: 255 NaN tokens blanked the whole dashboard). parse_constant
    # raises on any non-standard constant, so this fails loudly instead.
    def _reject_const(c):
        raise ValueError(f"non-standard JSON constant in export: {c}")
    json.loads(out.read_text(), parse_constant=_reject_const)
    assert "NaN" not in out.read_text()
    assert "Infinity" not in out.read_text()
    conn = dd.connect(DB)
    closes = dd.yf_closes(conn)
    conn.close()
    assert d["meta"]["as_of"] == str(dd.latest_date(obs).date())
    assert d["meta"]["trading_days"] == len(obs)
    assert d["meta"]["prices_as_of"] == str(closes.dropna(how="all").index.max().date())
    q = closes["qqq_close"].dropna()
    assert d["prices"]["QQQ"]["value"] == pytest.approx(q.iloc[-1], abs=0.01)
    assert d["prices"]["QQQ"]["date"] == str(q.index[-1].date())
    assert d["prices"]["QQQ"]["pct"] == pytest.approx(
        float(q.iloc[-1] / q.iloc[-2] - 1) * 100, abs=0.01)
    sent = {s["code"]: s for s in d["sentiment"]}
    # Sentiment shows the latest day, whose readings move as a new week
    # lands (NAAIM 72.9 -> 51.2 on Nov 19) and as the user completes the
    # row — derive from the DB, never pin. The value is the reading ON
    # the global latest date: on a partial day (Nov 20 has NAAIM but
    # no Fear & Greed yet) that is "No reading" (None), not the
    # previous day's value carried forward.
    from market_monitor.calcs import classify_band
    from market_monitor.dashboard_data import load_bands
    latest = dd.latest_date(obs)
    bands, _ = load_bands()
    for code in ("naaim", "fear_greed"):
        v = obs.loc[latest, code]
        if pd.isna(v):
            assert sent[code]["value"] is None
            assert sent[code]["band"] == "No reading"
        else:
            assert sent[code]["value"] == pytest.approx(float(v))
            band = classify_band(float(v), bands[code])
            assert sent[code]["band"] == (band["label"] if band else "Neutral")
    assert len(d["band_status"]) == 30
    assert len(d["extremes"]) == 19
    assert len(d["history"]) == len(obs)
    # Live-sheet corrections baked in, not the stale export values.
    assert d["history"]["2026-11-13"]["ndfd"] == pytest.approx(49.5)
    assert d["history"]["2026-11-12"]["ushl"] == pytest.approx(-469.0)
    # Live-sheet fills baked in: Nov 13 row completed, Nov 16 partial row.
    # Nov 13 is settled history (pinned); Nov 16/17 values are still
    # revised as the user completes the rows (derived from the DB).
    assert d["history"]["2026-11-13"]["fear_greed"] == pytest.approx(39.0)
    assert d["history"]["2026-11-13"]["ushl"] == pytest.approx(-680.0)
    assert d["history"]["2026-11-16"]["ncfd"] == pytest.approx(
        float(obs.loc["2026-11-16", "ncfd"]))
    assert d["history"]["2026-11-16"]["r2fd"] == pytest.approx(
        float(obs.loc["2026-11-16", "r2fd"]))
    # Workbook vs recomputed: SMA exact, EMA within $1.48.
    wb = {r["average"]: r for r in d["ma"]["QQQ"]["workbook_vs_recomputed"]}
    assert wb["SMA 50"]["diff"] == pytest.approx(0.0, abs=0.01)
    assert wb["EMA 20"]["diff"] == pytest.approx(-1.48, abs=0.01)

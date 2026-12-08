"""Equal-weight participation readout tests.

QQQE/QQQ and RSP/SPY from unadjusted yfinance closes stored in the
prices table (QQQE/RSP stored from 2024-09-01, plus a QQQ/SPY seed
for Sep–Nov 2024 under source='yfinance-early', so the 99-day window
covers Feb 19, 2025 — the standard Dec 2024 start holds only 53
sessions before that date, which would understate the 99-day high).
Display ONLY — the replay in docs/EQUAL_WEIGHT_SUMM_PLAN.md proved no
rule on these ratios works as a top signal, so there is no fire rule,
no band, no score here.

Pinned values are from the plan (recomputed from the 5y yfinance
pull, 1,255 sessions): Oct 6, 2026 QQQE/QQQ 0.1619 (-7.25% vs 99d
high, -3.41% vs 50d MA), RSP/SPY 0.2725 (-7.85%, -3.71%);
Feb 19, 2025 0.1811 (-3.43%, +1.56%), 0.2983 (-4.82%, -0.48%);
Nov 20, 2026 0.1732 (-0.75%, +4.45%), 0.3007 (at 99d high, +6.37%).

Test-durability rule (see daily_pipeline_test_maintenance): settled
days are pinned exactly against series sliced to each date, so later
days never move them; the latest day is derived from the DB, never
hardcoded as a calendar date.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from market_monitor import dashboard_data as dd
from market_monitor.calcs import (pct_below_99d_high, pct_vs_50d_ma,
                                  ratio_series)

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "market_monitor.db"

# date, qqq value, qqq % below 99d high, qqq % vs 50d MA,
#      rsp value, rsp % below 99d high, rsp % vs 50d MA
PINNED = [
    ("2025-02-19", 0.1811, -3.43, 1.56, 0.2983, -4.82, -0.48),
    ("2026-10-06", 0.1619, -7.25, -3.41, 0.2725, -7.85, -3.71),
    ("2026-11-20", 0.1732, -0.75, 4.45, 0.3007, 0.00, 6.37),
]


@pytest.fixture(scope="module")
def closes():
    conn = dd.connect(DB)
    c = dd.yf_closes(conn)
    conn.close()
    return c


@pytest.fixture(scope="module")
def pcloses():
    # Participation closes: standard yfinance rows PLUS the
    # pre-Dec-2024 QQQ/SPY seed (source='yfinance-early') — the seed
    # is what covers the 99-day window before Feb 19, 2025.
    conn = dd.connect(DB)
    c = dd.participation_closes(conn)
    conn.close()
    return c


def test_prices_hold_qqqe_rsp(closes):
    # QQQE/RSP stored from Yahoo (source='yfinance') starting
    # 2024-09-01 — the earlier start the 99-day window needs before
    # the Feb 19, 2025 pin. No workbook rows exist for either.
    assert "qqqe_close" in closes.columns
    assert "rsp_close" in closes.columns
    for col in ("qqqe_close", "rsp_close"):
        s = closes[col].dropna()
        assert s.index.min() == pd.Timestamp("2024-09-03")
        assert s.index.max() >= pd.Timestamp("2026-11-20")
        assert len(s) >= 558
    conn = dd.connect(DB)
    n = conn.execute(
        "SELECT COUNT(*) FROM prices WHERE ticker IN ('QQQE','RSP') "
        "AND source='yfinance'").fetchone()[0]
    n_wb = conn.execute(
        "SELECT COUNT(*) FROM prices WHERE ticker IN ('QQQE','RSP') "
        "AND source='workbook'").fetchone()[0]
    # Participation seed: QQQ/SPY Sep-Nov 2024 under a separate
    # source, so the standard yfinance series (and the Top Gauge
    # replay researched on it) does not move. Exactly 63 sessions
    # each, 2024-09-03..2024-11-29, no overlap with source='yfinance'.
    n_seed = conn.execute(
        "SELECT COUNT(*) FROM prices WHERE ticker IN ('QQQ','SPY') "
        "AND source='yfinance-early'").fetchone()[0]
    seed_range = conn.execute(
        "SELECT MIN(date), MAX(date) FROM prices "
        "WHERE source='yfinance-early'").fetchone()
    n_overlap = conn.execute(
        "SELECT COUNT(*) FROM prices WHERE ticker IN ('QQQ','SPY') "
        "AND source='yfinance' AND date < '2024-12-02'").fetchone()[0]
    conn.close()
    assert n >= 2 * 558
    assert n_wb == 0
    assert n_seed == 2 * 63
    assert seed_range == ("2024-09-03", "2024-11-29")
    assert n_overlap == 0


def test_ratio_series():
    num = pd.Series([10.0, 20.0, 30.0],
                    index=pd.bdate_range("2026-01-05", periods=3))
    den = pd.Series([2.0, 4.0, 5.0],
                    index=pd.bdate_range("2026-01-05", periods=3))
    r = ratio_series(num, den)
    assert r.tolist() == pytest.approx([5.0, 5.0, 6.0])
    # A missing close on either side stays NaN — never carried.
    den2 = pd.Series([2.0, float("nan"), 5.0],
                     index=pd.bdate_range("2026-01-05", periods=3))
    r2 = ratio_series(num, den2)
    assert pd.isna(r2.iloc[1]) and r2.iloc[0] == pytest.approx(5.0)
    # Misaligned dates align on the index, not positionally.
    den3 = pd.Series([4.0], index=[pd.Timestamp("2026-01-06")])
    r3 = ratio_series(num, den3)
    assert len(r3.dropna()) == 1
    assert r3.loc["2026-01-06"] == pytest.approx(5.0)
    assert ratio_series(pd.Series(dtype=float),
                        pd.Series(dtype=float)).empty


def test_pct_below_99d_high():
    # Rising ratio 1..150: the last value IS the 99-day high -> 0.00%;
    # every earlier day is below its own 99-day high; the first 98
    # days are NaN (a full window is required, never partial).
    rising = pd.Series(range(1, 151), dtype=float)
    pct = pct_below_99d_high(rising)
    assert pct.iloc[:98].isna().all()
    assert pct.iloc[98:].eq(0.0).all()
    # A ratio that fell: 100 after a 150 high -> -33.33%.
    fell = pd.Series([100.0] * 99 + [150.0] + [100.0])
    assert pct_below_99d_high(fell).iloc[-1] == pytest.approx(
        (100 / 150 - 1) * 100, abs=1e-9)
    # Flat ratio -> 0.00% once the window is full.
    assert pct_below_99d_high(pd.Series([5.0] * 200)).iloc[-1] == pytest.approx(0.0)
    # Fewer than 99 values -> all NaN.
    assert pct_below_99d_high(pd.Series(range(1, 99))).isna().all()
    assert pct_below_99d_high(pd.Series(dtype=float)).empty


def test_pct_vs_50d_ma():
    # Flat ratio -> 0.00% once the window is full; first 49 days NaN.
    flat = pd.Series([5.0] * 200)
    pct = pct_vs_50d_ma(flat)
    assert pct.iloc[:49].isna().all()
    assert pct.iloc[-1] == pytest.approx(0.0, abs=1e-9)
    # Ratio 10% above its 50-day mean (49 days at 100, today at 150:
    # mean 101, 150/101-1 = +48.51%).
    jump = pd.Series([100.0] * 49 + [150.0])
    assert pct_vs_50d_ma(jump).iloc[-1] == pytest.approx(
        (150 / 101 - 1) * 100, abs=1e-9)
    # Fewer than 50 values -> all NaN.
    assert pct_vs_50d_ma(pd.Series(range(1, 50))).isna().all()
    assert pct_vs_50d_ma(pd.Series(dtype=float)).empty


def test_participation_pinned(pcloses):
    # Settled values from the plan, sliced to each date so later days
    # never move them. The Feb 19, 2025 pin is the one that needs the
    # Sep 2024 start + seed: with only the standard Dec 2024 start
    # the 99-day high would read -2.14% / -3.79% (53 sessions), not
    # -3.43% / -4.82%.
    for (date, qv, qh, qm, rv, rh, rm) in PINNED:
        cutoff = pd.Timestamp(date)
        late = dd.participation_latest(
            pcloses["qqqe_close"].loc[:cutoff],
            pcloses["qqq_close"].loc[:cutoff],
            pcloses["rsp_close"].loc[:cutoff],
            pcloses["spy_close"].loc[:cutoff])
        assert late["date"] == cutoff
        assert late["qqq"]["value"] == pytest.approx(qv, abs=0.0001)
        assert late["qqq"]["pct_below_99d_high"] == pytest.approx(
            qh, abs=0.01)
        assert late["qqq"]["pct_vs_50d_ma"] == pytest.approx(qm, abs=0.01)
        assert late["rsp"]["value"] == pytest.approx(rv, abs=0.0001)
        assert late["rsp"]["pct_below_99d_high"] == pytest.approx(
            rh, abs=0.01)
        assert late["rsp"]["pct_vs_50d_ma"] == pytest.approx(rm, abs=0.01)
        assert late["building_history"] is False


def test_participation_latest_from_db(pcloses):
    # Moving target: the newest close moves every evening, so the
    # latest reading is checked against the stored series, never
    # pinned to a calendar date.
    late = dd.participation_latest(pcloses["qqqe_close"],
                                   pcloses["qqq_close"],
                                   pcloses["rsp_close"],
                                   pcloses["spy_close"])
    hist = dd.participation_history(pcloses["qqqe_close"],
                                    pcloses["qqq_close"],
                                    pcloses["rsp_close"],
                                    pcloses["spy_close"])
    assert late["date"] == hist.index[-1]
    assert late["building_history"] is False
    last = hist.iloc[-1]
    assert late["qqq"]["value"] == pytest.approx(float(last["qqq"]),
                                                 abs=0.0001)
    assert late["qqq"]["pct_below_99d_high"] == pytest.approx(
        float(last["qqq_pct_below_99d_high"]), abs=0.01)
    assert late["qqq"]["pct_vs_50d_ma"] == pytest.approx(
        float(last["qqq_pct_vs_50d_ma"]), abs=0.01)
    assert late["rsp"]["value"] == pytest.approx(float(last["rsp"]),
                                                 abs=0.0001)
    assert late["rsp"]["pct_below_99d_high"] == pytest.approx(
        float(last["rsp_pct_below_99d_high"]), abs=0.01)
    assert late["rsp"]["pct_vs_50d_ma"] == pytest.approx(
        float(last["rsp_pct_vs_50d_ma"]), abs=0.01)
    # History starts when the 99-day window first fills: the first
    # computable row is the 99th session from 2024-09-03 (2025-01-24).
    first = hist["qqq_pct_below_99d_high"].dropna().index[0]
    assert first == pd.Timestamp("2025-01-24")
    assert len(hist) >= 558
    # Ratio values exist from the first stored day; only the pct
    # readouts wait for their windows.
    assert hist["qqq"].dropna().index[0] == pd.Timestamp("2024-09-03")


def test_participation_no_rows():
    empty = pd.Series(dtype=float)
    late = dd.participation_latest(empty, empty, empty, empty)
    assert late["date"] is None
    assert late["qqq"] == {"value": None, "pct_below_99d_high": None,
                           "pct_vs_50d_ma": None}
    assert late["rsp"] == {"value": None, "pct_below_99d_high": None,
                           "pct_vs_50d_ma": None}
    assert late["building_history"] is True
    assert dd.participation_history(empty, empty, empty, empty).empty


def test_participation_building_history(pcloses):
    # Only 50 QQQE sessions: values exist but the 99-day high is not
    # computable yet — pct fields None, building True.
    qqqe = pcloses["qqqe_close"].dropna().iloc[:50]
    qqq = pcloses["qqq_close"].dropna().iloc[:50]
    rsp = pcloses["rsp_close"].dropna().iloc[:50]
    spy = pcloses["spy_close"].dropna().iloc[:50]
    late = dd.participation_latest(qqqe, qqq, rsp, spy)
    assert late["building_history"] is True
    assert late["qqq"]["value"] is not None
    assert late["qqq"]["pct_below_99d_high"] is None
    assert late["qqq"]["pct_vs_50d_ma"] is not None
    assert late["rsp"]["pct_below_99d_high"] is None


def test_static_export_participation(pcloses):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_static

    out = build_static.main()
    d = json.loads(out.read_text())
    part = d["top"]["participation"]
    # Latest block matches the data layer's own replay, never pinned.
    late = dd.participation_latest(pcloses["qqqe_close"],
                                   pcloses["qqq_close"],
                                   pcloses["rsp_close"],
                                   pcloses["spy_close"])
    assert part["latest"]["date"] == str(late["date"].date())
    assert part["latest"]["qqq"]["value"] == pytest.approx(
        late["qqq"]["value"], abs=0.0001)
    assert part["latest"]["qqq"]["pct_below_99d_high"] == pytest.approx(
        late["qqq"]["pct_below_99d_high"], abs=0.01)
    assert part["latest"]["qqq"]["pct_vs_50d_ma"] == pytest.approx(
        late["qqq"]["pct_vs_50d_ma"], abs=0.01)
    assert part["latest"]["rsp"]["value"] == pytest.approx(
        late["rsp"]["value"], abs=0.0001)
    assert part["latest"]["rsp"]["pct_below_99d_high"] == pytest.approx(
        late["rsp"]["pct_below_99d_high"], abs=0.01)
    assert part["latest"]["rsp"]["pct_vs_50d_ma"] == pytest.approx(
        late["rsp"]["pct_vs_50d_ma"], abs=0.01)
    assert part["latest"]["building_history"] == late["building_history"]
    # History matches the replay row for row, and carries the pinned
    # dates exactly.
    hist = dd.participation_history(pcloses["qqqe_close"],
                                    pcloses["qqq_close"],
                                    pcloses["rsp_close"],
                                    pcloses["spy_close"])
    assert [r["date"] for r in part["history"]] == [
        str(ddate.date()) for ddate in hist.index]
    by_date = {r["date"]: r for r in part["history"]}
    for (date, qv, qh, qm, rv, rh, rm) in PINNED:
        row = by_date[date]
        assert row["qqq"] == pytest.approx(qv, abs=0.0001)
        assert row["qqq_pct_below_99d_high"] == pytest.approx(qh, abs=0.01)
        assert row["qqq_pct_vs_50d_ma"] == pytest.approx(qm, abs=0.01)
        assert row["rsp"] == pytest.approx(rv, abs=0.0001)
        assert row["rsp_pct_below_99d_high"] == pytest.approx(rh, abs=0.01)
        assert row["rsp_pct_vs_50d_ma"] == pytest.approx(rm, abs=0.01)
    # Participation is a readout, not a workbook indicator: never in
    # band_status, and the rest of the `top` block is untouched.
    assert len(d["band_status"]) == 30
    assert all(r["code"] != "participation" for r in d["band_status"])
    assert d["top"]["latest"]["firing"] is False
    # The export is strict JSON: no NaN/Infinity tokens anywhere.
    raw = out.read_text()
    assert "NaN" not in raw and "Infinity" not in raw

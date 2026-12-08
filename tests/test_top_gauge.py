"""Top Gauge tests — market-top gauge (evidence-first selection).

Primary: QQQ new 99-day closing high AND $USHL < 0 on the same day.
Confirming leg: the same rule on SPY. Secondary readout: SPY new
99-day high AND $SPXA50R < 50. Full replay + evidence:
docs/TOP_GAUGE_RESEARCH.md. Settled fires (sliced to 2026-11-20):
QQQ Sep 22, Oct 2, Oct 5, Oct 6, 2026; SPY Oct 6, 2026; secondary
Oct 28-29, 2025, May 11, 13-14, Oct 6, 2026.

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
from market_monitor.calcs import forward_drawdown, is_new_high

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "market_monitor.db"


@pytest.fixture(scope="module")
def obs():
    conn = dd.connect(DB)
    o = dd.observations(conn)
    conn.close()
    return o


@pytest.fixture(scope="module")
def closes():
    conn = dd.connect(DB)
    c = dd.yf_closes(conn)
    conn.close()
    return c


def test_is_new_high():
    # Rising closes 1..150: the last close (150) beats the prior-99
    # max (149) -> True; every earlier day is a new high too, the
    # first 99 days are False (no 99 prior sessions).
    rising = pd.Series(range(1, 151))
    flags = is_new_high(rising)
    assert bool(flags.iloc[-1]) is True
    assert flags.iloc[:99].sum() == 0
    assert flags.iloc[99:].sum() == 51
    # Flat closes -> never strictly above -> False everywhere.
    assert not is_new_high(pd.Series([100.0] * 200)).any()
    # A close equal to the prior-99 max is not a new high.
    flat_then_equal = pd.Series([100.0] * 100 + [100.0])
    assert bool(is_new_high(flat_then_equal).iloc[-1]) is False
    # One tick above the prior-99 max is a new high.
    flat_then_up = pd.Series([100.0] * 100 + [100.01])
    assert bool(is_new_high(flat_then_up).iloc[-1]) is True
    # Fewer than 100 closes -> nothing is computable.
    assert not is_new_high(pd.Series(range(1, 100))).any()
    assert is_new_high(pd.Series(dtype=float)).empty
    # A NaN close never counts as a new high.
    with_nan = pd.Series([100.0] * 100 + [float("nan")] + [101.0])
    assert bool(is_new_high(with_nan).iloc[-2]) is False


def test_forward_drawdown():
    idx = pd.bdate_range("2026-01-05", periods=40)
    closes = pd.Series([100.0] * 20 + [90.0] + [95.0] * 19, index=idx)
    # From day 0: min over the next 20 sessions is 90 -> -10%.
    assert forward_drawdown(closes, idx[0]) == pytest.approx(-0.10)
    # From day 19: the next 20 sessions run to the end of the series
    # (20 sessions: idx[20..39]) -> min 90 -> -10%.
    assert forward_drawdown(closes, idx[19]) == pytest.approx(-0.10)
    # From day 20: only 19 forward sessions exist -> None.
    assert forward_drawdown(closes, idx[20]) is None
    # A date not in the series -> None.
    assert forward_drawdown(closes, pd.Timestamp("2025-01-01")) is None
    # Rising closes: min forward close is above the start, so the
    # "drawdown" is positive (+100% from close 1 to min forward 2).
    rising = pd.Series(range(1, 41), index=idx, dtype=float)
    assert forward_drawdown(rising, idx[0]) == pytest.approx(1.0)


def test_top_gauge_history_settled(closes, obs):
    # Settled history: slice both series to 2026-11-20 so later days
    # never move this test. Exactly 4 QQQ fires — Sep 22, Oct 2,
    # Oct 5, Oct 6, 2026 — with the closes, $USHL values and
    # 20-session drawdowns from docs/TOP_GAUGE_RESEARCH.md.
    cutoff = pd.Timestamp("2026-11-20")
    hist = dd.top_gauge_history(closes["qqq_close"].loc[:cutoff],
                                obs.loc[:cutoff])
    assert len(hist) == 4
    assert hist.index.tolist() == [pd.Timestamp(d) for d in
                                   ("2026-09-22", "2026-10-02",
                                    "2026-10-05", "2026-10-06")]
    assert hist["close"].tolist() == pytest.approx(
        [747.46, 749.58, 756.20, 759.66], abs=0.01)
    assert hist["ushl"].tolist() == [-150.0, -266.0, -393.0, -107.0]
    assert hist["drawdown_20"].tolist() == pytest.approx(
        [-0.0504, -0.0788, -0.0993, -0.1034], abs=0.001)


def test_top_gauge_spy_history_settled(closes, obs):
    # SPY confirming leg: exactly 1 fire, on the peak day itself.
    cutoff = pd.Timestamp("2026-11-20")
    hist = dd.top_gauge_spy_history(closes["spy_close"].loc[:cutoff],
                                    obs.loc[:cutoff])
    assert len(hist) == 1
    assert hist.index.tolist() == [pd.Timestamp("2026-10-06")]
    assert hist["close"].tolist() == pytest.approx([779.09], abs=0.01)
    assert hist["ushl"].tolist() == [-107.0]
    assert hist["drawdown_20"].tolist() == pytest.approx([-0.0346],
                                                         abs=0.001)


def test_top_gauge_secondary_history_settled(closes, obs):
    # Secondary readout (SPY new high & $SPXA50R < 50): 6 fires —
    # Oct 28-29, 2025 (the pullback), May 11, 13-14, 2026 (clean
    # false positives), Oct 6, 2026 (the top).
    cutoff = pd.Timestamp("2026-11-20")
    hist = dd.top_gauge_secondary_history(closes["spy_close"].loc[:cutoff],
                                          obs.loc[:cutoff])
    assert len(hist) == 6
    assert hist.index.tolist() == [pd.Timestamp(d) for d in
                                   ("2025-10-28", "2025-10-29",
                                    "2026-05-11", "2026-05-13",
                                    "2026-05-14", "2026-10-06")]
    assert hist["spxa50r"].tolist() == [47.8, 41.8, 49.0, 45.6, 47.0,
                                        30.8]
    assert hist["close"].tolist() == pytest.approx(
        [687.06, 687.39, 739.30, 742.31, 748.17, 779.09], abs=0.01)


def test_top_gauge_latest_from_db(closes, obs):
    # Moving target: the newest close moves every evening, so the
    # latest reading is checked against the history derived from the
    # same stored series, never pinned to a calendar date.
    qqq = closes["qqq_close"]
    spy = closes["spy_close"]
    late = dd.top_gauge_latest(qqq, spy, obs)
    hist = dd.top_gauge_history(qqq, obs)
    q = qqq.dropna().sort_index()
    assert late["date"] == q.index[-1]
    assert late["firing"] == (late["date"] in hist.index)
    assert late["days_since_last_fire"] == (
        len(q) - 1 - q.index.get_loc(hist.index[-1]))
    assert late["qqq_close"] == pytest.approx(float(q.iloc[-1]), abs=0.01)
    # $USHL may lag the latest close on partial days (breadth is
    # transcribed later) — the gauge reports None then, never the
    # last value carried forward.
    ushl_on_day = obs["ushl"].reindex([late["date"]]).iloc[0]
    if pd.isna(ushl_on_day):
        assert late["ushl"] is None
    else:
        assert late["ushl"] == pytest.approx(
            float(ushl_on_day), abs=0.01)
    assert late["n_fires"] == len(hist)
    assert late["building_history"] is False
    # SPY confirming leg + secondary readout agree with their own
    # histories, derived from the same stored series.
    spy_hist = dd.top_gauge_spy_history(spy, obs)
    assert late["spy_firing"] == (late["date"] in spy_hist.index)
    assert late["spy_close"] == pytest.approx(
        float(spy.dropna().iloc[-1]), abs=0.01)
    sec_hist = dd.top_gauge_secondary_history(spy, obs)
    assert late["secondary_last_fire"] == sec_hist.index[-1]


def test_top_gauge_no_rows():
    empty_obs = pd.DataFrame(columns=["ushl", "spxa50r"])
    late = dd.top_gauge_latest(pd.Series(dtype=float),
                               pd.Series(dtype=float), empty_obs)
    assert late["date"] is None
    assert late["firing"] is False
    assert late["days_since_last_fire"] is None
    assert late["qqq_close"] is None
    assert late["ushl"] is None
    assert late["building_history"] is True
    assert dd.top_gauge_history(pd.Series(dtype=float),
                                empty_obs).empty
    assert dd.top_gauge_spy_history(pd.Series(dtype=float),
                                    empty_obs).empty
    assert dd.top_gauge_secondary_history(pd.Series(dtype=float),
                                          empty_obs).empty


def test_top_gauge_building_history(closes, obs):
    # Only 50 QQQ closes: a new 99-day high needs 99 prior sessions,
    # so the gauge cannot be evaluated yet — no fires, building.
    qqq = closes["qqq_close"].dropna().iloc[-50:]
    spy = closes["spy_close"].dropna().iloc[-50:]
    late = dd.top_gauge_latest(qqq, spy, obs)
    assert late["building_history"] is True
    assert late["n_fires"] == 0
    assert late["firing"] is False
    assert dd.top_gauge_history(qqq, obs).empty


def test_top_gauge_missing_breadth_never_carried(closes, obs):
    # A day with no $USHL reading cannot fire, even when QQQ makes a
    # new 99-day high that day: the breadth leg is false, never
    # carried forward from the prior day.
    cutoff = pd.Timestamp("2026-10-06")
    o = obs.loc[:cutoff].copy()
    o.loc[cutoff, "ushl"] = float("nan")
    hist = dd.top_gauge_history(closes["qqq_close"].loc[:cutoff], o)
    assert pd.Timestamp("2026-10-06") not in hist.index
    assert len(hist) == 3  # Sep 22, Oct 2, Oct 5 remain


def test_static_export_top(closes, obs):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_static

    out = build_static.main()
    d = json.loads(out.read_text())
    top = d["top"]
    # Latest block matches the data layer's own replay, never pinned.
    late = dd.top_gauge_latest(closes["qqq_close"],
                               closes["spy_close"], obs)
    assert top["latest"]["date"] == str(late["date"].date())
    assert top["latest"]["firing"] == late["firing"]
    assert (top["latest"]["days_since_last_fire"]
            == late["days_since_last_fire"])
    assert top["latest"]["qqq_close"] == pytest.approx(
        late["qqq_close"], abs=0.01)
    assert top["latest"]["ushl"] == late["ushl"]
    # Histories match the replay row for row.
    hist = dd.top_gauge_history(closes["qqq_close"], obs)
    assert [r["date"] for r in top["history"]] == [
        str(d.date()) for d in hist.index]
    assert [r["qqq_close"] for r in top["history"]] == [
        pytest.approx(v, abs=0.01) for v in hist["close"]]
    assert [r["ushl"] for r in top["history"]] == [
        float(v) for v in hist["ushl"]]
    spy_hist = dd.top_gauge_spy_history(closes["spy_close"], obs)
    assert [r["date"] for r in top["spy"]["history"]] == [
        str(d.date()) for d in spy_hist.index]
    assert top["spy"]["latest"]["firing"] == late["spy_firing"]
    sec_hist = dd.top_gauge_secondary_history(closes["spy_close"], obs)
    assert [r["date"] for r in top["secondary"]["history"]] == [
        str(d.date()) for d in sec_hist.index]
    assert [r["spxa50r"] for r in top["secondary"]["history"]] == [
        float(v) for v in sec_hist["spxa50r"]]
    # Top Gauge is not a workbook indicator: never in band_status.
    assert len(d["band_status"]) == 30
    assert all(r["code"] != "top" for r in d["band_status"])
    # The export is strict JSON: no NaN/Infinity tokens anywhere.
    raw = out.read_text()
    assert "NaN" not in raw and "Infinity" not in raw

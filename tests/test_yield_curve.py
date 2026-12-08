"""Yield curve (3M-10Y inversion gauge) tests — user-specified.

Spread = ^IRX (13-week Treasury bill yield) minus ^TNX (10-year
Treasury note yield), in percentage points, from unadjusted Yahoo
closes. Inversion = spread strictly above zero (a print of exactly
0.00 is not an inversion). Episodes merge inversion runs split by
at most 10 trading days. The user's rule: an inversion must have
occurred within the preceding 24 months.

Replay 1962-2026 (docs/YIELD_CURVE_PLAN.md): 24 merged episodes;
8 of 8 NBER recessions since 1969 were preceded by an inversion
(lag 5-16 months) — and so were two non-recessions (1966;
2022-2024, the longest/deepest on record, no recession so far).

Test-durability rule (see daily_pipeline_test_maintenance): settled
episodes are pinned exactly against the series sliced to each
episode's end date, so later days never move them; the latest day
is derived from the DB, never hardcoded as a calendar date.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from market_monitor import dashboard_data as dd
from market_monitor.calcs import (yield_curve_episodes,
                                  yield_curve_status, yield_spread)

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "market_monitor.db"

# All 24 merged episodes (yfinance), pinned exactly — start, end,
# span in trading days, inverted days, max spread (2dp). Reproduced
# from the stored series 2026-11-23; the research report
# (docs/YIELD_CURVE_PLAN.md) lists the same 24.
ALL_EPISODES = [
    ("1966-01-12", "1966-01-19", 6, 6, 0.05),
    ("1966-09-08", "1967-02-07", 103, 98, 0.42),
    ("1968-12-19", "1969-02-07", 35, 30, 0.16),
    ("1969-04-11", "1969-04-23", 9, 9, 0.12),
    ("1969-06-10", "1969-09-15", 67, 57, 0.45),
    ("1969-10-20", "1970-02-09", 76, 63, 0.34),
    ("1973-06-01", "1974-09-16", 322, 296, 1.87),
    ("1974-10-28", "1974-11-04", 6, 5, 0.26),
    ("1978-11-01", "1980-04-29", 370, 347, 2.98),
    ("1980-10-27", "1981-03-17", 95, 95, 3.73),
    ("1981-04-06", "1981-09-08", 108, 101, 2.95),
    ("1982-02-16", "1982-02-16", 1, 1, 0.04),
    ("1989-05-31", "1989-06-12", 9, 3, 0.07),
    ("1989-07-21", "1989-07-25", 3, 3, 0.05),
    ("2000-07-27", "2001-01-18", 121, 117, 0.76),
    ("2006-08-01", "2007-05-14", 196, 191, 0.48),
    ("2007-07-31", "2007-08-07", 6, 2, 0.04),
    ("2019-03-27", "2019-03-27", 1, 1, 0.00),
    ("2019-05-23", "2019-10-09", 97, 81, 0.47),
    ("2020-02-20", "2020-03-02", 8, 8, 0.17),
    ("2022-11-10", "2024-12-10", 523, 517, 1.70),
    ("2025-03-03", "2025-03-03", 1, 1, 0.01),
    ("2025-04-01", "2025-04-04", 4, 4, 0.17),
    ("2025-04-29", "2025-04-30", 2, 2, 0.02),
]


def _ep_tuple(e):
    return (str(e["start"].date()), str(e["end"].date()),
            e["span_days"], e["inverted_days"],
            round(e["max_spread"], 2))


@pytest.fixture(scope="module")
def closes():
    conn = dd.connect(DB)
    c = dd.yf_closes(conn)
    conn.close()
    return c


@pytest.fixture(scope="module")
def spread(closes):
    return dd.yield_curve_spread_series(closes["irx_close"],
                                         closes["tnx_close"])


def test_yield_spread_alignment():
    # Both closes present: plain difference. A day missing either
    # close stays out — never forward-filled or carried.
    idx = pd.bdate_range("2026-01-05", periods=5)
    irx = pd.Series([4.0, 4.1, 4.2, 4.3, 4.4], index=idx)
    tnx = pd.Series([5.0, 5.0, float("nan"), 5.0, 5.0], index=idx)
    out = yield_spread(irx, tnx)
    assert len(out) == 4
    assert idx[2] not in out.index
    assert out.iloc[0] == pytest.approx(-1.0)
    assert out.iloc[-1] == pytest.approx(-0.6)
    # Empty input -> empty series, never raises.
    assert yield_spread(pd.Series(dtype=float),
                        pd.Series(dtype=float)).empty


def test_yield_curve_episodes_merge_synthetic():
    # Two inversion runs split by exactly 10 non-inverted trading
    # days merge into one episode; split by 11 they stay separate.
    def _series(inverted_positions, n=40):
        idx = pd.bdate_range("2026-01-05", periods=n)
        vals = [-0.5] * n
        for p in inverted_positions:
            vals[p] = 0.25
        return pd.Series(vals, index=idx)

    # Runs at positions 5-6 and 17-18: gap = 17 - 6 - 1 = 10 -> merge.
    merged = yield_curve_episodes(_series([5, 6, 17, 18]))
    assert len(merged) == 1
    assert merged[0]["inverted_days"] == 4
    assert merged[0]["span_days"] == 14  # positions 5..18 inclusive
    # Runs at positions 5-6 and 18-19: gap = 11 -> two episodes.
    split = yield_curve_episodes(_series([5, 6, 18, 19]))
    assert len(split) == 2
    assert [e["inverted_days"] for e in split] == [2, 2]
    # A print of exactly 0.00 is NOT an inversion day.
    zero = yield_curve_episodes(_series([5, 6, 7]))
    assert len(zero) == 1
    flat = pd.Series([0.0] * 10,
                     index=pd.bdate_range("2026-01-05", periods=10))
    assert yield_curve_episodes(flat) == []
    # Empty series -> no episodes.
    assert yield_curve_episodes(pd.Series(dtype=float)) == []


def test_yield_curve_status_synthetic():
    # INVERTED NOW: latest spread above zero.
    idx = pd.bdate_range("2026-01-05", periods=30)
    now = pd.Series([-0.5] * 29 + [0.3], index=idx)
    st = yield_curve_status(now)
    assert st["status"] == "INVERTED NOW"
    assert st["inverted"] is True
    assert st["spread"] == pytest.approx(0.3)
    assert st["last_inversion_date"] == idx[-1]
    assert st["months_since_last_inversion"] == pytest.approx(0.0)
    assert st["inversion_days_in_window"] == 1
    # INVERTED WITHIN 24 MONTHS: inverted 6 months ago, not today.
    past = pd.Series([-0.5] * 30, index=idx)
    past.iloc[5] = 0.2  # ~5 months before the latest date
    st = yield_curve_status(past)
    assert st["status"] == "INVERTED WITHIN 24 MONTHS"
    assert st["inverted"] is False
    assert st["last_inversion_date"] == idx[5]
    assert st["inversion_days_in_window"] == 1
    assert st["max_spread_in_window"] == pytest.approx(0.2)
    # NO INVERSION IN 24 MONTHS: the only inversion is 30 months back.
    idx2 = pd.bdate_range("2024-01-02", periods=600)
    old = pd.Series([-0.5] * 600, index=idx2)
    old.iloc[0] = 0.4  # Jan 2024, > 24 months before the latest date
    st = yield_curve_status(old)
    assert st["status"] == "NO INVERSION IN 24 MONTHS"
    assert st["last_inversion_date"] == idx2[0]
    assert st["inversion_days_in_window"] == 0
    assert st["max_spread_in_window"] is None
    # Window boundary: an inversion day exactly 24 calendar months
    # before the latest date is IN the window; 24 months + 1 day is
    # OUT. (2024-11-20 is exactly 24 months before 2026-11-20.)
    idx3 = pd.bdate_range("2024-11-01", end="2026-11-20")
    edge_in = pd.Series([-0.5] * len(idx3), index=idx3)
    edge_in.loc[pd.Timestamp("2024-11-20")] = 0.1
    assert (yield_curve_status(edge_in)["status"]
            == "INVERTED WITHIN 24 MONTHS")
    edge_out = pd.Series([-0.5] * len(idx3), index=idx3)
    edge_out.loc[pd.Timestamp("2024-11-19")] = 0.1
    assert (yield_curve_status(edge_out)["status"]
            == "NO INVERSION IN 24 MONTHS")
    # Empty series -> NO DATA, never raises.
    st = yield_curve_status(pd.Series(dtype=float))
    assert st["status"] == "NO DATA"
    assert st["date"] is None and st["spread"] is None
    assert st["inversion_days_in_window"] == 0


def test_yield_curve_episodes_all_pinned(spread):
    # The full 24-episode table, sliced to Nov 20, 2026 (settled
    # history — later days cannot move it). Every episode exact.
    cut = spread.loc[:pd.Timestamp("2026-11-20")]
    eps = yield_curve_episodes(cut)
    assert len(eps) == 24
    assert [_ep_tuple(e) for e in eps] == ALL_EPISODES


def test_yield_curve_episodes_pinned_individual(spread):
    # Each pinned episode sliced to its own end date, so later days
    # never move these pins. Max spread + its date pinned too.
    pins = [
        ("2024-12-10", "2022-11-10", "2024-12-10", 523, 517,
         1.70, "2023-05-04"),
        ("2019-10-09", "2019-05-23", "2019-10-09", 97, 81,
         0.47, "2019-08-28"),
        ("2007-05-14", "2006-08-01", "2007-05-14", 196, 191,
         0.48, "2007-02-27"),
        ("1967-02-07", "1966-09-08", "1967-02-07", 103, 98,
         0.42, "1966-10-18"),
    ]
    for cutoff, start, end, span, inv, mx, mx_date in pins:
        eps = yield_curve_episodes(
            spread.loc[:pd.Timestamp(cutoff)])
        last = eps[-1]
        assert _ep_tuple(last) == (start, end, span, inv, mx)
        assert last["max_spread"] == pytest.approx(mx, abs=0.005)
        assert str(last["max_spread_date"].date()) == mx_date


def test_yield_curve_latest_pinned_nov20(closes):
    # Settled latest state as of Nov 20, 2026 (sliced — the series
    # through that date cannot move): spread -0.79pp, last inversion
    # Apr 30, 2025, 18.7 months ago, 20 inversion days in the
    # trailing 24 months, status INVERTED WITHIN 24 MONTHS.
    cutoff = pd.Timestamp("2026-11-20")
    irx = closes["irx_close"].loc[:cutoff]
    tnx = closes["tnx_close"].loc[:cutoff]
    late = dd.yield_curve_latest(irx, tnx)
    assert late["date"] == cutoff
    assert late["irx"] == pytest.approx(4.122, abs=0.001)
    assert late["tnx"] == pytest.approx(4.912, abs=0.001)
    assert late["spread"] == pytest.approx(-0.79, abs=0.005)
    assert late["inverted"] is False
    assert str(late["last_inversion_date"].date()) == "2025-04-30"
    assert late["months_since_last_inversion"] == pytest.approx(
        18.7, abs=0.05)
    assert late["inversion_days_in_window"] == 20
    assert late["max_spread_in_window"] == pytest.approx(
        0.195, abs=0.005)
    assert late["status"] == "INVERTED WITHIN 24 MONTHS"
    assert late["building_history"] is False
    # The Mar 27, 2019 flicker (+0.004pp stored, rounds to +0.00pp)
    # IS an inversion day under the epsilon rule — only a true 0.0
    # print is excluded.
    assert (dd.yield_curve_spread_series(irx, tnx)
            .loc["2019-03-27"] == pytest.approx(0.004, abs=0.001))


def test_yield_curve_latest_from_db(closes):
    # Moving target: the newest yield day moves every evening, so the
    # latest reading is recomputed from the stored series here,
    # never pinned to a calendar date.
    irx = closes["irx_close"]
    tnx = closes["tnx_close"]
    late = dd.yield_curve_latest(irx, tnx)
    s = dd.yield_curve_spread_series(irx, tnx)
    assert late["date"] == s.index[-1]
    assert late["irx"] == pytest.approx(float(irx.loc[s.index[-1]]),
                                        abs=0.001)
    assert late["tnx"] == pytest.approx(float(tnx.loc[s.index[-1]]),
                                        abs=0.001)
    assert late["spread"] == pytest.approx(float(s.iloc[-1]), abs=0.001)
    # Independent recomputation of the window (plain pandas, not the
    # function under test).
    inv = s[s > 1e-9]
    assert str(late["last_inversion_date"].date()) == str(inv.index[-1].date())
    window_start = s.index[-1] - pd.DateOffset(months=24)
    in_window = inv[inv.index >= window_start]
    assert late["inversion_days_in_window"] == len(in_window)
    assert late["status"] in ("INVERTED NOW",
                              "INVERTED WITHIN 24 MONTHS",
                              "NO INVERSION IN 24 MONTHS")
    assert late["building_history"] is False
    # Episodes from the DB match the data layer row for row.
    hist = dd.yield_curve_history(irx, tnx)
    eps = yield_curve_episodes(s)
    assert len(hist) == len(eps)
    assert [str(d.date()) for d in hist.index] == [
        str(e["start"].date()) for e in eps]


def test_yield_curve_no_rows():
    empty = pd.Series(dtype=float)
    late = dd.yield_curve_latest(empty, empty)
    assert late["date"] is None
    assert late["status"] == "NO DATA"
    assert late["spread"] is None
    assert late["inversion_days_in_window"] == 0
    assert late["building_history"] is True
    assert dd.yield_curve_history(empty, empty).empty
    assert dd.yield_curve_recent(empty, empty).empty
    assert dd.yield_curve_spread_series(empty, empty).empty


def test_yield_curve_recent_window(closes):
    # Trailing 10 years of daily spreads for the chart: starts at or
    # after latest - 10 years, ends at the latest spread date.
    recent = dd.yield_curve_recent(closes["irx_close"],
                                    closes["tnx_close"])
    spread = dd.yield_curve_spread_series(closes["irx_close"],
                                           closes["tnx_close"])
    assert len(recent) > 2400
    assert recent.index[-1] == spread.index[-1]
    assert recent.index[0] >= spread.index[-1] - pd.DateOffset(years=10)
    assert recent["spread"].iloc[-1] == pytest.approx(
        float(spread.iloc[-1]), abs=0.001)


def test_fred_crosscheck():
    # Bundled FRED CSVs (data/source/DTB3.csv, DGS10.csv — the
    # verification path, not the nightly source): the FRED spread
    # agrees with the Yahoo spread to < 1bp on average. Blanks in
    # the CSVs are NaN days (bond holidays) and are dropped, never
    # filled. The 2008-09-29 crisis day (0.53pp) is bounded
    # separately — it is intraday-vs-close timing, not a data error.
    fred3 = pd.read_csv(ROOT / "data" / "source" / "DTB3.csv",
                        parse_dates=["observation_date"])
    fred10 = pd.read_csv(ROOT / "data" / "source" / "DGS10.csv",
                         parse_dates=["observation_date"])
    f3 = fred3.set_index("observation_date")["DTB3"]
    f10 = fred10.set_index("observation_date")["DGS10"]
    fs = (f3 - f10).dropna()
    conn = dd.connect(DB)
    c = dd.yf_closes(conn)
    conn.close()
    ys = dd.yield_curve_spread_series(c["irx_close"], c["tnx_close"])
    common = fs.index.intersection(ys.index)
    assert len(common) > 16000
    d = (fs.loc[common] - ys.loc[common]).abs()
    assert float(d.mean()) < 0.02
    assert float(d.max()) < 0.6
    assert d.idxmax() == pd.Timestamp("2008-09-29")
    assert float(d.drop(pd.Timestamp("2008-09-29")).max()) < 0.5
    # FRED agrees on the last inversion day (Apr 30, 2025) even
    # though its Mar 27, 2019 print is exactly 0.0 (Yahoo: +0.004).
    assert str(fs[fs > 1e-9].index[-1].date()) == "2025-04-30"
    assert float(fs.loc["2019-03-27"]) == 0.0


def test_static_export_yield_curve(closes):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_static

    out = build_static.main()
    d = json.loads(out.read_text())
    yc = d["yield_curve"]
    irx, tnx = closes["irx_close"], closes["tnx_close"]
    # Latest block matches the data layer's own replay, never pinned.
    late = dd.yield_curve_latest(irx, tnx)
    assert yc["latest"]["date"] == str(late["date"].date())
    assert yc["latest"]["status"] == late["status"]
    assert yc["latest"]["irx"] == pytest.approx(late["irx"], abs=0.001)
    assert yc["latest"]["tnx"] == pytest.approx(late["tnx"], abs=0.001)
    assert yc["latest"]["spread"] == pytest.approx(
        late["spread"], abs=0.001)
    assert (yc["latest"]["last_inversion_date"]
            == str(late["last_inversion_date"].date()))
    assert yc["latest"]["inversion_days_in_window"] == (
        late["inversion_days_in_window"])
    # Episodes match the replay row for row (24 on the full series).
    hist = dd.yield_curve_history(irx, tnx)
    assert len(yc["episodes"]) == len(hist) == 24
    assert [e["start"] for e in yc["episodes"]] == [
        str(d.date()) for d in hist.index]
    assert yc["episodes"][20]["start"] == "2022-11-10"
    assert yc["episodes"][20]["end"] == "2024-12-10"
    assert yc["episodes"][20]["max_spread"] == pytest.approx(
        1.70, abs=0.005)
    assert yc["episodes"][20]["max_spread_date"] == "2023-05-04"
    # Recent (chart) window matches the data layer.
    recent = dd.yield_curve_recent(irx, tnx)
    assert len(yc["recent"]) == len(recent)
    assert yc["recent"][-1]["date"] == str(recent.index[-1].date())
    assert yc["recent"][-1]["spread"] == pytest.approx(
        float(recent["spread"].iloc[-1]), abs=0.001)
    # The yield curve is not a workbook indicator: never in band_status.
    assert len(d["band_status"]) == 30
    assert all(r["code"] != "yield_curve" for r in d["band_status"])
    # No regressions in the other blocks (by value, not sha — the
    # export's meta.generated timestamp moves on every rebuild).
    # Every latest here is a moving target (new closes and McClellan
    # reads land every evening) — recompute each from the stored
    # series, never pin it.
    conn = dd.connect(DB)
    obs = dd.observations(conn)
    pc = dd.participation_closes(conn)
    conn.close()
    part = dd.participation_latest(pc["qqqe_close"], pc["qqq_close"],
                                  pc["rsp_close"], pc["spy_close"])
    assert d["top"]["participation"]["latest"]["qqq"]["value"] == (
        pytest.approx(part["qqq"]["value"], abs=0.0001))
    assert d["top"]["participation"]["latest"]["rsp"]["value"] == (
        pytest.approx(part["rsp"]["value"], abs=0.0001))
    mcc = dd.mcc_latest(obs)
    assert d["mcc"]["latest"]["summ"] == pytest.approx(
        mcc["mcc_summ"], abs=0.001)
    assert len(d["mcc"]["summ_history"]) == len(
        obs["mcc_summ"].dropna())
    bcc = dd.bcc_latest(closes["spy_close"], obs)
    assert d["bcc"]["latest"]["bcc"] == bcc["bcc"]
    assert len(d["top"]["history"]) == 4
    assert d["hindenburg"]["latest"]["status"] == "INACTIVE"
    assert d["hindenburg"]["latest"]["fires_in_window"] == 0
    # The export is strict JSON: no NaN/Infinity tokens anywhere.
    raw = out.read_text()
    assert "NaN" not in raw and "Infinity" not in raw

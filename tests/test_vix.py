"""VIX capitulation tests (user's 20y backtest).

Source: data/source/vix_qqq_20year_analysis.csv (5,011 rows,
2006-12-19 -> 2026-11-19), imported into the vix_history table
(source='vix-backtest') — deliberately NOT the observations pivot,
whose date range is a workbook concept (2024-12-16 onward).
Definitions verified exact against the file: 10d SMA = rolling
10-day mean of closes; "21d low" = lowest CLOSE of the last 21
trading days; Ratio = VIX close / VIX3M close. Ranks are rank 1 =
highest over the stored history. Signal: low > 10d SMA (of closes,
per the user's 2026-11-20 confirmation) AND close >= SMA * 1.10
AND close < open. Episode gap 59 trading days — the unique gap
reproducing all six of the user's top-10 lists.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from market_monitor import dashboard_data as dd
from market_monitor.calcs import (VIX_EPISODE_GAP, vix_signal,
                                  vix_top_episodes)

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "market_monitor.db"
CSV = ROOT / "data" / "source" / "vix_qqq_20year_analysis.csv"


@pytest.fixture(scope="module")
def obs():
    conn = dd.connect(DB)
    o = dd.observations(conn)
    conn.close()
    return o


@pytest.fixture(scope="module")
def vf():
    conn = dd.connect(DB)
    f = dd.vix_frame(conn)
    conn.close()
    return f


@pytest.fixture(scope="module")
def file_df():
    f = pd.read_csv(CSV, parse_dates=["Date"])
    return f.sort_values("Date").reset_index(drop=True)


def test_vix_history_stored(vf, obs):
    # 5,011 backtest days in their own table, no holiday-artifact
    # rows (the file has no 2025-06-19 Juneteenth row), and nothing
    # in the shared observations pivot (its date range stays 2024+).
    # The 5,011 pin is against the backtest's own range (through
    # 2026-11-19): the nightly Yahoo append adds real trading days
    # after that, so the total grows — check those structurally.
    backtest = vf.loc[: pd.Timestamp("2026-11-19")]
    assert backtest["vix_close"].dropna().shape[0] == 5011
    assert "2025-06-19" not in backtest["vix_close"].dropna().index
    assert backtest["vix_close"].loc["2026-11-19"] == pytest.approx(
        28.44, abs=0.005)
    appended = vf.loc[pd.Timestamp("2026-11-20"):]
    assert (appended.index > pd.Timestamp("2026-11-19")).all()
    assert appended["vix_close"].dropna().shape[0] == len(appended)
    assert "vix_close" not in obs.columns or (
        obs["vix_close"].dropna().index.min() >= pd.Timestamp("2024-12-16"))


def test_vix_definitions_exact_vs_file(vf, file_df):
    # Recompute the file's four derived columns from the stored
    # series and require an exact match (tolerance 0.01).
    closes = vf["vix_close"].dropna().sort_index()
    sma10 = closes.rolling(10).mean()
    # Align by date (Timestamp index on both sides); the first 9/20
    # rows are NaN on the recomputed side and skipped by max().
    f = file_df.set_index(pd.to_datetime(file_df["Date"]))
    assert (f["VIX_10d_SMA"] - sma10).abs().max() < 0.01
    pct_sma = (closes / sma10 - 1) * 100
    assert (f["%change from 10d_SMA"] - pct_sma).abs().max() < 0.01
    low21 = closes.rolling(21).min()
    pct21 = (closes / low21 - 1) * 100
    assert (f["%change from 21d_Low"] - pct21).abs().max() < 0.01
    ratio = closes / vf["vix3m_close"].dropna().sort_index()
    assert (f["Ratio of VIX /^VIX3M"] - ratio).abs().max() < 0.01


def test_vix_nov19_from_history(vf):
    # Settled history: Nov 19 pinned exactly, from the frame sliced
    # to the backtest's own range — later Yahoo-appended days never
    # move this test.
    vl = dd.vix_latest(vf.loc[: pd.Timestamp("2026-11-19")])
    assert vl["date"] == pd.Timestamp("2026-11-19")
    assert vl["close"] == pytest.approx(28.44, abs=0.005)
    assert vl["sma10"] == pytest.approx(22.19, abs=0.005)
    assert vl["pct_vs_sma"] == pytest.approx(28.2, abs=0.05)
    assert vl["pct_vs_21d_low"] == pytest.approx(71.2, abs=0.05)
    assert vl["vix3m"] == pytest.approx(27.03, abs=0.005)
    assert vl["ratio"] == pytest.approx(1.052, abs=0.001)
    assert vl["n"] == 5011
    assert vl["ranks"] == {"vix_close": 539, "sma10": 1337,
                           "pct_vs_sma": 111, "pct_vs_21d_low": 208,
                           "vix3m": 811, "ratio": 220}


def test_vix_latest_from_db(vf):
    # Moving target: the newest stored bar moves every evening, so
    # the latest day is checked against the stored series, never
    # pinned to a calendar date.
    vl = dd.vix_latest(vf)
    closes = vf["vix_close"].dropna().sort_index()
    assert vl["date"] == closes.index[-1]
    assert vl["close"] == pytest.approx(float(closes.iloc[-1]), abs=0.005)
    assert vl["n"] == len(closes)
    assert vl["signal"] == vix_signal(
        float(vf["vix_low"].loc[vl["date"]]),
        float(vf["vix_close"].loc[vl["date"]]),
        float(vf["vix_open"].loc[vl["date"]]), vl["sma10"])
    # Ranks are 1 = highest over the stored history; all within range.
    assert all(1 <= r <= vl["n"] for r in vl["ranks"].values())


def test_vix_signal_nov19_and_trigger_day(vf, file_df):
    # Nov 19: 1 of 3 — only the +10% condition holds. Read it from
    # the frame sliced to the backtest's range, not from latest.
    vl = dd.vix_latest(vf.loc[: pd.Timestamp("2026-11-19")])
    assert vl["signal"] == {"cond_low_above_sma": False,
                            "cond_close_10pct_above_sma": True,
                            "cond_close_below_open": False,
                            "triggered": False}
    # 2026-11-03 triggered in the file; check the rule on the file's
    # own numbers, not on the dashboard's derived series.
    row = file_df[file_df["Date"] == "2026-11-03"].iloc[0]
    assert vix_signal(row["VIX_Low"], row["VIX_Close"], row["VIX_Open"],
                      row["VIX_10d_SMA"])["triggered"] is True
    # A plain down day with a low close does not trigger.
    assert vix_signal(15.0, 16.0, 17.0, 20.0)["triggered"] is False


def test_vix_episodes_match_user_lists(vf):
    his = {
        "vix_close": ["2020-03-16", "2008-11-20", "2009-03-02",
                      "2025-04-08", "2011-08-08", "2010-05-20",
                      "2020-06-11", "2015-08-24", "2020-10-28",
                      "2024-08-05"],
        "sma10": ["2020-03-25", "2008-11-24", "2009-03-06",
                  "2011-10-05", "2025-04-16", "2010-06-01",
                  "2020-06-24", "2020-11-04", "2022-03-14",
                  "2022-10-19"],
        "pct_vs_sma": ["2018-02-05", "2015-08-24", "2024-08-05",
                       "2025-04-04", "2020-02-27", "2024-12-18",
                       "2011-08-08", "2010-05-07", "2007-02-27",
                       "2019-08-05"],
        "pct_vs_21d_low": ["2020-03-16", "2018-02-05", "2015-08-24",
                           "2024-08-05", "2025-04-08", "2010-05-20",
                           "2011-08-08", "2008-10-10", "2018-12-24",
                           "2024-12-18"],
        "vix3m": ["2020-03-18", "2008-11-20", "2009-02-23",
                  "2011-10-03", "2025-04-08", "2010-05-20",
                  "2020-06-12", "2020-10-28", "2022-03-07",
                  "2021-01-27"],
        "ratio": ["2008-10-24", "2020-02-28", "2018-02-05",
                  "2015-08-24", "2025-04-07", "2011-08-08",
                  "2018-12-24", "2010-05-06", "2007-08-15",
                  "2024-08-05"],
    }
    assert VIX_EPISODE_GAP == 59
    # The user's lists were computed over the file's own range
    # (through 2026-11-19): pin them against the frame sliced to
    # that range. Later Yahoo-appended days can legitimately enter
    # the top-10 lists (Nov 20's ratio 1.16 did) — the full-history
    # lists are checked structurally below instead.
    eps = dd.vix_episodes(vf.loc[: pd.Timestamp("2026-11-19")])
    for key, dates in his.items():
        assert [d for d, _ in eps[key]] == dates, key
        # Values are the file's values for those dates.
        assert len(eps[key]) == 10
    full = dd.vix_episodes(vf)
    for key in his:
        assert len(full[key]) == 10
        assert all(d <= str(vf.index[-1].date()) for d, _ in full[key])


def test_vix_trigger_episodes(vf):
    # Pinned against the backtest's own range (through 2026-11-19):
    # later Yahoo-appended days can add episodes, so the full
    # history is checked structurally below instead.
    tr = dd.vix_trigger_episodes(vf.loc[: pd.Timestamp("2026-11-19")])
    assert len(tr) == 27
    assert tr[0] == {"first": "2026-11-03", "last": "2026-11-06",
                     "days": 2, "max_close": 25.64}
    assert tr[-1]["first"] == "2007-02-28"
    # Most recent first.
    assert tr[0]["first"] > tr[1]["first"]
    full = dd.vix_trigger_episodes(vf)
    assert len(full) >= 27
    assert all(full[i]["first"] > full[i + 1]["first"]
               for i in range(len(full) - 1))
    assert any(e["first"] == "2026-11-03" for e in full)


def test_vix_no_rows():
    empty = pd.DataFrame(columns=["vix_close"])
    vl = dd.vix_latest(empty)
    assert vl["close"] is None and vl["signal"] is None
    assert dd.vix_episodes(empty)["vix_close"] == []
    assert dd.vix_trigger_episodes(empty) == []


def test_static_export_vix(obs, vf):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_static

    out = build_static.main()
    d = json.loads(out.read_text())
    # The export's vix block must equal the data layer's own replay
    # of the stored history — latest day derived, never pinned.
    vl = dd.vix_latest(vf)
    v = d["vix"]["latest"]
    assert v["date"] == str(vl["date"].date())
    assert v["close"] == pytest.approx(vl["close"], abs=0.005)
    assert v["sma10"] == pytest.approx(vl["sma10"], abs=0.005)
    assert v["pct_vs_sma"] == pytest.approx(vl["pct_vs_sma"], abs=0.05)
    assert v["pct_vs_21d_low"] == pytest.approx(vl["pct_vs_21d_low"],
                                                abs=0.05)
    assert v["vix3m"] == pytest.approx(vl["vix3m"], abs=0.005)
    assert v["ratio"] == pytest.approx(vl["ratio"], abs=0.001)
    assert v["ranks"] == vl["ranks"]
    assert v["signal"] == vl["signal"]
    assert v["n"] == vl["n"]
    eps = dd.vix_episodes(vf)
    assert [x[0] for x in d["vix"]["episodes"]["vix_close"]] == [
        d for d, _ in eps["vix_close"]]
    tr = dd.vix_trigger_episodes(vf)
    assert d["vix"]["triggers"] == tr


def test_update_vix_history_empty_pull(tmp_path):
    # Regression: the 10pm run on 2026-11-23 crashed with
    # AttributeError: 'Index' object has no attribute 'date' when
    # the Yahoo pull returned no new bars (history already current).
    # yfinance returns a plain Index for an empty history frame, so
    # .index.date does not exist. A store whose last VIX day is in
    # the future always pulls empty — no mocking needed.
    import importlib.util

    from market_monitor import store

    db = tmp_path / "vix_empty.db"
    conn = store.connect(db)
    store.upsert_vix_history(conn, [("2099-01-04", 20.0, 21.0, 19.0,
                                     20.5, 19.0, "test")])
    conn.commit()
    conn.close()

    spec = importlib.util.spec_from_file_location(
        "update_vix_history", ROOT / "scripts" / "update_vix_history.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    result = mod.update_vix_history(db)
    assert result == {"appended_days": 0, "skipped": []}

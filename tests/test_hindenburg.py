"""Hindenburg Omen tests — live gauge (canonical Miekka definition).

C1: NYSE new highs AND new lows each >= 2.2% of issues traded.
C2: ^NYA 50-day MA rising (above its value 50 trading days earlier).
C3: McClellan Oscillator < 0. C4: new highs <= 2x new lows.
Confirmed: 2+ fires within 36 calendar days.

Diary readings start 2026-11-16, McC OSC starts 2026-11-19, so the
stored history has ZERO fires — every diary day fails C1 on the
new-highs leg. That is the correct result, not an error: it is pinned
below, per day, with the exact percentages.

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
from market_monitor.calcs import (hindenburg_conditions,
                                  hindenburg_status, ma50_rising)

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "market_monitor.db"

# Settled diary days (WSJ diary, source='wsj-diary'): date, highs,
# lows, issues, NH%, NL%, McC OSC (None before Nov 19). Every day
# fails C1 on the new-highs leg (NH% < 2.2%).
DIARY_DAYS = [
    # OSC pins are the backfilled McClellan values (2026-11-23):
    # before the backfill no OSC was stored before Nov 19, so Nov
    # 16-18 pinned None; the backfill supplies them (-72.099 /
    # -138.391 / -130.579), so C3 is now true on all five days.
    ("2026-11-16", 39, 341, 2798, 39 / 2798 * 100, 341 / 2798 * 100, -72.099),
    ("2026-11-17", 18, 420, 2796, 18 / 2796 * 100, 420 / 2796 * 100, -138.391),
    ("2026-11-18", 21, 357, 2801, 21 / 2801 * 100, 357 / 2801 * 100, -130.579),
    ("2026-11-19", 10, 423, 2787, 10 / 2787 * 100, 423 / 2787 * 100, -193.396),
    ("2026-11-20", 14, 565, 2784, 14 / 2784 * 100, 565 / 2784 * 100, -241.738),
]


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


def test_ma50_rising():
    # Steadily rising closes: the 50-day MA rises, so the MA today
    # beats the MA 50 sessions earlier — but the first 99 days are
    # False (the lagged MA needs 50 prior sessions of its own).
    rising = pd.Series(range(1, 201), dtype=float)
    flags = ma50_rising(rising)
    assert not flags.iloc[:99].any()
    assert flags.iloc[99:].all()
    # Steadily falling closes: never rising.
    assert not ma50_rising(pd.Series(range(200, 0, -1),
                                     dtype=float)).any()
    # Flat closes: the MA equals its lagged value, never strictly above.
    assert not ma50_rising(pd.Series([100.0] * 200)).any()
    # Fewer than 100 closes -> nothing is computable.
    assert not ma50_rising(pd.Series(range(1, 100), dtype=float)).any()
    assert ma50_rising(pd.Series(dtype=float)).empty
    # A NaN close never counts as rising.
    with_nan = pd.Series([float("nan")] + list(range(2, 201)), dtype=float)
    assert bool(ma50_rising(with_nan).iloc[99]) is False


def test_hindenburg_conditions_each_leg():
    # All four true -> fire. Issues 2000, highs 100 (5.0%), lows 100
    # (5.0%): C1 true, C4 true (100 <= 200); MA rising, OSC negative.
    good = hindenburg_conditions(100, 100, 2000, True, -100.0)
    assert good["nh_pct"] == pytest.approx(5.0)
    assert good["nl_pct"] == pytest.approx(5.0)
    assert good == {**good, "c1": True, "c2": True, "c3": True,
                    "c4": True, "fire": True}
    # C1 fails on the new-highs leg (NH 1.0% < 2.2%, NL fine).
    assert hindenburg_conditions(20, 100, 2000, True, -100.0)["fire"] is False
    assert hindenburg_conditions(20, 100, 2000, True, -100.0)["c1"] is False
    # C1 fails on the new-lows leg (NL 1.0% < 2.2%, NH fine).
    assert hindenburg_conditions(100, 20, 2000, True, -100.0)["c1"] is False
    # C2 fails (MA not rising) -> no fire.
    assert hindenburg_conditions(100, 100, 2000, False, -100.0)["fire"] is False
    # C3 fails (OSC positive) -> no fire.
    assert hindenburg_conditions(100, 100, 2000, True, 50.0)["fire"] is False
    # C3 fails (OSC missing) -> no fire, never carried forward.
    assert hindenburg_conditions(100, 100, 2000, True, None)["fire"] is False
    assert hindenburg_conditions(100, 100, 2000, True, None)["c3"] is False
    # C4 is covered on its own in test_hindenburg_conditions_cap_leg.


def test_hindenburg_conditions_cap_leg():
    # C4 in isolation: NH 5.0% and NL 5.0% (C1 true), OSC negative,
    # MA rising — only the cap varies.
    assert hindenburg_conditions(100, 100, 2000, True, -100.0)["c4"] is True
    # Highs 201 > 2 x lows 100 -> cap fails.
    assert hindenburg_conditions(201, 100, 2000, True, -100.0)["c4"] is False
    # Highs exactly 2 x lows -> cap holds (<=, not <).
    assert hindenburg_conditions(200, 100, 2000, True, -100.0)["c4"] is True
    # Zero issues -> no percentages, all dependent legs false.
    cond = hindenburg_conditions(100, 100, 0, True, -100.0)
    assert cond["nh_pct"] is None and cond["fire"] is False


def test_hindenburg_threshold_boundaries():
    # Exactly 2.2% on both legs -> C1 true (>=, not >).
    at = hindenburg_conditions(22, 22, 1000, True, -1.0)
    assert at["nh_pct"] == pytest.approx(2.2)
    assert at["c1"] is True and at["fire"] is True
    # 2.19% -> C1 false.
    below = hindenburg_conditions(21.9, 22, 1000, True, -1.0)
    assert below["c1"] is False and below["fire"] is False
    # OSC exactly zero is not below zero -> C3 false.
    assert hindenburg_conditions(100, 100, 2000, True, 0.0)["c3"] is False


def test_hindenburg_status():
    latest = pd.Timestamp("2026-11-20")
    assert hindenburg_status([], latest) == "INACTIVE"
    assert hindenburg_status([pd.Timestamp("2026-11-20")],
                             latest) == "UNCONFIRMED"
    # Two fires 35 days apart: both inside the 36-day window.
    assert hindenburg_status([pd.Timestamp("2026-10-16"),
                              pd.Timestamp("2026-11-20")],
                             latest) == "CONFIRMED"
    # Two fires 36 days apart: inclusive window, both count.
    assert hindenburg_status([pd.Timestamp("2026-10-15"),
                              pd.Timestamp("2026-11-20")],
                             latest) == "CONFIRMED"
    # Two fires 37 days apart: only the recent one is in-window.
    assert hindenburg_status([pd.Timestamp("2026-10-14"),
                              pd.Timestamp("2026-11-20")],
                             latest) == "UNCONFIRMED"
    # A single fire 37 days before the latest date is out of window.
    assert hindenburg_status([pd.Timestamp("2026-10-14")],
                             latest) == "INACTIVE"
    # No latest date -> INACTIVE whatever the fires.
    assert hindenburg_status([pd.Timestamp("2026-11-20")], None) == "INACTIVE"


def test_hindenburg_diary_days_pinned(closes, obs):
    # Settled history: each diary day sliced to its own date, so later
    # days never move these pins. All five fail C1 on the new-highs
    # leg; the MA was falling on all five (verified against ^NYA);
    # C3 is true on all five — the OSC is negative every day, and the
    # Nov 16-18 values come from the 2026-11-23 McClellan backfill
    # (before it, no OSC was stored before Nov 19); C4 holds.
    nya = closes["nya_close"]
    for date, highs, lows, issues, nh, nl, osc in DIARY_DAYS:
        cutoff = pd.Timestamp(date)
        late = dd.hindenburg_latest(nya.loc[:cutoff], obs.loc[:cutoff])
        assert late["date"] == cutoff
        assert late["conditions"]["nh_pct"] == pytest.approx(nh, abs=0.01)
        assert late["conditions"]["nl_pct"] == pytest.approx(nl, abs=0.01)
        assert late["conditions"]["c1"] is False
        assert late["conditions"]["c2"] is False
        assert late["conditions"]["c3"] is (osc is not None and osc < 0)
        assert late["conditions"]["mcc_osc"] == osc
        assert late["conditions"]["c4"] is True
        assert late["status"] == "INACTIVE"
        assert late["fires_in_window"] == 0
        assert late["days_since_last_fire"] is None
        assert dd.hindenburg_history(nya.loc[:cutoff],
                                     obs.loc[:cutoff]).empty


def test_hindenburg_latest_from_db(closes, obs):
    # Moving target: the newest diary day moves every evening, so the
    # latest reading is checked against the stored series, never
    # pinned to a calendar date.
    nya = closes["nya_close"]
    diary = obs[["nyse_new_highs", "nyse_new_lows",
                 "nyse_issues_traded"]].dropna()
    late = dd.hindenburg_latest(nya, obs)
    assert late["date"] == diary.index[-1]
    assert late["status"] == "INACTIVE"
    assert late["fires_in_window"] == 0
    assert late["days_since_last_fire"] is None
    assert late["building_history"] is False
    assert dd.hindenburg_history(nya, obs).empty
    # Latest conditions match the stored diary row + OSC exactly.
    last = diary.iloc[-1]
    assert late["conditions"]["nh_pct"] == pytest.approx(
        float(last["nyse_new_highs"]) / float(last["nyse_issues_traded"])
        * 100, abs=0.01)
    # The OSC on the latest diary day may be missing (the McClellan
    # read lags the diary on partial days) — the gauge reports None
    # then, never the last non-null value carried forward.
    osc_on_day = obs["mcc_osc"].reindex([late["date"]]).iloc[0]
    if pd.isna(osc_on_day):
        assert late["conditions"]["mcc_osc"] is None
    else:
        assert late["conditions"]["mcc_osc"] == pytest.approx(
            float(osc_on_day), abs=0.001)


def test_hindenburg_no_rows():
    empty_obs = pd.DataFrame(columns=["nyse_new_highs", "nyse_new_lows",
                                      "nyse_issues_traded", "mcc_osc"])
    late = dd.hindenburg_latest(pd.Series(dtype=float), empty_obs)
    assert late["date"] is None
    assert late["status"] == "INACTIVE"
    assert late["fires_in_window"] == 0
    assert late["days_since_last_fire"] is None
    assert late["building_history"] is True
    assert dd.hindenburg_history(pd.Series(dtype=float),
                                 empty_obs).empty


def test_hindenburg_missing_osc_never_carried(closes, obs):
    # Nov 20 with the OSC blanked: C3 is false, never carried forward
    # from Nov 19 — and with C2 already false, still no fire.
    cutoff = pd.Timestamp("2026-11-20")
    o = obs.loc[:cutoff].copy()
    o.loc[cutoff, "mcc_osc"] = float("nan")
    late = dd.hindenburg_latest(closes["nya_close"].loc[:cutoff], o)
    assert late["conditions"]["mcc_osc"] is None
    assert late["conditions"]["c3"] is False
    assert late["status"] == "INACTIVE"


def test_hindenburg_synthetic_fire():
    # End-to-end replay with a genuine fire: rising ^NYA (MA rising
    # after the 100-day warmup), diary NH/NL both 5% of issues with
    # NH <= 2x NL, OSC negative — fires on the last two days and the
    # status confirms (2 fires within 36 calendar days).
    idx = pd.bdate_range("2026-06-01", periods=140)
    nya = pd.Series(range(1, 141), index=idx, dtype=float)
    obs = pd.DataFrame({
        "nyse_new_highs": [100.0, 100.0],
        "nyse_new_lows": [100.0, 100.0],
        "nyse_issues_traded": [2000.0, 2000.0],
        "mcc_osc": [-100.0, -120.0],
    }, index=idx[-2:])
    hist = dd.hindenburg_history(nya, obs)
    assert len(hist) == 2
    assert hist.index.tolist() == [idx[-2], idx[-1]]
    assert hist["nh_pct"].tolist() == pytest.approx([5.0, 5.0])
    assert hist["nl_pct"].tolist() == pytest.approx([5.0, 5.0])
    assert hist["ma_rising"].tolist() == [True, True]
    late = dd.hindenburg_latest(nya, obs)
    assert late["status"] == "CONFIRMED"
    assert late["fires_in_window"] == 2
    assert late["days_since_last_fire"] == 0
    assert late["building_history"] is False


def test_static_export_hindenburg(closes, obs):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_static

    out = build_static.main()
    d = json.loads(out.read_text())
    hb = d["hindenburg"]
    # Latest block matches the data layer's own replay, never pinned.
    late = dd.hindenburg_latest(closes["nya_close"], obs)
    assert hb["latest"]["date"] == str(late["date"].date())
    assert hb["latest"]["status"] == late["status"]
    assert hb["latest"]["fires_in_window"] == late["fires_in_window"]
    assert (hb["latest"]["days_since_last_fire"]
            == late["days_since_last_fire"])
    assert hb["latest"]["conditions"]["nh_pct"] == pytest.approx(
        late["conditions"]["nh_pct"], abs=0.01)
    assert hb["latest"]["conditions"]["ma_rising"] == late["conditions"]["ma_rising"]
    assert hb["latest"]["conditions"]["mcc_osc"] == late["conditions"]["mcc_osc"]
    assert (hb["latest"]["conditions"]["highs_cap_ok"]
            == late["conditions"]["highs_cap_ok"])
    # History matches the replay row for row (empty today).
    hist = dd.hindenburg_history(closes["nya_close"], obs)
    assert [r["date"] for r in hb["history"]] == [
        str(d.date()) for d in hist.index]
    assert len(hb["history"]) == 0
    # Hindenburg Omen is not a workbook indicator: never in band_status.
    assert len(d["band_status"]) == 30
    assert all(r["code"] != "hindenburg" for r in d["band_status"])
    # The export is strict JSON: no NaN/Infinity tokens anywhere.
    raw = out.read_text()
    assert "NaN" not in raw and "Infinity" not in raw

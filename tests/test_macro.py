"""Unit and integration tests for the 6-pillar Macro & Regime engine."""
from __future__ import annotations

import json
import math
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from market_monitor import dashboard_data as dd  # noqa: E402
from market_monitor import macro, store  # noqa: E402


def _bidx(n: int, start: str = "2025-01-02") -> pd.DatetimeIndex:
    return pd.bdate_range(start=start, periods=n)


# ---------------------------------------------------------- 1. Ratio & Leadership
def test_ratio_metrics_exact_math_and_missing():
    # Empty & zero denominator return clean Nones
    empty = macro.ratio_metrics(pd.Series(dtype=float), pd.Series(dtype=float))
    assert empty["value"] is None and empty["above_50d_ma"] is None

    idx = _bidx(105)
    zero_den = pd.Series(0.0, index=idx)
    num = pd.Series(100.0, index=idx)
    zres = macro.ratio_metrics(num, zero_den)
    assert zres["value"] is None and zres["history"] == []

    # Linear ramp ratio: num = 100 + i, den = 100 => ratio = 1.00 .. 2.04
    num_s = pd.Series([100.0 + i for i in range(105)], index=idx)
    den_s = pd.Series([100.0] * 105, index=idx)
    res = macro.ratio_metrics(num_s, den_s)
    assert res["date"] == str(idx[-1].date())
    assert res["value"] == pytest.approx(2.04, abs=1e-4)
    # 20d RoC: 2.04 / 1.84 - 1
    assert res["pct_20d"] == pytest.approx((2.04 / 1.84 - 1.0) * 100.0, abs=0.02)
    # 50d MA of last 50 values (1.55 .. 2.04) = 1.795
    assert res["pct_vs_50d_ma"] == pytest.approx((2.04 / 1.795 - 1.0) * 100.0, abs=0.02)
    assert res["pct_below_99d_high"] == pytest.approx(0.0, abs=1e-4)
    assert res["above_50d_ma"] is True
    assert len(res["history"]) == 105


def test_leadership_summary_has_all_five_pairs():
    idx = _bidx(60)
    cols = ["xly", "xlp", "smh", "spy_m", "xlk", "xlu", "sphb", "splv", "iwm_m"]
    data = {c: np.linspace(100.0, 110.0 + i * 2.0, 60) for i, c in enumerate(cols)}
    mdf = pd.DataFrame(data, index=idx)
    out = macro.leadership_summary(mdf)
    assert len(out["ratios"]) == 5
    labels = [r["label"] for r in out["ratios"]]
    assert labels == ["XLY / XLP", "SMH / SPY", "XLK / XLU", "SPHB / SPLV", "IWM / SPY"]
    for r in out["ratios"]:
        assert r["value"] is not None
        assert r["pct_20d"] is not None
        assert r["pct_vs_50d_ma"] is not None
        assert r["above_50d_ma"] in (True, False)


# ---------------------------------------------------------- 2. Credit Stress
def test_credit_tier_boundaries_and_summary():
    assert macro.credit_tier(None) == "No reading"
    assert "Benign" in macro.credit_tier(349.9)
    assert "Normal" in macro.credit_tier(350.0)
    assert "Normal" in macro.credit_tier(449.9)
    assert "Elevated" in macro.credit_tier(450.0)
    assert "Stress" in macro.credit_tier(600.0)

    idx = _bidx(30)
    mdf = pd.DataFrame({
        "hyg": np.linspace(78.0, 80.0, 30),
        "ief": np.linspace(95.0, 94.0, 30),
        "lqd": np.linspace(108.0, 109.0, 30),
        # FRED HY OAS in percentage points: 3.10 -> 3.60 (+50 bps)
        "hy_oas": np.linspace(3.10, 3.60, 30),
    }, index=idx)
    cs = macro.credit_stress_summary(mdf)
    assert cs["hy_oas"]["bps"] == 360.0
    assert "Normal" in cs["hy_oas"]["tier"]
    assert cs["hy_oas"]["pct_rank_5y"] == 100.0
    assert cs["hy_oas"]["change_20d_bps"] is not None
    assert cs["hyg_ief"]["value"] is not None
    assert cs["lqd_ief"]["value"] is not None


# ------------------------------------------------- 3. Vol, Chop & Correlation
def test_vol_chop_and_correlation_regimes():
    assert macro.chop_tier(None) == "No reading"
    assert "Quiet" in macro.chop_tier(2)
    assert "Normal" in macro.chop_tier(4)
    assert "Choppy" in macro.chop_tier(7)
    assert "High-Stress" in macro.chop_tier(8)

    assert macro.corr_regime(None) == "No reading"
    assert "Growth" in macro.corr_regime(-0.25)
    assert "Transitional" in macro.corr_regime(0.0)
    assert "Inflation" in macro.corr_regime(0.30)

    idx = _bidx(80)
    # Construct SPY alternating +1.5% / -1.5% on last 20 days -> chop_20d == 20
    spy_vals = [100.0]
    for i in range(1, 80):
        r = 0.015 if i % 2 == 0 else -0.015
        spy_vals.append(spy_vals[-1] * (1.0 + r))
    # TLT moves in exact same direction as SPY => corr ~ +1.0 (Inflation/Rate-Shock)
    tlt_vals = [v * 0.9 for v in spy_vals]
    mdf = pd.DataFrame({
        "spy_m": spy_vals,
        "tlt": tlt_vals,
        "vvix": [95.0] * 80,
        "skew": [140.0] * 80,
    }, index=idx)
    vix_s = pd.Series([28.0] * 80, index=idx)

    vc = macro.vol_chop_correlation_summary(mdf, vix_s)
    assert vc["one_pct_days_20d"] == 20
    assert "High-Stress" in vc["chop_tier"]
    assert vc["hv20"] is not None and vc["hv20"] > 15.0
    assert vc["vrp"] == pytest.approx(28.0 - vc["hv20"], abs=0.05)
    assert vc["spy_tlt_corr"]["value"] == pytest.approx(1.0, abs=1e-3)
    assert "Inflation" in vc["spy_tlt_corr"]["regime"]
    assert vc["vvix"]["value"] == 95.0
    assert vc["skew"]["value"] == 140.0


# ---------------------------------------------- 4. Liquidity, Dollar & Rates
def test_liquidity_rates_units_and_flags():
    idx = _bidx(55)
    # TNX rises +50 bps over last 20 trading days => Rapid Spike
    tnx = pd.Series(np.concatenate([np.full(35, 4.00), np.linspace(4.00, 4.50, 20)]), index=idx)
    # Weekly Wednesdays for WALCL & WTREGEN (millions), daily RRP (billions)
    wed = pd.date_range("2025-01-01", periods=20, freq="W-WED")
    mdf = pd.DataFrame(index=idx.union(wed))
    mdf.loc[idx, "dxy"] = np.linspace(100.0, 104.0, 55)
    mdf.loc[idx, "move"] = np.linspace(95.0, 125.0, 55)
    # WALCL = 6,800,000M ($6800B), TGA = 800,000M ($800B), RRP = 200B => Net = $5800.0B
    mdf.loc[wed, "fed_walcl"] = 6_800_000.0
    mdf.loc[wed, "fed_tga"] = 800_000.0
    mdf.loc[wed, "fed_rrp"] = 200.0

    lr = macro.liquidity_rates_summary(mdf, tnx)
    assert lr["tnx_velocity"]["vel_20d_bps"] == pytest.approx(50.0, abs=0.5)
    assert "Rapid Spike" in lr["tnx_velocity"]["flag"]
    assert lr["move"]["value"] == pytest.approx(125.0, abs=0.01)
    assert "Stress" in lr["move"]["tier"]
    assert lr["fed_liquidity"]["net_bn"] == pytest.approx(5800.0, abs=0.1)
    assert lr["fed_liquidity"]["walcl_bn"] == pytest.approx(6800.0, abs=0.1)
    assert lr["fed_liquidity"]["tga_bn"] == pytest.approx(800.0, abs=0.1)
    assert lr["fed_liquidity"]["rrp_bn"] == pytest.approx(200.0, abs=0.1)
    assert lr["fed_liquidity"]["change_4w_bn"] == pytest.approx(0.0, abs=0.1)


# ------------------------------------ 5. Breadth Thrusts & Distribution Days
def test_zweig_breadth_thrust_arm_and_fire():
    idx = _bidx(25)
    # 12 weak days (ratio = 0.25 -> EMA10 < 0.40, armed), then 6 very strong days (ratio = 0.95 -> EMA10 > 0.615 within 10 sessions)
    ratios = [0.25] * 12 + [0.95] * 6 + [0.55] * 7
    adv = pd.Series([r * 1000.0 for r in ratios], index=idx)
    dec = pd.Series([(1.0 - r) * 1000.0 for r in ratios], index=idx)
    zbt = macro.zweig_breadth_thrust(adv, dec)
    assert len(zbt["fires"]) == 1
    assert zbt["fires"][0]["sessions"] <= 10
    assert zbt["fires"][0]["ema10_pct"] > 61.5


def test_ninety_pct_volume_days():
    idx = _bidx(25)
    vals = [50.0] * 25
    vals[-1] = 8.5   # 90% Up Day (DVOL% <= 10%)
    vals[-3] = 92.4  # 90% Down Day (DVOL% >= 90%)
    vals[-5] = 91.0  # 90% Down Day
    res = macro.ninety_pct_volume_days(pd.Series(vals, index=idx))
    assert res["up_90_last_20d"] == 1
    assert res["down_90_last_20d"] == 2
    assert len(res["events"]) == 3


def test_distribution_days_counting_and_rally_expiration():
    idx = _bidx(30)
    closes = [100.0] * 30
    vols = [1_000_000.0] * 30
    # Day 10: drop -1% on higher vol -> qualifies
    closes[10] = 99.0
    vols[10] = 1_500_000.0
    # Day 15: drop -0.5% on LOWER vol -> does NOT qualify
    closes[15] = 99.5
    vols[15] = 800_000.0
    # Day 20: drop -0.3% on higher vol -> qualifies
    closes[20] = 99.7
    vols[20] = 1_600_000.0
    res = macro.distribution_days(pd.Series(closes, index=idx), pd.Series(vols, index=idx))
    assert res["active_count"] == 2
    assert res["status"] == "Low (0–2)"

    # Now rally +6% on day 25 -> expires both prior distribution days!
    closes_rally = list(closes)
    closes_rally[25] = 106.0
    res2 = macro.distribution_days(pd.Series(closes_rally, index=idx), pd.Series(vols, index=idx))
    assert res2["active_count"] == 0


# -------------------------------------------- 6. Structural Trend & Drawdown
def test_structural_trend_summary():
    idx = _bidx(260)
    vals = np.linspace(100.0, 200.0, 260)
    vals[-2] = 200.0
    vals[-1] = 180.0  # 10% below 52w high of 200
    mdf = pd.DataFrame({"qqq_m": vals, "spy_m": vals, "iwm_m": vals}, index=idx)
    out = macro.structural_trend_summary(mdf)
    assert [r["ticker"] for r in out] == ["QQQ", "SPY", "IWM"]
    q = out[0]
    assert q["high_52w"] == pytest.approx(200.0, abs=0.01)
    assert q["dd_52w_pct"] == pytest.approx(-10.0, abs=0.05)
    assert q["days_since_52w_high"] == 1
    assert q["sma200"] is not None


# ------------------------------------------------- 7. Live DB Integration
def test_live_db_build_macro_payload_strict_json():
    db_path = ROOT / "data" / "market_monitor.db"
    if not db_path.exists():
        pytest.skip("local DB not present")
    conn = store.connect(db_path)
    try:
        obs = dd.observations(conn)
        closes = dd.yf_closes(conn)
        payload = macro.build_macro_payload(conn, obs, closes)
    finally:
        conn.close()

    # Must serialize strictly with zero NaN/Infinity
    raw = json.dumps(payload, allow_nan=False)
    assert "NaN" not in raw and "Infinity" not in raw
    assert payload["as_of"] is not None
    assert len(payload["leadership"]["ratios"]) == 5
    assert payload["credit"]["hy_oas"]["bps"] is not None
    assert payload["liquidity_rates"]["fed_liquidity"]["net_bn"] is not None
    assert len(payload["structural"]) == 3
    qf = payload["quant_fragility"]
    assert qf["absorption_ratio"]["n_sectors"] == 11
    assert qf["absorption_ratio"]["delta_ar"] is not None
    assert 0.0 < qf["absorption_ratio"]["ar_pct"] <= 100.0
    assert qf["semivariance"]["asvr_21d"] is not None
    assert -1.0 <= qf["semivariance"]["asvr_21d"] <= 1.0


# ------------------------------------ 8. Timing Indicators (User Additions)
def test_absolute_momentum_spy_boundaries_and_crosses():
    # Empty & too-short series return building_history=True
    empty = macro.absolute_momentum_spy(pd.Series(dtype=float), pd.Series(dtype=float))
    assert empty["signal"] == "No reading" and empty["building_history"] is True

    idx = _bidx(260)
    # First 252 bars at 100.0; then:
    #   bar 252: 104.24 -> +4.24% == ^IRX 4.24% -> CASH (at or below)
    #   bar 253: 105.00 -> +5.00% >  ^IRX 4.24% -> LONG SPY (cross!)
    #   bar 254: 103.00 -> +3.00% <= ^IRX 4.24% -> CASH (cross!)
    prices = [100.0] * 260
    prices[252] = 104.24
    prices[253] = 105.00
    prices[254] = 103.00
    for j in range(255, 260):
        prices[j] = 102.00
    spy_s = pd.Series(prices, index=idx)
    irx_s = pd.Series([4.24] * 260, index=idx)

    res = macro.absolute_momentum_spy(spy_s, irx_s)
    assert res["building_history"] is False
    assert res["scored_days"] == 8
    assert res["history"][0]["signal"] == "CASH"      # exact tie at 4.24% => CASH
    assert res["history"][1]["signal"] == "LONG SPY"  # 5.00% > 4.24% => LONG SPY
    assert res["history"][2]["signal"] == "CASH"      # 3.00% <= 4.24% => CASH
    assert res["signal"] == "CASH"
    assert res["long_spy"] is False
    assert res["ret_252d_pct"] == pytest.approx(2.00, abs=0.01)
    assert res["irx_pct"] == pytest.approx(4.24, abs=0.01)
    assert res["spread_pp"] == pytest.approx(-2.24, abs=0.01)
    assert res["long_days"] == 1
    assert res["cash_days"] == 7
    assert len(res["crosses"]) == 2
    assert res["crosses"][0]["to_state"] == "LONG SPY"
    assert res["crosses"][1]["to_state"] == "CASH"


def test_nyse_new_lows_washout_strict_threshold_and_days_since():
    empty = macro.nyse_new_lows_washout(pd.Series(dtype=float), pd.Series(dtype=float))
    assert empty["status"] == "No reading" and empty["pct"] is None

    idx = _bidx(10)
    issues = pd.Series([1000.0] * 10, index=idx)
    # Day 2: exactly 200/1000 = 20.0% -> NOT washout (must be strictly > 20%)
    # Day 4: 201/1000 = 20.1% -> WASHOUT
    # Day 9 (latest): 166/1000 = 16.6% -> OK, 5 trading days since day 4
    lows = pd.Series([50.0, 100.0, 200.0, 150.0, 201.0, 120.0, 90.0, 80.0, 110.0, 166.0], index=idx)
    res = macro.nyse_new_lows_washout(lows, issues, trading_dates=idx)
    assert res["status"] == "OK"
    assert res["washout"] is False
    assert res["pct"] == pytest.approx(16.60, abs=0.01)
    assert res["washout_count"] == 1
    assert res["last_washout_date"] == str(idx[4].date())
    assert res["days_since_washout"] == 5
    assert res["history"][2]["washout"] is False  # exact 20.0% is NOT washout
    assert res["history"][4]["washout"] is True   # 20.1% IS washout


def test_nasdaq_rsma42_exact_math_and_sell_line():
    empty = macro.nasdaq_rsma42(pd.Series(dtype=float))
    assert empty["status"] == "No reading" and empty["building_history"] is True

    # Construct 255 sessions:
    # First 210 bars = 100.0 -> SMA42 at bar 41..209 = 100.0
    # Next 42 bars (210..251) = 90.0 -> SMA42 at bar 251 = 90.0 -> ratio = 0.9000 -> IN (at or above 0.90)
    # Bar 252 = 85.0 -> SMA42 drops below 90.0 -> ratio < 0.90 -> CASH (cross!)
    idx = _bidx(253)
    vals = [100.0] * 210 + [90.0] * 42 + [85.0]
    res = macro.nasdaq_rsma42(pd.Series(vals, index=idx))
    assert res["building_history"] is False
    assert res["scored_days"] == 2
    assert res["history"][0]["rsma42"] == pytest.approx(0.9000, abs=1e-4)
    assert res["history"][0]["status"] == "IN"     # exact 0.90 stays IN
    assert res["history"][1]["status"] == "CASH"   # below 0.90 sells to CASH
    assert res["status"] == "CASH"
    assert res["in_market"] is False
    assert len(res["crosses"]) == 1
    assert res["crosses"][0]["from_state"] == "IN"
    assert res["crosses"][0]["to_state"] == "CASH"


def test_live_db_build_timing_payload_strict_json():
    db_path = ROOT / "data" / "market_monitor.db"
    if not db_path.exists():
        pytest.skip("local DB not present")
    conn = store.connect(db_path)
    try:
        obs = dd.observations(conn)
        closes = dd.yf_closes(conn)
        timing = macro.build_timing_payload(conn, obs, closes)
    finally:
        conn.close()

    raw = json.dumps(timing, allow_nan=False)
    assert "NaN" not in raw and "Infinity" not in raw
    am = timing["abs_momentum"]
    bs = timing["bottom_signals"]
    assert am["signal"] in ("LONG SPY", "CASH")
    assert am["scored_days"] >= 500
    assert bs["nyse_new_lows"]["status"] in ("OK", "WASHOUT")
    assert bs["nyse_new_lows"]["last_washout_date"] == "2026-11-20"
    assert bs["nasdaq_rsma42"]["status"] in ("IN", "CASH")
    assert bs["nasdaq_rsma42"]["scored_days"] >= 500
    # Verify exact Oct 30, 2026 benchmark cited by user (^IXIC ~ 1.15)
    by_date = {r["date"]: r["rsma42"] for r in bs["nasdaq_rsma42"]["history"]}
    assert by_date["2026-10-30"] == pytest.approx(1.15, abs=0.01)
    ge = timing["gold_equities"]
    assert ge["signal"] in ("LONG SPY", "LONG GLD")
    assert ge["scored_months"] >= 70
    assert ge["ratio"] is not None and ge["sma20"] is not None
    assert ge["perf"]["strategy_pct"] is not None


# ------------------------------------ 9. Upstream Quant Fragility Indicators
def test_sector_absorption_ratio_shift_and_missing():
    # Missing sectors returns No reading
    empty = macro.sector_absorption_ratio(pd.DataFrame())
    assert empty["status"] == "No reading" and empty["building_history"] is True

    # Simulate 600 days of 11 sectors:
    # First 550 days: mostly independent noise (low AR)
    # Last 50 days: strong shared common factor (AR surges -> ΔAR > +1.0σ FRAGILE)
    rng = np.random.default_rng(42)
    idx = _bidx(600, start="2023-01-02")
    rets = rng.normal(0.0, 0.01, size=(600, 11))
    common = rng.normal(0.0, 0.03, size=50)
    for k in range(11):
        rets[550:, k] = common + rng.normal(0.0, 0.002, size=50)
    prices = 100.0 * np.exp(np.cumsum(rets, axis=0))
    mdf = pd.DataFrame(prices, index=idx, columns=list(macro.SECTOR_SERIES))

    res = macro.sector_absorption_ratio(mdf, cov_window=252, n_eig=2, short_window=15, long_window=252)
    assert res["building_history"] is False
    assert res["n_sectors"] == 11
    assert res["ar_pct"] > 50.0
    assert res["delta_ar"] > 1.0
    assert res["triggered"] is True
    assert res["status"] == "FRAGILE"


def test_asymmetric_semivariance_ratio_good_bad_and_balanced():
    empty = macro.asymmetric_semivariance_ratio(pd.Series(dtype=float))
    assert empty["status"] == "No reading" and empty["building_history"] is True

    idx = _bidx(80)
    # Pure downside moves on last 21 bars -> ASVR = -1.0 (BAD VOL, triggered)
    p_dn = [100.0]
    for _ in range(79):
        p_dn.append(p_dn[-1] * 0.99)
    res_dn = macro.asymmetric_semivariance_ratio(pd.Series(p_dn, index=idx))
    assert res_dn["asvr_21d"] == pytest.approx(-1.0, abs=1e-3)
    assert res_dn["asvr_63d"] == pytest.approx(-1.0, abs=1e-3)
    assert res_dn["bad_vol_share_pct"] == pytest.approx(100.0, abs=0.1)
    assert res_dn["triggered"] is True
    assert res_dn["status"] == "BAD VOL"

    # Pure upside moves -> ASVR = +1.0 (GOOD VOL, not triggered)
    p_up = [100.0]
    for _ in range(79):
        p_up.append(p_up[-1] * 1.01)
    res_up = macro.asymmetric_semivariance_ratio(pd.Series(p_up, index=idx))
    assert res_up["asvr_21d"] == pytest.approx(1.0, abs=1e-3)
    assert res_up["triggered"] is False
    assert res_up["status"] == "GOOD VOL"

    # Equal alternating +1% / -1% over 20 bars -> balanced near 0
    p_bal = [100.0]
    for i in range(79):
        p_bal.append(p_bal[-1] * (1.01 if i % 2 == 0 else 0.99))
    res_bal = macro.asymmetric_semivariance_ratio(pd.Series(p_bal, index=idx))
    assert abs(res_bal["asvr_21d"]) < 0.10
    assert res_bal["triggered"] is False
    assert res_bal["status"] == "BALANCED"


def test_gold_equities_rotation_month_end_and_flip_pending():
    empty = macro.gold_equities_rotation(pd.Series(dtype=float), pd.Series(dtype=float))
    assert empty["signal"] == "No reading" and empty["building_history"] is True

    # Build 22 completed month-ends + 1 mid-month day (2025-11-12):
    # Months 1..20 (2024-01..2025-08): SPY=200, GLD=100 -> ratio=2.00 -> 20M SMA=2.00 -> tie => LONG GLD
    # Month 21 (2025-09): SPY=240, GLD=100 -> ratio=2.40 > 20M SMA=2.02 -> LONG SPY (switch!)
    # Month 22 (2025-10): SPY=250, GLD=100 -> ratio=2.50 > 20M SMA=2.045 -> LONG SPY
    # Mid-month (2025-11-12): SPY=160, GLD=100 -> ratio=1.60 < proj 20M SMA -> flip_pending=True (LONG GLD)
    me_dates = pd.date_range("2024-01-31", periods=22, freq="BME")
    all_dates = me_dates.append(pd.DatetimeIndex([pd.Timestamp("2025-11-12")]))
    spy_vals = [200.0] * 20 + [240.0, 250.0, 160.0]
    gld_vals = [100.0] * 23

    res = macro.gold_equities_rotation(pd.Series(spy_vals, index=all_dates), pd.Series(gld_vals, index=all_dates))
    assert res["building_history"] is False
    assert res["scored_months"] == 3
    assert res["history"][0]["signal"] == "LONG GLD"   # exact tie at 2.00 => LONG GLD
    assert res["history"][1]["signal"] == "LONG SPY"   # 2.40 > 2.02 => LONG SPY
    assert res["signal"] == "LONG SPY"                 # locked from completed Oct month-end
    assert res["month_end_date"] == str(me_dates[-1].date())
    assert res["is_month_end"] is False
    assert res["live_date"] == "2025-11-12"
    assert res["live_signal"] == "LONG GLD"
    assert res["flip_pending"] is True
    assert len(res["switches"]) == 1
    assert res["switches"][0]["to_state"] == "LONG SPY"
    # Zero-lookahead equity check:
    #   Month 20->21 held GLD (0% return) -> strat_idx stays 100.0
    #   Month 21->22 held SPY (250/240 - 1 = +4.167%) -> strat_idx = 104.17
    assert res["history"][1]["strategy_idx"] == pytest.approx(100.0, abs=0.01)
    assert res["history"][2]["strategy_idx"] == pytest.approx(104.17, abs=0.02)


def test_build_daily_changes_detects_flips_bands_and_movers():
    idx = _bidx(3)
    obs = pd.DataFrame({"fear_greed": [50.0, 48.0, 18.0], "ushl": [100.0, 50.0, -400.0]}, index=idx)
    closes = pd.DataFrame({
        "spy_close": [500.0, 505.0, 495.0],
        "qqq_close": [450.0, 455.0, 445.0],
        "iwm_close": [210.0, 212.0, 208.0],
        "vix_close": [15.0, 16.0, 20.0],
    }, index=idx)
    bands_cfg = (
        {"fg": [{"label": "Extreme Fear", "low": None, "high": 25.0, "color": "#34A853"}]},
        {"fear_greed": "fg"},
    )
    d0, d1 = str(idx[-2].date()), str(idx[-1].date())
    macro_p = {
        "credit": {
            "hyg_ief": {"history": [{"date": d0, "value": 0.85, "ma50": 0.84}, {"date": d1, "value": 0.83, "ma50": 0.84}]},
            "lqd_ief": {"history": []},
            "hy_oas": {"history": [{"date": d0, "bps": 340.0}, {"date": d1, "bps": 365.0}]},
        },
        "leadership": {"ratios": []},
        "vol_regime": {"history": [{"date": d0, "chop_20d": 4}, {"date": d1, "chop_20d": 5}]},
        "thrusts": {"distribution": {"SPY": {"active_count": 3, "active_days": [{"date": d1, "pct": -1.98, "vol_chg_pct": 18.0, "sessions_ago": 0}]}, "QQQ": {"active_days": []}}},
        "quant_fragility": {
            "absorption_ratio": {"history": [{"date": d0, "ar_pct": 62.0, "delta_ar": 0.85}, {"date": d1, "ar_pct": 66.0, "delta_ar": 1.25}]},
            "semivariance": {"history": [{"date": d0, "asvr_21d": -0.20}, {"date": d1, "asvr_21d": -0.45}]},
        },
    }
    timing_p = {
        "abs_momentum": {
            "building_history": False, "date": d1, "days_in_state": 0,
            "last_cross": {"date": d1, "from_state": "LONG SPY", "to_state": "CASH", "ret_252d_pct": 3.5, "irx_pct": 4.2, "spread_pp": -0.7},
        },
        "bottom_signals": {"nyse_new_lows": {"history": []}, "nasdaq_rsma42": {"building_history": False, "last_cross": None, "history": []}},
        "gold_equities": {"building_history": False, "flip_pending": True, "live_date": d1, "live_signal": "LONG GLD", "live_ratio": 1.80, "live_proj_sma20": 1.90, "live_pct_vs_sma20": -5.26},
    }
    out = macro.build_daily_changes(obs, closes, macro_p, timing_p, bands_cfg=bands_cfg)
    titles = [f["title"] for f in out["flips"]]
    assert any("Absolute Momentum" in t for t in titles)
    assert any("Gold vs Equities" in t for t in titles)
    assert any("Sector ΔAR crossed above +1.0σ" in t for t in titles)
    assert any("SPY ASVR (21d) dropped below" in t for t in titles)
    assert any("HYG / IEF crossed below" in t for t in titles)
    assert any("HY OAS tier changed" in t for t in titles)
    assert any("1% Days (20d) moved 4 → 5" in t for t in titles)
    assert any("New SPY Distribution Day" in t for t in titles)
    assert len(out["band_changes"]) == 1
    assert out["band_changes"][0]["to_band"] == "Extreme Fear"
    assert len(out["movers"]) >= 4
    # Strict JSON check
    json.dumps(out, allow_nan=False)

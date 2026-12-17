"""Holy Grail Macro & Regime engine — pure calculations + payload builder.

Covers the 6 institutional regime pillars missing from equity-only breadth:
  1. Credit Stress: HYG/IEF, LQD/IEF, FRED High-Yield OAS (BAMLH0A0HYM2)
  2. Cross-Asset Leadership: XLY/XLP, SMH/SPY, XLK/XLU, SPHB/SPLV, IWM/SPY
  3. Volatility, Chop & Correlation: SPY HV20, VIX-HV20 VRP, 20d |ret|>=1%
     chop counter, ^VVIX, ^SKEW, 60d Stock-Bond Correlation corr(SPY, TLT)
  4. Liquidity, Dollar & Rate Velocity: ^TNX 20d bps velocity, DXY, ^MOVE,
     Fed Net Liquidity (WALCL/1000 - WTREGEN/1000 - RRPONTSYD, in $B)
  5. Breadth Thrusts & Distribution: Zweig Breadth Thrust (from stored NYSE
     Adv/Dec), Lowry 90% Up/Down Volume days (from stored DVOL%), and
     canonical O'Neil Distribution Days (SPY & QQQ)
  6. Structural Trend & Drawdown: QQQ/SPY/IWM % vs 200d SMA & 52-week drawdown

Strict rules:
- Pure calculations with explicit epsilons (1e-9) — never invent an overall
  composite market score or black-box bullish/bearish verdict.
- Missing readings stay None ("No reading"), never zero-filled or carried forward.
"""
from __future__ import annotations

import math
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from .calcs import classify_band, ema
from .indicators import INDICATORS

EPS = 1e-9

# Yahoo Finance macro tickers (fetched from 2024-01-01 into `macro_series`,
# source='yfinance-macro'). Isolated from `prices` so existing replay windows
# (Top Gauge, Participation, Yield Curve) remain untouched.
MACRO_YF_TICKERS: dict[str, str] = {
    "hyg": "HYG",
    "ief": "IEF",
    "lqd": "LQD",
    "xly": "XLY",
    "xlp": "XLP",
    "smh": "SMH",
    "xlk": "XLK",
    "xlu": "XLU",
    "sphb": "SPHB",
    "splv": "SPLV",
    "tlt": "TLT",
    "dxy": "DX-Y.NYB",
    "move": "^MOVE",
    "vvix": "^VVIX",
    "skew": "^SKEW",
    "spy_m": "SPY",
    "qqq_m": "QQQ",
    "iwm_m": "IWM",
    "ixic": "^IXIC",
    # Remaining 7 S&P 500 SPDR sector ETFs (completing all 11 for Sector Absorption Ratio)
    "xlf": "XLF",
    "xlv": "XLV",
    "xle": "XLE",
    "xli": "XLI",
    "xlb": "XLB",
    "xlre": "XLRE",
    "xlc": "XLC",
    # Gold vs Equities 20-month SMA rotation (2019+ history, isolated from spy_m)
    "gld": "GLD",
    "spy_lt": "SPY",
}

SECTOR_SERIES: tuple[str, ...] = (
    "xlk", "xlf", "xlv", "xly", "xlp", "xle", "xli", "xlb", "xlu", "xlre", "xlc",
)

# Per-series Yahoo fetch starts for indicators whose lookback requires extra history:
#   - spy_m from 2023-11-30: 252 trading-day return starts 2024-12-02 (512 scored days through 2026-12-16)
#   - ixic  from 2023-12-01: RSMA42 (42d MA / 42d MA lagged 210 bars) starts 2024-12-02 (512 scored days)
#   - 11 SPDR sectors from 2022-01-01: 252d rolling PCA + 252d Z-score warmup for ΔAR
#   - gld / spy_lt from 2019-01-01: 20-month SMA warmup + multi-year monthly rotation history
# Isolated in `macro_series` so `prices` (source='yfinance') and the Top Gauge replay window stay untouched.
MACRO_YF_STARTS: dict[str, str] = {
    "spy_m": "2023-11-30",
    "ixic": "2023-12-01",
    "gld": "2019-01-01",
    "spy_lt": "2019-01-01",
    **{code: "2022-01-01" for code in SECTOR_SERIES},
}

# Tickers whose daily Volume is also stored for O'Neil Distribution Days.
MACRO_VOLUME_SERIES: dict[str, str] = {
    "spy_vol": "SPY",
    "qqq_vol": "QQQ",
}

# Public FRED CSV endpoints (no API key required; source='fred-csv').
# Units verified live:
#   BAMLH0A0HYM2: percentage points (e.g. 3.55 = 355 bps)
#   WALCL:        millions of USD (weekly Wednesday)
#   WTREGEN:      millions of USD (weekly Wednesday)
#   RRPONTSYD:    billions of USD (daily)
MACRO_FRED_SERIES: dict[str, str] = {
    "hy_oas": "BAMLH0A0HYM2",
    "fed_walcl": "WALCL",
    "fed_tga": "WTREGEN",
    "fed_rrp": "RRPONTSYD",
}

LEADERSHIP_PAIRS: list[tuple[str, str, str, str, str]] = [
    ("xly_xlp", "XLY / XLP", "xly", "xlp", "Consumer Discretionary vs Staples (economic cycle)"),
    ("smh_spy", "SMH / SPY", "smh", "spy_m", "Semiconductors vs S&P 500 (growth leadership)"),
    ("xlk_xlu", "XLK / XLU", "xlk", "xlu", "Technology vs Utilities (offensive vs defensive)"),
    ("sphb_splv", "SPHB / SPLV", "sphb", "splv", "High Beta vs Low Volatility (risk appetite)"),
    ("iwm_spy", "IWM / SPY", "iwm_m", "spy_m", "Small Caps vs Large Caps (domestic breadth)"),
]


def _f(v, nd: int | None = None) -> float | None:
    if v is None or pd.isna(v):
        return None
    fv = float(v)
    if math.isnan(fv) or math.isinf(fv):
        return None
    return round(fv, nd) if nd is not None else fv


def load_macro_frame(conn: sqlite3.Connection) -> pd.DataFrame:
    """Pivot `macro_series` into DatetimeIndex x series DataFrame."""
    try:
        df = pd.read_sql("SELECT date, series, value FROM macro_series", conn)
    except Exception:
        return pd.DataFrame()
    if df.empty:
        return pd.DataFrame()
    piv = df.pivot(index="date", columns="series", values="value")
    piv.index = pd.to_datetime(piv.index)
    return piv.sort_index()


def _col(df: pd.DataFrame, name: str) -> pd.Series:
    if df.empty or name not in df.columns:
        return pd.Series(dtype=float)
    return df[name].dropna().sort_index()


# ------------------------------------------------------------ 1. Ratios
def ratio_metrics(num: pd.Series, den: pd.Series,
                  ma_window: int = 50, high_window: int = 99,
                  roc_window: int = 20) -> dict:
    """Compute ratio num/den on overlapping dates + 20d RoC, % vs 50d MA, % vs 99d high."""
    if num.empty or den.empty:
        return {
            "date": None, "value": None, "pct_20d": None,
            "pct_vs_50d_ma": None, "pct_below_99d_high": None,
            "above_50d_ma": None, "history": [],
        }
    common = num.index.intersection(den.index)
    if len(common) == 0:
        return {
            "date": None, "value": None, "pct_20d": None,
            "pct_vs_50d_ma": None, "pct_below_99d_high": None,
            "above_50d_ma": None, "history": [],
        }
    n_s = num.loc[common].astype(float)
    d_s = den.loc[common].astype(float)
    valid = (d_s > EPS) & n_s.notna() & d_s.notna()
    r = (n_s[valid] / d_s[valid]).sort_index()
    if r.empty:
        return {
            "date": None, "value": None, "pct_20d": None,
            "pct_vs_50d_ma": None, "pct_below_99d_high": None,
            "above_50d_ma": None, "history": [],
        }

    ma50 = r.rolling(ma_window, min_periods=ma_window).mean()
    hi99 = r.rolling(high_window, min_periods=high_window).max()
    last_val = float(r.iloc[-1])
    last_ma = None if pd.isna(ma50.iloc[-1]) else float(ma50.iloc[-1])
    last_hi = None if pd.isna(hi99.iloc[-1]) else float(hi99.iloc[-1])
    pct_20d = (
        None if len(r) <= roc_window
        else (last_val / float(r.iloc[-1 - roc_window]) - 1.0) * 100.0
    )
    pct_vs_ma = None if last_ma is None else (last_val / last_ma - 1.0) * 100.0
    pct_below_hi = None if last_hi is None else (last_val / last_hi - 1.0) * 100.0
    above_ma = None if last_ma is None else bool(last_val > last_ma + EPS)

    # Trailing 260 trading sessions for charts
    tail_idx = r.index[-260:]
    hist = [
        {
            "date": str(d.date()),
            "value": _f(r.loc[d], 4),
            "ma50": _f(ma50.loc[d], 4),
        }
        for d in tail_idx
    ]
    return {
        "date": str(r.index[-1].date()),
        "value": _f(last_val, 4),
        "pct_20d": _f(pct_20d, 2),
        "pct_vs_50d_ma": _f(pct_vs_ma, 2),
        "pct_below_99d_high": _f(pct_below_hi, 2),
        "above_50d_ma": above_ma,
        "history": hist,
    }


# ------------------------------------------------------------ 2. Credit
def credit_tier(oas_bps: float | None) -> str:
    if oas_bps is None:
        return "No reading"
    if oas_bps < 350.0:
        return "Benign (< 350 bps)"
    if oas_bps < 450.0:
        return "Normal (350–450 bps)"
    if oas_bps < 600.0:
        return "Elevated (450–600 bps)"
    return "Stress (≥ 600 bps)"


def credit_stress_summary(macro_df: pd.DataFrame) -> dict:
    hyg_ief = ratio_metrics(_col(macro_df, "hyg"), _col(macro_df, "ief"))
    lqd_ief = ratio_metrics(_col(macro_df, "lqd"), _col(macro_df, "ief"))
    oas_pp = _col(macro_df, "hy_oas")
    if oas_pp.empty:
        oas_block = {
            "date": None, "bps": None, "change_20d_bps": None,
            "pct_rank_5y": None, "tier": "No reading", "history": [],
        }
    else:
        oas_bps = oas_pp * 100.0
        last_bps = float(oas_bps.iloc[-1])
        chg_20 = None if len(oas_bps) <= 20 else float(oas_bps.iloc[-1] - oas_bps.iloc[-21])
        # Trailing 5 calendar years percentile rank
        cutoff = oas_bps.index[-1] - pd.Timedelta(days=365 * 5)
        w5 = oas_bps.loc[oas_bps.index >= cutoff]
        pct_rank = float((w5 <= last_bps).mean() * 100.0) if len(w5) else None
        tail = oas_bps.tail(520)
        oas_block = {
            "date": str(oas_bps.index[-1].date()),
            "bps": _f(last_bps, 0),
            "change_20d_bps": _f(chg_20, 0),
            "pct_rank_5y": _f(pct_rank, 1),
            "tier": credit_tier(last_bps),
            "history": [{"date": str(d.date()), "bps": _f(v, 0)} for d, v in tail.items()],
        }
    return {"hyg_ief": hyg_ief, "lqd_ief": lqd_ief, "hy_oas": oas_block}


# ------------------------------------------------------------ 3. Leadership
def leadership_summary(macro_df: pd.DataFrame) -> dict:
    ratios = []
    for key, label, num_k, den_k, desc in LEADERSHIP_PAIRS:
        m = ratio_metrics(_col(macro_df, num_k), _col(macro_df, den_k))
        ratios.append({
            "key": key,
            "label": label,
            "description": desc,
            **m,
        })
    return {"ratios": ratios}


# ----------------------------------------------------- 4. Vol, Chop & Corr
def chop_tier(days_1pct: int | None) -> str:
    if days_1pct is None:
        return "No reading"
    if days_1pct <= 2:
        return "Quiet Trend (0–2)"
    if days_1pct <= 4:
        return "Normal / Active (3–4)"
    if days_1pct <= 7:
        return "Choppy / Unstable (5–7)"
    return "High-Stress Vol (8+)"


def corr_regime(corr: float | None) -> str:
    if corr is None:
        return "No reading"
    if corr < -0.15:
        return "Growth / Hedge (corr < −0.15)"
    if corr > 0.15:
        return "Inflation / Rate-Shock (corr > +0.15)"
    return "Transitional (−0.15 to +0.15)"


def vol_chop_correlation_summary(macro_df: pd.DataFrame,
                                 vix_series: pd.Series) -> dict:
    spy = _col(macro_df, "spy_m")
    tlt = _col(macro_df, "tlt")
    vvix = _col(macro_df, "vvix")
    skew = _col(macro_df, "skew")

    # 20d realized volatility (annualized simple returns, ddof=1) & 1% move count
    hv20_val = None
    vrp_val = None
    chop_20d = None
    hv_date = None
    hv_hist = []
    if len(spy) >= 21:
        ret = spy.pct_change().dropna()
        hv20_s = ret.rolling(20, min_periods=20).std(ddof=1) * math.sqrt(252.0) * 100.0
        chop_s = (ret.abs() >= 0.01 - EPS).astype(int).rolling(20, min_periods=20).sum()
        hv20_clean = hv20_s.dropna()
        if len(hv20_clean):
            hv_date = str(hv20_clean.index[-1].date())
            hv20_val = float(hv20_clean.iloc[-1])
            chop_20d = int(chop_s.loc[hv20_clean.index[-1]])
            if not vix_series.empty:
                v_clean = vix_series.dropna().sort_index()
                if hv20_clean.index[-1] in v_clean.index:
                    vrp_val = float(v_clean.loc[hv20_clean.index[-1]] - hv20_val)
            tail = hv20_clean.tail(260)
            for d in tail.index:
                v_pt = (
                    float(vix_series.loc[d])
                    if (not vix_series.empty and d in vix_series.index and pd.notna(vix_series.loc[d]))
                    else None
                )
                hv_hist.append({
                    "date": str(d.date()),
                    "hv20": _f(tail.loc[d], 2),
                    "vix": _f(v_pt, 2),
                    "chop_20d": int(chop_s.loc[d]) if pd.notna(chop_s.loc[d]) else None,
                })

    # 60d rolling stock-bond correlation corr(SPY ret, TLT ret)
    corr_val = None
    corr_date = None
    corr_hist = []
    if len(spy) >= 61 and len(tlt) >= 61:
        common = spy.index.intersection(tlt.index)
        if len(common) >= 61:
            r_spy = spy.loc[common].pct_change().dropna()
            r_tlt = tlt.loc[common].pct_change().dropna()
            c60 = r_spy.rolling(60, min_periods=60).corr(r_tlt).dropna()
            if len(c60):
                corr_date = str(c60.index[-1].date())
                corr_val = float(c60.iloc[-1])
                tail = c60.tail(260)
                corr_hist = [{"date": str(d.date()), "corr": _f(v, 3)} for d, v in tail.items()]

    def _simple_metric(s: pd.Series) -> dict:
        if s.empty:
            return {"date": None, "value": None, "avg_20d": None, "change_20d": None}
        avg20 = float(s.tail(20).mean()) if len(s) >= 20 else None
        chg20 = float(s.iloc[-1] - s.iloc[-21]) if len(s) > 20 else None
        return {
            "date": str(s.index[-1].date()),
            "value": _f(s.iloc[-1], 2),
            "avg_20d": _f(avg20, 2),
            "change_20d": _f(chg20, 2),
        }

    return {
        "date": hv_date,
        "hv20": _f(hv20_val, 2),
        "vrp": _f(vrp_val, 2),
        "one_pct_days_20d": chop_20d,
        "chop_tier": chop_tier(chop_20d),
        "vvix": _simple_metric(vvix),
        "skew": _simple_metric(skew),
        "spy_tlt_corr": {
            "date": corr_date,
            "value": _f(corr_val, 3),
            "regime": corr_regime(corr_val),
            "history": corr_hist,
        },
        "history": hv_hist,
    }


# ---------------------------------------------- 5. Liquidity, Dollar & Rates
def liquidity_rates_summary(macro_df: pd.DataFrame,
                            tnx_series: pd.Series) -> dict:
    # 10Y Treasury Yield 20-day velocity in bps
    tnx = tnx_series.dropna().sort_index() if not tnx_series.empty else pd.Series(dtype=float)
    if len(tnx) >= 21:
        vel = (tnx - tnx.shift(20)) * 100.0
        vel_clean = vel.dropna()
        tnx_block = {
            "date": str(tnx.index[-1].date()),
            "yield_pct": _f(tnx.iloc[-1], 3),
            "vel_20d_bps": _f(vel_clean.iloc[-1], 1),
            "flag": (
                "Rapid Spike (≥ +40 bps)" if vel_clean.iloc[-1] >= 40.0 - EPS
                else ("Sharp Drop (≤ −40 bps)" if vel_clean.iloc[-1] <= -40.0 + EPS
                      else "Stable (±40 bps)")
            ),
            "history": [
                {"date": str(d.date()), "yield_pct": _f(tnx.loc[d], 3), "vel_20d_bps": _f(v, 1)}
                for d, v in vel_clean.tail(260).items()
            ],
        }
    else:
        tnx_block = {"date": None, "yield_pct": None, "vel_20d_bps": None, "flag": "No reading", "history": []}

    # US Dollar Index (DXY)
    dxy = _col(macro_df, "dxy")
    if not dxy.empty:
        ma50 = dxy.rolling(50, min_periods=50).mean()
        pct20 = None if len(dxy) <= 20 else (float(dxy.iloc[-1]) / float(dxy.iloc[-21]) - 1.0) * 100.0
        pct_ma = None if pd.isna(ma50.iloc[-1]) else (float(dxy.iloc[-1]) / float(ma50.iloc[-1]) - 1.0) * 100.0
        dxy_block = {
            "date": str(dxy.index[-1].date()),
            "value": _f(dxy.iloc[-1], 2),
            "pct_20d": _f(pct20, 2),
            "pct_vs_50d_ma": _f(pct_ma, 2),
            "history": [
                {"date": str(d.date()), "value": _f(dxy.loc[d], 2), "ma50": _f(ma50.loc[d], 2)}
                for d in dxy.index[-260:]
            ],
        }
    else:
        dxy_block = {"date": None, "value": None, "pct_20d": None, "pct_vs_50d_ma": None, "history": []}

    # Bond Vol (^MOVE)
    move = _col(macro_df, "move")
    if not move.empty:
        chg20 = None if len(move) <= 20 else float(move.iloc[-1] - move.iloc[-21])
        move_block = {
            "date": str(move.index[-1].date()),
            "value": _f(move.iloc[-1], 2),
            "change_20d": _f(chg20, 2),
            "tier": (
                "Stress (≥ 120)" if float(move.iloc[-1]) >= 120.0 - EPS
                else ("Elevated (100–120)" if float(move.iloc[-1]) >= 100.0 - EPS else "Normal (< 100)")
            ),
            "history": [{"date": str(d.date()), "value": _f(v, 2)} for d, v in move.tail(260).items()],
        }
    else:
        move_block = {"date": None, "value": None, "change_20d": None, "tier": "No reading", "history": []}

    # Fed Net Liquidity ($B) = WALCL/1000 - WTREGEN/1000 - RRPONTSYD (weekly dates)
    walcl = _col(macro_df, "fed_walcl")
    tga = _col(macro_df, "fed_tga")
    rrp = _col(macro_df, "fed_rrp")
    common_w = walcl.index.intersection(tga.index)
    liq_rows = []
    for d in common_w:
        # Match RRP on exact date or latest prior business day within 3 calendar days
        rrp_sub = rrp.loc[(rrp.index <= d) & (rrp.index >= d - pd.Timedelta(days=3))]
        if rrp_sub.empty:
            continue
        w_bn = float(walcl.loc[d]) / 1000.0
        t_bn = float(tga.loc[d]) / 1000.0
        r_bn = float(rrp_sub.iloc[-1])
        net_bn = w_bn - t_bn - r_bn
        liq_rows.append((d, net_bn, w_bn, t_bn, r_bn))

    if liq_rows:
        ldf = pd.DataFrame(liq_rows, columns=["date", "net_bn", "walcl_bn", "tga_bn", "rrp_bn"]).set_index("date")
        last_r = ldf.iloc[-1]
        chg_4w = None if len(ldf) <= 4 else float(last_r["net_bn"] - ldf.iloc[-5]["net_bn"])
        chg_13w = None if len(ldf) <= 13 else float(last_r["net_bn"] - ldf.iloc[-14]["net_bn"])
        liq_block = {
            "date": str(ldf.index[-1].date()),
            "net_bn": _f(last_r["net_bn"], 1),
            "walcl_bn": _f(last_r["walcl_bn"], 1),
            "tga_bn": _f(last_r["tga_bn"], 1),
            "rrp_bn": _f(last_r["rrp_bn"], 1),
            "change_4w_bn": _f(chg_4w, 1),
            "change_13w_bn": _f(chg_13w, 1),
            "history": [
                {"date": str(d.date()), "net_bn": _f(r["net_bn"], 1)}
                for d, r in ldf.tail(160).iterrows()
            ],
        }
    else:
        liq_block = {
            "date": None, "net_bn": None, "walcl_bn": None, "tga_bn": None,
            "rrp_bn": None, "change_4w_bn": None, "change_13w_bn": None, "history": [],
        }

    return {"tnx_velocity": tnx_block, "dxy": dxy_block, "move": move_block, "fed_liquidity": liq_block}


# ------------------------------------ 6. Breadth Thrusts & Distribution Days
def zweig_breadth_thrust(adv: pd.Series, dec: pd.Series,
                         period: int = 10, arm_below: float = 0.40,
                         trigger_above: float = 0.615, window: int = 10) -> dict:
    """Canonical Zweig Breadth Thrust (ZBT) from NYSE Advances & Declines."""
    if adv.empty or dec.empty:
        return {
            "date": None, "ratio_pct": None, "ema10_pct": None,
            "armed": False, "armed_since": None, "triggered": False,
            "fires": [], "history": [],
        }
    common = adv.index.intersection(dec.index)
    a = adv.loc[common].astype(float)
    d = dec.loc[common].astype(float)
    tot = a + d
    valid = (tot > EPS) & a.notna() & d.notna()
    ratio = (a[valid] / tot[valid]).sort_index()
    if len(ratio) < period:
        return {
            "date": str(ratio.index[-1].date()) if len(ratio) else None,
            "ratio_pct": _f(ratio.iloc[-1] * 100.0, 2) if len(ratio) else None,
            "ema10_pct": None, "armed": False, "armed_since": None,
            "triggered": False, "fires": [], "history": [],
        }

    zbt_ema = ema(ratio, period=period, seed_window=period).dropna()
    dates = list(zbt_ema.index)
    vals = [float(v) for v in zbt_ema.values]
    fires = []
    last_below_idx: int | None = None
    for i, v in enumerate(vals):
        if v < arm_below - EPS:
            last_below_idx = i
        elif (
            v > trigger_above + EPS
            and last_below_idx is not None
            and (i - last_below_idx) <= window
        ):
            fires.append({
                "date": str(dates[i].date()),
                "ema10_pct": _f(v * 100.0, 2),
                "armed_date": str(dates[last_below_idx].date()),
                "sessions": i - last_below_idx,
            })
            last_below_idx = None  # consume arming after fire

    last_idx = len(vals) - 1
    armed = (
        last_below_idx is not None
        and (last_idx - last_below_idx) <= window
        and vals[last_idx] <= trigger_above + EPS
    )
    triggered_today = bool(fires and fires[-1]["date"] == str(dates[-1].date()))
    hist = [
        {"date": str(dt_.date()), "ema10_pct": _f(v * 100.0, 2)}
        for dt_, v in zip(dates[-180:], vals[-180:])
    ]
    return {
        "date": str(dates[-1].date()),
        "ratio_pct": _f(float(ratio.loc[dates[-1]]) * 100.0, 2),
        "ema10_pct": _f(vals[-1] * 100.0, 2),
        "armed": armed,
        "armed_since": str(dates[last_below_idx].date()) if armed and last_below_idx is not None else None,
        "triggered": triggered_today,
        "fires": fires,
        "history": hist,
    }


def ninety_pct_volume_days(dvol_pct: pd.Series, window: int = 20) -> dict:
    """Lowry 90% Up-Volume (DVOL% <= 10%) and 90% Down-Volume (DVOL% >= 90%) days."""
    s = dvol_pct.dropna().sort_index()
    if s.empty:
        return {
            "date": None, "latest_dvol_pct": None,
            "up_90_last_20d": 0, "down_90_last_20d": 0, "events": [],
        }
    tail20 = s.tail(window)
    up20 = int((tail20 <= 10.0 + EPS).sum())
    dn20 = int((tail20 >= 90.0 - EPS).sum())
    events = []
    for d, v in s.items():
        fv = float(v)
        if fv >= 90.0 - EPS:
            events.append({"date": str(d.date()), "type": "90% Down Day", "dvol_pct": _f(fv, 2)})
        elif fv <= 10.0 + EPS:
            events.append({"date": str(d.date()), "type": "90% Up Day", "dvol_pct": _f(fv, 2)})
    return {
        "date": str(s.index[-1].date()),
        "latest_dvol_pct": _f(s.iloc[-1], 2),
        "up_90_last_20d": up20,
        "down_90_last_20d": dn20,
        "events": events[-25:],
    }


def distribution_days(close: pd.Series, volume: pd.Series,
                      lookback: int = 25, drop_threshold: float = -0.002,
                      rally_expire: float = 0.05) -> dict:
    """Canonical IBD/O'Neil Distribution Day count over trailing `lookback` sessions.

    A session qualifies as a distribution day when:
      - daily close return <= -0.20% (-0.002), AND
      - daily volume > prior session volume (both > 0).
    Expires after `lookback` trading sessions OR if a subsequent close rallies
    >= +5.0% above that distribution day's close.
    """
    if close.empty or volume.empty:
        return {"date": None, "active_count": None, "status": "No reading", "active_days": []}
    common = close.index.intersection(volume.index)
    c = close.loc[common].astype(float)
    v = volume.loc[common].astype(float)
    valid = c.notna() & v.notna() & (c > EPS) & (v > EPS)
    c, v = c[valid].sort_index(), v[valid].sort_index()
    if len(c) < 2:
        return {"date": None, "active_count": None, "status": "No reading", "active_days": []}

    rets = c.pct_change()
    vol_up = v > v.shift(1) + EPS
    is_dist = (rets <= drop_threshold + EPS) & vol_up

    n = len(c)
    start_idx = max(1, n - lookback)
    active = []
    for i in range(start_idx, n):
        if not bool(is_dist.iloc[i]):
            continue
        c_i = float(c.iloc[i])
        # Check rally expiration on strictly subsequent closes
        if i + 1 < n and float(c.iloc[i + 1:].max()) >= c_i * (1.0 + rally_expire) - EPS:
            continue
        vol_chg = (float(v.iloc[i]) / float(v.iloc[i - 1]) - 1.0) * 100.0
        active.append({
            "date": str(c.index[i].date()),
            "close": _f(c_i, 2),
            "pct": _f(float(rets.iloc[i]) * 100.0, 2),
            "volume": int(round(float(v.iloc[i]))),
            "vol_chg_pct": _f(vol_chg, 1),
            "sessions_ago": (n - 1) - i,
        })

    cnt = len(active)
    status = "Heavy (5+)" if cnt >= 5 else ("Moderate (3–4)" if cnt >= 3 else "Low (0–2)")
    return {
        "date": str(c.index[-1].date()),
        "active_count": cnt,
        "status": status,
        "active_days": list(reversed(active)),
    }


# -------------------------------------------- 7. Structural Trend & Drawdown
def structural_trend_summary(macro_df: pd.DataFrame) -> list[dict]:
    out = []
    for label, key in (("QQQ", "qqq_m"), ("SPY", "spy_m"), ("IWM", "iwm_m")):
        s = _col(macro_df, key)
        if s.empty:
            out.append({
                "ticker": label, "date": None, "close": None, "sma200": None,
                "pct_vs_sma200": None, "high_52w": None, "dd_52w_pct": None,
                "days_since_52w_high": None,
            })
            continue
        last_c = float(s.iloc[-1])
        sma200 = float(s.tail(200).mean()) if len(s) >= 200 else None
        pct_200 = None if sma200 is None else (last_c / sma200 - 1.0) * 100.0
        w252 = s.tail(252)
        hi_val = float(w252.max())
        hi_date = w252.idxmax()
        days_since = int(len(w252.loc[hi_date:]) - 1)
        dd_pct = (last_c / hi_val - 1.0) * 100.0
        out.append({
            "ticker": label,
            "date": str(s.index[-1].date()),
            "close": _f(last_c, 2),
            "sma200": _f(sma200, 2),
            "pct_vs_sma200": _f(pct_200, 2),
            "high_52w": _f(hi_val, 2),
            "dd_52w_pct": _f(dd_pct, 2),
            "days_since_52w_high": days_since,
        })
    return out


# ------------------------------------------ 8. Timing Indicators (User Spec)
def absolute_momentum_spy(spy_close: pd.Series, irx_close: pd.Series,
                          lookback: int = 252) -> dict:
    """Gary Antonacci's Absolute Momentum (daily 252-bar SPY vs ^IRX T-bill rate).

    - Trailing 252-trading-day unadjusted SPY return (%) vs Yahoo ^IRX (%) close.
    - Yahoo quotes ^IRX directly in percent (e.g. 4.24 = 4.24%); no /100 adjustment
      needed when comparing against percentage return (equivalent to decimal vs irx/100).
    - Strictly ret_252d > tbill_rate -> LONG SPY; at or below -> CASH (exit to T-bills).
    - Bond-market holidays use Yahoo's published carried ^IRX close as-is.
    """
    empty = {
        "date": None, "signal": "No reading", "long_spy": None,
        "headline": "No reading — waiting for 252 prior SPY closes and ^IRX",
        "spy_close": None, "spy_prior_close": None, "prior_date": None,
        "ret_252d_pct": None, "irx_pct": None, "spread_pp": None,
        "scored_days": 0, "long_days": 0, "cash_days": 0,
        "days_in_state": None, "last_cross": None, "crosses": [],
        "building_history": True, "history": [],
    }
    if spy_close is None or irx_close is None or spy_close.empty or irx_close.empty:
        return empty

    s = pd.Series(spy_close).dropna().sort_index().astype(float)
    irx = pd.Series(irx_close).dropna().sort_index().astype(float)
    if len(s) <= lookback:
        return empty

    prior = s.shift(lookback)
    prior_dates = pd.Series(s.index, index=s.index).shift(lookback)
    valid_spy = (prior > EPS) & s.notna() & prior.notna()
    ret_pct = ((s[valid_spy] / prior[valid_spy]) - 1.0) * 100.0

    common = ret_pct.index.intersection(irx.index).sort_values()
    if len(common) == 0:
        return empty

    hist = []
    crosses = []
    prev_state: str | None = None
    last_flip_idx = 0
    long_days = 0
    cash_days = 0

    for i, d in enumerate(common):
        r_val = float(ret_pct.loc[d])
        irx_val = float(irx.loc[d])
        sp_val = r_val - irx_val
        is_long = bool(r_val > irx_val + EPS)
        sig = "LONG SPY" if is_long else "CASH"
        if is_long:
            long_days += 1
        else:
            cash_days += 1
        sc = float(s.loc[d])
        row = {
            "date": str(pd.Timestamp(d).date()),
            "spy_close": _f(sc, 2),
            "ret_252d_pct": _f(r_val, 2),
            "irx_pct": _f(irx_val, 2),
            "spread_pp": _f(sp_val, 2),
            "signal": sig,
        }
        hist.append(row)
        if prev_state is not None and sig != prev_state:
            crosses.append({
                "date": row["date"],
                "from_state": prev_state,
                "to_state": sig,
                "spy_close": row["spy_close"],
                "ret_252d_pct": row["ret_252d_pct"],
                "irx_pct": row["irx_pct"],
                "spread_pp": row["spread_pp"],
            })
            last_flip_idx = i
        prev_state = sig

    last_d = common[-1]
    last_row = hist[-1]
    is_long_now = last_row["signal"] == "LONG SPY"
    headline = (
        "SPY 252-day return is above the 13-week T-bill rate — stay LONG SPY"
        if is_long_now
        else "SPY 252-day return is at or below the 13-week T-bill rate — exit to CASH (T-bills)"
    )
    p_dt = prior_dates.loc[last_d]
    return {
        "date": last_row["date"],
        "signal": last_row["signal"],
        "long_spy": is_long_now,
        "headline": headline,
        "spy_close": last_row["spy_close"],
        "spy_prior_close": _f(prior.loc[last_d], 2),
        "prior_date": None if pd.isna(p_dt) else str(pd.Timestamp(p_dt).date()),
        "ret_252d_pct": last_row["ret_252d_pct"],
        "irx_pct": last_row["irx_pct"],
        "spread_pp": last_row["spread_pp"],
        "scored_days": len(hist),
        "long_days": long_days,
        "cash_days": cash_days,
        "days_in_state": (len(hist) - 1) - last_flip_idx if crosses else len(hist),
        "last_cross": crosses[-1] if crosses else None,
        "crosses": crosses,
        "building_history": False,
        "history": hist,
    }


def nyse_new_lows_washout(new_lows: pd.Series, issues_traded: pd.Series,
                          threshold_pct: float = 20.0,
                          trading_dates: pd.DatetimeIndex | None = None) -> dict:
    """Shrewd'm NYSE New Lows washout gauge (WSJ Market Diary denominator).

    - Percent = (nyse_new_lows / nyse_issues_traded) * 100.
    - Strictly > 20.0% -> WASHOUT (bottom warning, not a bottom call).
    - <= 20.0% -> OK (no washout).
    - Unrelated to Nasdaq RSMA42; never combined into one signal.
    """
    empty = {
        "date": None, "status": "No reading", "washout": None,
        "headline": "No reading — no WSJ Market Diary rows stored yet",
        "lows": None, "issues": None, "pct": None,
        "threshold_pct": threshold_pct,
        "last_washout_date": None, "days_since_washout": None,
        "washout_count": 0, "scored_days": 0,
        "washout_days": [], "history": [],
    }
    if new_lows is None or issues_traded is None or new_lows.empty or issues_traded.empty:
        return empty

    nl = pd.Series(new_lows).dropna().sort_index().astype(float)
    iss = pd.Series(issues_traded).dropna().sort_index().astype(float)
    common = nl.index.intersection(iss.index).sort_values()
    if len(common) == 0:
        return empty

    hist = []
    washouts = []
    last_w_idx: int | None = None
    last_w_dt: pd.Timestamp | None = None

    for i, d in enumerate(common):
        l_val = float(nl.loc[d])
        i_val = float(iss.loc[d])
        if i_val <= EPS or l_val < 0:
            continue
        pct = (l_val / i_val) * 100.0
        is_w = bool(pct > threshold_pct + EPS)
        d_str = str(pd.Timestamp(d).date())
        rec = {
            "date": d_str,
            "lows": int(round(l_val)),
            "issues": int(round(i_val)),
            "pct": _f(pct, 2),
            "washout": is_w,
        }
        hist.append(rec)
        if is_w:
            last_w_idx = len(hist) - 1
            last_w_dt = pd.Timestamp(d)
            washouts.append({
                "date": d_str, "lows": rec["lows"],
                "issues": rec["issues"], "pct": rec["pct"],
            })

    if not hist:
        return empty

    last = hist[-1]
    last_dt = pd.Timestamp(last["date"])
    days_since: int | None = None
    if last_w_dt is not None:
        if last_w_dt == last_dt:
            days_since = 0
        elif trading_dates is not None and len(trading_dates) > 0:
            td = pd.DatetimeIndex(trading_dates).sort_values().unique()
            between = td[(td > last_w_dt) & (td <= last_dt)]
            days_since = int(len(between)) if len(between) > 0 else (len(hist) - 1) - int(last_w_idx)
        else:
            days_since = (len(hist) - 1) - int(last_w_idx)

    is_w_now = bool(last["washout"])
    status = "WASHOUT" if is_w_now else "OK"
    headline = (
        "Washout — new lows are above the 20% bottom-warning line"
        if is_w_now
        else "No washout — new lows are below the 20% bottom-warning line"
    )
    return {
        "date": last["date"],
        "status": status,
        "washout": is_w_now,
        "headline": headline,
        "lows": last["lows"],
        "issues": last["issues"],
        "pct": last["pct"],
        "threshold_pct": threshold_pct,
        "last_washout_date": washouts[-1]["date"] if washouts else None,
        "days_since_washout": days_since,
        "washout_count": len(washouts),
        "scored_days": len(hist),
        "washout_days": washouts,
        "history": hist,
    }


def nasdaq_rsma42(ixic_close: pd.Series, ma_window: int = 42,
                  lag_bars: int = 210, sell_line: float = 0.90) -> dict:
    """Shrewd'm Nasdaq RSMA42 trend exit gauge on ^IXIC (Nasdaq Composite).

    - RSMA42 = SMA42(close) / SMA42(close).shift(210)
      (average of latest 42 trading days divided by average of the 42 trading days
      ending 210 bars ago).
    - Below 0.90 -> CASH (sell to cash); at or above 0.90 -> IN (stay invested).
    - Unrelated to NYSE New Lows; never combined into one signal.
    """
    empty = {
        "date": None, "status": "No reading", "in_market": None,
        "headline": "No reading — waiting for 252 ^IXIC closes",
        "rsma42": None, "sell_line": sell_line, "close": None,
        "sma42": None, "sma42_lag": None,
        "scored_days": 0, "last_cross": None, "crosses": [],
        "building_history": True, "history": [],
    }
    if ixic_close is None or ixic_close.empty:
        return empty

    s = pd.Series(ixic_close).dropna().sort_index().astype(float)
    if len(s) < ma_window + lag_bars:
        return empty

    sma42 = s.rolling(ma_window, min_periods=ma_window).mean()
    sma42_lag = sma42.shift(lag_bars)
    valid = sma42.notna() & sma42_lag.notna() & (sma42_lag > EPS)
    ratio = (sma42[valid] / sma42_lag[valid]).sort_index()
    if ratio.empty:
        return empty

    hist = []
    crosses = []
    prev_state: str | None = None
    for d in ratio.index:
        rv = float(ratio.loc[d])
        cv = float(s.loc[d])
        is_in = bool(rv >= sell_line - EPS)
        st = "IN" if is_in else "CASH"
        row = {
            "date": str(pd.Timestamp(d).date()),
            "close": _f(cv, 2),
            "sma42": _f(sma42.loc[d], 2),
            "sma42_lag": _f(sma42_lag.loc[d], 2),
            "rsma42": _f(rv, 4),
            "status": st,
        }
        hist.append(row)
        if prev_state is not None and st != prev_state:
            crosses.append({
                "date": row["date"],
                "from_state": prev_state,
                "to_state": st,
                "rsma42": row["rsma42"],
                "close": row["close"],
            })
        prev_state = st

    last = hist[-1]
    is_in_now = last["status"] == "IN"
    headline = (
        "RSMA42 at or above 0.90 — stay invested in the Nasdaq"
        if is_in_now
        else "RSMA42 below 0.90 — recent 42-day average is >10% below a year ago (sell to cash)"
    )
    return {
        "date": last["date"],
        "status": last["status"],
        "in_market": is_in_now,
        "headline": headline,
        "rsma42": last["rsma42"],
        "sell_line": sell_line,
        "close": last["close"],
        "sma42": last["sma42"],
        "sma42_lag": last["sma42_lag"],
        "scored_days": len(hist),
        "last_cross": crosses[-1] if crosses else None,
        "crosses": crosses,
        "building_history": False,
        "history": hist,
    }


def gold_equities_rotation(spy_close: pd.Series, gld_close: pd.Series,
                           ma_months: int = 20) -> dict:
    """QuantifiedStrategies S&P 500 vs Gold (SPY / GLD) 20-Month SMA Rotation.

    Rules (evaluated at each completed calendar month-end close):
      - If (SPY / GLD) > 20-month simple moving average -> LONG SPY for the coming month.
      - If (SPY / GLD) <= 20-month simple moving average -> LONG GLD for the coming month.
    Also provides a live mid-month preview (latest daily close vs projected 20M SMA)
    and a zero-lookahead monthly rotation equity curve vs Buy & Hold SPY and GLD.
    """
    empty = {
        "month_end_date": None, "signal": "No reading", "long_spy": None,
        "headline": "No reading — waiting for 20 completed months of SPY & GLD",
        "ratio": None, "sma20": None, "pct_vs_sma20": None,
        "spy_close": None, "gld_close": None,
        "live_date": None, "live_ratio": None, "live_proj_sma20": None,
        "live_pct_vs_sma20": None, "live_signal": None, "is_month_end": None,
        "flip_pending": False,
        "scored_months": 0, "spy_months": 0, "gld_months": 0,
        "months_in_state": None, "last_switch": None, "switches": [],
        "perf": {"strategy_pct": None, "spy_pct": None, "gld_pct": None},
        "building_history": True, "history": [],
    }
    if spy_close is None or gld_close is None or spy_close.empty or gld_close.empty:
        return empty

    s = pd.Series(spy_close).dropna().sort_index().astype(float)
    g = pd.Series(gld_close).dropna().sort_index().astype(float)
    common = s.index.intersection(g.index).sort_values()
    if len(common) == 0:
        return empty

    df = pd.DataFrame({"spy": s.loc[common], "gld": g.loc[common]})
    df = df[(df["spy"] > EPS) & (df["gld"] > EPS)].copy()
    if df.empty:
        return empty
    df["ratio"] = df["spy"] / df["gld"]

    # Last actual trading day of each calendar month
    ym = df.index.to_period("M")
    m_rows = []
    for _, grp in df.groupby(ym, sort=True):
        last_d = grp.index[-1]
        m_rows.append((last_d, float(grp.iloc[-1]["spy"]), float(grp.iloc[-1]["gld"]), float(grp.iloc[-1]["ratio"])))
    mdf = pd.DataFrame(m_rows, columns=["date", "spy", "gld", "ratio"]).set_index("date").sort_index()

    last_dt = pd.Timestamp(df.index[-1])
    next_bday = last_dt + pd.offsets.BDay(1)
    is_month_end = bool(next_bday.month != last_dt.month)
    completed = mdf if is_month_end else mdf.iloc[:-1]
    if len(completed) < ma_months:
        return empty

    sma20 = completed["ratio"].rolling(ma_months, min_periods=ma_months).mean()
    scored = completed.loc[sma20.notna()].copy()
    scored["sma20"] = sma20.loc[scored.index]
    if scored.empty:
        return empty

    hist = []
    switches = []
    prev_sig: str | None = None
    last_flip_idx = 0
    spy_months = 0
    gld_months = 0

    # Zero-lookahead monthly equity curve indexed to 100 on first scored month-end
    strat_idx = 100.0
    spy_idx = 100.0
    gld_idx = 100.0
    prev_spy: float | None = None
    prev_gld: float | None = None

    for i, (d, row) in enumerate(scored.iterrows()):
        sc = float(row["spy"])
        gc = float(row["gld"])
        rv = float(row["ratio"])
        mv = float(row["sma20"])
        pct_vs = (rv / mv - 1.0) * 100.0
        is_long_spy = bool(rv > mv + EPS)
        sig = "LONG SPY" if is_long_spy else "LONG GLD"

        if prev_sig is not None and prev_spy is not None and prev_gld is not None:
            r_spy = sc / prev_spy - 1.0
            r_gld = gc / prev_gld - 1.0
            spy_idx *= (1.0 + r_spy)
            gld_idx *= (1.0 + r_gld)
            strat_idx *= (1.0 + (r_spy if prev_sig == "LONG SPY" else r_gld))

        if is_long_spy:
            spy_months += 1
        else:
            gld_months += 1

        d_str = str(pd.Timestamp(d).date())
        rec = {
            "date": d_str,
            "spy_close": _f(sc, 2),
            "gld_close": _f(gc, 2),
            "ratio": _f(rv, 4),
            "sma20": _f(mv, 4),
            "pct_vs_sma20": _f(pct_vs, 2),
            "signal": sig,
            "strategy_idx": _f(strat_idx, 2),
            "spy_idx": _f(spy_idx, 2),
            "gld_idx": _f(gld_idx, 2),
        }
        hist.append(rec)
        if prev_sig is not None and sig != prev_sig:
            switches.append({
                "date": d_str,
                "from_state": prev_sig,
                "to_state": sig,
                "ratio": rec["ratio"],
                "sma20": rec["sma20"],
                "pct_vs_sma20": rec["pct_vs_sma20"],
            })
            last_flip_idx = i
        prev_sig = sig
        prev_spy = sc
        prev_gld = gc

    last_rec = hist[-1]
    is_long_now = last_rec["signal"] == "LONG SPY"
    headline = (
        "SPY / GLD closed above its 20-month SMA — stay LONG SPY this month"
        if is_long_now
        else "SPY / GLD closed at or below its 20-month SMA — rotate to LONG GLD this month"
    )

    # Live mid-month preview (or exact month-end if today is month-end)
    live_ratio = float(df.iloc[-1]["ratio"])
    if is_month_end:
        proj_sma = float(scored.iloc[-1]["sma20"])
    else:
        proj_sma = (float(completed["ratio"].tail(ma_months - 1).sum()) + live_ratio) / float(ma_months)
    live_pct = (live_ratio / proj_sma - 1.0) * 100.0
    live_sig = "LONG SPY" if live_ratio > proj_sma + EPS else "LONG GLD"
    flip_pending = bool((not is_month_end) and (live_sig != last_rec["signal"]))

    return {
        "month_end_date": last_rec["date"],
        "signal": last_rec["signal"],
        "long_spy": is_long_now,
        "headline": headline,
        "ratio": last_rec["ratio"],
        "sma20": last_rec["sma20"],
        "pct_vs_sma20": last_rec["pct_vs_sma20"],
        "spy_close": last_rec["spy_close"],
        "gld_close": last_rec["gld_close"],
        "live_date": str(last_dt.date()),
        "live_ratio": _f(live_ratio, 4),
        "live_proj_sma20": _f(proj_sma, 4),
        "live_pct_vs_sma20": _f(live_pct, 2),
        "live_signal": live_sig,
        "is_month_end": is_month_end,
        "flip_pending": flip_pending,
        "scored_months": len(hist),
        "spy_months": spy_months,
        "gld_months": gld_months,
        "months_in_state": (len(hist) - 1) - last_flip_idx + 1 if switches else len(hist),
        "last_switch": switches[-1] if switches else None,
        "switches": switches,
        "perf": {
            "strategy_pct": _f(strat_idx - 100.0, 1),
            "spy_pct": _f(spy_idx - 100.0, 1),
            "gld_pct": _f(gld_idx - 100.0, 1),
        },
        "building_history": False,
        "history": hist,
    }


def build_timing_payload(conn: sqlite3.Connection, obs: pd.DataFrame,
                         closes: pd.DataFrame) -> dict:
    """Assemble strict-JSON-ready timing gauges (Absolute Momentum, Bottom Signals,
    and Gold vs Equities 20-Month SMA Rotation).

    None of these are workbook series: none has a workbook band and none enters
    band_status. NYSE New Lows and Nasdaq RSMA42 are kept strictly separate.
    """
    mdf = load_macro_frame(conn)
    spy_m = _col(mdf, "spy_m")
    spy_fallback = (
        closes["spy_close"].dropna().sort_index()
        if (not closes.empty and "spy_close" in closes.columns)
        else pd.Series(dtype=float)
    )
    spy_for_mom = spy_m if len(spy_m) > len(spy_fallback) else spy_fallback
    irx_s = (
        closes["irx_close"].dropna().sort_index()
        if (not closes.empty and "irx_close" in closes.columns)
        else pd.Series(dtype=float)
    )
    ixic_s = _col(mdf, "ixic")
    lows_s = obs["nyse_new_lows"].dropna() if "nyse_new_lows" in obs.columns else pd.Series(dtype=float)
    iss_s = obs["nyse_issues_traded"].dropna() if "nyse_issues_traded" in obs.columns else pd.Series(dtype=float)
    cal = spy_for_mom.index if not spy_for_mom.empty else None
    spy_lt = _col(mdf, "spy_lt")
    gld_s = _col(mdf, "gld")

    return {
        "abs_momentum": absolute_momentum_spy(spy_for_mom, irx_s),
        "bottom_signals": {
            "nyse_new_lows": nyse_new_lows_washout(lows_s, iss_s, trading_dates=cal),
            "nasdaq_rsma42": nasdaq_rsma42(ixic_s),
        },
        "gold_equities": gold_equities_rotation(spy_lt, gld_s),
    }


# ------------------------------------ 9. Upstream Quant Fragility Indicators
def sector_absorption_ratio(macro_df: pd.DataFrame,
                            cov_window: int = 252,
                            n_eig: int = 2,
                            short_window: int = 15,
                            long_window: int = 252,
                            trigger_z: float = 1.0) -> dict:
    """Kritzman–Li–Page–Rigobon Sector Absorption Ratio (AR) & Standardized Shift (ΔAR).

    - Universe: all 11 S&P 500 SPDR sector ETFs (XLK, XLF, XLV, XLY, XLP, XLE,
      XLI, XLB, XLU, XLRE, XLC).
    - AR_t = sum(top `n_eig` eigenvalues of rolling covariance) / sum(all eigenvalues).
      With N=11 sectors, n_eig=2 ≈ 1/5 of sectors (Kritzman's canonical rule).
    - ΔAR_t = (mean_15d(AR) - mean_252d(AR)) / std_252d(AR).
    - Risk-off fragility trigger: ΔAR > +1.0σ (sectors tightening into one trade).
    """
    empty = {
        "date": None, "ar_pct": None, "ar_15d_pct": None, "ar_1y_pct": None,
        "delta_ar": None, "status": "No reading", "tier": "No reading",
        "triggered": False, "trigger_z": trigger_z,
        "n_sectors": 0, "n_eig": n_eig, "cov_window": cov_window,
        "building_history": True, "history": [],
    }
    if macro_df is None or macro_df.empty:
        return empty

    avail = [c for c in SECTOR_SERIES if c in macro_df.columns]
    if len(avail) < len(SECTOR_SERIES):
        return {**empty, "n_sectors": len(avail)}

    px = macro_df[avail].dropna().sort_index().astype(float)
    rets = px.pct_change().dropna()
    if len(rets) < cov_window + long_window:
        return {**empty, "n_sectors": len(avail)}

    mat = rets.to_numpy(dtype=float)
    dates = rets.index
    ar_vals = np.full(len(rets), np.nan, dtype=float)
    for i in range(cov_window - 1, len(rets)):
        win = mat[i - cov_window + 1 : i + 1]
        cov = np.cov(win, rowvar=False, ddof=1)
        ev = np.maximum(np.linalg.eigvalsh(cov), 0.0)
        tot = float(ev.sum())
        if tot > EPS:
            ar_vals[i] = float(ev[-n_eig:].sum()) / tot

    ar_s = pd.Series(ar_vals, index=dates).dropna()
    if len(ar_s) < long_window:
        return {**empty, "n_sectors": len(avail)}

    ar_15 = ar_s.rolling(short_window, min_periods=short_window).mean()
    ar_1y = ar_s.rolling(long_window, min_periods=long_window).mean()
    sd_1y = ar_s.rolling(long_window, min_periods=long_window).std(ddof=1)
    valid = ar_15.notna() & ar_1y.notna() & sd_1y.notna() & (sd_1y > EPS)
    z_s = ((ar_15[valid] - ar_1y[valid]) / sd_1y[valid]).sort_index()
    if z_s.empty:
        return {**empty, "n_sectors": len(avail)}

    last_d = z_s.index[-1]
    last_z = float(z_s.loc[last_d])
    triggered = bool(last_z > trigger_z + EPS)
    if triggered:
        status = "FRAGILE"
        tier = f"Elevated Fragility (> +{trigger_z:.1f}σ)"
    elif last_z < -trigger_z - EPS:
        status = "DECOUPLING"
        tier = f"Decoupling (< −{trigger_z:.1f}σ)"
    else:
        status = "NORMAL"
        tier = f"Normal (−{trigger_z:.1f}σ to +{trigger_z:.1f}σ)"

    tail = z_s.index[-260:]
    hist = [
        {
            "date": str(pd.Timestamp(d).date()),
            "ar_pct": _f(float(ar_s.loc[d]) * 100.0, 2),
            "ar_15d_pct": _f(float(ar_15.loc[d]) * 100.0, 2),
            "ar_1y_pct": _f(float(ar_1y.loc[d]) * 100.0, 2),
            "delta_ar": _f(float(z_s.loc[d]), 2),
        }
        for d in tail
    ]
    return {
        "date": str(pd.Timestamp(last_d).date()),
        "ar_pct": _f(float(ar_s.loc[last_d]) * 100.0, 2),
        "ar_15d_pct": _f(float(ar_15.loc[last_d]) * 100.0, 2),
        "ar_1y_pct": _f(float(ar_1y.loc[last_d]) * 100.0, 2),
        "delta_ar": _f(last_z, 2),
        "status": status,
        "tier": tier,
        "triggered": triggered,
        "trigger_z": trigger_z,
        "n_sectors": len(avail),
        "n_eig": n_eig,
        "cov_window": cov_window,
        "building_history": False,
        "history": hist,
    }


def asymmetric_semivariance_ratio(spy_close: pd.Series,
                                  short_window: int = 21,
                                  long_window: int = 63,
                                  trigger_below: float = -0.35) -> dict:
    """Asymmetric Semi-Variance Ratio (ASVR) — Good Vol (upside) vs Bad Vol (downside).

    - Splits SPY rolling realized variance into upside semi-variance RV+ = sum(max(r, 0)^2)
      and downside semi-variance RV- = sum(min(r, 0)^2).
    - ASVR = (RV+ - RV-) / (RV+ + RV-) in [-1, +1].
    - Risk-off trigger: ASVR(21d) < -0.35 (>67.5% of variance from downside shocks).
    - Also computes 63-day ASVR for slower regime confirmation.
    """
    empty = {
        "date": None, "asvr_21d": None, "asvr_63d": None,
        "good_vol_21d": None, "bad_vol_21d": None, "bad_vol_share_pct": None,
        "status": "No reading", "tier": "No reading",
        "triggered": False, "trigger_below": trigger_below,
        "short_window": short_window, "long_window": long_window,
        "building_history": True, "history": [],
    }
    if spy_close is None or spy_close.empty:
        return empty

    s = pd.Series(spy_close).dropna().sort_index().astype(float)
    if len(s) <= short_window:
        return empty

    rets = s.pct_change().dropna()
    r_up2 = rets.clip(lower=0.0) ** 2
    r_dn2 = rets.clip(upper=0.0) ** 2

    up21 = r_up2.rolling(short_window, min_periods=short_window).sum()
    dn21 = r_dn2.rolling(short_window, min_periods=short_window).sum()
    tot21 = up21 + dn21
    valid21 = tot21.notna() & (tot21 > EPS)
    if not bool(valid21.any()):
        return empty

    asvr21 = ((up21[valid21] - dn21[valid21]) / tot21[valid21]).sort_index()
    good21 = np.sqrt((252.0 / short_window) * up21[valid21]) * 100.0
    bad21 = np.sqrt((252.0 / short_window) * dn21[valid21]) * 100.0
    bad_share = (dn21[valid21] / tot21[valid21]) * 100.0

    up63 = r_up2.rolling(long_window, min_periods=long_window).sum()
    dn63 = r_dn2.rolling(long_window, min_periods=long_window).sum()
    tot63 = up63 + dn63
    valid63 = tot63.notna() & (tot63 > EPS)
    asvr63 = ((up63[valid63] - dn63[valid63]) / tot63[valid63]).sort_index()

    last_d = asvr21.index[-1]
    v21 = float(asvr21.loc[last_d])
    v63 = float(asvr63.loc[last_d]) if last_d in asvr63.index else None
    triggered = bool(v21 < trigger_below - EPS)
    if triggered:
        status = "BAD VOL"
        tier = f"Bad Vol Dominant (< {trigger_below:+.2f})"
    elif v21 > abs(trigger_below) + EPS:
        status = "GOOD VOL"
        tier = f"Good Vol Dominant (> +{abs(trigger_below):.2f})"
    else:
        status = "BALANCED"
        tier = f"Balanced ({trigger_below:+.2f} to +{abs(trigger_below):.2f})"

    tail = asvr21.index[-260:]
    hist = [
        {
            "date": str(pd.Timestamp(d).date()),
            "asvr_21d": _f(float(asvr21.loc[d]), 3),
            "asvr_63d": _f(float(asvr63.loc[d]), 3) if d in asvr63.index else None,
            "good_vol_21d": _f(float(good21.loc[d]), 2),
            "bad_vol_21d": _f(float(bad21.loc[d]), 2),
        }
        for d in tail
    ]
    return {
        "date": str(pd.Timestamp(last_d).date()),
        "asvr_21d": _f(v21, 3),
        "asvr_63d": _f(v63, 3),
        "good_vol_21d": _f(float(good21.loc[last_d]), 2),
        "bad_vol_21d": _f(float(bad21.loc[last_d]), 2),
        "bad_vol_share_pct": _f(float(bad_share.loc[last_d]), 1),
        "status": status,
        "tier": tier,
        "triggered": triggered,
        "trigger_below": trigger_below,
        "short_window": short_window,
        "long_window": long_window,
        "building_history": False,
        "history": hist,
    }


# --------------------------------------------------- Unified Payload Builder
def build_macro_payload(conn: sqlite3.Connection, obs: pd.DataFrame,
                        closes: pd.DataFrame) -> dict:
    """Assemble the complete strict-JSON-ready `macro` block for app.py & HTML."""
    mdf = load_macro_frame(conn)
    vix_s = closes["vix_close"] if (not closes.empty and "vix_close" in closes.columns) else pd.Series(dtype=float)
    tnx_s = closes["tnx_close"] if (not closes.empty and "tnx_close" in closes.columns) else pd.Series(dtype=float)

    adv_s = obs["nyse_advances"].dropna() if "nyse_advances" in obs.columns else pd.Series(dtype=float)
    dec_s = obs["nyse_declines"].dropna() if "nyse_declines" in obs.columns else pd.Series(dtype=float)
    dvol_s = obs["dvol_pct"].dropna() if "dvol_pct" in obs.columns else pd.Series(dtype=float)

    return {
        "as_of": str(mdf.index.max().date()) if not mdf.empty else None,
        "credit": credit_stress_summary(mdf),
        "leadership": leadership_summary(mdf),
        "vol_regime": vol_chop_correlation_summary(mdf, vix_s),
        "liquidity_rates": liquidity_rates_summary(mdf, tnx_s),
        "thrusts": {
            "zbt": zweig_breadth_thrust(adv_s, dec_s),
            "volume_90pct": ninety_pct_volume_days(dvol_s),
            "distribution": {
                "SPY": distribution_days(_col(mdf, "spy_m"), _col(mdf, "spy_vol")),
                "QQQ": distribution_days(_col(mdf, "qqq_m"), _col(mdf, "qqq_vol")),
            },
        },
        "structural": structural_trend_summary(mdf),
        "quant_fragility": {
            "absorption_ratio": sector_absorption_ratio(mdf),
            "semivariance": asymmetric_semivariance_ratio(_col(mdf, "spy_m")),
        },
    }


# ------------------------------------ 10. "What Changed Today?" Diff Engine
def _load_bands_cfg() -> tuple[dict, dict]:
    p = Path(__file__).resolve().parents[2] / "config" / "bands.yaml"
    if not p.exists():
        return {}, {}
    with open(p, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    return cfg.get("bands", {}), cfg.get("indicator_bands", {})


def build_daily_changes(obs: pd.DataFrame, closes: pd.DataFrame,
                        macro_payload: dict, timing_payload: dict,
                        bands_cfg: tuple[dict, dict] | None = None) -> dict:
    """Factual 'What Changed Today?' diff strip across timing, macro, quant & bands.

    Purely factual state transitions and 1-day deltas — never invents a score.
    """
    as_of = str(obs.index.max().date()) if (obs is not None and not obs.empty) else None
    prices_as_of = (
        str(closes.dropna(how="all").index.max().date())
        if (closes is not None and not closes.empty and not closes.dropna(how="all").empty)
        else None
    )

    flips: list[dict] = []
    band_changes: list[dict] = []
    movers: list[dict] = []

    def _add_flip(cat: str, sev: str, dt: str | None, title: str, detail: str):
        flips.append({
            "category": cat, "severity": sev, "date": dt,
            "title": title, "detail": detail,
        })

    # --- 1. Timing state flips (today or recent <= 5 sessions)
    absm = (timing_payload or {}).get("abs_momentum") or {}
    if not absm.get("building_history") and absm.get("last_cross"):
        lc = absm["last_cross"]
        dis = absm.get("days_in_state")
        if lc.get("date") == absm.get("date"):
            _add_flip(
                "Timing", "alert" if lc["to_state"] == "CASH" else "bull", lc["date"],
                f"Absolute Momentum (SPY) flipped {lc['from_state']} → {lc['to_state']}",
                f"SPY 252d {lc['ret_252d_pct']:+.2f}% vs ^IRX {lc['irx_pct']:.2f}% ({lc['spread_pp']:+.2f}pp)",
            )
        elif dis is not None and dis <= 5:
            _add_flip(
                "Timing", "warn" if lc["to_state"] == "CASH" else "bull", lc["date"],
                f"Recent Absolute Momentum flip ({dis}d ago): {lc['from_state']} → {lc['to_state']}",
                f"Current spread {absm.get('spread_pp', 0):+.2f}pp (SPY 252d {absm.get('ret_252d_pct', 0):+.2f}% vs ^IRX {absm.get('irx_pct', 0):.2f}%)",
            )

    bsig = (timing_payload or {}).get("bottom_signals") or {}
    rsma = bsig.get("nasdaq_rsma42") or {}
    if not rsma.get("building_history") and rsma.get("last_cross"):
        rc = rsma["last_cross"]
        rh = rsma.get("history") or []
        recent_dates = {r["date"] for r in rh[-5:]}
        if rc.get("date") in recent_dates:
            _add_flip(
                "Timing", "alert" if rc["to_state"] == "CASH" else "bull", rc["date"],
                f"Nasdaq RSMA42 (^IXIC) crossed 0.90: {rc['from_state']} → {rc['to_state']}",
                f"RSMA42 {rc['rsma42']:.4f} (^IXIC {rc['close']:,.2f})",
            )

    nlw = bsig.get("nyse_new_lows") or {}
    nl_h = nlw.get("history") or []
    if len(nl_h) >= 2 and nl_h[-1]["washout"] != nl_h[-2]["washout"]:
        to_st = "WASHOUT" if nl_h[-1]["washout"] else "OK"
        from_st = "WASHOUT" if nl_h[-2]["washout"] else "OK"
        _add_flip(
            "Breadth", "warn" if nl_h[-1]["washout"] else "info", nl_h[-1]["date"],
            f"NYSE New Lows flipped {from_st} → {to_st}",
            f"{nl_h[-2]['pct']:.2f}% → {nl_h[-1]['pct']:.2f}% of WSJ issues (20% washout line)",
        )

    geq = (timing_payload or {}).get("gold_equities") or {}
    if not geq.get("building_history"):
        if geq.get("flip_pending"):
            _add_flip(
                "Rotation", "warn", geq.get("live_date"),
                f"Gold vs Equities (SPY/GLD) month-end flip pending → {geq.get('live_signal')}",
                f"Live SPY/GLD {geq['live_ratio']:.4f} vs proj 20M SMA {geq['live_proj_sma20']:.4f} ({geq['live_pct_vs_sma20']:+.2f}%)",
            )
        elif geq.get("is_month_end") and geq.get("last_switch") and geq["last_switch"]["date"] == geq.get("month_end_date"):
            sw = geq["last_switch"]
            _add_flip(
                "Rotation", "warn" if sw["to_state"] == "LONG GLD" else "bull", sw["date"],
                f"Gold vs Equities rotated {sw['from_state']} → {sw['to_state']}",
                f"Month-end SPY/GLD {sw['ratio']:.4f} vs 20M SMA {sw['sma20']:.4f} ({sw['pct_vs_sma20']:+.2f}%)",
            )

    # --- 2. Quant Fragility & Macro threshold crossovers (latest vs prior day)
    qf = (macro_payload or {}).get("quant_fragility") or {}
    ar_h = (qf.get("absorption_ratio") or {}).get("history") or []
    if len(ar_h) >= 2 and ar_h[-1].get("delta_ar") is not None and ar_h[-2].get("delta_ar") is not None:
        p_z, c_z = ar_h[-2]["delta_ar"], ar_h[-1]["delta_ar"]
        if p_z <= 1.0 and c_z > 1.0:
            _add_flip("Quant", "alert", ar_h[-1]["date"], "Sector ΔAR crossed above +1.0σ (FRAGILE)", f"{p_z:+.2f}σ → {c_z:+.2f}σ (AR {ar_h[-1]['ar_pct']:.1f}%)")
        elif p_z > 1.0 and c_z <= 1.0:
            _add_flip("Quant", "bull", ar_h[-1]["date"], "Sector ΔAR cooled back below +1.0σ", f"{p_z:+.2f}σ → {c_z:+.2f}σ")

    sv_h = (qf.get("semivariance") or {}).get("history") or []
    if len(sv_h) >= 2 and sv_h[-1].get("asvr_21d") is not None and sv_h[-2].get("asvr_21d") is not None:
        p_sv, c_sv = sv_h[-2]["asvr_21d"], sv_h[-1]["asvr_21d"]
        if p_sv >= -0.35 and c_sv < -0.35:
            _add_flip("Quant", "alert", sv_h[-1]["date"], "SPY ASVR (21d) dropped below −0.35 (BAD VOL)", f"{p_sv:+.2f} → {c_sv:+.2f}")
        elif p_sv < -0.35 and c_sv >= -0.35:
            _add_flip("Quant", "bull", sv_h[-1]["date"], "SPY ASVR (21d) recovered above −0.35", f"{p_sv:+.2f} → {c_sv:+.2f}")
        elif p_sv <= 0.35 and c_sv > 0.35:
            _add_flip("Quant", "bull", sv_h[-1]["date"], "SPY ASVR (21d) crossed above +0.35 (GOOD VOL)", f"{p_sv:+.2f} → {c_sv:+.2f}")

    # Credit & Leadership 50d MA crosses
    cred = (macro_payload or {}).get("credit") or {}
    for lbl, blk in (("HYG / IEF", cred.get("hyg_ief")), ("LQD / IEF", cred.get("lqd_ief"))):
        h = (blk or {}).get("history") or []
        if len(h) >= 2 and h[-1].get("ma50") is not None and h[-2].get("ma50") is not None:
            p_ab = h[-2]["value"] > h[-2]["ma50"] + EPS
            c_ab = h[-1]["value"] > h[-1]["ma50"] + EPS
            if p_ab != c_ab:
                _add_flip(
                    "Credit", "bull" if c_ab else "alert", h[-1]["date"],
                    f"{lbl} crossed {'above' if c_ab else 'below'} its 50-day MA",
                    f"{h[-2]['value']:.4f} → {h[-1]['value']:.4f} (50d MA {h[-1]['ma50']:.4f})",
                )

    oas_h = (cred.get("hy_oas") or {}).get("history") or []
    if len(oas_h) >= 2 and oas_h[-1].get("bps") is not None and oas_h[-2].get("bps") is not None:
        p_o, c_o = oas_h[-2]["bps"], oas_h[-1]["bps"]
        p_t, c_t = credit_tier(p_o), credit_tier(c_o)
        if p_t != c_t:
            _add_flip("Credit", "warn" if c_o > p_o else "bull", oas_h[-1]["date"], f"HY OAS tier changed: {p_t} → {c_t}", f"{p_o:.0f} → {c_o:.0f} bps ({c_o - p_o:+.0f} bps)")
        elif abs(c_o - p_o) >= 15.0:
            _add_flip("Credit", "warn" if c_o > p_o else "bull", oas_h[-1]["date"], f"HY OAS moved {c_o - p_o:+.0f} bps in 1 session", f"{p_o:.0f} → {c_o:.0f} bps")

    for r in ((macro_payload or {}).get("leadership") or {}).get("ratios") or []:
        h = r.get("history") or []
        if len(h) >= 2 and h[-1].get("ma50") is not None and h[-2].get("ma50") is not None:
            p_ab = h[-2]["value"] > h[-2]["ma50"] + EPS
            c_ab = h[-1]["value"] > h[-1]["ma50"] + EPS
            if p_ab != c_ab:
                _add_flip(
                    "Leadership", "bull" if c_ab else "warn", h[-1]["date"],
                    f"{r['label']} crossed {'above' if c_ab else 'below'} its 50-day MA",
                    f"{h[-2]['value']:.4f} → {h[-1]['value']:.4f} (50d MA {h[-1]['ma50']:.4f})",
                )

    # Chop counter change
    vr_h = ((macro_payload or {}).get("vol_regime") or {}).get("history") or []
    if len(vr_h) >= 2 and vr_h[-1].get("chop_20d") is not None and vr_h[-2].get("chop_20d") is not None:
        p_c, c_c = int(vr_h[-2]["chop_20d"]), int(vr_h[-1]["chop_20d"])
        if p_c != c_c:
            p_ct, c_ct = chop_tier(p_c), chop_tier(c_c)
            sev = "warn" if c_c > p_c and c_c >= 5 else ("bull" if c_c < p_c else "info")
            tier_note = f" ({p_ct} → {c_ct})" if p_ct != c_ct else f" ({c_ct})"
            _add_flip("Vol/Chop", sev, vr_h[-1]["date"], f"1% Days (20d) moved {p_c} → {c_c}", f"SPY 20d chop count{tier_note}")

    # New Distribution Day today
    dist = ((macro_payload or {}).get("thrusts") or {}).get("distribution") or {}
    for tk in ("SPY", "QQQ"):
        blk = dist.get(tk) or {}
        for drow in blk.get("active_days") or []:
            if drow.get("sessions_ago") == 0:
                cnt = blk.get("active_count", 0)
                _add_flip(
                    "Distribution", "alert" if cnt >= 5 else "warn", drow["date"],
                    f"New {tk} Distribution Day ({cnt} active in 25d)",
                    f"{tk} {drow['pct']:+.2f}% on +{drow['vol_chg_pct']:.1f}% volume",
                )

    # --- 3. Workbook Band Transitions (latest reading vs prior reading, within last 2 obs dates)
    if obs is not None and not obs.empty and len(obs) >= 2:
        bands_def, ind_bands = bands_cfg if bands_cfg is not None else _load_bands_cfg()
        recent_obs_dates = set(obs.index[-2:])
        for code, band_set in ind_bands.items():
            if code not in obs.columns or band_set not in bands_def:
                continue
            s = obs[code].dropna().sort_index()
            if len(s) < 2 or s.index[-1] not in recent_obs_dates:
                continue
            p_v, c_v = float(s.iloc[-2]), float(s.iloc[-1])
            pb = classify_band(p_v, bands_def[band_set])
            cb = classify_band(c_v, bands_def[band_set])
            p_lbl = pb["label"] if pb else "Neutral"
            c_lbl = cb["label"] if cb else "Neutral"
            if p_lbl != c_lbl:
                c_col = cb["color"] if cb else "#9AA0A6"
                band_changes.append({
                    "code": code,
                    "label": INDICATORS.get(code, {}).get("label", code),
                    "date": str(s.index[-1].date()),
                    "from_band": p_lbl,
                    "to_band": c_lbl,
                    "color": c_col,
                    "from_val": _f(p_v, 2),
                    "to_val": _f(c_v, 2),
                })

    # --- 4. Key 1-Day Market & Breadth Deltas (always visible even on quiet days)
    if closes is not None and not closes.empty:
        for lbl, col in (("QQQ", "qqq_close"), ("SPY", "spy_close"), ("IWM", "iwm_close"), ("VIX", "vix_close")):
            if col not in closes.columns:
                continue
            s = closes[col].dropna().sort_index()
            if len(s) >= 2 and float(s.iloc[-2]) > EPS:
                chg = (float(s.iloc[-1]) / float(s.iloc[-2]) - 1.0) * 100.0
                movers.append({
                    "label": lbl,
                    "date": str(s.index[-1].date()),
                    "value": _f(s.iloc[-1], 2),
                    "delta_txt": f"{chg:+.2f}%",
                    "direction": "up" if chg > 0 else ("down" if chg < 0 else "flat"),
                })

    if obs is not None and not obs.empty:
        recent_obs_dates = set(obs.index[-2:])
        for lbl, col, unit in (
            ("Fear & Greed", "fear_greed", "pt"),
            ("$USHL", "ushl", ""),
            ("T2108", "t2108", "pp"),
            ("$S5FD", "s5fd", "pp"),
            ("$NDFD", "ndfd", "pp"),
        ):
            if col not in obs.columns:
                continue
            s = obs[col].dropna().sort_index()
            if len(s) >= 2 and s.index[-1] in recent_obs_dates:
                dlt = float(s.iloc[-1]) - float(s.iloc[-2])
                if abs(dlt) >= EPS:
                    nd = 0 if col == "ushl" else 1
                    movers.append({
                        "label": lbl,
                        "date": str(s.index[-1].date()),
                        "value": _f(s.iloc[-1], nd),
                        "delta_txt": f"{dlt:+.{nd}f}{unit}",
                        "direction": "up" if dlt > 0 else "down",
                    })

    # Sort flips by severity priority: alert -> warn -> bull -> info
    sev_order = {"alert": 0, "warn": 1, "bull": 2, "info": 3}
    flips.sort(key=lambda x: sev_order.get(x["severity"], 9))

    return {
        "as_of": as_of,
        "prices_as_of": prices_as_of,
        "flips": flips,
        "band_changes": band_changes,
        "movers": movers,
        "total_events": len(flips) + len(band_changes),
    }

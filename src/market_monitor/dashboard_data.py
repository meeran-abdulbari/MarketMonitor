"""Dashboard data layer (Stage 3): read the SQLite store, build the series
and tables the Streamlit pages render. No Streamlit imports here, so this
module is unit-testable on its own.
"""
from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yaml

from .calcs import (BCC_NHNL_WMA_PERIOD, ESBD_MIN_HISTORY,
                    HINDENBURG_CONFIRM_DAYS, HINDENBURG_MA_LAG,
                    HINDENBURG_MA_WINDOW, TOP_NEW_HIGH_WINDOW,
                    VIX_EPISODE_GAP, YIELD_CURVE_LOOKBACK_MONTHS,
                    bcc_interpretation, bcc_value,
                    bpnya_signal, classify_band, classify_esbd_fixed,
                    classify_esbd_statistical, dbe_flag, dvol_pct, ema,
                    esbd_stats, forward_drawdown,
                    hindenburg_conditions, hindenburg_status,
                    is_new_high, ma50_rising, ma_vs_price, nhnl_bit,
                    pct_below_99d_high, pct_vs_50d_ma, ratio_series,
                    sma_slope_bit, sma_workbook_series, vix_rank_desc,
                    vix_signal, vix_top_episodes, wma, yield_curve_episodes,
                    yield_curve_status, yield_spread)
from .indicators import INDICATORS

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "data" / "market_monitor.db"
BANDS_YAML = ROOT / "config" / "bands.yaml"

TICKERS = {"QQQ": "qqq_close", "SPY": "spy_close", "IWM": "iwm_close"}
# Breadth universes: (title, [FD, TW, FI, TH], bullish-pct indicator)
UNIVERSES = {
    "Nasdaq-100": ("ndfd", "ndtw", "ndfi", "ndth", "nasdaq_bullish_pct"),
    "Composite": ("ncfd", "nctw", "ncfi", "ncth", "composite_bullish_pct"),
    "S&P 500": ("s5fd", "s5tw", "s5fi", "s5th", "sp_bull_pct"),
    "Russell 2000": ("r2fd", "r2tw", "r2fi", "r2th", None),
}


def connect(db_path: str | Path = DB) -> sqlite3.Connection:
    return sqlite3.connect(str(db_path))


def load_bands() -> tuple[dict, dict]:
    with open(BANDS_YAML) as f:
        cfg = yaml.safe_load(f)
    return cfg["bands"], cfg["indicator_bands"]


def observations(conn: sqlite3.Connection) -> pd.DataFrame:
    """Pivot of all observations: DatetimeIndex, columns = indicator codes."""
    df = pd.read_sql("SELECT date, indicator, value FROM observations", conn)
    piv = df.pivot(index="date", columns="indicator", values="value")
    piv.index = pd.to_datetime(piv.index)
    return piv.sort_index()


def yf_closes(conn: sqlite3.Connection) -> pd.DataFrame:
    """yfinance closes from the prices table, columns = indicator codes."""
    q = ("SELECT date, ticker, close FROM prices WHERE source='yfinance'")
    df = pd.read_sql(q, conn, parse_dates=["date"])
    mapping = {"QQQ": "qqq_close", "SPY": "spy_close", "IWM": "iwm_close",
               "^VIX": "vix_close", "TQQQ": "tqqq_close", "^NYA": "nya_close",
               "QQQE": "qqqe_close", "RSP": "rsp_close",
               "^IRX": "irx_close", "^TNX": "tnx_close"}
    df["indicator"] = df["ticker"].map(mapping)
    piv = df.pivot(index="date", columns="indicator", values="close")
    return piv.sort_index()


def latest_date(obs: pd.DataFrame) -> pd.Timestamp:
    return obs.index.max()


def latest_values(obs: pd.DataFrame, date: pd.Timestamp | None = None) -> dict:
    date = date or latest_date(obs)
    row = obs.loc[date]
    return {k: (None if pd.isna(v) else float(v)) for k, v in row.items()}


def last_value_date(obs: pd.DataFrame, indicator: str) -> pd.Timestamp | None:
    s = obs[indicator].dropna()
    return s.index.max() if len(s) else None


def band_status(obs: pd.DataFrame, date: pd.Timestamp | None = None) -> pd.DataFrame:
    """One row per banded indicator: value, band label, band colour, or None
    (neutral — the workbook leaves those cells unbanded). Indicators with
    NO conditional-formatting rule in the workbook at all (AAII spread,
    Bull-Bear, CPC) get band 'No band in workbook' — they are still shown,
    never hidden."""
    bands, indicator_bands = load_bands()
    date = date or latest_date(obs)
    vals = latest_values(obs, date)
    rows = []
    codes = list(indicator_bands) + [c for c in ("aaii_spread", "bull_bear", "cpc")
                                     if c not in indicator_bands]
    for code in codes:
        band_set = indicator_bands.get(code)
        v = vals.get(code)
        if v is None:
            # No reading that day (e.g. the partial 2026-11-13 row) — this is
            # NOT "Neutral"; the workbook cell is simply blank.
            band_label, color = "No reading", "#9AA0A6"
        elif band_set is None:
            band_label, color = "No band in workbook", "#9AA0A6"
        else:
            band = classify_band(v, bands[band_set])
            band_label = band["label"] if band else "Neutral"
            color = band["color"] if band else "#9AA0A6"
        rows.append({
            "indicator": code,
            "label": INDICATORS[code]["label"],
            "description": INDICATORS[code]["description"],
            "group": INDICATORS[code]["group"],
            "freq": INDICATORS[code]["freq"],
            "value": v,
            "band": band_label,
            "color": color,
            "last_date": (last_value_date(obs, code) or pd.NaT),
        })
    out = pd.DataFrame(rows)
    out["stale"] = out["last_date"] < date
    return out


def ma_frame(conn: sqlite3.Connection, ticker: str) -> pd.DataFrame:
    """Price + workbook-SMA (calendar window) + EMA (SMA-seeded, same-day)
    series for one ticker, from yfinance closes in the DB."""
    closes = yf_closes(conn)[TICKERS[ticker]].dropna()
    df = pd.DataFrame({"close": closes})
    for per in (50, 20, 10):
        df[f"sma{per}"] = sma_workbook_series(closes, per)
    for per in (50, 20, 8):
        df[f"ema{per}"] = ema(closes, per)
    return df


def ma_status(ma: pd.DataFrame) -> pd.DataFrame:
    """Latest MA vs price table for one ticker (workbook rule: MA <= price
    is green/above, MA > price is yellow/below)."""
    last = ma.iloc[-1]
    rows = []
    for col in ("sma50", "sma20", "sma10", "ema50", "ema20", "ema8"):
        rows.append({
            "average": col.upper().replace("SMA", "SMA ").replace("EMA", "EMA "),
            "value": float(last[col]),
            "vs_price": ma_vs_price(float(last["close"]), float(last[col])),
            "distance_pct": (float(last["close"]) / float(last[col]) - 1) * 100,
        })
    return pd.DataFrame(rows)


def extremes(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql(
        "SELECT indicator, min_value, max_value, notes FROM extremes", conn)


def notes(conn: sqlite3.Connection, kind: str | None = None) -> pd.DataFrame:
    q = "SELECT date, kind, text FROM notes ORDER BY date"
    df = pd.read_sql(q, conn, parse_dates=["date"])
    if kind:
        df = df[df.kind == kind]
    return df


def tqqq_log(conn: sqlite3.Connection) -> pd.DataFrame:
    df = pd.read_sql(
        "SELECT date, close, action, holding, comment FROM tqqq_log ORDER BY date",
        conn, parse_dates=["date"])
    return df


def workbook_ma_snapshot(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql("SELECT * FROM workbook_ma", conn)


def data_coverage(obs: pd.DataFrame) -> pd.DataFrame:
    """Per-indicator coverage: first/last value date, count, missing days."""
    rows = []
    for code in obs.columns:
        s = obs[code].dropna()
        rows.append({
            "indicator": code,
            "label": INDICATORS.get(code, {}).get("label", code),
            "group": INDICATORS.get(code, {}).get("group", "—"),
            "first": s.index.min() if len(s) else pd.NaT,
            "last": s.index.max() if len(s) else pd.NaT,
            "values": len(s),
            "missing_in_range": (len(obs) - len(s)) if len(s) else len(obs),
        })
    return pd.DataFrame(rows)


def esbd_series(obs: pd.DataFrame) -> pd.DataFrame:
    """ESBD history: one row per day with a diary reading, columns
    highs / lows / issues / esbd. Empty frame when no ESBD rows exist yet."""
    cols = {"nyse_new_highs": "highs", "nyse_new_lows": "lows",
            "nyse_issues_traded": "issues", "esbd": "esbd"}
    if "esbd" not in obs.columns:
        return pd.DataFrame(columns=["highs", "lows", "issues", "esbd"])
    out = obs[[c for c in cols if c in obs.columns]].rename(columns=cols)
    return out.dropna(subset=["esbd"]).sort_index()


def esbd_latest(obs: pd.DataFrame) -> dict:
    """Latest ESBD reading with both versions' signal states.

    No ESBD rows yet -> value None, fixed/statistical "No reading" /
    "building history", building_history True. A missing reading is never
    zero or "Neutral".
    """
    series = esbd_series(obs)
    mean, sd, n = esbd_stats(series["esbd"]) if len(series) else (None, None, 0)
    if len(series) == 0:
        return {"date": None, "value": None, "highs": None, "lows": None,
                "issues": None, "fixed": "No reading",
                "statistical": "building history",
                "mean": None, "sd": None, "n": 0, "building_history": True}
    last = series.iloc[-1]
    value = float(last["esbd"])
    return {
        "date": series.index[-1],
        "value": value,
        "highs": (None if pd.isna(last["highs"]) else float(last["highs"])),
        "lows": (None if pd.isna(last["lows"]) else float(last["lows"])),
        "issues": (None if pd.isna(last["issues"]) else float(last["issues"])),
        "fixed": classify_esbd_fixed(value),
        "statistical": classify_esbd_statistical(value, mean, sd, n),
        "mean": mean, "sd": sd, "n": n,
        "building_history": n < ESBD_MIN_HISTORY,
    }


# $NAHL extreme bottoms, supplied by the user (2026-11-19) — saved so the
# card can show how close the current close is to a bottom. No dates were
# supplied and none are invented. Note the two -1040 entries are kept as
# listed (Covid lows and Bear Market lows both at -1040).
NAHL_EXTREMES = [
    {"value": -1040, "label": "Covid lows"},
    {"value": -1040, "label": "Bear Market lows"},
    {"value": -905, "label": "Tariff lows"},
]

NAHL_WMA_PERIOD = 9


def nahl_latest(obs: pd.DataFrame) -> dict:
    """Latest $NAHL close + 9-day WMA signal + distance to saved bottoms.

    No $NAHL rows yet -> close None, "No reading". WMA is None (and
    building_history True) until 9 closes exist. Bullish = close above
    the 9-day WMA; fresh_cross is True only on a fresh cross up
    (yesterday's close at/below its WMA, today's above) — needs 10
    closes. Distance is signed: close minus extreme, so positive means
    above that bottom; nearest is by absolute distance.
    """
    if "nahl" not in obs.columns:
        s = pd.Series(dtype=float)
    else:
        s = obs["nahl"].dropna().sort_index()
    n = len(s)
    if n == 0:
        return {"date": None, "close": None, "wma9": None, "n": 0,
                "bullish": None, "fresh_cross": None,
                "building_history": True,
                "extremes": [{"value": e["value"], "label": e["label"],
                              "distance": None} for e in NAHL_EXTREMES],
                "nearest": None}
    close = float(s.iloc[-1])
    wma9 = wma(s.values, NAHL_WMA_PERIOD)
    prev_wma = wma(s.values[:-1], NAHL_WMA_PERIOD) if n >= 10 else None
    prev_close = float(s.iloc[-2]) if n >= 2 else None
    bullish = None if wma9 is None else close > wma9
    fresh_cross = None
    if bullish is True and prev_wma is not None and prev_close is not None:
        fresh_cross = prev_close <= prev_wma
    extremes = [{"value": e["value"], "label": e["label"],
                 "distance": close - e["value"]} for e in NAHL_EXTREMES]
    nearest = min(extremes, key=lambda e: abs(e["distance"]))
    return {"date": s.index[-1], "close": close, "wma9": wma9, "n": n,
            "bullish": bullish, "fresh_cross": fresh_cross,
            "building_history": wma9 is None,
            "extremes": extremes, "nearest": nearest}


def bpnya_latest(obs: pd.DataFrame) -> dict:
    """Latest $BPNYA close + reversal signal state.

    No $BPNYA rows yet -> close None, state "neutral", low/trigger None.
    The signal is computed from the stored closes by
    calcs.bpnya_signal: armed below 31, bullish at low * 1.06.
    `pct_above_low` is the close's % rise above the armed low (None
    while neutral with no low).
    """
    if "bpnya" not in obs.columns:
        s = pd.Series(dtype=float)
    else:
        s = obs["bpnya"].dropna().sort_index()
    if len(s) == 0:
        return {"date": None, "close": None, "state": "neutral",
                "low": None, "trigger": None, "armed_since": None,
                "triggered_today": False, "pct_above_low": None}
    sig = bpnya_signal(s)
    close = float(s.iloc[-1])
    pct = (None if sig["low"] is None
           else (close / sig["low"] - 1) * 100)
    return {"date": s.index[-1], "close": close, **sig,
            "pct_above_low": pct}


def mcc_latest(obs: pd.DataFrame) -> dict:
    """Latest McClellan card reading: DVOL% + McC OSC + prior + change,
    plus the second-row Summation Index (SUMM + prior + change).

    All values are stored observations from mcoscillator.com; the
    McC OSC and McC SUMM are published by the site, never recomputed.
    SUMM is the running sum of OSC. No rows yet -> everything None.
    `change` is McC OSC minus PRIOR McC OSC; `summ_change` is McC
    SUMM minus PRIOR McC SUMM. A day with OSC rows but no SUMM rows
    yet (pre-backfill shape) returns summ fields None, never zero.
    """
    if "mcc_osc" not in obs.columns:
        s = pd.Series(dtype=float)
    else:
        s = obs["mcc_osc"].dropna().sort_index()
    if len(s) == 0:
        return {"date": None, "up_volume": None, "down_volume": None,
                "dvol_pct": None, "mcc_osc": None, "prior_mcc_osc": None,
                "change": None, "mcc_summ": None,
                "prior_mcc_summ": None, "summ_change": None}
    last = s.index[-1]

    def _at(code):
        if code not in obs.columns:
            return None
        v = obs[code].dropna()
        return None if last not in v.index else float(v.loc[last])

    osc = float(s.loc[last])
    prior = _at("mcc_osc_prior")
    summ = _at("mcc_summ")
    prior_summ = _at("mcc_summ_prior")
    return {"date": last,
            "up_volume": _at("nyse_up_volume"),
            "down_volume": _at("nyse_down_volume"),
            "dvol_pct": _at("dvol_pct"),
            "mcc_osc": osc,
            "prior_mcc_osc": prior,
            "change": None if prior is None else osc - prior,
            "mcc_summ": summ,
            "prior_mcc_summ": prior_summ,
            "summ_change": (None if summ is None or prior_summ is None
                            else summ - prior_summ)}


def mcc_summ_history(obs: pd.DataFrame) -> pd.DataFrame:
    """McClellan Summation history: date-indexed frame, column summ.

    One row per day with a stored mcc_summ value (164 days after the
    2026-03-31 -> 2026-11-20 backfill). Empty frame with the summ
    column when no SUMM rows exist yet."""
    if "mcc_summ" not in obs.columns:
        return pd.DataFrame(columns=["summ"])
    out = obs[["mcc_summ"]].dropna().sort_index().rename(
        columns={"mcc_summ": "summ"})
    return out


# --- Bear Catcher (BCC) — Shrewd'm Mechanical Investing board ---
# BCC = SMA slope (bit 1) + Nasdaq NH/NL WMA (bit 2) + DBE 99-day
# high (bit 4). SPY closes come from the prices table (source=
# 'yfinance' only — the table also holds workbook rows per date;
# callers pass the yfinance series, e.g. yf_closes(conn)["spy_close"]).
# $NAHL closes come from the observations pivot. History starts on
# the first day all three bits are computable (2026-11-17: first day
# with 9 $NAHL closes). No backfill: $NAHL has no Yahoo history.

def _bcc_rows(spy: pd.Series, obs: pd.DataFrame) -> list[dict]:
    """Full per-day BCC detail rows, oldest first.

    One row per trading day with both a SPY close and a $NAHL close
    where all three bits are computable. The detail is computed by
    replaying the truncated series up to each day, so history and
    latest can never drift apart. Returns [] when nothing is
    computable yet.
    """
    if spy is None or obs is None or "nahl" not in obs.columns:
        return []
    s = spy.dropna().sort_index()
    n = obs["nahl"].dropna().sort_index()
    if len(s) == 0 or len(n) == 0:
        return []
    rows = []
    for d in sorted(set(s.index) & set(n.index)):
        s_upto = s.loc[:d]
        n_upto = n.loc[:d]
        sma = sma_slope_bit(s_upto)
        dbe = dbe_flag(s_upto)
        wma9 = wma(n_upto.values, BCC_NHNL_WMA_PERIOD)
        nh = nhnl_bit(wma9)
        value = bcc_value(sma["bit"], nh, dbe["bit"])
        if value is None:
            continue
        rows.append({
            "date": pd.Timestamp(d),
            "bcc": value,
            "interpretation": bcc_interpretation(value),
            "sma": sma["bit"],
            "sma200_today": sma["sma_today"],
            "sma200_lag": sma["sma_lag"],
            "sma200_lag_date": sma["lag_date"],
            "nhnl": nh,
            "nahl_wma9": wma9,
            "nahl_close": float(n_upto.iloc[-1]),
            "dbe": dbe["bit"],
            "last_new_high": dbe["last_new_high"],
            "days_since_new_high": dbe["days_since"],
            "new_highs_in_window": dbe["count_in_window"],
        })
    return rows


def bcc_history(spy: pd.Series, obs: pd.DataFrame) -> pd.DataFrame:
    """BCC history: date-indexed frame with bcc + the three bits.

    Empty frame (columns bcc/sma/nhnl/dbe) when no day is computable
    yet — e.g. fewer than 9 $NAHL closes.
    """
    rows = _bcc_rows(spy, obs)
    if not rows:
        return pd.DataFrame(columns=["bcc", "sma", "nhnl", "dbe"])
    out = pd.DataFrame(rows).set_index("date").sort_index()
    return out[["bcc", "sma", "nhnl", "dbe"]]


def bcc_latest(spy: pd.Series, obs: pd.DataFrame) -> dict:
    """Latest BCC reading: value + interpretation + the three bits
    with their underlying numbers.

    No computable day yet -> bcc None, building_history True, and
    n_nahl (stored $NAHL closes) so the page can say "5 of 9
    closes". Never raises on empty input.
    """
    n_nahl = 0
    if obs is not None and "nahl" in obs.columns:
        n_nahl = len(obs["nahl"].dropna())
    rows = _bcc_rows(spy, obs)
    if not rows:
        return {"date": None, "bcc": None, "interpretation": None,
                "sma": None, "sma200_today": None, "sma200_lag": None,
                "sma200_lag_date": None, "nhnl": None, "nahl_wma9": None,
                "nahl_close": None, "dbe": None, "last_new_high": None,
                "days_since_new_high": None, "new_highs_in_window": None,
                "building_history": True, "n_nahl": n_nahl,
                "n_days": 0}
    last = dict(rows[-1])
    last.update({"building_history": False, "n_nahl": n_nahl,
                 "n_days": len(rows)})
    return last


# --- Top Gauge — market-top gauge (evidence-first selection) ---
# Primary: QQQ new 99-day closing high AND $USHL < 0 on the same day.
# Confirming leg: the same rule on SPY. Secondary readout: SPY new
# 99-day high AND $SPXA50R < 50. All three replay from stored data
# each call (yfinance closes + observations pivot); no state file.
# A missing breadth reading on a day makes that leg false — never
# carried forward. Full replay + evidence:
# docs/TOP_GAUGE_RESEARCH.md.
TOP_USHL_THRESHOLD = 0.0
TOP_SPXA50R_THRESHOLD = 50.0


def _top_gauge_rows(closes, obs, breadth_code, threshold) -> list[dict]:
    """Replay one Top Gauge leg: one row per fire day, oldest first.

    {date, close, breadth, drawdown_20} — drawdown_20 is the min
    close over the next 20 sessions vs the fire-date close (None
    until 20 forward sessions exist). Returns [] when nothing is
    computable yet.
    """
    if closes is None or obs is None or breadth_code not in obs.columns:
        return []
    s = pd.Series(closes).dropna().sort_index()
    b = obs[breadth_code].dropna().sort_index()
    if len(s) == 0 or len(b) == 0:
        return []
    new_high = is_new_high(s)
    rows = []
    for d in sorted(set(s.index) & set(b.index)):
        if not bool(new_high.loc[d]):
            continue
        bv = float(b.loc[d])
        if not bv < threshold:
            continue
        rows.append({"date": pd.Timestamp(d), "close": float(s.loc[d]),
                     "breadth": bv,
                     "drawdown_20": forward_drawdown(s, d)})
    return rows


def top_gauge_history(qqq, obs) -> pd.DataFrame:
    """QQQ Top Gauge fires: date-indexed frame, columns close / ushl /
    drawdown_20. Empty frame with those columns when no fire exists yet."""
    rows = _top_gauge_rows(qqq, obs, "ushl", TOP_USHL_THRESHOLD)
    if not rows:
        return pd.DataFrame(columns=["close", "ushl", "drawdown_20"])
    out = pd.DataFrame(rows).set_index("date").sort_index()
    out = out.rename(columns={"breadth": "ushl"})
    return out[["close", "ushl", "drawdown_20"]]


def top_gauge_spy_history(spy, obs) -> pd.DataFrame:
    """SPY confirming-leg fires: same shape as top_gauge_history."""
    rows = _top_gauge_rows(spy, obs, "ushl", TOP_USHL_THRESHOLD)
    if not rows:
        return pd.DataFrame(columns=["close", "ushl", "drawdown_20"])
    out = pd.DataFrame(rows).set_index("date").sort_index()
    out = out.rename(columns={"breadth": "ushl"})
    return out[["close", "ushl", "drawdown_20"]]


def top_gauge_secondary_history(spy, obs) -> pd.DataFrame:
    """Secondary-readout fires (SPY new high & $SPXA50R < 50):
    date-indexed frame, columns close / spxa50r / drawdown_20."""
    rows = _top_gauge_rows(spy, obs, "spxa50r", TOP_SPXA50R_THRESHOLD)
    if not rows:
        return pd.DataFrame(columns=["close", "spxa50r", "drawdown_20"])
    out = pd.DataFrame(rows).set_index("date").sort_index()
    out = out.rename(columns={"breadth": "spxa50r"})
    return out[["close", "spxa50r", "drawdown_20"]]


def top_gauge_latest(qqq, spy, obs) -> dict:
    """Latest Top Gauge state: QQQ primary + SPY confirming leg +
    secondary readout.

    `date` is the latest QQQ close date. `firing` is True only when
    that date itself fired. `days_since_last_fire` counts trading
    days from the last fire to the latest close (0 when firing).
    `building_history` is True while fewer than 100 QQQ closes exist
    (a new high needs 99 prior sessions) or no $USHL readings exist
    at all — the gauge cannot be evaluated yet. A long silence with
    enough history is not building: it is silent. Never raises on
    empty input.
    """
    q = (pd.Series(dtype=float) if qqq is None
         else pd.Series(qqq).dropna().sort_index())
    s = (pd.Series(dtype=float) if spy is None
         else pd.Series(spy).dropna().sort_index())
    q_rows = _top_gauge_rows(q, obs, "ushl", TOP_USHL_THRESHOLD)
    s_rows = _top_gauge_rows(s, obs, "ushl", TOP_USHL_THRESHOLD)
    sec_rows = _top_gauge_rows(s, obs, "spxa50r", TOP_SPXA50R_THRESHOLD)
    ushl = (pd.Series(dtype=float) if obs is None
            or "ushl" not in obs.columns
            else obs["ushl"].dropna().sort_index())
    building = len(q) < TOP_NEW_HIGH_WINDOW + 1 or len(ushl) == 0
    if len(q) == 0:
        return {"date": None, "firing": False,
                "days_since_last_fire": None, "qqq_close": None,
                "ushl": None, "spy_date": None, "spy_firing": False,
                "spy_days_since_last_fire": None, "spy_close": None,
                "secondary_last_fire": None,
                "secondary_days_since_last_fire": None,
                "n_fires": 0, "building_history": True}

    def _days_since(fire_dates, series):
        if not fire_dates or len(series) == 0:
            return None
        return int(series.index.get_loc(series.index[-1])
                   - series.index.get_loc(fire_dates[-1]))

    last = q.index[-1]
    spy_last = s.index[-1] if len(s) else None
    return {
        "date": last,
        "firing": last in [r["date"] for r in q_rows],
        "days_since_last_fire": _days_since(
            [r["date"] for r in q_rows], q),
        "qqq_close": float(q.loc[last]),
        "ushl": (None if last not in ushl.index
                 else float(ushl.loc[last])),
        "spy_date": spy_last,
        "spy_firing": (spy_last in [r["date"] for r in s_rows]
                       if spy_last is not None else False),
        "spy_days_since_last_fire": _days_since(
            [r["date"] for r in s_rows], s),
        "spy_close": (None if spy_last is None
                      else float(s.loc[spy_last])),
        "secondary_last_fire": (sec_rows[-1]["date"] if sec_rows else None),
        "secondary_days_since_last_fire": _days_since(
            [r["date"] for r in sec_rows], s),
        "n_fires": len(q_rows),
        "building_history": building,
    }


# --- Equal-weight participation readout ---
# qqq_ratio = QQQE / QQQ, rsp_ratio = RSP / SPY (unadjusted yfinance
# closes). Display ONLY — the replay in docs/EQUAL_WEIGHT_SUMM_PLAN.md
# proved no rule on these ratios works as a top signal, so there is no
# fire rule, no band, no score. Per ratio: latest value, % below its
# 99-day high, % vs its 50-day MA (same window definitions as the Top
# Gauge). Full replay from stored prices each call; no state file.
# Empty input returns Nones, never raises.
PARTICIPATION_COLUMNS = ["qqq", "qqq_pct_below_99d_high",
                         "qqq_pct_vs_50d_ma", "rsp",
                         "rsp_pct_below_99d_high", "rsp_pct_vs_50d_ma"]


def participation_closes(conn: sqlite3.Connection) -> pd.DataFrame:
    """QQQE/QQQ/RSP/SPY closes for the participation readout.

    The standard yfinance rows PLUS the pre-Dec-2024 QQQ/SPY seed
    rows (source='yfinance-early', stored by run_stage2 — see
    prices.PARTICIPATION_SEED_*). The seed is what lets the ratio
    99-day window cover Feb 19, 2025; it is deliberately excluded
    from yf_closes() so the Top Gauge replay window does not move.
    Always returns the four columns (possibly empty). Only the
    participation readout reads this — every other consumer uses
    yf_closes()."""
    q = ("SELECT date, ticker, close FROM prices WHERE "
         "ticker IN ('QQQE','QQQ','RSP','SPY') AND "
         "source IN ('yfinance','yfinance-early')")
    df = pd.read_sql(q, conn, parse_dates=["date"])
    mapping = {"QQQE": "qqqe_close", "QQQ": "qqq_close",
               "RSP": "rsp_close", "SPY": "spy_close"}
    df["indicator"] = df["ticker"].map(mapping)
    piv = df.pivot(index="date", columns="indicator", values="close")
    piv = piv.sort_index()
    for col in ("qqqe_close", "qqq_close", "rsp_close", "spy_close"):
        if col not in piv.columns:
            piv[col] = pd.Series(dtype=float)
    return piv[["qqqe_close", "qqq_close", "rsp_close", "spy_close"]]


def participation_history(qqqe, qqq, rsp, spy) -> pd.DataFrame:
    """Participation history: date-indexed frame with both ratios and
    their two readouts per day. One row per day with both closes of a
    ratio; the pct readouts are NaN until their window is full (99
    sessions for the high, 50 for the MA). Empty frame with the six
    columns when nothing is computable yet."""
    q = ratio_series(qqqe, qqq)
    r = ratio_series(rsp, spy)
    if len(q) == 0 and len(r) == 0:
        return pd.DataFrame(columns=PARTICIPATION_COLUMNS)
    out = pd.DataFrame({
        "qqq": q,
        "qqq_pct_below_99d_high": pct_below_99d_high(q),
        "qqq_pct_vs_50d_ma": pct_vs_50d_ma(q),
        "rsp": r,
        "rsp_pct_below_99d_high": pct_below_99d_high(r),
        "rsp_pct_vs_50d_ma": pct_vs_50d_ma(r),
    }).sort_index()
    return out[PARTICIPATION_COLUMNS]


def participation_latest(qqqe, qqq, rsp, spy) -> dict:
    """Latest participation reading: both ratios with value + % below
    99-day high + % vs 50-day MA.

    `date` is the latest date with a ratio value. `building_history`
    is True while either ratio has fewer than 99 aligned sessions
    (the % below 99-day high is not computable yet) — the values are
    still reported, the pct fields are None. No ratio values at all
    -> everything None, building_history True. Never raises on empty
    input."""
    hist = participation_history(qqqe, qqq, rsp, spy)
    empty = {"date": None,
             "qqq": {"value": None, "pct_below_99d_high": None,
                     "pct_vs_50d_ma": None},
             "rsp": {"value": None, "pct_below_99d_high": None,
                     "pct_vs_50d_ma": None},
             "building_history": True}
    if len(hist) == 0:
        return empty
    last = hist.index[-1]

    def _cell(prefix):
        row = hist.loc[last]
        return {
            "value": (None if pd.isna(row[prefix])
                      else float(row[prefix])),
            "pct_below_99d_high": (
                None if pd.isna(row[f"{prefix}_pct_below_99d_high"])
                else float(row[f"{prefix}_pct_below_99d_high"])),
            "pct_vs_50d_ma": (
                None if pd.isna(row[f"{prefix}_pct_vs_50d_ma"])
                else float(row[f"{prefix}_pct_vs_50d_ma"])),
        }

    q = _cell("qqq")
    r = _cell("rsp")
    building = (q["pct_below_99d_high"] is None
                or r["pct_below_99d_high"] is None)
    return {"date": last, "qqq": q, "rsp": r,
            "building_history": building}


# --- Hindenburg Omen (canonical Miekka definition) ---
# Live gauge; history builds forward from 2026-11-16 (WSJ diary
# readings) — no backtest is possible, and the stored history has
# ZERO fires (every diary day fails C1 on the new-highs leg). ^NYA
# closes come from the prices table (source='yfinance'); diary counts
# + McClellan OSC from the observations pivot. A missing reading on a
# day makes that leg false — never carried forward. Status: INACTIVE
# / UNCONFIRMED / CONFIRMED from fires in the last 36 calendar days.
# Full replay each call (no state file).
HINDENBURG_DIARY_CODES = ("nyse_new_highs", "nyse_new_lows",
                          "nyse_issues_traded")


def _hindenburg_rows(nya, obs) -> list[dict]:
    """Replay: one row per day with a diary reading (highs/lows/issues
    all present), oldest first. Each row carries the day's inputs plus
    the four conditions and the fire flag. Returns [] when nothing is
    computable yet."""
    if nya is None or obs is None:
        return []
    nya_s = pd.Series(nya).dropna().sort_index()
    if any(c not in obs.columns for c in HINDENBURG_DIARY_CODES):
        return []
    d = obs[list(HINDENBURG_DIARY_CODES)].dropna().sort_index()
    if len(d) == 0:
        return []
    rising = ma50_rising(nya_s)
    osc = (pd.Series(dtype=float) if "mcc_osc" not in obs.columns
           else obs["mcc_osc"].dropna().sort_index())
    rows = []
    for dt in d.index:
        highs = float(d.loc[dt, "nyse_new_highs"])
        lows = float(d.loc[dt, "nyse_new_lows"])
        issues = float(d.loc[dt, "nyse_issues_traded"])
        idx = rising.index[rising.index <= dt]
        is_rising = bool(rising.loc[idx[-1]]) if len(idx) else False
        mcc = None if dt not in osc.index else float(osc.loc[dt])
        cond = hindenburg_conditions(highs, lows, issues, is_rising, mcc)
        rows.append({"date": pd.Timestamp(dt), "highs": highs,
                     "lows": lows, "issues": issues,
                     "nh_pct": cond["nh_pct"], "nl_pct": cond["nl_pct"],
                     "ma_rising": is_rising, "mcc_osc": mcc,
                     "c1": cond["c1"], "c2": cond["c2"],
                     "c3": cond["c3"], "c4": cond["c4"],
                     "fire": cond["fire"]})
    return rows


def hindenburg_history(nya, obs) -> pd.DataFrame:
    """Hindenburg Omen fires: date-indexed frame, columns nh_pct /
    nl_pct / ma_rising / mcc_osc / highs / lows / issues. Empty frame
    with those columns when no fire exists yet (the stored history
    has none)."""
    rows = [r for r in _hindenburg_rows(nya, obs) if r["fire"]]
    cols = ["nh_pct", "nl_pct", "ma_rising", "mcc_osc", "highs",
            "lows", "issues"]
    if not rows:
        return pd.DataFrame(columns=cols)
    out = pd.DataFrame(rows).set_index("date").sort_index()
    return out[cols]


def hindenburg_latest(nya, obs) -> dict:
    """Latest Hindenburg Omen state, evaluated on the latest diary
    date. `status` is INACTIVE / UNCONFIRMED / CONFIRMED from fires
    in the last 36 calendar days. `days_since_last_fire` is calendar
    days from the last fire to the latest diary date (None when never
    fired). `building_history` is True while fewer than 100 ^NYA
    closes exist (the 50-day MA vs 50 sessions earlier is not
    computable) or no diary readings exist at all. Never raises on
    empty input."""
    rows = _hindenburg_rows(nya, obs)
    nya_s = (pd.Series(dtype=float) if nya is None
             else pd.Series(nya).dropna().sort_index())
    building = (len(nya_s) < HINDENBURG_MA_WINDOW + HINDENBURG_MA_LAG
                or len(rows) == 0)
    empty = {"date": None, "status": "INACTIVE", "fires_in_window": 0,
             "days_since_last_fire": None,
             "highs": None, "lows": None, "issues": None,
             "conditions": {"nh_pct": None, "nl_pct": None,
                            "ma_rising": None, "mcc_osc": None,
                            "highs_cap_ok": None, "c1": False,
                            "c2": False, "c3": False, "c4": False},
             "building_history": True}
    if not rows:
        return empty
    last = rows[-1]
    latest = last["date"]
    fires = [r["date"] for r in rows if r["fire"]]
    in_window = [f for f in fires
                 if 0 <= (latest - f).days <= HINDENBURG_CONFIRM_DAYS]
    return {
        "date": latest,
        "status": hindenburg_status(fires, latest),
        "fires_in_window": len(in_window),
        "days_since_last_fire": (
            None if not fires else int((latest - fires[-1]).days)),
        "highs": last["highs"], "lows": last["lows"],
        "issues": last["issues"],
        "conditions": {"nh_pct": last["nh_pct"], "nl_pct": last["nl_pct"],
                       "ma_rising": last["ma_rising"],
                       "mcc_osc": last["mcc_osc"],
                       "highs_cap_ok": last["c4"], "c1": last["c1"],
                       "c2": last["c2"], "c3": last["c3"],
                       "c4": last["c4"]},
        "building_history": building,
    }


# --- Yield curve (3M-10Y inversion gauge) ---
# Spread = ^IRX (13-week Treasury bill yield) minus ^TNX (10-year
# Treasury note yield), in percentage points, from unadjusted Yahoo
# closes stored in the prices table (source='yfinance'). Inversion =
# spread strictly above zero. The user's rule: an inversion must
# have occurred within the preceding 24 months. Replay 1962-2026
# (docs/YIELD_CURVE_PLAN.md): 24 merged episodes; 8 of 8 NBER
# recessions since 1969 were preceded by an inversion (lag 5-16
# months) — and so were two non-recessions (1966; 2022-2024, the
# longest/deepest on record, no recession so far). A conditions
# gauge, not a timing signal. Full replay from stored prices each
# call; no state file. Empty input returns Nones / NO DATA, never
# raises. NOTE: Yahoo prints a carried value on bond-market holidays
# (FRED leaves the day blank); the stored value is used as
# published, never adjusted here.


def _yield_curve_rows(irx, tnx) -> list[dict]:
    """Replay: one row per day with both yields present, oldest first.

    Each row carries the day's ^IRX / ^TNX closes plus the spread.
    Returns [] when nothing is computable yet."""
    if irx is None or tnx is None:
        return []
    a = pd.Series(irx).dropna().sort_index()
    b = pd.Series(tnx).dropna().sort_index()
    common = a.index.intersection(b.index).sort_values()
    rows = []
    for dt in common:
        rows.append({"date": pd.Timestamp(dt),
                     "irx": float(a.loc[dt]), "tnx": float(b.loc[dt]),
                     "spread": float(a.loc[dt]) - float(b.loc[dt])})
    return rows


def yield_curve_spread_series(irx, tnx) -> "pd.Series":
    """The aligned spread series (^IRX - ^TNX), oldest first.

    Single replay path: the episodes, the latest state and the
    chart's trailing-10-year window all derive from this series."""
    rows = _yield_curve_rows(irx, tnx)
    if not rows:
        return pd.Series(dtype=float)
    return pd.Series({r["date"]: r["spread"] for r in rows}).sort_index()


def yield_curve_history(irx, tnx) -> pd.DataFrame:
    """Merged inversion episodes: date-indexed by episode start,
    columns end / span_days / inverted_days / max_spread /
    max_spread_date. Empty frame with those columns when no
    inversion day exists yet."""
    cols = ["end", "span_days", "inverted_days", "max_spread",
            "max_spread_date"]
    eps = yield_curve_episodes(yield_curve_spread_series(irx, tnx))
    if not eps:
        return pd.DataFrame(columns=cols)
    out = pd.DataFrame(eps).set_index("start").sort_index()
    return out[cols]


def yield_curve_recent(irx, tnx, years: int = 10) -> pd.DataFrame:
    """Trailing-`years` daily spreads for the chart: date-indexed
    frame with a single `spread` column. Empty frame with that
    column when nothing is stored yet."""
    s = yield_curve_spread_series(irx, tnx)
    if len(s) == 0:
        return pd.DataFrame(columns=["spread"])
    cutoff = s.index[-1] - pd.DateOffset(years=years)
    out = s.loc[s.index >= cutoff].to_frame("spread").sort_index()
    return out


def yield_curve_latest(irx, tnx) -> dict:
    """Latest yield-curve state, evaluated on the latest date with
    both yields stored.

    `status` is INVERTED NOW / INVERTED WITHIN 24 MONTHS / NO
    INVERSION IN 24 MONTHS / NO DATA (empty input). `months_since_
    last_inversion` is calendar days / 30.4375. `building_history`
    is True while no spread day exists at all (nothing stored yet);
    the 24-month window itself needs no warmup — a short series
    simply has fewer inversion days in it. Never raises on empty
    input."""
    rows = _yield_curve_rows(irx, tnx)
    empty = {"date": None, "irx": None, "tnx": None, "spread": None,
             "inverted": None, "last_inversion_date": None,
             "months_since_last_inversion": None,
             "inversion_days_in_window": 0,
             "max_spread_in_window": None, "status": "NO DATA",
             "building_history": True}
    if not rows:
        return empty
    spread = yield_curve_spread_series(irx, tnx)
    st = yield_curve_status(
        spread, lookback_months=YIELD_CURVE_LOOKBACK_MONTHS)
    last = rows[-1]
    return {
        "date": st["date"],
        "irx": last["irx"],
        "tnx": last["tnx"],
        "spread": st["spread"],
        "inverted": st["inverted"],
        "last_inversion_date": st["last_inversion_date"],
        "months_since_last_inversion": st["months_since_last_inversion"],
        "inversion_days_in_window": st["inversion_days_in_window"],
        "max_spread_in_window": st["max_spread_in_window"],
        "status": st["status"],
        "building_history": False,
    }


# --- VIX capitulation (user's 20y backtest) ---
# Metrics are recomputed from the stored ^VIX OHLC + ^VIX3M closes
# (vix_history table, NOT the observations pivot). Definitions
# verified exact against the backtest file: 10d SMA = rolling 10-day
# mean of closes; "21d low" = lowest CLOSE of the last 21 trading
# days; Ratio = VIX close / VIX3M close. Ranks are rank 1 = highest
# over the whole stored history.

def vix_frame(conn) -> pd.DataFrame:
    """The VIX history table as a date-indexed DataFrame.

    The 20y backtest lives in its own table (vix_history), not in
    the observations pivot, so its 2006-2026 range never leaks into
    the workbook's date range, day counts or latest-date logic.
    """
    return pd.read_sql(
        "SELECT date, vix_open, vix_high, vix_low, vix_close, "
        "vix3m_close FROM vix_history ORDER BY date",
        conn, index_col="date", parse_dates=["date"])


def _vix_series(vf: pd.DataFrame) -> dict:
    """Aligned VIX series from the history frame (may be empty)."""
    out = {}
    for code in ("vix_open", "vix_high", "vix_low", "vix_close",
                 "vix3m_close"):
        out[code] = (pd.Series(dtype=float) if code not in vf.columns
                     else vf[code].dropna().sort_index())
    closes = out["vix_close"]
    out["sma10"] = closes.rolling(10).mean().dropna()
    out["low21"] = closes.rolling(21).min().dropna()
    out["pct_vs_sma"] = ((closes / out["sma10"] - 1) * 100).dropna()
    out["pct_vs_21d_low"] = ((closes / out["low21"] - 1) * 100).dropna()
    out["ratio"] = (closes / out["vix3m_close"]).dropna()
    return out


def vix_latest(vf: pd.DataFrame) -> dict:
    """Latest VIX capitulation reading: six metrics + ranks + signal.

    No VIX rows yet -> everything None. `top_pct` is rank / N * 100
    over the stored history (N grows as nightly updates append).
    """
    s = _vix_series(vf)
    closes = s["vix_close"]
    if len(closes) == 0:
        return {"date": None, "open": None, "high": None, "low": None,
                "close": None, "sma10": None, "pct_vs_sma": None,
                "pct_vs_21d_low": None, "vix3m": None, "ratio": None,
                "ranks": {}, "top_pct": {}, "n": 0, "signal": None}
    last = closes.index[-1]
    sma10 = float(s["sma10"].loc[last])
    low21 = float(s["low21"].loc[last])
    close = float(closes.loc[last])
    vix3m = float(s["vix3m_close"].loc[last])
    metrics = {"vix_close": close, "sma10": sma10,
               "pct_vs_sma": (close / sma10 - 1) * 100,
               "pct_vs_21d_low": (close / low21 - 1) * 100,
               "vix3m": vix3m, "ratio": close / vix3m}
    series = {"vix_close": closes, "sma10": s["sma10"],
              "pct_vs_sma": s["pct_vs_sma"],
              "pct_vs_21d_low": s["pct_vs_21d_low"],
              "vix3m": s["vix3m_close"], "ratio": s["ratio"]}
    ranks, top_pct = {}, {}
    for key, value in metrics.items():
        n = len(series[key])
        r = vix_rank_desc(series[key], value)
        ranks[key] = r
        top_pct[key] = round(r / n * 100, 1)
    sig = vix_signal(float(s["vix_low"].loc[last]), close,
                     float(s["vix_open"].loc[last]), sma10)
    return {"date": last, "open": float(s["vix_open"].loc[last]),
            "high": float(s["vix_high"].loc[last]),
            "low": float(s["vix_low"].loc[last]), "close": close,
            "sma10": sma10, "pct_vs_sma": metrics["pct_vs_sma"],
            "pct_vs_21d_low": metrics["pct_vs_21d_low"],
            "vix3m": vix3m, "ratio": metrics["ratio"],
            "ranks": ranks, "top_pct": top_pct,
            "n": len(closes), "signal": sig}


def vix_episodes(vf: pd.DataFrame) -> dict:
    """Best day per separate episode, top 10, for each of the six
    VIX metrics. Episodes are separated by VIX_EPISODE_GAP (59)
    trading days — the gap recovered from the user's own lists.
    Returns {metric: [(date_str, value), ...]} in value order.
    """
    s = _vix_series(vf)
    series = {"vix_close": s["vix_close"], "sma10": s["sma10"],
              "pct_vs_sma": s["pct_vs_sma"],
              "pct_vs_21d_low": s["pct_vs_21d_low"],
              "vix3m": s["vix3m_close"], "ratio": s["ratio"]}
    out = {}
    for key, values in series.items():
        out[key] = [(str(pd.Timestamp(d).date()), round(v, 2))
                    for d, v in vix_top_episodes(values)]
    return out


def vix_trigger_episodes(vf: pd.DataFrame) -> list[dict]:
    """Past episodes when all three signal conditions held, most
    recent first. Trigger days within VIX_EPISODE_GAP (59) trading
    days of each other belong to one episode (same separation as
    the best-day lists). Each episode: first/last date, trigger
    days, highest VIX close inside it.
    """
    s = _vix_series(vf)
    closes = s["vix_close"]
    if len(closes) == 0:
        return []
    # Reindex to the full close index first: pandas 3 refuses to
    # compare Series with non-identical labels (sma10 starts 9 rows
    # in), and the first rows are NaN -> not triggers either way.
    sma10 = s["sma10"].reindex(closes.index)
    trig = ((s["vix_low"].reindex(closes.index) > sma10)
            & (closes >= sma10 * 1.10)
            & (closes < s["vix_open"].reindex(closes.index))).dropna()
    days = trig[trig].index.tolist()
    if not days:
        return []
    pos = {d: i for i, d in enumerate(closes.index)}
    groups, cur = [], [days[0]]
    for d in days[1:]:
        if pos[d] - pos[cur[-1]] > VIX_EPISODE_GAP:
            groups.append(cur)
            cur = [d]
        else:
            cur.append(d)
    groups.append(cur)
    out = []
    for g in groups:
        out.append({"first": str(pd.Timestamp(g[0]).date()),
                    "last": str(pd.Timestamp(g[-1]).date()),
                    "days": len(g),
                    "max_close": round(float(closes.loc[g].max()), 2)})
    return out[::-1]


def staleness(obs: pd.DataFrame) -> dict:
    """What the dashboard header shows about data freshness."""
    last = latest_date(obs)
    # Market days are ET days: this VM runs on UTC, so date.today()
    # flips to the next calendar day at 19:00 ET. Count in
    # America/New_York so the value is stable across the 6pm and
    # 10pm builds of the same trading day — a UTC flip at 10pm
    # changed the export content hash and forced a rebuild on a
    # quiet night (2026-11-24).
    today = pd.Timestamp(
        dt.datetime.now(dt.timezone.utc).astimezone(
            ZoneInfo("America/New_York")).date())
    # Trading days are weekdays; a Friday last-date on a Sunday is 0 days stale.
    return {
        "last_data_date": last,
        "today": today,
        "calendar_days_old": (today - last).days,
        "discontinued": {
            "bull_bear": last_value_date(obs, "bull_bear"),
            "cpc": last_value_date(obs, "cpc"),
        },
    }

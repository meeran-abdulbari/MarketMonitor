"""Build the static-data export for the hosted (web artifact) dashboard.

Reads the verified SQLite store and writes dashboard/static_data.json with
EVERYTHING the page needs precomputed — the artifact builder embeds this
file verbatim and must NOT recompute values (SMA calendar-window semantics,
EMA same-day vs the workbook's 1-day lag, and the two live-sheet
corrections are all baked in here; see docs/STAGE2_REPORT.md).

Run: ./venv/bin/python scripts/build_static.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from market_monitor import dashboard_data as dd  # noqa: E402
from market_monitor.calcs import BCC_INTERPRETATIONS, sma_workbook  # noqa: E402
from market_monitor.indicators import INDICATORS  # noqa: E402
from market_monitor.macro import build_daily_changes, build_macro_payload, build_timing_payload  # noqa: E402

OUT = ROOT / "dashboard" / "static_data.json"


def _sanitize(obj):
    """Recursively convert NaN/±inf floats to None.

    Python's json.dumps emits bare NaN/Infinity by default, which is not
    valid JSON — the artifact page's JSON.parse then throws on load and
    nothing renders (Nov 17: 255 NaN tokens — 254 empty TQQQ comments, 1
    $NDFD extremes max — blanked the whole dashboard). Every missing value
    in the export must be null, the sentinel the page already uses.
    """
    import math

    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize(v) for v in obj]
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    return obj


def _series(df: pd.DataFrame, cols: list[str]) -> dict:
    """Date-indexed frame -> {date_str: {col: value-or-None}} (NaN -> None)."""
    out = {}
    for d, row in df[cols].iterrows():
        out[str(d.date())] = {c: (None if pd.isna(row[c]) else round(float(row[c]), 4))
                              for c in cols}
    return out


def main() -> Path:
    conn = dd.connect()
    obs = dd.observations(conn)
    closes = dd.yf_closes(conn)
    bands = dd.band_status(obs)
    stale = dd.staleness(obs)
    as_of = dd.latest_date(obs)

    data: dict = {
        "meta": {
            "as_of": str(as_of.date()),
            "prices_as_of": str(closes.dropna(how="all").index.max().date()),
            "generated": pd.Timestamp.now(tz="America/New_York").isoformat(),
            "trading_days": len(obs),
            "first_date": str(obs.index.min().date()),
            "calendar_days_old": stale["calendar_days_old"],
            "discontinued": {k: (str(v.date()) if v is not None else None)
                             for k, v in stale["discontinued"].items()},
            "notes": [
                "Breadth/sentiment as-of is the last observation date; "
                "prices as-of is the last Yahoo close date. They can differ "
                "by a day when the breadth log has not been updated yet — "
                "the page must show both dates, never merge them.",
                "No composite score or market-regime formula exists in the "
                "source workbook. Signals are the workbook's own "
                "conditional-formatting bands only.",
                "Breadth readings are manual transcriptions (Barchart / "
                "StockCharts / CNN / NAAIM / AAII). There is no automated "
                "feed for them; the dashboard flags staleness instead of "
                "pretending one exists.",
                "SMA 50/20/10 are the workbook's calendar-window means "
                "[TODAY()-N, TODAY()], not textbook trailing-N SMAs.",
                "EMA shown is the correct same-day EMA (SMA-seeded). The "
                "workbook's displayed EMA is 1-day lagged; current values "
                "agree within $1.48 (0.21%).",
                "Live-sheet corrections applied (source='live-sheet'): "
                "$USHL 2026-11-12 -468 -> -469; $NDFD 2026-11-13 80.19 -> 49.5; "
                "$S5FD 2026-11-13 75.94 -> 51.09; $S5TW 2026-11-13 71.37 -> 66.99; "
                "$S5FI 2026-11-13 72.96 -> 71.37.",
                "ESBD (Extremely Simple Bottom Detector) is the user's own "
                "spec, not a workbook calculation: (NYSE new highs - NYSE "
                "new lows) / NYSE issues traded, from the WSJ Market Diary "
                "(source='wsj-diary'). History builds forward from "
                "2026-11-16 — the diary page shows only the latest day, so "
                "there is no backfill. Fixed lines: Minor below -16.67%, "
                "Major below -33.33%, no Extreme. Statistical lines: "
                "mean - 2/4/8 SD over all stored ESBD values; 'building "
                "history' until 30 days exist.",
                "BCC (Bear Catcher Combined, Shrewd'm Mechanical Investing "
                "board): SMA slope (bit 1) + Nasdaq NH/NL 9-day WMA (bit 2) "
                "+ DBE 99-day high (bit 4). SMA: SPY 200-day SMA today vs "
                "10 trading days ago. NH/NL: 9-day WMA of $NAHL closes, "
                "bullish above zero. DBE: 1 when SPY closed at a new "
                "99-day high at least once in the last 99 trading days "
                "(close-based, not intraday highs). History starts "
                "2026-11-17, the first day with 9 $NAHL closes — no "
                "backfill, $NAHL has no Yahoo history. BCC is a composite, "
                "never a workbook band.",
                "Top Gauge (market-top gauge, evidence-first selection — "
                "docs/TOP_GAUGE_RESEARCH.md): QQQ closes at a new 99-day "
                "high AND $USHL < 0 on the same day. Confirming leg: the "
                "same rule on SPY. Secondary readout: SPY new 99-day high "
                "AND $SPXA50R < 50. Replay over 495 sessions (Dec 2024 – "
                "Nov 2026): 4 QQQ fires, 2 episodes, 0 false positives; "
                "it caught the Oct 6, 2026 top with up to 10 sessions of "
                "lead. One major top in the testable window — the "
                "evidence is the rarity of the condition, not a proven "
                "edge. Shock tops are missed by design (Feb 19, 2025 had "
                "healthy breadth: $USHL +64). $USHL is NYSE + Nasdaq net "
                "new highs, not Nasdaq-only. No composite score, never a "
                "workbook band.",
                "Equal-weight participation (docs/EQUAL_WEIGHT_SUMM_PLAN.md "
                "Part A) — display ONLY, no signal, no band, no score: "
                "QQQE/QQQ and RSP/SPY from unadjusted Yahoo closes, each "
                "with its latest value, % below its 99-day high and % vs "
                "its 50-day MA. The replay proved no rule on these ratios "
                "works as a top signal (R1 misses the Oct 6, 2026 top; R2 "
                "fires ~1/3 of days; R3 has 35-41 false-positive "
                "episodes). At the Oct 6, 2026 top both ratios were 7-8% "
                "below their 99-day highs; by Nov 20, 2026 they had "
                "recovered (QQQE/QQQ -0.75%, RSP/SPY at its 99-day high). "
                "The ratios corroborate the Top Gauge; they do not add a "
                "new signal.",
                "Hindenburg Omen (canonical Miekka definition) — live "
                "gauge, history builds forward from 2026-11-16 (WSJ diary "
                "readings): NYSE new highs and new lows each >= 2.2% of "
                "issues traded, ^NYA 50-day MA rising (above its value 50 "
                "trading days earlier), McClellan Oscillator < 0, new "
                "highs <= 2x new lows. Confirmed: 2+ fires within 36 "
                "calendar days. No backtest possible — the stored history "
                "has zero fires. Classic success rate is low and disputed "
                "(~25% per published estimates): a warning gauge, not a "
                "sell signal. Never a workbook band.",
                "McClellan Summation Index (docs/EQUAL_WEIGHT_SUMM_PLAN.md "
                "Part B) — display ONLY, no signal, no band, no score: "
                "the A-D Summation Index is the running sum of the "
                "McClellan Oscillator, as published by mcoscillator.com. "
                "Backfilled 2026-03-31 -> 2026-11-20 (164 trading days) "
                "from the site's OSC-DATA.xls (data/source/OSC-DATA.xls, "
                "scripts/import_mcc_history.py); the nightly read stores "
                "it via store_mcc.py --summ / --prior-summ. The identity "
                "SUMM(t) - SUMM(t-1) - OSC(t) is exact on the file's own "
                "values (0.000000) and holds to 0.001 on the stored "
                "3-decimal site values. SUMM crossed below zero Sep 18, "
                "2026, was -1,128 at the Oct 6, 2026 top and bottomed "
                "Oct 8 at -1,184.3; Nov 20, 2026: -524.819. One top in "
                "the backfilled window cannot support a signal rule — "
                "no threshold is proposed. The .xls download stays a "
                "verification/backfill path, not the nightly source.",
                "Yield curve (3M-10Y inversion gauge, user-specified — "
                "docs/YIELD_CURVE_PLAN.md): spread = ^IRX (13-week "
                "Treasury bill yield) minus ^TNX (10-year Treasury "
                "note yield), in percentage points, from unadjusted "
                "Yahoo closes. Inversion = spread strictly above zero "
                "(a print of exactly 0.00 is not an inversion). The "
                "user's rule: an inversion must have occurred within "
                "the preceding 24 months. Statuses: INVERTED NOW / "
                "INVERTED WITHIN 24 MONTHS / NO INVERSION IN 24 "
                "MONTHS. Episodes merge inversion runs split by at "
                "most 10 trading days (a stated definition choice). "
                "Replay 1962-2026: 24 merged episodes; 8 of 8 NBER "
                "recessions since 1969 were preceded by an inversion "
                "(lag 5-16 months) — and so were two non-recessions "
                "(1966; 2022-2024, the longest/deepest on record, no "
                "recession so far). A conditions gauge, not a timing "
                "signal. Yahoo prints a carried value on bond-market "
                "holidays (FRED leaves the day blank); the stored "
                "value is used as published. Never a workbook band.",
            ],
        },
        "indicators": {c: {"label": m["label"], "group": m["group"],
                           "freq": m["freq"], "source": m.get("source"),
                           "unit": m.get("unit")}
                       for c, m in INDICATORS.items()
                       if c not in ("events", "thinking") and not str(c).startswith("tqqq_")},
        "prices": {},
        "sentiment": [],
        "band_status": [],
        "ma": {},
        "breadth": {},
        "gauges": {},
        "esbd": {},
        "nahl": {},
        "bpnya": {},
        "mcc": {},
        "vix": {},
        "bcc": {},
        "top": {},
        "hindenburg": {},
        "yield_curve": {},
        "macro": {},
        "extremes": [],
        "history": {},
        "coverage": [],
    }

    # --- prices (latest Yahoo close + its own trailing day % change) ---
    # Value and % change must come from the SAME series: pairing a fresh
    # close with the workbook's % column (last observation date) silently
    # mismatches the day when breadth lags prices by a day.
    for label, code in (("QQQ", "qqq_close"), ("SPY", "spy_close"),
                        ("IWM", "iwm_close"), ("VIX", "vix_close")):
        s = closes[code].dropna()
        data["prices"][label] = {
            "value": round(float(s.iloc[-1]), 2),
            "pct": round(float(s.iloc[-1] / s.iloc[-2] - 1) * 100, 2),
            "date": str(s.index[-1].date()),
        }

    # --- sentiment cards + full band table ---
    for code in ("fear_greed", "naaim", "t2108", "aaii_spread",
                 "composite_bullish_pct", "ushl"):
        row = bands.set_index("indicator").loc[code]
        data["sentiment"].append({
            "code": code, "label": row["label"],
            "value": (None if pd.isna(row["value"]) else round(float(row["value"]), 2)),
            "band": row["band"], "color": row["color"],
            "last_date": (None if pd.isna(row["last_date"])
                          else str(pd.Timestamp(row["last_date"]).date())),
        })
    for _, row in bands.iterrows():
        data["band_status"].append({
            "code": row["indicator"], "label": row["label"],
            "description": row["description"],
            "group": row["group"], "freq": row["freq"],
            "value": (None if pd.isna(row["value"]) else round(float(row["value"]), 2)),
            "band": row["band"], "color": row["color"],
            "last_date": (None if pd.isna(row["last_date"])
                          else str(pd.Timestamp(row["last_date"]).date())),
        })

    # --- moving averages ---
    wb_ma = dd.workbook_ma_snapshot(conn)
    for ticker in ("QQQ", "SPY", "IWM"):
        ma = dd.ma_frame(conn, ticker)
        status = dd.ma_status(ma)
        wb = wb_ma.set_index("ticker").loc[ticker]
        calc_close = ma.loc[ma.index <= "2026-11-13", "close"].iloc[-1]
        calc_sma = {p: sma_workbook(ma["close"], pd.Timestamp("2026-11-15"), p)
                    for p in (50, 20, 10)}
        calc_ema = {p: ma.loc[ma.index <= "2026-11-13", f"ema{p}"].iloc[-1]
                    for p in (50, 20, 8)}
        data["ma"][ticker] = {
            "series": _series(ma, ["close", "sma50", "sma20", "sma10",
                                   "ema50", "ema20", "ema8"]),
            "status": [{"average": r["average"],
                        "value": round(float(r["value"]), 2),
                        "vs_price": r["vs_price"],
                        "distance_pct": round(float(r["distance_pct"]), 2)}
                       for _, r in status.iterrows()],
            "workbook_vs_recomputed": [
                {"average": label,
                 "workbook": (None if pd.isna(w) else round(float(w), 2)),
                 "recomputed": (None if pd.isna(c) else round(float(c), 2)),
                 "diff": (None if pd.isna(c) or pd.isna(w)
                          else round(float(c - w), 2))}
                for label, w, c in (
                    ("Price", wb["price"], calc_close),
                    ("SMA 50", wb["sma50"], calc_sma[50]),
                    ("SMA 20", wb["sma20"], calc_sma[20]),
                    ("SMA 10", wb["sma10"], calc_sma[10]),
                    ("EMA 50", wb["ema50"], calc_ema[50]),
                    ("EMA 20", wb["ema20"], calc_ema[20]),
                    ("EMA 8", wb["ema8"], calc_ema[8]))],
        }

    # --- breadth universes + other gauges ---
    for name, codes in dd.UNIVERSES.items():
        fd, tw, fi, th, bull = codes
        data["breadth"][name] = {
            "series": _series(obs, [c for c in (fd, tw, fi, th, bull) if c]),
            "latest": [
                {"code": c, "label": INDICATORS[c]["label"],
                 "value": (None if pd.isna(obs[c].dropna().iloc[-1])
                           else round(float(obs[c].dropna().iloc[-1]), 2)),
                 "date": str(obs[c].dropna().index[-1].date()),
                 "week_ago": (None if len(obs[c].dropna()) < 6 else
                              round(float(obs[c].dropna().iloc[-6]), 2)),
                 "min": round(float(obs[c].min()), 2),
                 "max": round(float(obs[c].max()), 2)}
                for c in (fd, tw, fi, th, bull) if c],
        }
    data["gauges"] = _series(obs, ["ushl", "t2108", "naa200r", "mmfi", "spxa50r"])

    # --- ESBD (Extremely Simple Bottom Detector) — user-specified, from
    # the WSJ Market Diary NYSE readings (source='wsj-diary').
    es = dd.esbd_series(obs)
    es_latest = dd.esbd_latest(obs)
    # Statistical mean/SD/lines are null while building history (n < 30):
    # a 2-point SD is noise, and the page must not draw signal lines off
    # it. n and the building_history flag are always carried so the page
    # can say "2 of 30 days".
    stat = {"mean": None, "sd": None, "n": es_latest["n"],
            "minor_below": None, "major_below": None, "extreme_below": None,
            "building_history": es_latest["building_history"]}
    if (not es_latest["building_history"]
            and es_latest["mean"] is not None and es_latest["sd"] is not None):
        stat.update({
            "mean": round(es_latest["mean"], 4),
            "sd": round(es_latest["sd"], 4),
            "minor_below": round(es_latest["mean"] - 2 * es_latest["sd"], 4),
            "major_below": round(es_latest["mean"] - 4 * es_latest["sd"], 4),
            "extreme_below": round(es_latest["mean"] - 8 * es_latest["sd"], 4),
        })
    data["esbd"] = {
        "latest": {
            "date": (None if es_latest["date"] is None
                     else str(pd.Timestamp(es_latest["date"]).date())),
            "value": (None if es_latest["value"] is None
                      else round(es_latest["value"], 4)),
            "highs": es_latest["highs"],
            "lows": es_latest["lows"],
            "issues": es_latest["issues"],
            "fixed": es_latest["fixed"],
            "statistical": es_latest["statistical"],
        },
        "history": _series(es, ["highs", "lows", "issues", "esbd"]),
        "fixed_thresholds": {"minor_below": -16.67, "major_below": -33.33,
                             "extreme_below": None},
        "statistical": stat,
    }

    # --- $NAHL (Nasdaq Net New Highs) — StockCharts close, NOT a workbook
    # column. WMA(9) needs 9 stored closes; until then building_history.
    nl = dd.nahl_latest(obs)
    data["nahl"] = {
        "latest": {
            "date": (None if nl["date"] is None
                     else str(pd.Timestamp(nl["date"]).date())),
            "close": nl["close"],
            "wma9": (None if nl["wma9"] is None else round(nl["wma9"], 2)),
            "n": nl["n"],
            "bullish": nl["bullish"],
            "fresh_cross": nl["fresh_cross"],
            "building_history": nl["building_history"],
        },
        "extremes": nl["extremes"],
        "nearest": nl["nearest"],
    }

    # --- $BPNYA (NYSE Bullish Percent) — StockCharts close, NOT a workbook
    # column. Signal is armed below 31, bullish at low * 1.06 (6%
    # RELATIVE rise from the low — the user's rule, not 6 points).
    bl = dd.bpnya_latest(obs)
    data["bpnya"] = {
        "latest": {
            "date": (None if bl["date"] is None
                     else str(pd.Timestamp(bl["date"]).date())),
            "close": bl["close"],
            "state": bl["state"],
            "low": bl["low"],
            "trigger": (None if bl["trigger"] is None
                        else round(bl["trigger"], 2)),
            "armed_since": (None if bl["armed_since"] is None
                            else str(pd.Timestamp(bl["armed_since"]).date())),
            "triggered_today": bl["triggered_today"],
            "pct_above_low": (None if bl["pct_above_low"] is None
                              else round(bl["pct_above_low"], 2)),
        },
    }

    # --- McClellan (mcoscillator.com) — NYSE readings, NOT workbook
    # columns. DVOL% computed from the stored volumes; McC OSC and
    # McC SUMM stored as published by the site, never recomputed.
    # SUMM is the running sum of OSC; summ_history is one row per day
    # with a stored SUMM value (164 days after the 2026-03-31 ->
    # 2026-11-20 backfill). Card only — no chart, no band_status entry.
    ml = dd.mcc_latest(obs)
    summ_hist = dd.mcc_summ_history(obs)
    data["mcc"] = {
        "latest": {
            "date": (None if ml["date"] is None
                     else str(pd.Timestamp(ml["date"]).date())),
            "up_volume": ml["up_volume"],
            "down_volume": ml["down_volume"],
            "dvol_pct": (None if ml["dvol_pct"] is None
                         else round(ml["dvol_pct"], 2)),
            "mcc_osc": ml["mcc_osc"],
            "prior_mcc_osc": ml["prior_mcc_osc"],
            "change": (None if ml["change"] is None
                       else round(ml["change"], 3)),
            "summ": ml["mcc_summ"],
            "prior_summ": ml["prior_mcc_summ"],
            "summ_change": (None if ml["summ_change"] is None
                            else round(ml["summ_change"], 3)),
        },
        "summ_history": [
            {"date": str(d.date()),
             "summ": (None if pd.isna(r["summ"])
                      else round(float(r["summ"]), 3))}
            for d, r in summ_hist.iterrows()
        ],
    }

    # --- Bear Catcher (BCC) — Shrewd'm Mechanical Investing board's
    # combined signal. Computed from stored data at export time: SPY
    # closes (source='yfinance' via yf_closes) + $NAHL closes.
    # History starts 2026-11-17 (first day with 9 $NAHL closes); no
    # backfill. BCC is a composite, never a workbook band.
    bcc = dd.bcc_latest(closes["spy_close"], obs)
    bcc_hist = dd.bcc_history(closes["spy_close"], obs)
    data["bcc"] = {
        "latest": {
            "date": (None if bcc["date"] is None
                     else str(pd.Timestamp(bcc["date"]).date())),
            "bcc": bcc["bcc"],
            "interpretation": bcc["interpretation"],
            "sma": bcc["sma"],
            "sma200_today": (None if bcc["sma200_today"] is None
                             else round(bcc["sma200_today"], 2)),
            "sma200_lag": (None if bcc["sma200_lag"] is None
                           else round(bcc["sma200_lag"], 2)),
            "sma200_lag_date": (None if bcc["sma200_lag_date"] is None
                                else str(pd.Timestamp(bcc["sma200_lag_date"]).date())),
            "nhnl": bcc["nhnl"],
            "nahl_wma9": (None if bcc["nahl_wma9"] is None
                          else round(bcc["nahl_wma9"], 2)),
            "nahl_close": bcc["nahl_close"],
            "dbe": bcc["dbe"],
            "last_new_high": (None if bcc["last_new_high"] is None
                              else str(pd.Timestamp(bcc["last_new_high"]).date())),
            "days_since_new_high": bcc["days_since_new_high"],
            "new_highs_in_window": bcc["new_highs_in_window"],
            "building_history": bcc["building_history"],
            "n_nahl": bcc["n_nahl"],
        },
        "history": [
            {"date": str(d.date()), "bcc": int(r["bcc"]),
             "sma": int(r["sma"]), "nhnl": int(r["nhnl"]),
             "dbe": int(r["dbe"])}
            for d, r in bcc_hist.iterrows()
        ],
        "interpretations": {str(k): v
                            for k, v in BCC_INTERPRETATIONS.items()},
    }

    # --- Top Gauge — market-top gauge (evidence-first selection,
    # docs/TOP_GAUGE_RESEARCH.md). Primary: QQQ new 99-day closing
    # high AND $USHL < 0 on the same day. Confirming leg: the same
    # rule on SPY. Secondary readout: SPY new 99-day high AND
    # $SPXA50R < 50. Computed from stored data at export time;
    # history starts ~2025-04-28 (first day with 99 prior closes).
    # No composite score, never a workbook band.
    tg = dd.top_gauge_latest(closes["qqq_close"], closes["spy_close"], obs)
    tg_hist = dd.top_gauge_history(closes["qqq_close"], obs)
    tg_spy_hist = dd.top_gauge_spy_history(closes["spy_close"], obs)
    tg_sec_hist = dd.top_gauge_secondary_history(closes["spy_close"], obs)
    _pcloses = dd.participation_closes(conn)

    def _top_rows(hist, close_key, breadth_key):
        return [
            {"date": str(d.date()),
             close_key: round(float(r["close"]), 2),
             breadth_key: float(r[breadth_key]),
             "drawdown_20": (None if pd.isna(r["drawdown_20"])
                             else round(float(r["drawdown_20"]), 4))}
            for d, r in hist.iterrows()
        ]

    def _participation_block(qqqe, qqq, rsp, spy):
        """Equal-weight participation readout (display only, no signal):
        latest value + % below 99-day high + % vs 50-day MA per ratio,
        plus the full history (one row per day with a ratio value; the
        pct readouts are null until their window is full)."""
        part = dd.participation_latest(qqqe, qqq, rsp, spy)
        part_hist = dd.participation_history(qqqe, qqq, rsp, spy)

        def _ratio(d):
            return {
                "value": (None if d["value"] is None
                          else round(d["value"], 4)),
                "pct_below_99d_high": (
                    None if d["pct_below_99d_high"] is None
                    else round(d["pct_below_99d_high"], 2)),
                "pct_vs_50d_ma": (
                    None if d["pct_vs_50d_ma"] is None
                    else round(d["pct_vs_50d_ma"], 2)),
            }

        return {
            "latest": {
                "date": (None if part["date"] is None
                         else str(pd.Timestamp(part["date"]).date())),
                "qqq": _ratio(part["qqq"]),
                "rsp": _ratio(part["rsp"]),
                "building_history": part["building_history"],
            },
            "history": [
                {"date": str(d.date()),
                 "qqq": (None if pd.isna(r["qqq"])
                         else round(float(r["qqq"]), 4)),
                 "qqq_pct_below_99d_high": (
                     None if pd.isna(r["qqq_pct_below_99d_high"])
                     else round(float(r["qqq_pct_below_99d_high"]), 2)),
                 "qqq_pct_vs_50d_ma": (
                     None if pd.isna(r["qqq_pct_vs_50d_ma"])
                     else round(float(r["qqq_pct_vs_50d_ma"]), 2)),
                 "rsp": (None if pd.isna(r["rsp"])
                         else round(float(r["rsp"]), 4)),
                 "rsp_pct_below_99d_high": (
                     None if pd.isna(r["rsp_pct_below_99d_high"])
                     else round(float(r["rsp_pct_below_99d_high"]), 2)),
                 "rsp_pct_vs_50d_ma": (
                     None if pd.isna(r["rsp_pct_vs_50d_ma"])
                     else round(float(r["rsp_pct_vs_50d_ma"]), 2))}
                for d, r in part_hist.iterrows()
            ],
        }

    data["top"] = {
        "latest": {
            "date": (None if tg["date"] is None
                     else str(pd.Timestamp(tg["date"]).date())),
            "firing": tg["firing"],
            "days_since_last_fire": tg["days_since_last_fire"],
            "qqq_close": (None if tg["qqq_close"] is None
                          else round(tg["qqq_close"], 2)),
            "ushl": tg["ushl"],
        },
        "history": _top_rows(tg_hist, "qqq_close", "ushl"),
        "spy": {
            "latest": {
                "date": (None if tg["spy_date"] is None
                         else str(pd.Timestamp(tg["spy_date"]).date())),
                "firing": tg["spy_firing"],
                "days_since_last_fire": tg["spy_days_since_last_fire"],
                "spy_close": (None if tg["spy_close"] is None
                              else round(tg["spy_close"], 2)),
                "ushl": tg["ushl"],
            },
            "history": _top_rows(tg_spy_hist, "spy_close", "ushl"),
        },
        "secondary": {
            "history": _top_rows(tg_sec_hist, "spy_close", "spxa50r"),
        },
        # --- Equal-weight participation (docs/EQUAL_WEIGHT_SUMM_PLAN.md
        # Part A) — readout only, no signal. QQQE/QQQ and RSP/SPY from
        # unadjusted Yahoo closes: participation_closes() is the
        # standard yfinance rows PLUS the pre-Dec-2024 QQQ/SPY seed
        # (source='yfinance-early'), which the 99-day window needs
        # before Feb 19, 2025.
        "participation": _participation_block(
            *(_pcloses[c] for c in ("qqqe_close", "qqq_close",
                                    "rsp_close", "spy_close"))),
    }

    # --- Hindenburg Omen (canonical Miekka definition) — live gauge,
    # history builds forward from 2026-11-16 (WSJ diary readings).
    # C1: NYSE NH% and NL% each >= 2.2% of issues traded; C2: ^NYA
    # 50-day MA rising (above its value 50 trading days earlier);
    # C3: McClellan Oscillator < 0; C4: NH <= 2x NL. Confirmed: 2+
    # fires within 36 calendar days. No backtest possible; classic
    # success rate low and disputed (~25%) — a warning gauge, not a
    # sell signal. Computed from stored data at export time.
    nya = (closes["nya_close"] if "nya_close" in closes.columns
           else pd.Series(dtype=float))
    hb = dd.hindenburg_latest(nya, obs)
    hb_hist = dd.hindenburg_history(nya, obs)
    data["hindenburg"] = {
        "latest": {
            "date": (None if hb["date"] is None
                     else str(pd.Timestamp(hb["date"]).date())),
            "status": hb["status"],
            "fires_in_window": hb["fires_in_window"],
            "days_since_last_fire": hb["days_since_last_fire"],
            "conditions": {
                "nh_pct": (None if hb["conditions"]["nh_pct"] is None
                           else round(hb["conditions"]["nh_pct"], 2)),
                "nl_pct": (None if hb["conditions"]["nl_pct"] is None
                           else round(hb["conditions"]["nl_pct"], 2)),
                "ma_rising": hb["conditions"]["ma_rising"],
                "mcc_osc": hb["conditions"]["mcc_osc"],
                "highs_cap_ok": hb["conditions"]["highs_cap_ok"],
            },
        },
        "history": [
            {"date": str(d.date()),
             "nh_pct": round(float(r["nh_pct"]), 2),
             "nl_pct": round(float(r["nl_pct"]), 2),
             "ma_rising": bool(r["ma_rising"]),
             "mcc_osc": (None if pd.isna(r["mcc_osc"])
                         else float(r["mcc_osc"])),
             "highs": float(r["highs"]),
             "lows": float(r["lows"]),
             "issues": float(r["issues"])}
            for d, r in hb_hist.iterrows()
        ],
    }

    # --- Yield curve (3M-10Y inversion gauge, user-specified —
    # docs/YIELD_CURVE_PLAN.md). Spread = ^IRX close minus ^TNX
    # close, in percentage points, from unadjusted Yahoo closes
    # stored in the prices table. Inversion = spread strictly above
    # zero; episodes merge runs split by at most 10 trading days;
    # status is judged on the trailing 24 calendar months. `recent`
    # is the trailing 10 years of daily spreads for the chart.
    # Computed from stored data at export time; no new cron step
    # (the two series refresh with the run_stage2 yfinance pull).
    irx = (closes["irx_close"] if "irx_close" in closes.columns
           else pd.Series(dtype=float))
    tnx = (closes["tnx_close"] if "tnx_close" in closes.columns
           else pd.Series(dtype=float))
    yc = dd.yield_curve_latest(irx, tnx)
    yc_hist = dd.yield_curve_history(irx, tnx)
    yc_recent = dd.yield_curve_recent(irx, tnx)
    data["yield_curve"] = {
        "latest": {
            "date": (None if yc["date"] is None
                     else str(pd.Timestamp(yc["date"]).date())),
            "irx": (None if yc["irx"] is None else round(yc["irx"], 3)),
            "tnx": (None if yc["tnx"] is None else round(yc["tnx"], 3)),
            "spread": (None if yc["spread"] is None
                       else round(yc["spread"], 3)),
            "inverted": yc["inverted"],
            "last_inversion_date": (
                None if yc["last_inversion_date"] is None
                else str(pd.Timestamp(yc["last_inversion_date"]).date())),
            "months_since_last_inversion": (
                None if yc["months_since_last_inversion"] is None
                else round(yc["months_since_last_inversion"], 1)),
            "inversion_days_in_window": yc["inversion_days_in_window"],
            "max_spread_in_window": (
                None if yc["max_spread_in_window"] is None
                else round(yc["max_spread_in_window"], 3)),
            "status": yc["status"],
        },
        "episodes": [
            {"start": str(d.date()),
             "end": str(pd.Timestamp(r["end"]).date()),
             "span_days": int(r["span_days"]),
             "inverted_days": int(r["inverted_days"]),
             "max_spread": round(float(r["max_spread"]), 3),
             "max_spread_date": str(
                 pd.Timestamp(r["max_spread_date"]).date())}
            for d, r in yc_hist.iterrows()
        ],
        "recent": [
            {"date": str(d.date()),
             "spread": round(float(r["spread"]), 3)}
            for d, r in yc_recent.iterrows()
        ],
    }

    # --- VIX capitulation (user's 20y backtest) — metrics recomputed
    # from the vix_history table (NOT the observations pivot).
    # Ranks are rank 1 = highest over the stored history; the signal
    # is the user's 3-condition rule (10d SMA of closes).
    vf = dd.vix_frame(conn)
    vl = dd.vix_latest(vf)
    data["vix"] = {
        "latest": {
            "date": (None if vl["date"] is None
                     else str(pd.Timestamp(vl["date"]).date())),
            "close": vl["close"],
            "sma10": (None if vl["sma10"] is None
                      else round(vl["sma10"], 2)),
            "pct_vs_sma": (None if vl["pct_vs_sma"] is None
                           else round(vl["pct_vs_sma"], 1)),
            "pct_vs_21d_low": (None if vl["pct_vs_21d_low"] is None
                               else round(vl["pct_vs_21d_low"], 1)),
            "vix3m": vl["vix3m"],
            "ratio": (None if vl["ratio"] is None
                      else round(vl["ratio"], 3)),
            "ranks": vl["ranks"],
            "top_pct": vl["top_pct"],
            "n": vl["n"],
            "signal": vl["signal"],
        },
        "episodes": dd.vix_episodes(vf),
        "triggers": dd.vix_trigger_episodes(vf),
    }

    # --- extremes ---
    extr = dd.extremes(conn)
    for _, row in extr.iterrows():
        cur = obs[row["indicator"]].dropna()
        cur_v = None if len(cur) == 0 else round(float(cur.iloc[-1]), 2)
        pos = None
        if cur_v is not None and row["max_value"] > row["min_value"]:
            pos = round((cur_v - row["min_value"])
                        / (row["max_value"] - row["min_value"]) * 100, 1)
        data["extremes"].append({
            "code": row["indicator"],
            "label": INDICATORS[row["indicator"]]["label"],
            "min": row["min_value"], "max": row["max_value"],
            "notes": (None if pd.isna(row["notes"]) else str(row["notes"])),
            "current": cur_v, "position_pct": pos,
        })

    # --- Macro & Regime pack (credit, leadership, vol/chop/corr, liquidity,
    # thrusts, distribution days, structural trend) ---
    data["macro"] = build_macro_payload(conn, obs, closes)

    # --- Timing Indicators (user-specified, not workbook bands) ---
    # 1. Absolute Momentum (SPY 252d return vs ^IRX T-bill rate)
    # 2. Bottom Signals (NYSE New Lows washout & Nasdaq RSMA42 ^IXIC — side by side, never combined)
    # 3. Gold vs Equities Rotation (SPY / GLD vs 20-month SMA, month-end rebalance)
    timing = build_timing_payload(conn, obs, closes)
    data["abs_momentum"] = timing["abs_momentum"]
    data["bottom_signals"] = timing["bottom_signals"]
    data["gold_equities"] = timing["gold_equities"]
    data["daily_changes"] = build_daily_changes(obs, closes, data["macro"], timing)

    # --- full history (for Historical Analysis + Data Explorer) ---
    # Exclude TQQQ position-log columns from public export.
    hist_cols = [c for c in obs.columns if not str(c).startswith("tqqq_")]
    data["history"] = _series(obs, hist_cols)

    # --- coverage ---
    for _, row in dd.data_coverage(obs).iterrows():
        if str(row["indicator"]).startswith("tqqq_"):
            continue
        data["coverage"].append({
            "code": row["indicator"], "label": row["label"],
            "first": (None if pd.isna(row["first"]) else str(pd.Timestamp(row["first"]).date())),
            "last": (None if pd.isna(row["last"]) else str(pd.Timestamp(row["last"]).date())),
            "count": int(row["values"]),
        })
    conn.close()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    data = _sanitize(data)
    # allow_nan=False: a NaN leaking through must fail the build loudly
    # here, never ship as invalid JSON to the artifact again.
    OUT.write_text(json.dumps(data, indent=1, allow_nan=False))
    print(f"wrote {OUT} ({OUT.stat().st_size/1024:.0f} KB), "
          f"as_of={data['meta']['as_of']}, days={data['meta']['trading_days']}")
    return OUT


if __name__ == "__main__":
    main()

"""Price sourcing via yfinance (Stage 2 decision: approved as proposed).

Workbook prices come from GoogleFinance QUERY — not runnable in Python —
so closes are re-sourced from Yahoo Finance and reconciled against the
workbook's cached closes before anything trusts them. Adjusted close is
NOT used: the workbook's GoogleFinance "close" is the unadjusted close,
so we compare against yfinance "Close" (unadjusted). Dividends/splits
would show up as reconciliation deltas and are reported, not hidden.
"""
from __future__ import annotations

import pandas as pd
import yfinance as yf

from .indicators import PRICE_STARTS, PRICE_TICKERS

TICKER_TO_CODE = {v: k for k, v in PRICE_TICKERS.items()}

# Participation seed window (docs/EQUAL_WEIGHT_SUMM_PLAN.md, Part A).
# The ratio 99-day high needs 99 sessions before its earliest pinned
# date (Feb 19, 2025 — the window opens ~Sep 30, 2024), but the
# standard yfinance start (2024-12-01) holds only 53 sessions before
# that date for QQQ/SPY. The seed fetches QQQ/SPY closes from
# 2024-09-01 and stores only the rows BEFORE the standard start, under
# source='yfinance-early' — a separate source on purpose: storing them
# as 'yfinance' would move the Top Gauge's replay window (researched
# on 495 sessions from 2024-12-02) and surface a Dec 16, 2024 fire
# the published research never counted. Only the participation readout
# reads the seed (see dashboard_data.participation_closes); every
# other consumer reads source='yfinance' and is untouched.
PARTICIPATION_SEED_START = "2024-09-01"
PARTICIPATION_SEED_CUTOFF = "2024-12-02"  # standard yfinance start


def fetch_closes(tickers: dict[str, str] | None = None,
                 start: str = "2024-12-01") -> pd.DataFrame:
    """Daily unadjusted closes, indexed by date, columns = indicator codes.

    Returns a DataFrame with a DatetimeIndex (trading days only) and one
    column per indicator code (qqq_close, spy_close, iwm_close, vix_close,
    tqqq_close, nya_close, qqqe_close, rsp_close, irx_close, tnx_close).
    Days with no data stay NaN. ^NYA (NYSE Composite) is pulled for the
    Hindenburg Omen's 10-week MA leg only — it has no workbook column,
    so the reconcile step never compares it. QQQE/RSP are pulled for
    the equal-weight participation readout only (same treatment); their
    per-ticker starts in PRICE_STARTS cover the 99-day window before
    Feb 19, 2025. ^IRX/^TNX are pulled for the yield-curve inversion
    gauge only (same treatment); their per-ticker starts in
    PRICE_STARTS cover the full 1962+ episode history. Close only is
    stored for the yield indexes — Yahoo's OHLC for them is
    inconsistently populated (see docs/YIELD_CURVE_PLAN.md).
    """
    tickers = tickers or PRICE_TICKERS
    frames = {}
    for code, ticker in tickers.items():
        start_t = PRICE_STARTS.get(code, start)
        hist = yf.Ticker(ticker).history(start=start_t, auto_adjust=False)
        if hist.empty:
            frames[code] = pd.Series(dtype=float)
            continue
        s = hist["Close"].copy()
        s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
        frames[code] = s
    df = pd.DataFrame(frames).sort_index()
    df.index.name = "date"
    return df


def reconcile(workbook_closes: pd.DataFrame, yf_closes: pd.DataFrame,
              tol: float = 0.02) -> pd.DataFrame:
    """Compare workbook cached closes vs yfinance closes.

    Both frames: DatetimeIndex, columns = indicator codes. Returns a
    long-form DataFrame with date, indicator, workbook, yfinance, diff,
    diff_pct and a match flag (|diff| <= tol, or both missing). Only dates
    present in the workbook frame are compared.
    """
    rows = []
    common = workbook_closes.index.intersection(yf_closes.index)
    for code in workbook_closes.columns:
        if code not in yf_closes.columns:
            continue
        for d in common:
            wb = workbook_closes.at[d, code]
            yv = yf_closes.at[d, code]
            if pd.isna(wb) and pd.isna(yv):
                continue
            if pd.isna(wb) or pd.isna(yv):
                rows.append(dict(date=d, indicator=code, workbook=wb, yfinance=yv,
                                 diff=None, diff_pct=None, match=False,
                                 note="missing on one side"))
                continue
            diff = float(yv - wb)
            diff_pct = diff / float(wb) if wb else None
            rows.append(dict(date=d, indicator=code, workbook=float(wb),
                             yfinance=float(yv), diff=diff, diff_pct=diff_pct,
                             match=abs(diff) <= tol, note=""))
    return pd.DataFrame(rows)


def fetch_participation_seed() -> pd.DataFrame:
    """QQQ/SPY closes for the participation seed window only.

    Fetches from PARTICIPATION_SEED_START and keeps only the rows
    before PARTICIPATION_SEED_CUTOFF (the standard yfinance start).
    Store with source='yfinance-early' (see the constants above) —
    never as 'yfinance'.
    """
    frame = fetch_closes({"qqq_close": "QQQ", "spy_close": "SPY"},
                         start=PARTICIPATION_SEED_START)
    return frame.loc[frame.index < PARTICIPATION_SEED_CUTOFF]


def store_prices(conn, closes: pd.DataFrame, source: str = "yfinance") -> int:
    """Upsert closes into prices (date, ticker, source).

    Yahoo prints ^VIX bars on equity holidays (Thanksgiving
    2026-11-26) when QQQ did not trade — the same holiday-artifact
    rows update_vix_history.py excludes with its QQQ-traded guard.
    A ^VIX close is stored only on a date where QQQ has a close in
    this same frame; otherwise the export's prices block would show
    a VIX from a day the market was closed.
    """
    qqq_traded = (
        set(closes.index[closes["qqq_close"].notna()])
        if "qqq_close" in closes.columns else None
    )
    rows = []
    for d, row in closes.iterrows():
        for code, val in row.items():
            if pd.isna(val):
                continue
            if (code == "vix_close" and qqq_traded is not None
                    and d not in qqq_traded):
                continue
            rows.append((d.strftime("%Y-%m-%d"), PRICE_TICKERS[code], float(val), source))
    conn.executemany(
        """INSERT INTO prices(date, ticker, close, source) VALUES (?, ?, ?, ?)
           ON CONFLICT(date, ticker, source) DO UPDATE SET close=excluded.close""",
        rows,
    )
    conn.commit()
    return len(rows)

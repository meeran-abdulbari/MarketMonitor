"""Extend the stored VIX history with fresh Yahoo bars (nightly).

Pulls ^VIX and ^VIX3M daily bars after the last stored vix_history
date and appends them (source='yahoo-vix'). A date is appended only
if it is a real trading day: QQQ must have a non-NaN close that day
(Yahoo carries VIX-only artifact rows on some equity holidays —
Memorial Day and Labor Day 2026 are in the backtest file's exclusion
set for exactly this reason), and both ^VIX and ^VIX3M must have a
row. Anything else is skipped and reported, never stored. Metrics
are recomputed from the stored series by market_monitor.calcs, so
nothing here can drift from the backtest's definitions.

Idempotent: re-running appends nothing new.

Run: ./venv/bin/python scripts/update_vix_history.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from market_monitor import store  # noqa: E402

DB = ROOT / "data" / "market_monitor.db"


def update_vix_history(db_path: str | Path = DB) -> dict:
    conn = store.connect(db_path)
    try:
        last = conn.execute(
            "SELECT MAX(date) FROM vix_history").fetchone()[0]
    finally:
        conn.close()
    if last is None:
        raise ValueError("no VIX history stored yet — run "
                         "scripts/import_vix_history.py first")
    start = (pd.Timestamp(last) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    vix = yf.Ticker("^VIX").history(start=start, auto_adjust=False)
    vix3m = yf.Ticker("^VIX3M").history(start=start, auto_adjust=False)
    qqq = yf.Ticker("QQQ").history(start=start, auto_adjust=False)

    def _closes(h):
        if h.empty:
            return pd.Series(dtype=float)
        s = h["Close"].dropna()
        s.index = pd.to_datetime(s.index.date)
        return s

    vix_c, vix3m_c = _closes(vix), _closes(vix3m)
    qqq_c = _closes(qqq)

    def _dates(h):
        # yfinance returns a plain Index (no .date attribute) when a
        # history pull is empty — e.g. a second run on the same day,
        # when nothing new has posted yet. Treat that as no new bars,
        # not a failure (hit by the 10pm run on 2026-11-23).
        if h.empty:
            return set()
        return set(h.index.date)

    rows, skipped = [], []
    for date in sorted(_dates(vix) | _dates(vix3m)):
        d = pd.Timestamp(date)
        if d not in qqq_c.index:
            skipped.append((str(d.date()), "QQQ did not trade"))
            continue
        if d not in vix_c.index or d not in vix3m_c.index:
            skipped.append((str(d.date()), "missing ^VIX or ^VIX3M bar"))
            continue
        r = vix.loc[vix.index.date == date].iloc[0]
        rows.append((str(d.date()), float(r["Open"]), float(r["High"]),
                     float(r["Low"]), float(r["Close"]),
                     float(vix3m_c.loc[d]), "yahoo-vix"))
    if rows:
        conn = store.connect(db_path)
        try:
            store.upsert_vix_history(conn, rows)
            conn.commit()
        finally:
            conn.close()
    return {"appended_days": len(rows), "skipped": skipped}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default=str(DB), help="SQLite DB path")
    args = p.parse_args(argv)
    result = update_vix_history(args.db)
    print(f"appended {result['appended_days']} VIX days")
    for date, why in result["skipped"]:
        print(f"  skipped {date}: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

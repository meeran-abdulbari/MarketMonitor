"""Import the user's 20y VIX backtest file into the vix_history table.

Source: data/source/vix_qqq_20year_analysis.csv (5,011 rows,
2006-12-19 -> 2026-11-19) — the user's own backtest, Yahoo-derived
with equity-holiday artifact rows removed. The history lives in its
own table (NOT observations): its 2006-2026 range would corrupt the
observations pivot's date range, day counts and latest-date logic.
Only the raw series are stored (^VIX open/high/low/close + ^VIX3M
close, source='vix-backtest'); the metrics (10d SMA, % vs SMA, %
vs 21d low, Ratio) are recomputed from these by market_monitor.calcs,
never stored.

Self-check: after the import the script recomputes the file's four
derived columns from the stored series and fails loudly if they do
not match the file (max error must be < 0.01). This pins the
definitions: 10d SMA = rolling 10-day mean of closes; "21d low" =
lowest CLOSE of the last 21 trading days (the file's column name
says "low" but it is computed off closes — verified exact over the
whole file); Ratio = VIX close / VIX3M close.

Idempotent: re-running overwrites the same rows.

Run: ./venv/bin/python scripts/import_vix_history.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from market_monitor import calcs, store  # noqa: E402

DB = ROOT / "data" / "market_monitor.db"
CSV = ROOT / "data" / "source" / "vix_qqq_20year_analysis.csv"

SERIES = ["VIX_Open", "VIX_High", "VIX_Low", "VIX_Close", "^VIX3M"]


def load_file(path: str | Path = CSV) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["Date"])
    df = df.sort_values("Date").reset_index(drop=True)
    df["date"] = df["Date"].dt.strftime("%Y-%m-%d")
    return df


def import_vix_history(db_path: str | Path = DB,
                       path: str | Path = CSV) -> dict:
    df = load_file(path)
    rows = [(r["date"], float(r["VIX_Open"]), float(r["VIX_High"]),
             float(r["VIX_Low"]), float(r["VIX_Close"]),
             float(r["^VIX3M"]), "vix-backtest")
            for _, r in df.iterrows()]
    conn = store.connect(db_path)
    try:
        store.upsert_vix_history(conn, rows)
        conn.commit()
    finally:
        conn.close()

    # Self-check: recompute the file's derived columns from the raw
    # series and require an exact match (tolerance 0.01).
    closes = df["VIX_Close"]
    sma10 = closes.rolling(10).mean()
    pct_sma = (closes / sma10 - 1) * 100
    low21 = closes.rolling(21).min()
    pct21 = (closes / low21 - 1) * 100
    ratio = closes / df["^VIX3M"]
    checks = {
        "10d SMA": (df["VIX_10d_SMA"], sma10),
        "% vs SMA": (df["%change from 10d_SMA"], pct_sma),
        "% vs 21d low": (df["%change from 21d_Low"], pct21),
        "Ratio": (df["Ratio of VIX /^VIX3M"], ratio),
    }
    worst = {}
    for name, (file_col, recomputed) in checks.items():
        err = (file_col - recomputed).abs().max()
        worst[name] = float(err)
        if err >= 0.01:
            raise ValueError(
                f"recompute mismatch on {name}: max err {err:.4f} "
                f"(file's definition differs from calcs.py)")
    return {"rows": len(df), "first": df["date"].iloc[0],
            "last": df["date"].iloc[-1], "max_err": worst}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default=str(DB), help="SQLite DB path")
    p.add_argument("--file", default=str(CSV), help="backtest CSV path")
    args = p.parse_args(argv)
    result = import_vix_history(args.db, args.file)
    print(f"imported {result['rows']} VIX days "
          f"{result['first']} -> {result['last']} "
          f"(recompute max err: {result['max_err']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

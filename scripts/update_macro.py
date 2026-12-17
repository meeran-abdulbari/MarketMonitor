"""Refresh macro regime series (Yahoo cross-asset ETFs/vol + public FRED CSVs).

Populates the isolated `macro_series` table in data/market_monitor.db:
  - 18 Yahoo Finance macro tickers (from 2024-01-01, unadjusted Close)
  - SPY & QQQ daily Volumes (for IBD/O'Neil Distribution Days)
  - 4 public FRED CSV series (from 2020-01-01, no API key):
      BAMLH0A0HYM2 (US High Yield OAS)
      WALCL       (Fed Total Assets, weekly)
      WTREGEN     (Treasury General Account, weekly)
      RRPONTSYD   (Overnight Reverse Repo, daily)

Idempotent: all writes are upserts on (date, series). Missing values (such as
FRED '.') are skipped — never zero-filled, never carried forward. Partial
source failures are logged explicitly without corrupting stored series.

Run: venv\\Scripts\\python.exe scripts\\update_macro.py
"""
from __future__ import annotations

import argparse
import io
import math
import sys
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from market_monitor import store  # noqa: E402
from market_monitor.macro import (  # noqa: E402
    MACRO_FRED_SERIES,
    MACRO_VOLUME_SERIES,
    MACRO_YF_STARTS,
    MACRO_YF_TICKERS,
)

DEFAULT_DB = ROOT / "data" / "market_monitor.db"
YF_START = "2024-01-01"
FRED_START = "2020-01-01"


def fetch_yahoo_macro(start: str = YF_START) -> tuple[list[tuple], list[str]]:
    """Fetch unadjusted closes (+ SPY/QQQ volume) from Yahoo Finance."""
    rows: list[tuple] = []
    warnings: list[str] = []
    vol_by_ticker = {tk: code for code, tk in MACRO_VOLUME_SERIES.items()}

    for code, ticker in MACRO_YF_TICKERS.items():
        ticker_start = MACRO_YF_STARTS.get(code, start)
        try:
            hist = yf.Ticker(ticker).history(start=ticker_start, auto_adjust=False)
        except Exception as exc:
            warnings.append(f"Yahoo {ticker} ({code}) failed: {exc}")
            continue
        if hist.empty or "Close" not in hist.columns:
            warnings.append(f"Yahoo {ticker} ({code}) returned empty history")
            continue
        idx = pd.to_datetime(hist.index).tz_localize(None).normalize()
        closes = hist["Close"].to_numpy(dtype=float)
        for d, val in zip(idx, closes):
            if math.isnan(val) or math.isinf(val):
                continue
            rows.append((d.strftime("%Y-%m-%d"), code, float(val), "yfinance-macro"))

        if ticker in vol_by_ticker and "Volume" in hist.columns:
            vcode = vol_by_ticker[ticker]
            vols = hist["Volume"].to_numpy(dtype=float)
            for d, vol in zip(idx, vols):
                if math.isnan(vol) or math.isinf(vol) or vol <= 0:
                    continue
                rows.append((d.strftime("%Y-%m-%d"), vcode, float(vol), "yfinance-macro"))

    return rows, warnings


def fetch_fred_macro(start: str = FRED_START,
                     timeout: int = 25) -> tuple[list[tuple], list[str]]:
    """Fetch public FRED CSV series without API key. Skips '.' missing markers."""
    rows: list[tuple] = []
    warnings: list[str] = []
    sess = requests.Session()

    for code, fred_id in MACRO_FRED_SERIES.items():
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={fred_id}&cosd={start}"
        df = None
        last_err = None
        for _attempt in range(2):
            try:
                r = sess.get(url, timeout=timeout)
                r.raise_for_status()
                df = pd.read_csv(io.StringIO(r.text), dtype=str)
                break
            except Exception as exc:
                last_err = exc
        if df is None:
            warnings.append(f"FRED {fred_id} ({code}) failed: {last_err}")
            continue
        if df.shape[1] < 2:
            warnings.append(f"FRED {fred_id} ({code}) unexpected CSV shape")
            continue
        df.columns = ["date", "val"] + list(df.columns[2:])
        for _, rec in df.iterrows():
            d_str = str(rec["date"]).strip()
            v_str = str(rec["val"]).strip()
            if len(d_str) != 10 or d_str < start or v_str in ("", ".", "NaN", "nan"):
                continue
            try:
                fv = float(v_str)
            except ValueError:
                continue
            if math.isnan(fv) or math.isinf(fv):
                continue
            rows.append((d_str, code, fv, "fred-csv"))

    return rows, warnings


def update_macro(db_path: str | Path = DEFAULT_DB,
                 skip_fred: bool = False) -> dict:
    yf_rows, yf_warn = fetch_yahoo_macro()
    fred_rows, fred_warn = ([], []) if skip_fred else fetch_fred_macro()
    all_rows = yf_rows + fred_rows
    if all_rows:
        conn = store.connect(db_path)
        try:
            store.upsert_macro_series(conn, all_rows)
            conn.commit()
        finally:
            conn.close()
    return {
        "yf_rows": len(yf_rows),
        "fred_rows": len(fred_rows),
        "warnings": yf_warn + fred_warn,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", default=str(DEFAULT_DB), help="SQLite DB path")
    ap.add_argument("--skip-fred", action="store_true")
    args = ap.parse_args(argv)
    res = update_macro(args.db, skip_fred=args.skip_fred)
    print(f"macro_series upserted: {res['yf_rows']} yahoo + {res['fred_rows']} fred rows")
    for w in res["warnings"]:
        print(f"  warning: {w}", file=sys.stderr)
    if res["yf_rows"] == 0 and res["fred_rows"] == 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

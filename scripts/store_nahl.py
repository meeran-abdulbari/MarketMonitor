"""Store one day's $NAHL close (Nasdaq Net New Highs).

The StockCharts page's numbers load dynamically, so the daily fetch is a
live-browser read done by the refresh cron's job agent — NOT by this
script and NOT by scripts/run_stage2.py. The agent reads the quote
header's "Last" value + its date on
https://stockcharts.com/sc3/ui/?s=%24NAHL (no sign-in needed, verified
2026-11-19) and passes the numbers here. This script only validates and
upserts the one observation (source='stockcharts').

The seed history (2026-11-05..2026-11-19) was supplied by the user from
StockCharts; the two latest values were verified against the page
(2026-11-18 prev close -584, 2026-11-19 last -744).

If a day's browser read fails or yields no number, this script is never
called for that day — nothing is stored, never a carried-forward or
invented value.

Run: ./venv/bin/python scripts/store_nahl.py --date 2026-11-19 --close -744
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from market_monitor import store  # noqa: E402

DB = ROOT / "data" / "market_monitor.db"


def store_nahl(db_path: str | Path, date: str, close: float) -> float:
    """Validate and upsert the day's $NAHL close.

    Idempotent: re-running the same day overwrites the same cell.
    Returns the close. Raises ValueError on bad inputs.
    """
    if len(date) != 10 or date[4] != "-" or date[7] != "-":
        raise ValueError(f"date must be YYYY-MM-DD, got {date!r}")
    conn = store.connect(db_path)
    try:
        store.upsert_observations(conn, [
            (date, "nahl", float(close), None, "stockcharts", None),
        ])
        conn.commit()
    finally:
        conn.close()
    return float(close)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--date", required=True, help="$NAHL date, YYYY-MM-DD")
    p.add_argument("--close", required=True, type=float,
                   help="$NAHL close (Last) from the StockCharts quote header")
    p.add_argument("--db", default=str(DB), help="SQLite DB path")
    args = p.parse_args(argv)
    try:
        value = store_nahl(args.db, args.date, args.close)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"{args.date}: $NAHL close={value:.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

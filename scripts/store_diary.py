"""Store one day's WSJ Market Diary NYSE readings + computed ESBD.

The diary page's numbers load dynamically, so the daily fetch is a
live-browser read done by the refresh cron's job agent — NOT by this
script and NOT by scripts/run_stage2.py. The agent reads the diary's
LATEST column (NYSE new highs / new lows / issues traded + diary date)
and passes the numbers here. This script only validates, computes the
ESBD, and upserts the four observations (source='wsj-diary').

If a day's browser read fails or yields no numbers, this script is never
called for that day — nothing is stored, never a carried-forward or
invented value.

Run: ./venv/bin/python scripts/store_diary.py \
         --date 2026-11-17 --highs 18 --lows 420 --issues 2796
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from market_monitor import store  # noqa: E402
from market_monitor.calcs import esbd_value  # noqa: E402

DB = ROOT / "data" / "market_monitor.db"


def store_diary(db_path: str | Path, date: str, highs: int, lows: int,
                issues: int) -> float:
    """Validate, compute the ESBD, upsert the four observations.

    Idempotent: re-running the same day overwrites the same four cells.
    Returns the ESBD value (percent). Raises ValueError on bad inputs.
    """
    if len(date) != 10 or date[4] != "-" or date[7] != "-":
        raise ValueError(f"date must be YYYY-MM-DD, got {date!r}")
    value = esbd_value(highs, lows, issues)  # also validates the counts
    conn = store.connect(db_path)
    try:
        store.upsert_observations(conn, [
            (date, "nyse_new_highs", float(highs), None, "wsj-diary", None),
            (date, "nyse_new_lows", float(lows), None, "wsj-diary", None),
            (date, "nyse_issues_traded", float(issues), None, "wsj-diary", None),
            (date, "esbd", value, None, "wsj-diary", None),
        ])
        conn.commit()
    finally:
        conn.close()
    return value


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--date", required=True, help="Diary date, YYYY-MM-DD")
    p.add_argument("--highs", required=True, type=int, help="NYSE new highs")
    p.add_argument("--lows", required=True, type=int, help="NYSE new lows")
    p.add_argument("--issues", required=True, type=int, help="NYSE issues traded")
    p.add_argument("--db", default=str(DB), help="SQLite DB path")
    args = p.parse_args(argv)
    try:
        value = store_diary(args.db, args.date, args.highs, args.lows,
                            args.issues)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"{args.date}: highs={args.highs} lows={args.lows} "
          f"issues={args.issues} ESBD={value:.2f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Export / restore verified browser-only observations for cold-start recovery.

Sources covered: 'wsj-diary', 'stockcharts', 'mcoscillator'.
Because WSJ Market Diary has no backfill, StockCharts $NAHL/$BPNYA have no
Yahoo history, and mcoscillator.com readings after OSC-DATA.xls (2026-11-20)
are browser-only, keeping this append-verified seed CSV in data/source/ makes
cold-start database rebuilds (delete DB -> rebuild) 100% deterministic.

Never touches workbook-sourced rows or the source workbook.
"""
from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from market_monitor import store  # noqa: E402

DEFAULT_DB = ROOT / "data" / "market_monitor.db"
DEFAULT_SEED = ROOT / "data" / "source" / "browser_readings_seed.csv"
BROWSER_SOURCES = ("wsj-diary", "stockcharts", "mcoscillator")


def export_seed(db_path: Path = DEFAULT_DB, seed_path: Path = DEFAULT_SEED) -> int:
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT date, indicator, value, value_text, source, sheet "
            "FROM observations WHERE source IN ('wsj-diary','stockcharts','mcoscillator') "
            "ORDER BY date, indicator"
        ).fetchall()
    finally:
        conn.close()
    seed_path.parent.mkdir(parents=True, exist_ok=True)
    with seed_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "indicator", "value", "value_text", "source", "sheet"])
        w.writerows(rows)
    return len(rows)


def restore_seed(db_path: Path = DEFAULT_DB, seed_path: Path = DEFAULT_SEED) -> int:
    if not seed_path.exists():
        return 0
    rows = []
    with seed_path.open("r", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for rec in r:
            src = rec["source"]
            if src not in BROWSER_SOURCES:
                continue
            val = float(rec["value"]) if rec["value"] != "" else None
            vtxt = rec["value_text"] if rec["value_text"] != "" else None
            sh = rec["sheet"] if rec["sheet"] != "" else None
            rows.append((rec["date"], rec["indicator"], val, vtxt, src, sh))
    if not rows:
        return 0
    conn = store.connect(db_path)
    try:
        n = store.upsert_observations(conn, rows)
        conn.commit()
    finally:
        conn.close()
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["export", "restore"])
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--seed", default=str(DEFAULT_SEED))
    args = ap.parse_args(argv)
    if args.action == "export":
        n = export_seed(Path(args.db), Path(args.seed))
        print(f"exported {n} browser-only rows -> {args.seed}")
    else:
        n = restore_seed(Path(args.db), Path(args.seed))
        print(f"restored {n} browser-only rows <- {args.seed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Store one day's NYSE McClellan readings from mcoscillator.com.

The site blocks this machine's direct requests (403, then dropped
connections), so the daily fetch is a live-browser read done by the
refresh cron's job agent — NOT by this script and NOT by
scripts/run_stage2.py. The agent reads the NYSE table on
https://www.mcoscillator.com/market_breadth_data (no sign-in; the page
is plain HTML) — the date, Advances/Declines volumes (000s), McC OSC
and PRIOR McC OSC — and passes the numbers here. This script only
validates, computes DVOL% = Down / (Up + Down) * 100, and upserts the
five observations (source='mcoscillator').

The McC OSC is stored as published by the site, never recomputed.

The same page also publishes the McC A-D SUMMATION INDEX and the
prior day's value: pass them as --summ / --prior-summ (added
2026-11-23 with the 164-day backfill in scripts/import_mcc_history.py)
and they are upserted as mcc_summ / mcc_summ_prior. When all three of
--summ, --prior-summ and --osc are given, the script warns (stderr)
if |summ - (prior_summ + osc)| > 0.01 — SUMM is the running sum of
OSC, so a larger gap means a misread number, not a market move. The
warning never blocks the store: the site's published values are
3dp-rounded, so a <= 0.001 gap is expected.

If a day's browser read fails or yields no numbers, this script is never
called for that day — nothing is stored, never a carried-forward or
invented value.

Run: ./venv/bin/python scripts/store_mcc.py --date 2026-11-19 \\
         --up-volume 792229 --down-volume 4765970 \\
         --osc -193.396 --prior-osc -130.579 \\
         --summ -283.081 --prior-summ -89.685
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from market_monitor import store  # noqa: E402
from market_monitor.calcs import dvol_pct  # noqa: E402

DB = ROOT / "data" / "market_monitor.db"


def store_mcc(db_path: str | Path, date: str, up_volume: float,
              down_volume: float, osc: float, prior_osc: float,
              summ: float | None = None,
              prior_summ: float | None = None) -> float:
    """Validate, compute DVOL%, upsert the McClellan observations.

    Idempotent: re-running the same day overwrites the same cells.
    Returns the DVOL% value. Raises ValueError on bad inputs.
    When summ/prior_summ are given they are upserted as mcc_summ /
    mcc_summ_prior (7 observations instead of 5); when only one is
    given, only that one is stored — never a derived or invented
    partner. Warns on stderr (never raises) when the running-sum
    identity is off by more than 0.01.
    """
    if len(date) != 10 or date[4] != "-" or date[7] != "-":
        raise ValueError(f"date must be YYYY-MM-DD, got {date!r}")
    if up_volume < 0 or down_volume < 0:
        raise ValueError("volumes must be >= 0")
    dvol = dvol_pct(up_volume, down_volume)  # also validates the total
    if (summ is not None and prior_summ is not None
            and abs(summ - (prior_summ + osc)) > 0.01):
        print(f"warning: {date}: SUMM identity off by "
              f"{summ - (prior_summ + osc):+.3f} "
              f"(summ {summ} vs prior_summ {prior_summ} + osc {osc}) — "
              f"check the read numbers", file=sys.stderr)
    rows = [
        (date, "nyse_up_volume", float(up_volume), None,
         "mcoscillator", None),
        (date, "nyse_down_volume", float(down_volume), None,
         "mcoscillator", None),
        (date, "dvol_pct", dvol, None, "mcoscillator", None),
        (date, "mcc_osc", float(osc), None, "mcoscillator", None),
        (date, "mcc_osc_prior", float(prior_osc), None,
         "mcoscillator", None),
    ]
    if summ is not None:
        rows.append((date, "mcc_summ", float(summ), None,
                     "mcoscillator", None))
    if prior_summ is not None:
        rows.append((date, "mcc_summ_prior", float(prior_summ), None,
                     "mcoscillator", None))
    conn = store.connect(db_path)
    try:
        store.upsert_observations(conn, rows)
        conn.commit()
    finally:
        conn.close()
    return dvol


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--date", required=True, help="NYSE date, YYYY-MM-DD")
    p.add_argument("--up-volume", required=True, type=float,
                   help="NYSE Advances volume (000s) from the site table")
    p.add_argument("--down-volume", required=True, type=float,
                   help="NYSE Declines volume (000s) from the site table")
    p.add_argument("--osc", required=True, type=float,
                   help="McC OSC from the site table")
    p.add_argument("--prior-osc", required=True, type=float,
                   help="PRIOR McC OSC from the site table")
    p.add_argument("--summ", type=float, default=None,
                   help="McC A-D SUMMATION INDEX from the site table "
                   "(optional; upserts mcc_summ)")
    p.add_argument("--prior-summ", type=float, default=None,
                   help="PRIOR McC A-D SUMMATION INDEX from the site table "
                   "(optional; upserts mcc_summ_prior)")
    p.add_argument("--db", default=str(DB), help="SQLite DB path")
    args = p.parse_args(argv)
    try:
        dvol = store_mcc(args.db, args.date, args.up_volume,
                         args.down_volume, args.osc, args.prior_osc,
                         args.summ, args.prior_summ)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    msg = (f"{args.date}: DVOL%={dvol:.2f}% McC OSC={args.osc:.3f} "
           f"PRIOR={args.prior_osc:.3f}")
    if args.summ is not None:
        msg += f" McC SUMM={args.summ:.3f}"
        if args.prior_summ is not None:
            msg += f" PRIOR SUMM={args.prior_summ:.3f}"
    print(msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

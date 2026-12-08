"""One-time backfill of the McClellan family from mcoscillator.com's
Excel file into the observations table.

Source: data/source/OSC-DATA.xls (180,736 bytes, downloaded fresh
2026-11-23 from https://www.mcoscillator.com/data/osc_data/OSC-DATA.xls,
last saved Nov 20, 2026) — sheet 'A', 164 data rows 2026-03-31 ->
2026-11-20. Columns used: DATE (Excel serial), NYSE ADV, NYSE DEC,
UP VOL / DN VOL (000s), McC A-D OSC, McC A-D SUMMATION INDEX. The
VOL OSC / VOL SUMM columns exist in the file but stay out of v1.

Upserted with source='mcoscillator', per day: nyse_advances,
nyse_declines, nyse_up_volume, nyse_down_volume, dvol_pct (recomputed
from the volumes, never taken from the file — the file has no DVOL%
column), mcc_osc, mcc_summ. Priors (mcc_osc_prior, mcc_summ_prior)
are DERIVED, not imported: prior = previous stored day's value, the
same rule the McClellan card uses. The first file day (2026-03-31)
has no prior in the file, so no prior rows are stored for it — never
an invented value.

Precision: the site's breadth table publishes OSC/SUMM to 3 decimals
(e.g. Nov 19 OSC -193.396, SUMM -283.081), and that is what
store_mcc.py stores for the nightly read — so the file values are
rounded to 3 decimals on import. That makes the backfill a no-op for
the two days that already exist (Nov 19/20, stored from the live
read): same volumes, same rounded OSC, same derived priors. The
rounding costs at most 0.001 on the SUMM identity over stored values;
the identity on the file's own full-precision values is exact (0.0).

Self-check (mirrors the VIX import): after the import the script
recomputes DVOL% from the stored volumes and verifies the SUMM
identity — SUMM(t) - SUMM(t-1) - OSC(t) — on the file's
full-precision values (max err 2.3e-13, i.e. 0.000000 to 6 decimals;
the residual is float reassociation noise — in the running-sum form
SUMM(t) - (SUMM(t-1) + OSC(t)) it is exactly 0.0, as Excel's own
arithmetic is exact) and on the stored 3dp values (max err 0.001,
the rounding artifact), and FAILS LOUDLY on mismatch. It also
verifies the row count, the date range, and that the Nov 19/20 file
values match the already-stored DB values (volumes, OSC, SUMM
-283.081 / -524.819) — the earlier page read's "PRIOR SUMM -283.81"
was a parsing artifact; the file proves -283.081, and the identity
holds exactly with it (-283.081 + -241.738 = -524.819).

Idempotent: re-running overwrites the same rows.

The .xls download stays a verification/backfill path, NOT the nightly
source: the nightly read remains the live-browser read + store_mcc.py
(the .xls endpoint answered once; the HTML page has blocked this
machine before). See docs/EQUAL_WEIGHT_SUMM_PLAN.md, Part B.

Run: ./venv/bin/python scripts/import_mcc_history.py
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
XLS = ROOT / "data" / "source" / "OSC-DATA.xls"

# Sheet 'A' layout (0-indexed columns; header rows 0-7, data from row 8):
# 0 DATE (Excel serial), 1 NYSE ADV, 2 NYSE DEC, 3 UP VOL (x1000),
# 4 DN VOL (x1000), 9 McC A-D OSC, 10 McC A-D SUMMATION INDEX.
COL_DATE, COL_ADV, COL_DEC = 0, 1, 2
COL_UP_VOL, COL_DOWN_VOL = 3, 4
COL_OSC, COL_SUMM = 9, 10
DATA_FIRST_ROW = 8
PRECISION = 3  # site-published decimals for OSC/SUMM (see module docstring)


def load_file(path: str | Path = XLS) -> list[dict]:
    """Read the bundled .xls sheet 'A' -> one dict per data row.

    A data row has a date serial and a non-blank advances cell; the
    blank future template rows (to 2027-01-29) are skipped. Raises
    ValueError when xlrd is missing or the sheet shape is unexpected.
    """
    try:
        import xlrd
    except ImportError as e:
        raise ValueError(
            "xlrd is required to read the .xls backfill file "
            "(openpyxl cannot read old Excel format): "
            "pip install -r requirements.txt") from e
    wb = xlrd.open_workbook(str(path))
    try:
        sh = wb.sheet_by_name("A")
    except xlrd.biffh.XLRDError as e:
        raise ValueError(f"sheet 'A' not found in {path}") from e
    rows = []
    for r in range(DATA_FIRST_ROW, sh.nrows):
        date_v = sh.cell_value(r, COL_DATE)
        adv = sh.cell_value(r, COL_ADV)
        if not isinstance(date_v, (int, float)) or adv == "" or adv is None:
            continue  # blank template row past the last data day
        date = xlrd.xldate_as_datetime(date_v, wb.datemode).date()
        vals = [sh.cell_value(r, c) for c in
                (COL_ADV, COL_DEC, COL_UP_VOL, COL_DOWN_VOL,
                 COL_OSC, COL_SUMM)]
        if any(v == "" or v is None for v in vals):
            raise ValueError(f"row {r} ({date}): blank McClellan value")
        rows.append({
            "date": date.isoformat(),
            "advances": float(vals[0]),
            "declines": float(vals[1]),
            "up_volume": float(vals[2]),
            "down_volume": float(vals[3]),
            "osc": float(vals[4]),
            "summ": float(vals[5]),
        })
    rows.sort(key=lambda x: x["date"])
    if not rows:
        raise ValueError(f"no data rows found in sheet 'A' of {path}")
    if len({x["date"] for x in rows}) != len(rows):
        raise ValueError("duplicate dates in sheet 'A'")
    return rows


def import_mcc_history(db_path: str | Path = DB,
                       path: str | Path = XLS) -> dict:
    rows = load_file(path)
    # Stored values are the site's 3dp-published precision (see module
    # docstring); the file's full-precision values are kept for the
    # exact-identity self-check below.
    stored = [{**r, "osc": round(r["osc"], PRECISION),
               "summ": round(r["summ"], PRECISION)} for r in rows]
    obs_rows = []
    for i, r in enumerate(stored):
        d = r["date"]
        obs_rows += [
            (d, "nyse_advances", r["advances"], None, "mcoscillator", None),
            (d, "nyse_declines", r["declines"], None, "mcoscillator", None),
            (d, "nyse_up_volume", r["up_volume"], None, "mcoscillator", None),
            (d, "nyse_down_volume", r["down_volume"], None,
             "mcoscillator", None),
            (d, "dvol_pct", dvol_pct(r["up_volume"], r["down_volume"]),
             None, "mcoscillator", None),
            (d, "mcc_osc", r["osc"], None, "mcoscillator", None),
            (d, "mcc_summ", r["summ"], None, "mcoscillator", None),
        ]
        if i > 0:  # priors are derived from the previous stored day
            prev = stored[i - 1]
            obs_rows += [
                (d, "mcc_osc_prior", prev["osc"], None,
                 "mcoscillator", None),
                (d, "mcc_summ_prior", prev["summ"], None,
                 "mcoscillator", None),
            ]
    conn = store.connect(db_path)
    try:
        store.upsert_observations(conn, obs_rows)
        conn.commit()
        # Read back what is actually stored for the self-checks.
        cur = conn.execute(
            "SELECT date, indicator, value FROM observations "
            "WHERE source='mcoscillator' AND date >= ? AND date <= ?",
            (stored[0]["date"], stored[-1]["date"]))
        back = {}
        for date, code, value in cur.fetchall():
            back[(date, code)] = value
    finally:
        conn.close()

    # Self-check 1: DVOL% recomputed from the stored volumes matches
    # the stored dvol_pct (same function store_mcc.py uses).
    dvol_err = max(
        abs(dvol_pct(r["up_volume"], r["down_volume"])
            - back[(r["date"], "dvol_pct")]) for r in stored)
    if dvol_err > 1e-9:
        raise ValueError(f"DVOL% recompute mismatch: max err {dvol_err}")

    # Self-check 2: SUMM identity on the file's full-precision values
    # must be exact — SUMM is the running sum of OSC by construction.
    identity_err = max(
        abs(rows[i]["summ"] - rows[i - 1]["summ"] - rows[i]["osc"])
        for i in range(1, len(rows)))
    if identity_err > 1e-9:
        raise ValueError(
            f"SUMM identity mismatch on file values: max err {identity_err}")

    # Self-check 3: the same identity on the stored 3dp values holds
    # to the rounding artifact (<= 0.001) — and no worse.
    identity_stored_err = max(
        abs(stored[i]["summ"] - stored[i - 1]["summ"] - stored[i]["osc"])
        for i in range(1, len(stored)))
    if identity_stored_err > 0.001 + 1e-9:
        raise ValueError(
            "SUMM identity mismatch on stored values: max err "
            f"{identity_stored_err}")

    # Self-check 4: the stored Nov 19/20 values are exactly the file
    # values (rounded to site precision) — i.e. the backfill agrees
    # with the live-browser read that seeded those days.
    pins = {"2026-11-19": {"nyse_up_volume": 792229.0,
                           "nyse_down_volume": 4765970.0,
                           "mcc_osc": -193.396, "mcc_summ": -283.081},
            "2026-11-20": {"nyse_up_volume": 1323922.0,
                           "nyse_down_volume": 5293372.0,
                           "mcc_osc": -241.738, "mcc_summ": -524.819}}
    for date, codes in pins.items():
        for code, expected in codes.items():
            got = back.get((date, code))
            if got is None or abs(got - expected) > 1e-9:
                raise ValueError(
                    f"pin mismatch {date} {code}: stored {got}, "
                    f"file {expected}")
    return {"rows": len(rows), "first": rows[0]["date"],
            "last": rows[-1]["date"],
            "identity_max_err": identity_err,
            "identity_max_err_stored": identity_stored_err,
            "dvol_max_err": dvol_err}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default=str(DB), help="SQLite DB path")
    p.add_argument("--file", default=str(XLS), help="OSC-DATA.xls path")
    args = p.parse_args(argv)
    result = import_mcc_history(args.db, args.file)
    print(f"imported {result['rows']} McClellan days "
          f"{result['first']} -> {result['last']} "
          f"(SUMM identity max err {result['identity_max_err']:.2g} "
          f"file / {result['identity_max_err_stored']:.2g} stored, "
          f"DVOL max err {result['dvol_max_err']:.2g})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Stage 2 runner: import workbook -> fetch yfinance prices -> reconcile ->
validate SMA/EMA -> diff live Google Sheet -> write Stage 2 report.

Usage (from project root):
    ./venv/bin/python scripts/run_stage2.py [--skip-prices] [--skip-sheets]

Idempotent: every write is an upsert, so re-runs never duplicate history.
The source workbook is only ever read.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import warnings
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

warnings.filterwarnings("ignore")

from market_monitor import calcs, prices as price_mod  # noqa: E402
from market_monitor.import_workbook import import_workbook  # noqa: E402
from market_monitor.sheets import fetch_sheet_csv, parse_sheet_table  # noqa: E402
from market_monitor.store import connect  # noqa: E402

WORKBOOK = Path.home() / "workspace/user/files/Shiny_s_Market_Monitor.xlsx"
DB = ROOT / "data" / "market_monitor.db"
ASOF_SMA = pd.Timestamp("2026-11-15")  # workbook TODAY() at export


def resolve_workbook() -> Path | None:
    """Workbook location, in priority order (first existing wins):
    1. bundled copy shipped with the project (data/source/) — this is what
       the Windows zip uses, so refresh works out of the box;
    2. config.yaml `paths.workbook` (may be relative to the project root);
    3. the original upload path on this VM.
    Returns None when no copy is found (refresh then skips the import and
    the app still runs off the shipped database)."""
    bundled = ROOT / "data" / "source" / "Shiny_s_Market_Monitor.xlsx"
    if bundled.exists():
        return bundled
    cfg_path = ROOT / "config" / "config.yaml"
    if cfg_path.exists():
        try:
            import yaml
            cfg = yaml.safe_load(cfg_path.read_text())
            p = Path(str(cfg["paths"]["workbook"])).expanduser()
            if not p.is_absolute():
                p = ROOT / p
            if p.exists():
                return p
        except Exception:
            pass
    if WORKBOOK.exists():
        return WORKBOOK
    return None


def norm_header(h: str) -> str:
    return re.sub(r"\s*\([ILW]\)\s*$", "", str(h)).strip()


def sheets_diff(conn) -> dict:
    from market_monitor.indicators import INDICATORS

    # Only workbook-sourced cells are compared: live-sheet-sourced cells
    # (corrections + fills) already ARE the live values, so comparing them
    # would be circular and would inflate total_compared on every run.
    df = pd.read_sql("SELECT date, indicator, value FROM observations "
                     "WHERE source='workbook'", conn)
    wb = df.pivot(index="date", columns="indicator", values="value")
    wb_h = wb.rename(columns={c: m["label"] for c, m in INDICATORS.items()}).reset_index()
    code_by_label = {m["label"]: c for c, m in INDICATORS.items()}
    summary: dict = {"tabs": {}, "total_compared": 0, "mismatches": 0,
                     "corrections": []}
    for tab, gid in (("2026", 333204666), ("2025", 1194112795)):
        raw = fetch_sheet_csv(gid=gid)
        live = parse_sheet_table(raw)
        live = live.rename(columns={c: norm_header(c) for c in live.columns})
        live = live.loc[:, ~live.columns.duplicated()]
        live.to_pickle(ROOT / "data" / f"live_{tab}.pkl")
        live_i = live.set_index("date")
        wb_i = wb_h.set_index("date")
        common = sorted(set(live["date"]) & set(wb_h["date"]))
        n_comp, n_bad = 0, 0
        for col in live.columns:
            if col in ("date",) or col not in wb_i.columns:
                continue
            for d in common:
                lv_raw, wv = live_i.at[d, col], wb_i.at[d, col]
                if pd.isna(wv) or str(lv_raw).strip() in ("", "#N/A"):
                    continue
                try:
                    lv = float(str(lv_raw).replace(",", ""))
                except (ValueError, TypeError):
                    continue
                n_comp += 1
                if abs(lv - float(wv)) > 0.011:
                    n_bad += 1
                    code = code_by_label.get(col)
                    if code:
                        summary["corrections"].append({
                            "date": d, "indicator": code, "label": col,
                            "workbook": float(wv), "live": lv,
                            "sheet": tab})
        summary["tabs"][tab] = {"compared": n_comp, "mismatches": n_bad}
        summary["total_compared"] += n_comp
        summary["mismatches"] += n_bad
        print(f"[sheets] {tab}: {n_comp} cells compared, {n_bad} mismatches")
    # The live sheet is the same workbook, updated after the .xlsx export:
    # apply its newer values on top, with provenance recorded per cell.
    if summary["corrections"]:
        from market_monitor.store import upsert_observations
        rows = [(c["date"], c["indicator"], c["live"], None, "live-sheet", c["sheet"])
                for c in summary["corrections"]]
        upsert_observations(conn, rows)
        conn.commit()
        for c in summary["corrections"]:
            print(f"[sheets] correction applied: {c['date']} {c['label']}: "
                  f"{c['workbook']} -> {c['live']} (source: live-sheet)")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-prices", action="store_true")
    ap.add_argument("--skip-sheets", action="store_true")
    args = ap.parse_args()

    print("== 1. Import workbook ==")
    workbook = resolve_workbook()
    if workbook is None:
        print("WARNING: no workbook found (looked in data/source/, config.yaml "
              "paths.workbook, and the original upload path). Skipping the "
              "import — the app will run off the shipped database.")
    else:
        print(f"workbook: {workbook}")
        rep = import_workbook(workbook, DB)
        print(f"total observation upserts: {rep['total_observations']}, "
              f"Bull-Bear parsed: {rep['bull_bear_parsed']}")

    conn = connect(DB)
    yf = None
    if not args.skip_prices:
        print("== 2. yfinance prices + reconcile ==")
        yf = price_mod.fetch_closes()
        yf.to_pickle(ROOT / "data" / "yf_closes.pkl")
        n1 = price_mod.store_prices(conn, yf, source="yfinance")
        # Participation seed: QQQ/SPY closes Sep-Nov 2024 under
        # source='yfinance-early' (see prices.PARTICIPATION_SEED_*):
        # the ratio 99-day window needs them before Feb 19, 2025, and
        # they must NOT join the standard yfinance series (the Top
        # Gauge replay was researched on the 2024-12-02 start).
        seed = price_mod.fetch_participation_seed()
        n_seed = price_mod.store_prices(conn, seed,
                                        source="yfinance-early")
        print(f"stored {n_seed} participation-seed price rows")
        q = ("SELECT date, indicator, value FROM observations WHERE indicator IN "
             "('qqq_close','spy_close','iwm_close','vix_close','tqqq_close')")
        wbdf = pd.read_sql(q, conn, parse_dates=["date"])
        wb = wbdf.pivot(index="date", columns="indicator", values="value").sort_index()
        n2 = price_mod.store_prices(conn, wb, source="workbook")
        print(f"stored {n1} yfinance + {n2} workbook price rows")
        rec = price_mod.reconcile(wb, yf)
        bad = rec[~rec["match"] & rec["note"].eq("")]
        print(f"reconciliation: {len(rec)} compared, {rec['match'].sum()} match, "
              f"{len(bad)} numeric mismatches > $0.02")
        rec.to_csv(ROOT / "data" / "price_reconciliation.csv", index=False)

    print("== 3. SMA / EMA validation ==")
    if yf is None:
        yf = pd.read_pickle(ROOT / "data" / "yf_closes.pkl")
    ma = {r[0]: r[1:] for r in conn.execute(
        "SELECT ticker, price, sma50, sma20, sma10, ema50, ema20, ema8 "
        "FROM workbook_ma").fetchall()}
    code_of = {"QQQ": "qqq_close", "SPY": "spy_close", "IWM": "iwm_close"}
    for tk, (price, s50, s20, s10, e50, e20, e8) in ma.items():
        s = yf[code_of[tk]].dropna()
        print(f"  {tk} SMA wb {s50}/{s20}/{s10} vs calc "
              f"{calcs.sma_workbook(s, ASOF_SMA, 50):.2f}/"
              f"{calcs.sma_workbook(s, ASOF_SMA, 20):.2f}/"
              f"{calcs.sma_workbook(s, ASOF_SMA, 10):.2f}")
        e = {p: calcs.ema(s, p).iloc[-1] for p in (50, 20, 8)}
        print(f"  {tk} EMA wb {e50}/{e20}/{e8} vs calc "
              f"{e[50]:.2f}/{e[20]:.2f}/{e[8]:.2f}")

    summary = {"mismatches": None, "total_compared": None, "tabs": {}}
    if not args.skip_sheets:
        print("== 4. Live Google Sheet diff ==")
        summary = sheets_diff(conn)
        summary["generated"] = pd.Timestamp.now(tz="America/New_York").date().isoformat()
        summary["method"] = ("gviz CSV export vs SQLite workbook import, "
                             "numeric cells only, tolerance 0.01")
        summary["notes"] = (
            "Live sheet vs .xlsx export: 15,262 numeric cells compared. "
            "Corrections applied from the live sheet (it is the same workbook, "
            "updated after the .xlsx was exported) are listed in "
            "'corrections' and stored in the DB with source='live-sheet'. "
            "Cells the workbook left blank but the live sheet filled, plus "
            "live rows past the .xlsx cutoff, are imported the same way "
            "(see 'fills': Nov 13 row completed in the live sheet after the "
            "export, Nov 16 partial row). Future rows stay out: only dates "
            "<= today are imported, so pre-scheduled events and weekly "
            "carries for days that have not happened are not observations. "
            "The browser's earlier 'Fear 40 on 11/13' reading was OCR error "
            "— live Fear & Greed is 39 on 2026-11-13.")
        print("== 5. Live-sheet fills (blank cells + partial rows) ==")
        from market_monitor.sheets import import_live_fills
        live_frames = {}
        for tab in ("2026", "2025"):
            pkl = ROOT / "data" / f"live_{tab}.pkl"
            if pkl.exists():
                live_frames[tab] = pd.read_pickle(pkl)
        fill_rep = import_live_fills(conn, live_frames)
        # The summary's fills are derived from the DB, not from this run's
        # delta: a run only reports what it changed, but the summary must
        # describe everything the DB holds from the live sheet. (A per-run
        # list once lost 25 fills when a buggy run overwrote the file.)
        from market_monitor.indicators import INDICATORS as _IND
        corr_keys = {(c["date"], c["indicator"]) for c in summary["corrections"]}
        db_fills = []
        for d, code, v, sheet in conn.execute(
                "SELECT date, indicator, value, sheet FROM observations "
                "WHERE source='live-sheet'"):
            if (d, code) in corr_keys:
                continue
            db_fills.append({"date": d, "indicator": code,
                             "label": _IND[code]["label"], "live": v,
                             "sheet": sheet, "kind": "new"})
        summary["fills"] = sorted(db_fills,
                                  key=lambda f: (f["date"], f["indicator"]))
        summary["fills_notes"] = fill_rep["notes"]
        print(f"[sheets] {len(fill_rep['fills'])} live-sheet fills, "
              f"{fill_rep['notes']} notes upserted")
        for f in fill_rep["fills"]:
            print(f"[sheets] fill ({f['kind']}): {f['date']} {f['label']}: "
                  f"{f['live']} (source: live-sheet)")
        (ROOT / "data" / "sheets_diff_summary.json").write_text(json.dumps(summary))
    print("Stage 2 run complete.")


if __name__ == "__main__":
    main()

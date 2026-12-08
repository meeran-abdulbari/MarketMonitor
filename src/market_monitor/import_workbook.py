"""Import Shiny's Market Monitor .xlsx into SQLite (read-only on the source).

Rules (from Stage 1 inspection):
- Use cached values (data_only=True): GOOGLEFINANCE formulas survive in the
  .xlsx only as __xludf.DUMMYFUNCTION wrappers; their cached fallbacks ARE
  the closes. Live prices are re-sourced separately (see prices.py).
- Literal-arithmetic cells (e.g. Bull-Bear `=62.3-16.4`, $USHL `=-139+333`)
  are already evaluated in the cached values; they are imported as values.
  The Bull-Bear inputs are additionally recovered by parsing the E/F
  formulas into bull_pct_ibd / bear_pct_ibd observations.
- Future template rows are EXCLUDED: in the 2026 sheet, dates are
  pre-generated to 2027-01-08 but only rows up to the last row with a
  numeric QQQ close (2026-11-13) are real. Rows after that carry only
  forward-copied weekly values and '#N/A' prices. The cutoff is logged.
- '#N/A' cells are skipped (no observation), never stored as zero.
- Upserts by (date, indicator): re-imports never duplicate history.
- The source workbook is never written to.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import openpyxl

from .indicators import INDICATORS, NUMERIC_INDICATORS
from .store import connect, set_meta, upsert_observations

DATA_SHEETS = ("2026", "2025")
ARITH_RE = re.compile(r"^=\s*([0-9.]+)\s*-\s*([0-9.]+)\s*$")
RATIO_RE = re.compile(r"^=\s*([0-9.]+)\s*/\s*([0-9.]+)\s*$")

# Extreme Values sheet labels -> indicator codes (where they map).
EXTREME_LABEL_MAP = {
    "$NDFI (I)": "ndfi",
    "T2108 (L)": "t2108",
    "Fear & Greed (I)": "fear_greed",
    "$MMFI (I)": "mmfi",
    "$NAA200R (L)": "naa200r",
    "NAAIM (W)": "naaim",
    "Bull-Bear (W)": "bull_bear",
    "Bull/Bear Ratio": "bull_bear_ratio",
    "$USHL (L)": "ushl",
    "!AAIIBULL-!AAIIBEAR (W)": "aaii_spread",
    "$SPXA50R (L)": "spxa50r",
    "CPC (I)": "cpc",
    "VIX": "vix_close",
    "$NCFD": "ncfd",
    "R2TW": "r2tw",
    "S&P Bullish % Index (L)": "sp_bull_pct",
    "$NCTW": "nctw",
    "$NCFI": "ncfi",
    "$NDFD": "ndfd",
}


def _date_str(value) -> str | None:
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    return None


def _is_na(value) -> bool:
    return isinstance(value, str) and value.strip() in ("#N/A", "#VALUE!", "#DIV/0!")


def last_real_row(ws_values) -> int:
    """Last row whose QQQ close (col Q=17) is numeric. Future template rows
    have '#N/A' there. Returns 2 if none found."""
    last = 2
    for r in range(3, ws_values.max_row + 1):
        v = ws_values.cell(r, 17).value
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            last = r
    return last


def parse_bull_bear(e_formula, f_formula):
    """Recover IBD bull/bear inputs from `=62.3-16.4` (and `=62.3/16.4`).

    Returns (bull, bear) or (None, None). The F (ratio) formula is used as
    a cross-check when present; one row (2025-11-05) has E but no F, and
    is accepted on E alone since 57.7-13.5 == cached 44.2.
    """
    if not isinstance(e_formula, str):
        return None, None
    m1 = ARITH_RE.match(e_formula)
    if not m1:
        return None, None
    bull_e, bear_e = float(m1.group(1)), float(m1.group(2))
    if isinstance(f_formula, str):
        m2 = RATIO_RE.match(f_formula)
        if not m2:
            return None, None
        bull_f, bear_f = float(m2.group(1)), float(m2.group(2))
        if abs(bull_e - bull_f) > 1e-9 or abs(bear_e - bear_f) > 1e-9:
            return None, None  # inconsistent literals — do not guess
    return bull_e, bear_e


def import_workbook(workbook_path: str | Path, db_path: str | Path,
                    verbose: bool = True) -> dict:
    workbook_path = Path(workbook_path).expanduser()
    wbv = openpyxl.load_workbook(workbook_path, data_only=True)
    wbf = openpyxl.load_workbook(workbook_path, data_only=False)

    conn = connect(db_path)
    report: dict = {"sheets": {}, "excluded_future_rows": {}, "bull_bear_parsed": 0,
                    "bull_bear_unparsed": [], "tqqq_rows": 0, "ema_rows": 0}
    total_obs = 0

    for sheet in DATA_SHEETS:
        wsv, wsf = wbv[sheet], wbf[sheet]
        cutoff = last_real_row(wsv)
        excluded = [r for r in range(cutoff + 1, wsv.max_row + 1)
                    if _date_str(wsv.cell(r, 1).value) is not None]
        report["excluded_future_rows"][sheet] = len(excluded)
        rows: list[tuple] = []
        notes: list[tuple] = []
        tqqq_rows: list[tuple] = []
        dates_seen: list[str] = []

        for r in range(3, cutoff + 1):
            date = _date_str(wsv.cell(r, 1).value)
            if date is None:
                continue
            dates_seen.append(date)
            for code in NUMERIC_INDICATORS:
                # Indicators with no workbook column (e.g. the ESBD diary
                # readings, source='wsj-diary') are not workbook cells.
                if "col" not in INDICATORS[code]:
                    continue
                col_letter = INDICATORS[code]["col"]
                cell = wsv[f"{col_letter}{r}"]
                v = cell.value
                if v is None or _is_na(v):
                    continue
                if isinstance(v, bool):
                    continue
                if isinstance(v, (int, float)):
                    rows.append((date, code, float(v), None, "workbook", sheet))
                elif isinstance(v, str):
                    rows.append((date, code, None, v, "workbook", sheet))
            # Bull/Bear inputs from literal formulas (2025 sheet only).
            if sheet == "2025":
                bull, bear = parse_bull_bear(wsf.cell(r, 5).value, wsf.cell(r, 6).value)
                if bull is not None:
                    rows.append((date, "bull_pct_ibd", bull, None, "workbook-formula", sheet))
                    rows.append((date, "bear_pct_ibd", bear, None, "workbook-formula", sheet))
                    report["bull_bear_parsed"] += 1
                elif isinstance(wsv.cell(r, 5).value, (int, float)):
                    report["bull_bear_unparsed"].append((date, wsf.cell(r, 5).value))
            # Text notes.
            for kind, col in (("events", "AT"), ("thinking", "AU")):
                v = wsv[f"{col}{r}"].value
                if isinstance(v, str) and v.strip():
                    notes.append((date, kind, v.strip(), sheet))
            # TQQQ log (2025 only, cols AV:AY).
            if sheet == "2025":
                tq_close = wsv[f"AV{r}"].value
                tq_action = wsv[f"AW{r}"].value
                tq_holding = wsv[f"AX{r}"].value
                tq_comment = wsv[f"AY{r}"].value
                if any(v is not None for v in (tq_close, tq_action, tq_holding, tq_comment)):
                    tqqq_rows.append((
                        date,
                        float(tq_close) if isinstance(tq_close, (int, float)) else None,
                        float(tq_action) if isinstance(tq_action, (int, float)) else None,
                        float(tq_holding) if isinstance(tq_holding, (int, float)) else None,
                        tq_comment if isinstance(tq_comment, str) else None,
                        sheet,
                    ))
                    if isinstance(tq_comment, str) and tq_comment.strip():
                        notes.append((date, "tqqq_comment", tq_comment.strip(), sheet))

        n = upsert_observations(conn, rows)
        total_obs += n
        if notes:
            conn.executemany(
                """INSERT INTO notes(date, kind, text, sheet) VALUES (?, ?, ?, ?)
                   ON CONFLICT(date, kind) DO UPDATE SET text=excluded.text, sheet=excluded.sheet""",
                notes,
            )
        if tqqq_rows:
            conn.executemany(
                """INSERT INTO tqqq_log(date, close, action, holding, comment, sheet)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(date) DO UPDATE SET close=excluded.close, action=excluded.action,
                     holding=excluded.holding, comment=excluded.comment, sheet=excluded.sheet""",
                tqqq_rows,
            )
            report["tqqq_rows"] += len(tqqq_rows)
        report["sheets"][sheet] = {
            "cutoff_row": cutoff,
            "first_date": dates_seen[0] if dates_seen else None,
            "last_date": dates_seen[-1] if dates_seen else None,
            "trading_days": len(dates_seen),
            "observations": n,
            "notes": len(notes),
        }
        if verbose:
            print(f"[{sheet}] rows 3..{cutoff} ({dates_seen[0]}..{dates_seen[-1]}, "
                  f"{len(dates_seen)} days), {n} observations, "
                  f"{len(excluded)} future template rows excluded")

    # Moving Averages snapshot (hidden sheet): cached values as reference.
    ws_ma_v = wbv["Moving Averages"]
    ma_rows = []
    for r, ticker in ((3, "QQQ"), (4, "SPY"), (5, "IWM")):
        vals = [ws_ma_v[f"{c}{r}"].value for c in ("B", "C", "D", "E", "F", "G", "H")]
        if all(isinstance(v, (int, float)) for v in vals):
            ma_rows.append((ticker, *vals))
    conn.executemany(
        """INSERT INTO workbook_ma(ticker, price, sma50, sma20, sma10, ema50, ema20, ema8)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(ticker) DO UPDATE SET price=excluded.price, sma50=excluded.sma50,
             sma20=excluded.sma20, sma10=excluded.sma10, ema50=excluded.ema50,
             ema20=excluded.ema20, ema8=excluded.ema8""",
        ma_rows,
    )

    # EMA Calcs history (hidden sheet): offset, ticker, close, EMA 50/20/8.
    ws_ema_v = wbv["EMA Calcs"]
    ema_rows = []
    for r in range(2, ws_ema_v.max_row + 1):
        offset = ws_ema_v.cell(r, 1).value
        if not isinstance(offset, (int, float)):
            continue
        for ticker, c0, e50, e20, e8 in (("QQQ", "B", "E", "F", "G"),
                                        ("SPY", "C", "H", "I", "J"),
                                        ("IWM", "D", "K", "L", "M")):
            close = ws_ema_v[f"{c0}{r}"].value
            ema_rows.append((
                int(offset), ticker,
                float(close) if isinstance(close, (int, float)) else None,
                _f(ws_ema_v[f"{e50}{r}"].value),
                _f(ws_ema_v[f"{e20}{r}"].value),
                _f(ws_ema_v[f"{e8}{r}"].value),
            ))
    conn.executemany(
        """INSERT INTO workbook_ema_history(offset_days, ticker, close, ema50, ema20, ema8)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(offset_days, ticker) DO UPDATE SET close=excluded.close,
             ema50=excluded.ema50, ema20=excluded.ema20, ema8=excluded.ema8""",
        ema_rows,
    )
    report["ema_rows"] = len(ema_rows)

    # Extreme Values observed (rows 2-20).
    ws_x = wbv["Extreme Values observed"]
    ext_rows = []
    for r in range(2, 21):
        label = ws_x.cell(r, 1).value
        lo, hi = ws_x.cell(r, 2).value, ws_x.cell(r, 3).value
        if not isinstance(label, str):
            continue
        notes_txt = " | ".join(
            str(ws_x[f"{c}{r}"].value) for c in ("E", "F", "G", "H")
            if ws_x[f"{c}{r}"].value is not None)
        ext_rows.append((EXTREME_LABEL_MAP.get(label, label),
                         float(lo) if isinstance(lo, (int, float)) else None,
                         float(hi) if isinstance(hi, (int, float)) else None,
                         notes_txt or None))
    conn.executemany(
        """INSERT INTO extremes(indicator, min_value, max_value, notes) VALUES (?, ?, ?, ?)
           ON CONFLICT(indicator) DO UPDATE SET min_value=excluded.min_value,
             max_value=excluded.max_value, notes=excluded.notes""",
        ext_rows,
    )
    report["extremes"] = len(ext_rows)

    conn.execute(
        "INSERT INTO import_log(run_at, source, rows_upserted, detail) VALUES "
        "(datetime('now'), 'workbook', ?, ?)",
        (total_obs, str({k: v["last_date"] for k, v in report["sheets"].items()})),
    )
    set_meta(conn, "workbook_last_import", dt.datetime.now().isoformat())
    set_meta(conn, "workbook_path", str(workbook_path))
    conn.commit()
    report["total_observations"] = total_obs
    return report


def _f(v):
    return float(v) if isinstance(v, (int, float)) else None

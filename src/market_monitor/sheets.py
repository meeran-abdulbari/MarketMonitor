"""Live Google Sheet comparison via the public gviz CSV export.

The sheet is link-shared (view-only, no sign-in), so each tab can be
fetched as CSV without credentials:
  https://docs.google.com/spreadsheets/d/<id>/gviz/tq?tqx=out:csv&gid=<gid>
This module only READS. It never writes to the sheet.
"""
from __future__ import annotations

import io
import re

import pandas as pd
import requests

SPREADSHEET_ID = "1SV1OvcAWoEieKdS5RaNYR8vr9UPTKbqwZadjkC08FlA"
GIDS = {"2025": 1194112795, "2026": 333204666}

# Live-sheet header aliases: the sheet's column names drift when Shiny
# renames one (2026-11-30: the Nasdaq Bullish % column became
# 'NDX Bullish %' in the 2026 tab and 'NDX Bullish % Index' in the
# 2025 tab). Map them to the workbook's label here — parse_sheet_table
# is the single point where live headers enter the system, so the diff
# and the fills both keep matching the column. Without the alias the
# whole column drops out of the diff (2026-11-30: 15,261 -> 14,774
# compared cells) and its fills stop landing.
HEADER_ALIASES = {
    "NDX Bullish %": "Nasdaq Bullish % Index",
    "NDX Bullish % Index": "Nasdaq Bullish % Index",
}


def fetch_sheet_csv(spreadsheet_id: str = SPREADSHEET_ID, gid: int = 333204666,
                    timeout: int = 30) -> pd.DataFrame:
    url = (f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/gviz/tq"
           f"?tqx=out:csv&gid={gid}")
    r = requests.get(url, timeout=timeout)
    r.raise_for_status()
    # gviz CSV: row 1 = group labels, row 2 = headers, row 3+ = data.
    raw = pd.read_csv(io.StringIO(r.text), header=None, dtype=str, keep_default_na=False)
    return raw


def parse_sheet_table(raw: pd.DataFrame) -> pd.DataFrame:
    """Turn the raw gviz CSV into a tidy frame.

    gviz merges the sheet's rows 1+2 into ONE CSV header row
    (e.g. "Link Fear & Greed (I)"); data starts at CSV row 1.
    Returns columns: date + one column per header (row-1 group labels and
    the "Link " prefix stripped). Rows with no parseable date are dropped.
    Values are kept as strings here; numeric conversion happens in the diff.
    """
    headers = []
    for h in raw.iloc[0].tolist():
        h = str(h).strip()
        if h.startswith("Link "):
            h = h[len("Link "):].strip()
        # Canonicalise renamed headers (HEADER_ALIASES): compare the
        # header with its (I)/(L)/(W) suffix stripped, so 'NDX Bullish
        # % (I)' and 'NDX Bullish % Index (I)' both map to the
        # workbook label 'Nasdaq Bullish % Index'.
        base = re.sub(r"\s*\([ILW]\)\s*$", "", h).strip()
        headers.append(HEADER_ALIASES.get(base, h))
    df = raw.iloc[1:].copy()
    df.columns = headers
    df = df.rename(columns={headers[0]: "date"})
    df["date"] = pd.to_datetime(df["date"], format="%m/%d/%y", errors="coerce")
    df = df[df["date"].notna()].copy()
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    return df.reset_index(drop=True)


def diff_vs_workbook(sheet_df: pd.DataFrame, workbook_df: pd.DataFrame,
                     tol: float = 0.011) -> pd.DataFrame:
    """Compare live-sheet values vs workbook cached values.

    Both frames must have a 'date' column (YYYY-MM-DD strings) and matching
    indicator header names. Returns mismatches where both sides are numeric
    and |diff| > tol, plus rows present on one side only.
    """
    wb = workbook_df.set_index("date")
    sh = sheet_df.set_index("date")
    rows = []
    common_cols = [c for c in wb.columns if c in sh.columns and c != "date"]
    for col in common_cols:
        for d in sorted(set(wb.index) | set(sh.index)):
            in_wb, in_sh = d in wb.index, d in sh.index
            if not (in_wb and in_sh):
                rows.append(dict(date=d, indicator=col, workbook=None, live=None,
                                 note="present only in " + ("workbook" if in_wb else "live sheet")))
                continue
            w_raw, s_raw = wb.at[d, col], sh.at[d, col]
            try:
                w = float(str(w_raw).replace(",", "").replace("%", ""))
                s = float(str(s_raw).replace(",", "").replace("%", ""))
            except (TypeError, ValueError):
                continue  # non-numeric on either side (text, blank, #N/A)
            if abs(w - s) > tol:
                rows.append(dict(date=d, indicator=col, workbook=w, live=s,
                                 diff=s - w, note="value differs"))
    return pd.DataFrame(rows)


def import_live_fills(conn, live_frames: dict, as_of: str | None = None,
                      tol: float = 0.011) -> dict:
    """Import live-sheet values the .xlsx import never saw.

    Two cases the workbook-diff misses, because it only compares cells where
    the workbook already has a value:
    1. **Fills** — the workbook cell is blank but the live sheet has a value
       (e.g. the .xlsx was exported mid-day Nov 13; the user later filled
       the whole Nov 13 row in the live sheet).
    2. **New dates** — live rows for dates past the .xlsx import cutoff
       (partial rows: a few intraday cells + carried weekly values + events).

    Only rows with date <= ``as_of`` are imported (default: today in
    America/New_York) — future template rows (pre-scheduled events, weekly
    carries for days that have not happened) stay out. Only non-blank cells
    are imported, with source='live-sheet'. A cell whose stored source is
    already 'live-sheet' is updated when the live value moves (later
    revision); a 'workbook'-sourced cell is never touched here — that is
    the diff/corrections path. TQQQ columns are excluded (2025-only history,
    fully imported from the workbook). Events/Thinking text is upserted into
    notes the same way. Returns {"fills": [...], "notes": n}.
    """
    import re
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from market_monitor.indicators import INDICATORS
    from market_monitor.store import upsert_observations

    if as_of is None:
        as_of = datetime.now(ZoneInfo("America/New_York")).date().isoformat()

    def _norm(label: str) -> str:
        # Strip parenthetical suffixes: 'Bull-Bear (IBD)' -> 'Bull-Bear'.
        return re.sub(r"\s*\([^)]*\)\s*$", "", str(label)).strip()

    code_by_label = {_norm(m["label"]): c for c, m in INDICATORS.items()}
    existing = {(d, i): (v, s) for d, i, v, s in conn.execute(
        "SELECT date, indicator, value, source FROM observations")}
    existing_notes = {(d, k): t for d, k, t in conn.execute(
        "SELECT date, kind, text FROM notes")}

    fills, note_rows = [], []
    for tab, live in live_frames.items():
        for _, row in live.iterrows():
            d = str(row["date"])
            if d > as_of:
                continue
            for col in live.columns:
                if col in ("date", "Events", "Thinking"):
                    continue
                code = code_by_label.get(_norm(col))
                if code is None or code.startswith("tqqq_"):
                    continue
                raw = str(row[col]).strip()
                if raw in ("", "#N/A"):
                    continue
                try:
                    v = float(raw.replace(",", "").replace("%", ""))
                except (TypeError, ValueError):
                    continue
                # The sheet prints % changes as percents (-2.67%); the DB
                # stores DAY % changes as fractions (-0.0267), same as the
                # workbook importer. Bullish-% levels (nasdaq/composite/S&P
                # Bull %) are NOT day changes — they stay as printed (55.0).
                if code in ("qqq_pct", "spy_pct", "iwm_pct", "vix_pct"):
                    v /= 100.0
                key = (d, code)
                if key not in existing:
                    fills.append({"date": d, "indicator": code, "label": col,
                                  "live": v, "sheet": tab, "kind": "new"})
                elif existing[key][1] == "live-sheet" and abs(existing[key][0] - v) > tol:
                    fills.append({"date": d, "indicator": code, "label": col,
                                  "live": v, "sheet": tab, "kind": "revised"})
            for col, kind in (("Events", "events"), ("Thinking", "thinking")):
                if col not in live.columns:
                    continue
                text = str(row[col]).strip()
                if not text or text == "#N/A":
                    continue
                if existing_notes.get((d, kind)) != text:
                    note_rows.append((d, kind, text, tab))
    if fills:
        upsert_observations(conn, [(f["date"], f["indicator"], f["live"], None,
                                    "live-sheet", f["sheet"]) for f in fills])
    if note_rows:
        conn.executemany(
            "INSERT INTO notes(date, kind, text, sheet) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(date, kind) DO UPDATE SET text=excluded.text, "
            "sheet=excluded.sheet", note_rows)
    conn.commit()
    return {"fills": fills, "notes": len(note_rows)}

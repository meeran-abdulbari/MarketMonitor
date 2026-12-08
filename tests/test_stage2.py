"""Stage 2 tests — every assertion traces to a cached workbook value.

Run from the project root:  ./venv/bin/python -m pytest tests/ -v
Data fixtures: data/market_monitor.db (imported workbook), data/yf_closes.pkl,
data/live_2025.pkl / data/live_2026.pkl (gviz CSV snapshots from Stage 2).
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "market_monitor.db"
YF = ROOT / "data" / "yf_closes.pkl"

TOL_PRICE = 0.02   # workbook closes are 2dp; yfinance is full precision
TOL_PCT = 1e-9


@pytest.fixture(scope="module")
def conn():
    assert DB.exists(), "Run the importer first (scripts/run_stage2.py)"
    c = sqlite3.connect(str(DB))
    yield c
    c.close()


@pytest.fixture(scope="module")
def obs(conn):
    df = pd.read_sql("SELECT date, indicator, value FROM observations", conn)
    return df.pivot(index="date", columns="indicator", values="value")


def test_import_counts(conn):
    # Workbook import baseline (fixed .xlsx): 17,200 observations over 481
    # trading days. The 5 live-sheet corrections overwrote 5 of those cells,
    # so the workbook-sourced count is 17,195 — that number never moves.
    # Live-sheet fills only ADD rows (Nov 13 completion + partial rows for
    # dates since the export), so totals are lower bounds, not exact.
    from datetime import datetime
    from zoneinfo import ZoneInfo

    n_obs = conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0]
    n_dates = conn.execute("SELECT COUNT(DISTINCT date) FROM observations").fetchone()[0]
    n_wb = conn.execute(
        "SELECT COUNT(*) FROM observations "
        "WHERE source IN ('workbook', 'workbook-formula')").fetchone()[0]
    assert n_wb == 17195, f"expected 17195 workbook-sourced observations, got {n_wb}"
    assert n_obs >= 17231, f"expected >= 17231 observations after fills, got {n_obs}"
    assert n_dates >= 482, f"expected >= 482 trading days after fills, got {n_dates}"
    first, last = conn.execute(
        "SELECT MIN(date), MAX(date) FROM observations").fetchone()
    today = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    assert first == "2024-12-16"
    # Latest observation is the latest date with data — on a morning before
    # the day's log lands that is yesterday, never the future.
    assert "2026-11-16" <= last <= today, f"latest observation {last}"


def test_import_cutoffs_exclude_future_template(conn):
    # The .xlsx importer excludes the future template rows: no
    # workbook-sourced observation after 2026-11-13.
    assert conn.execute(
        "SELECT COUNT(*) FROM observations WHERE date > '2026-11-13' "
        "AND source='workbook'").fetchone()[0] == 0
    # Live-sheet fills only import dates <= today: nothing in the future.
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo("America/New_York")).date()
    assert conn.execute(
        "SELECT COUNT(*) FROM observations WHERE date > ?", (today.isoformat(),)
    ).fetchone()[0] == 0
    # ...and the next template row (tomorrow) is still excluded.
    tomorrow = (today + timedelta(days=1)).isoformat()
    assert conn.execute(
        "SELECT COUNT(*) FROM observations WHERE date=?", (tomorrow,)
    ).fetchone()[0] == 0
    # The latest stored date is recent (within 4 calendar days — a
    # Monday morning after a holiday weekend is 4 days back) and never
    # in the future. Mornings before the evening refresh have no rows
    # for today yet, so "today has rows" is not asserted here.
    latest = conn.execute(
        "SELECT MAX(date) FROM observations").fetchone()[0]
    assert latest is not None
    latest_date = datetime.fromisoformat(latest).date()
    assert latest_date <= today
    assert (today - latest_date).days <= 4


def test_live_sheet_fills_in_db(conn):
    """Live-sheet fills: the Nov 13 row completed in the live sheet after
    the .xlsx export, plus the Nov 16 partial row. All source='live-sheet'.
    Pinned exactly — a new fill must update this test deliberately."""
    def val(date, code):
        row = conn.execute(
            "SELECT value, source FROM observations WHERE date=? AND indicator=?",
            (date, code)).fetchone()
        assert row is not None, f"missing {date} {code}"
        return row

    # Nov 13 completion (blank in the .xlsx, filled in the live sheet).
    for code, expected in (("fear_greed", 39.0), ("ushl", -680.0),
                           ("t2108", 46.94), ("ncfd", 33.46),
                           ("s5th", 63.81), ("r2fd", 29.61),
                           ("composite_bullish_pct", 46.25),
                           ("spxa50r", 71.8), ("mmfi", 45.87),
                           ("nasdaq_bullish_pct", 55.0)):
        v, s = val("2026-11-13", code)
        assert v == pytest.approx(expected, abs=0.01)
        assert s == "live-sheet"
    # Nov 16 breadth readings are revised as the user completes the row
    # ($NCFD 26.35 -> 24.14 on Nov 17), so only presence + source are
    # pinned here; the closes are final and pinned exactly.
    for code in ("ncfd", "r2fd", "fear_greed", "t2108", "ushl", "ndfd"):
        v, s = val("2026-11-16", code)
        assert v is not None and s == "live-sheet"
    assert val("2026-11-16", "naaim")[0] == pytest.approx(72.9)
    assert val("2026-11-16", "aaii_spread")[0] == pytest.approx(-20.6)
    for code, expected in (("qqq_close", 661.75), ("spy_close", 739.95),
                           ("iwm_close", 272.94)):
        v, s = val("2026-11-16", code)
        assert v == pytest.approx(expected, abs=0.01)
        assert s == "live-sheet"
    # % changes are stored as fractions, not percents (DB convention).
    for code, expected in (("qqq_pct", -0.0267), ("spy_pct", -0.0191),
                           ("iwm_pct", -0.0166)):
        v, s = val("2026-11-16", code)
        assert v == pytest.approx(expected, abs=0.0001)
        assert s == "live-sheet"
    # Nov 17 partial row: same treatment (closes final, breadth moving).
    for code in ("ncfd", "ndfd", "fear_greed", "naaim"):
        v, s = val("2026-11-17", code)
        assert v is not None and s == "live-sheet"
    for code, expected in (("qqq_close", 656.95), ("spy_close", 732.44),
                           ("iwm_close", 269.05)):
        v, s = val("2026-11-17", code)
        assert v == pytest.approx(expected, abs=0.01)
        assert s == "live-sheet"
    # Nov 16 Events note imported; Nov 13 Events note unchanged.
    ev16 = conn.execute(
        "SELECT text FROM notes WHERE date='2026-11-16' AND kind='events'"
    ).fetchone()
    assert ev16 is not None and "Barr (5)" in ev16[0]
    ev13 = conn.execute(
        "SELECT text FROM notes WHERE date='2026-11-13' AND kind='events'"
    ).fetchone()
    assert ev13 is not None and ev13[0].startswith("PPI (8:30)")


def test_reference_closes(obs):
    assert obs.at["2026-11-13", "qqq_close"] == pytest.approx(679.89, abs=0.005)
    assert obs.at["2026-11-13", "spy_close"] == pytest.approx(754.37, abs=0.005)
    assert obs.at["2026-11-13", "iwm_close"] == pytest.approx(277.54, abs=0.005)
    assert obs.at["2026-11-13", "vix_close"] == pytest.approx(19.30, abs=0.005)
    assert obs.at["2026-11-12", "qqq_close"] == pytest.approx(688.17, abs=0.005)
    assert obs.at["2025-04-08", "qqq_close"] == pytest.approx(416.06, abs=0.005)
    assert obs.at["2025-04-09", "qqq_close"] == pytest.approx(466.00, abs=0.005)


def test_crash_week_breadth(obs):
    assert obs.at["2025-04-08", "ndfd"] == pytest.approx(0.01, abs=0.005)
    assert obs.at["2025-04-08", "vix_close"] == pytest.approx(52.33, abs=0.005)
    assert obs.at["2025-04-09", "ndfd"] == pytest.approx(89.1, abs=0.005)
    assert obs.at["2025-04-07", "ndfd"] == pytest.approx(0.01, abs=0.005)


def test_pct_change_recomputed_from_workbook_closes(obs):
    """Workbook formula R/AH/AO/AS: Price(n)/Price(n-1) - 1, within each sheet.

    Recomputed from the workbook's own closes, so it must match to 1e-9
    for every workbook row that has an in-sheet prior row (rows 4+ of each
    sheet). Live-sheet rows (Nov 16) carry the sheet's 2dp-rounded % print,
    so they only need to match within 1e-4.
    """
    from market_monitor.calcs import pct_change

    s = pd.Series(obs["qqq_close"].values,
                  index=pd.to_datetime(obs.index))
    # Merged series is continuous across the year boundary except the 8
    # overlap days (identical) and the Dec 2025 gap is not a gap in dates.
    calc = pct_change(s)
    stored = pd.Series(obs["qqq_pct"].values, index=pd.to_datetime(obs.index))
    both = pd.DataFrame({"calc": calc, "stored": stored}).dropna()
    # Skip the first merged row (no prior close in the file).
    both = both.iloc[1:]
    diff = (both["calc"] - both["stored"]).abs()
    wb = diff[diff.index <= pd.Timestamp("2026-11-13")]
    assert wb.max() < 1e-9, f"max workbook pct diff {wb.max()} on {wb.idxmax()}"
    assert diff.max() < 1e-4, f"max pct diff {diff.max()} on {diff.idxmax()}"


def test_bull_bear_inputs_parsed(obs):
    # 2024-12-16: =62.3-16.4 -> spread 45.9, ratio 62.3/16.4 = 3.80
    assert obs.at["2024-12-16", "bull_pct_ibd"] == pytest.approx(62.3, abs=0.005)
    assert obs.at["2024-12-16", "bear_pct_ibd"] == pytest.approx(16.4, abs=0.005)
    assert obs.at["2024-12-16", "bull_bear"] == pytest.approx(45.9, abs=0.005)
    assert obs.at["2024-12-16", "bull_bear_ratio"] == pytest.approx(62.3 / 16.4, abs=0.001)
    # All 83 Bull-Bear rows recovered, including the F-less 2025-11-05 row.
    assert obs["bull_pct_ibd"].notna().sum() == 83
    assert obs.at["2025-11-05", "bull_pct_ibd"] == pytest.approx(57.7, abs=0.005)
    assert obs.at["2025-11-05", "bear_pct_ibd"] == pytest.approx(13.5, abs=0.005)


def test_tqqq_log(conn):
    row = conn.execute(
        "SELECT close, action, holding FROM tqqq_log WHERE date='2024-12-17'").fetchone()
    assert row == pytest.approx((46.02, -50.0, 50.0), abs=0.01)
    n = conn.execute("SELECT COUNT(*) FROM tqqq_log").fetchone()[0]
    assert n == 263
    last = conn.execute(
        "SELECT holding FROM tqqq_log WHERE date='2025-12-31'").fetchone()[0]
    assert last == pytest.approx(50.0, abs=0.01)
    # Workbook quirk: the last row (2026-01-02) has NO holding formula at
    # all (AX265 is empty), so the holding is genuinely missing there —
    # carried forward nowhere. The DB records that honestly as NULL.
    assert conn.execute(
        "SELECT holding FROM tqqq_log WHERE date='2026-01-02'").fetchone()[0] is None


def test_moving_averages_snapshot(conn):
    ma = {r[0]: r[1:] for r in conn.execute(
        "SELECT ticker, price, sma50, sma20, sma10, ema50, ema20, ema8 "
        "FROM workbook_ma").fetchall()}
    assert ma["QQQ"][0] == pytest.approx(679.89, abs=0.005)
    assert ma["QQQ"][1:] == pytest.approx(
        (715.53, 689.26, 673.67, 709.33, 695.42, 683.00), abs=0.01)


def test_sma_workbook_semantics():
    """Workbook SMA = mean of closes in [TODAY()-N, TODAY()] (calendar days),
    TODAY() = 2026-11-15 (export day). Textbook trailing-N SMA does NOT match.
    The textbook comparison is truncated to the as-of date, so later closes
    pulled by a refresh cannot move it."""
    from market_monitor.calcs import sma, sma_workbook

    yf = pd.read_pickle(YF)
    asof = pd.Timestamp("2026-11-15")
    expected = {"qqq_close": (715.53, 689.26, 673.67),
                "spy_close": (764.31, 756.53, 748.89),
                "iwm_close": (278.15, 279.44, 278.12)}
    for code, (s50, s20, s10) in expected.items():
        s = yf[code].dropna()
        assert sma_workbook(s, asof, 50) == pytest.approx(s50, abs=0.01)
        assert sma_workbook(s, asof, 20) == pytest.approx(s20, abs=0.01)
        assert sma_workbook(s, asof, 10) == pytest.approx(s10, abs=0.01)
        # And the textbook version is materially different (documents the gap):
        # QQQ's trailing-20 SMA is $6+ away from the workbook value.
        if code == "qqq_close":
            s15 = s[s.index <= asof]
            assert abs(sma(s15, 20).iloc[-1] - s20) > 1.0


def test_ema_reproduces_workbook_recursion(conn):
    """Workbook EMA, lag-1 aligned (each row references the row below, so
    the displayed EMA is through the previous row's price), matches the
    SMA-seeded EMA to the cent for EMA20/8 over healthy stretches."""
    from market_monitor.calcs import ema, ema_workbook_seed_zero

    df = pd.read_sql(
        "SELECT offset_days, ticker, close, ema50, ema20, ema8 "
        "FROM workbook_ema_history ORDER BY offset_days", conn)
    for ticker in ("QQQ", "SPY", "IWM"):
        sub = df[df.ticker == ticker].sort_values("offset_days")
        closes = pd.Series(sub["close"].values,
                           index=sub["offset_days"].values, dtype=float)
        wb = sub.set_index("offset_days")
        for period, col, tol in ((20, "ema20", 0.05), (8, "ema8", 0.05),
                                 (50, "ema50", 0.15)):
            mine = ema(closes, period)
            seg = [o for o in range(-99, 0)
                   if pd.notna(wb.at[o, col]) and (o - 1) in mine.index]
            diffs = [abs(mine[o - 1] - wb.at[o, col]) for o in seg]
            assert max(diffs) <= tol, f"{ticker} EMA{period} lag-1 max diff {max(diffs)}"
        # Current values (offset -1) within $1.50 of the workbook snapshot.
        ma = conn.execute(
            "SELECT ema50, ema20, ema8 FROM workbook_ma WHERE ticker=?",
            (ticker,)).fetchone()
        for period, wb_val in zip((50, 20, 8), ma):
            assert abs(ema(closes, period).iloc[-1] - wb_val) <= 1.50


def test_ema_seed_defect_reproduced():
    """Seed-from-0 (the workbook defect): the first EMA after the seed is
    just price x k. Workbook: QQQ 50-EMA at the row above the seed is
    433.11 x 2/51 = 16.98 (cached), not a real EMA."""
    from market_monitor.calcs import ema_workbook_seed_zero

    assert 433.11 * (2 / 51) == pytest.approx(16.98, abs=0.01)
    closes = pd.Series([100.0, 100.0, 100.0, 100.0, 100.0])
    out = ema_workbook_seed_zero(closes, 50)
    assert out.iloc[0] == 0.0
    assert out.iloc[1] == pytest.approx(100.0 * (2 / 51), abs=1e-9)


def test_yfinance_reconciliation(conn):
    """Workbook cached closes vs yfinance: equities agree to $0.02 except
    9 known stale-fallback days; VIX disagrees on 9 days (manual intraday
    captures, not closes). TQQQ is only compared to 2026-01-02 (2025 sheet).

    The mismatch counts are pinned only over the settled workbook range
    (<= 2026-11-13): the prices table's 'workbook' side also carries
    live-sheet fills past the .xlsx cutoff, and those revise — Nov 27's
    QQQ close moved 650.99 -> 651.01 in the sheet (2026-11-30), a 2-cent
    move that broke the old all-dates count pin. Post-cutoff dates are
    checked only by the loose max-% bound below.
    """
    import pandas as pd

    q = ("SELECT date, ticker, close, source FROM prices")
    df = pd.read_sql(q, conn, parse_dates=["date"])
    piv = {s: g.pivot(index="date", columns="ticker", values="close")
           for s, g in df.groupby("source")}
    wb, yf = piv["workbook"], piv["yfinance"]
    cutoff = pd.Timestamp("2026-11-13")
    for ticker in ("QQQ", "SPY", "IWM"):
        common = wb.index.intersection(yf.index)
        settled = common[common <= cutoff]
        d = (yf.loc[settled, ticker] - wb.loc[settled, ticker]).abs()
        bad = d[d > TOL_PRICE]
        assert len(bad) <= 4, f"{ticker}: {len(bad)} mismatches {bad.to_dict()}"
        assert ((yf.loc[common, ticker] - wb.loc[common, ticker])
                / wb.loc[common, ticker]).abs().max() < 0.002
    # VIX: exactly the 9 known divergent days, all in the settled range.
    common = wb.index.intersection(yf.index)
    settled = common[common <= cutoff]
    d = (yf.loc[settled, "^VIX"] - wb.loc[settled, "^VIX"]).abs()
    assert len(d[d > TOL_PRICE]) == 9
    assert pd.Timestamp("2025-01-27") in d[d > TOL_PRICE].index
    # TQQQ only to 2026-01-02.
    common = [d for d in wb.index.intersection(yf.index)
              if d <= pd.Timestamp("2026-01-02")]
    d = (yf.loc[common, "TQQQ"] - wb.loc[common, "TQQQ"]).abs()
    assert d.max() <= 0.01


def test_bands_spot_checks():
    import yaml

    from market_monitor.calcs import classify_band

    with open(ROOT / "config" / "bands.yaml") as f:
        bands = yaml.safe_load(f)["bands"]
    assert classify_band(10, bands["fear_greed"])["label"] == "Extreme fear"
    assert classify_band(57, bands["fear_greed"]) is None  # neutral gap 40-65
    assert classify_band(46, bands["naa200r"])["label"] == "High"
    assert classify_band(-3000, bands["ushl"])["label"] == "Extreme low"
    assert classify_band(-0.025, bands["pct_change"])["label"] == "Large down day"
    assert classify_band(0.03, bands["pct_change"])["label"] == "Large up day"
    assert classify_band(0.005, bands["pct_change"]) is None


def test_sheets_diff_summary(conn):
    """Live Google Sheet (gviz CSV) vs workbook import: the sheet moved
    after the .xlsx export, so cells differ and the newer live values
    are applied as corrections (source='live-sheet'): the original two
    ($USHL 2026-11-12, $NDFD 2026-11-13) plus, from the 2026-11-16
    refresh, three revised Nov 13 S&P breadth readings ($S5FD / $S5TW /
    $S5FI — the intraday snapshots revised down). The correction set
    is pinned exactly; a new correction must update this test
    deliberately, not pass silently.

    The compared-cell counts are NOT pinned: the live sheet is edited
    by hand, and one historical 2025-tab cell going blank (2026-11-27:
    15,262 -> 15,261 — the workbook value is still in the DB, nothing
    was lost) broke the old absolute pin. The counts are derived from
    the stored inputs instead — the live pickles plus the
    workbook-sourced cells, with the corrections added back (they were
    workbook-sourced when the diff ran). A floor guards a wholesale
    parse failure; a single edited cell moves the count by one."""
    import re

    from market_monitor.indicators import INDICATORS

    summary = json.loads((ROOT / "data" / "sheets_diff_summary.json").read_text())
    corrections = summary["corrections"]
    assert {(c["date"], c["indicator"]): (c["workbook"], c["live"])
            for c in corrections} == {
        ("2026-11-12", "ushl"): (-468.0, -469.0),
        ("2026-11-13", "ndfd"): (80.19, 49.5),
        ("2026-11-13", "s5fd"): (75.94, 51.09),
        ("2026-11-13", "s5tw"): (71.37, 66.99),
        ("2026-11-13", "s5fi"): (72.96, 71.37),
    }
    assert summary["mismatches"] == len(corrections)

    # Rebuild the workbook frame as the diff saw it: the DB's
    # workbook-sourced cells plus the corrections (their source is now
    # 'live-sheet', but they were 'workbook' when compared).
    df = pd.read_sql("SELECT date, indicator, value FROM observations "
                     "WHERE source='workbook'", conn)
    wb = df.pivot(index="date", columns="indicator", values="value")
    for c in corrections:
        wb.loc[c["date"], c["indicator"]] = c["workbook"]
    wb_h = wb.rename(columns={code: m["label"]
                              for code, m in INDICATORS.items()}).reset_index()
    wb_i = wb_h.set_index("date")

    # The same counting rule as run_stage2.sheets_diff: a cell counts
    # when the workbook has a value and the live cell parses as a
    # float (commas stripped; blank / #N/A / non-numeric skipped —
    # the % change columns come through as '1.44%' strings and never
    # counted, then or now).
    total = 0
    for tab in ("2026", "2025"):
        live = pd.read_pickle(ROOT / "data" / f"live_{tab}.pkl")
        live = live.rename(columns={col: re.sub(r"\s*\([ILW]\)\s*$", "", str(col)).strip()
                                    for col in live.columns})
        live = live.loc[:, ~live.columns.duplicated()]
        live_i = live.set_index("date")
        common = sorted(set(live["date"]) & set(wb_h["date"]))
        n_comp = 0
        for col in live.columns:
            if col in ("date",) or col not in wb_i.columns:
                continue
            for d in common:
                lv_raw, wv = live_i.at[d, col], wb_i.at[d, col]
                if pd.isna(wv) or str(lv_raw).strip() in ("", "#N/A"):
                    continue
                try:
                    float(str(lv_raw).replace(",", ""))
                except (ValueError, TypeError):
                    continue
                n_comp += 1
        assert summary["tabs"][tab]["compared"] == n_comp
        total += n_comp
    assert summary["total_compared"] == total
    assert total >= 15000  # floor: a wholesale parse failure collapses it
    # Fills (blank in the workbook, value in the live sheet): the Nov 13
    # row completed after the export + the Nov 16 partial row. Pinned as a
    # subset — later fills add entries, they must not remove these.
    fills = {(f["date"], f["indicator"]): f["live"] for f in summary["fills"]}
    assert len(fills) >= 31
    # Nov 13 fills are settled history: pinned exactly. Nov 16/17 values
    # are still revised as the user completes the rows — only presence.
    for key, expected in {("2026-11-13", "fear_greed"): 39.0,
                          ("2026-11-13", "ushl"): -680.0,
                          ("2026-11-13", "ncfd"): 33.46}.items():
        assert fills[key] == pytest.approx(expected, abs=0.01)
    for key in (("2026-11-16", "ncfd"), ("2026-11-16", "r2fd"),
                ("2026-11-17", "ncfd"), ("2026-11-17", "ndfd")):
        assert key in fills


def test_parse_sheet_table_aliases_ndx_bullish():
    # Regression: Shiny renamed the Nasdaq Bullish % column in the live
    # sheet (2026-11-30) — 'NDX Bullish %' in the 2026 tab, 'NDX
    # Bullish % Index' in the 2025 tab. Both variants must map to the
    # workbook label, or the whole column drops out of the diff and
    # its fills stop landing (2026-11-30: 15,261 -> 14,774 compared).
    from market_monitor.sheets import parse_sheet_table

    for header in ("NDX Bullish % (I)", "NDX Bullish % Index (I)"):
        raw = pd.DataFrame([["date", header], ["11/27/26", "42"]])
        df = parse_sheet_table(raw)
        assert list(df.columns) == ["date", "Nasdaq Bullish % Index"]
        assert df.iloc[0]["Nasdaq Bullish % Index"] == "42"


def test_live_sheet_corrections_in_db(conn):
    assert conn.execute(
        "SELECT value FROM observations WHERE date='2026-11-12' "
        "AND indicator='ushl'").fetchone()[0] == pytest.approx(-469.0)
    assert conn.execute(
        "SELECT value FROM observations WHERE date='2026-11-13' "
        "AND indicator='ndfd'").fetchone()[0] == pytest.approx(49.5)
    assert conn.execute(
        "SELECT source FROM observations WHERE date='2026-11-13' "
        "AND indicator='ndfd'").fetchone()[0] == "live-sheet"
    # The 2026-11-16 refresh added three more Nov 13 S&P breadth revisions.
    for code, live in (("s5fd", 51.09), ("s5tw", 66.99), ("s5fi", 71.37)):
        row = conn.execute(
            "SELECT value, source FROM observations WHERE date='2026-11-13' "
            f"AND indicator='{code}'").fetchone()
        assert row[0] == pytest.approx(live)
        assert row[1] == "live-sheet"

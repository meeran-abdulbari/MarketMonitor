"""SQLite storage for the Market Monitor.

One row per (date, indicator) in `observations`; prices, notes, the TQQQ
log, workbook reference snapshots and extremes live in their own tables.
All writes are upserts keyed on (date, indicator) so re-imports and
incremental updates never duplicate history.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    date TEXT NOT NULL,
    indicator TEXT NOT NULL,
    value REAL,
    value_text TEXT,
    source TEXT NOT NULL DEFAULT 'workbook',
    sheet TEXT,
    PRIMARY KEY (date, indicator)
);
CREATE TABLE IF NOT EXISTS prices (
    date TEXT NOT NULL,
    ticker TEXT NOT NULL,
    close REAL,
    source TEXT NOT NULL,
    PRIMARY KEY (date, ticker, source)
);
CREATE TABLE IF NOT EXISTS notes (
    date TEXT NOT NULL,
    kind TEXT NOT NULL,          -- 'events' | 'thinking' | 'tqqq_comment'
    text TEXT NOT NULL,
    sheet TEXT,
    PRIMARY KEY (date, kind)
);
CREATE TABLE IF NOT EXISTS tqqq_log (
    date TEXT PRIMARY KEY,
    close REAL,
    action REAL,
    holding REAL,
    comment TEXT,
    sheet TEXT
);
CREATE TABLE IF NOT EXISTS workbook_ma (
    -- Cached Moving Averages snapshot (one row per ticker, as of export).
    ticker TEXT PRIMARY KEY,
    price REAL, sma50 REAL, sma20 REAL, sma10 REAL,
    ema50 REAL, ema20 REAL, ema8 REAL
);
CREATE TABLE IF NOT EXISTS workbook_ema_history (
    -- Cached EMA Calcs rows: offset = WORKDAY(TODAY(), offset), row 2 = -1.
    offset_days INTEGER NOT NULL,
    ticker TEXT NOT NULL,
    close REAL,
    ema50 REAL, ema20 REAL, ema8 REAL,
    PRIMARY KEY (offset_days, ticker)
);
CREATE TABLE IF NOT EXISTS extremes (
    indicator TEXT PRIMARY KEY,
    min_value REAL,
    max_value REAL,
    notes TEXT
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS vix_history (
    -- The user's 20y VIX backtest (^VIX OHLC + ^VIX3M close), kept in
    -- its own table on purpose: its 2006-2026 date range would corrupt
    -- the observations pivot's date range, day counts and latest-date
    -- logic, which are workbook concepts (2024-12-16 onward).
    date TEXT PRIMARY KEY,
    vix_open REAL,
    vix_high REAL,
    vix_low REAL,
    vix_close REAL,
    vix3m_close REAL,
    source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS import_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at TEXT NOT NULL,
    source TEXT NOT NULL,
    rows_upserted INTEGER NOT NULL,
    detail TEXT
);
CREATE TABLE IF NOT EXISTS macro_series (
    -- Cross-asset macro regime data (credit, leadership, vol structure,
    -- FRED OAS & Fed liquidity, SPY/QQQ volume for distribution days).
    -- Isolated from `observations` and `prices` so existing workbook/gauge
    -- invariants and replay windows never move.
    date TEXT NOT NULL,
    series TEXT NOT NULL,
    value REAL,
    source TEXT NOT NULL,
    PRIMARY KEY (date, series)
);
CREATE INDEX IF NOT EXISTS idx_obs_indicator_date ON observations(indicator, date);
CREATE INDEX IF NOT EXISTS idx_prices_ticker_date ON prices(ticker, date);
CREATE INDEX IF NOT EXISTS idx_macro_series_date ON macro_series(series, date);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    db_path = Path(db_path).expanduser()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, value))


def get_meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def upsert_observations(conn: sqlite3.Connection, rows) -> int:
    """rows: iterable of (date, indicator, value, value_text, source, sheet)."""
    cur = conn.executemany(
        """INSERT INTO observations(date, indicator, value, value_text, source, sheet)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(date, indicator) DO UPDATE SET
             value=excluded.value, value_text=excluded.value_text,
             source=excluded.source, sheet=excluded.sheet""",
        list(rows),
    )
    return cur.rowcount


def observation_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0]


def upsert_vix_history(conn: sqlite3.Connection, rows) -> int:
    """rows: iterable of (date, vix_open, vix_high, vix_low, vix_close,
    vix3m_close, source). Upsert keyed on date."""
    cur = conn.executemany(
        """INSERT INTO vix_history(date, vix_open, vix_high, vix_low,
               vix_close, vix3m_close, source)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(date) DO UPDATE SET
             vix_open=excluded.vix_open, vix_high=excluded.vix_high,
             vix_low=excluded.vix_low, vix_close=excluded.vix_close,
             vix3m_close=excluded.vix3m_close, source=excluded.source""",
        list(rows),
    )
    return cur.rowcount


def date_range(conn: sqlite3.Connection, indicator: str | None = None):
    q = "SELECT MIN(date), MAX(date), COUNT(DISTINCT date) FROM observations"
    args: tuple = ()
    if indicator:
        q += " WHERE indicator = ?"
        args = (indicator,)
    return conn.execute(q, args).fetchone()


def latest_values(conn: sqlite3.Connection, date: str):
    rows = conn.execute(
        "SELECT indicator, value FROM observations WHERE date = ?", (date,)
    ).fetchall()
    return dict(rows)


def upsert_macro_series(conn: sqlite3.Connection, rows) -> int:
    """rows: iterable of (date, series, value, source). Upsert keyed on (date, series)."""
    cur = conn.executemany(
        """INSERT INTO macro_series(date, series, value, source)
           VALUES (?, ?, ?, ?)
           ON CONFLICT(date, series) DO UPDATE SET
             value=excluded.value, source=excluded.source""",
        list(rows),
    )
    return cur.rowcount

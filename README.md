# Shiny's Market Monitor — Python/Streamlit rebuild

A local-first rebuild of the Shiny's Market Monitor spreadsheet: a daily
breadth/sentiment log (2024-12-16 → 2026-11-13, 481 trading days, ~40
indicators/day) with the workbook's own signal bands, plus QQQ/SPY/IWM/VIX
prices, SMA/EMA moving averages and a TQQQ position log.

> **Status: Stage 3 complete (dashboard built, 21/21 tests pass).**
> Run it with `start.bat` (Windows) or `./venv/bin/python -m streamlit run app.py`
> — it opens at http://localhost:8501. Stage 4 (validation report + deploy
> notes) remains. See [docs/STAGE1_FINDINGS.md](docs/STAGE1_FINDINGS.md),
> [docs/STAGE2_REPORT.md](docs/STAGE2_REPORT.md) and
> [docs/STAGE3_REPORT.md](docs/STAGE3_REPORT.md).

## How to access it (Windows)

`http://localhost:8501` is not a website — it is an address on **your own
computer**. The dashboard only exists while the app is running on your PC,
so the steps are:

1. **Install Python** (once): from [python.org](https://www.python.org/downloads/)
   get Python 3.11 or newer. On the installer, tick **"Add python.exe to
   PATH"** before clicking Install.
2. **Get the project folder** on your Windows machine (download the zip,
   right-click → Extract All).
3. **Double-click `start.bat`**. A black window opens: it creates the
   virtual environment on first run (a minute or two), installs the
   packages, refreshes the data, runs the tests, then starts the dashboard.
4. **Your browser opens at http://localhost:8501** automatically. If it
   doesn't, type that address into your browser yourself while the black
   window is open.
5. **Keep the black window open** while you use the dashboard. Closing it
   stops the app; `localhost:8501` will stop working until you run
   `start.bat` again. Your data is saved in `data/market_monitor.db`, so
   nothing is lost between runs.

Notes: the refresh step needs internet (Yahoo Finance prices + the live
Google Sheet check). If port 8501 is already in use, change `port` in
`.streamlit/config.toml`. On Linux/macOS the equivalent is
`./venv/bin/python -m streamlit run app.py` after the Quick-start steps
below.

## Quick start (Windows)

```bat
start.bat
```

That creates the virtualenv on first run, installs requirements, refreshes
data (workbook import + yfinance prices + live-sheet diff) and runs the
test suite. On Linux/macOS:

```bash
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
cp config/config.example.yaml config/config.yaml   # edit paths if needed
./venv/bin/python scripts/run_stage2.py
./venv/bin/python -m pytest tests/ -q
```

## Layout

- `src/market_monitor/` — `import_workbook.py` (xlsx → SQLite, read-only on
  the source), `store.py`, `prices.py` (yfinance + reconciliation),
  `sheets.py` (live Google Sheet via public gviz CSV), `calcs.py`
  (pct-change, SMA, EMA, band classification), `indicators.py` (registry).
- `config/bands.yaml` — the workbook's conditional-formatting bands as data.
- `data/market_monitor.db` — the SQLite store (upserts by date × indicator).
- `tests/test_stage2.py` — 14 tests against cached workbook values.

## Key facts the build preserves (do not "fix" silently)

- The workbook has **no composite score and no regime formula** — signals
  are the conditional-formatting bands plus the Extreme Values table.
- The workbook's "SMA 50/20/10" are **calendar-window means**
  (`[TODAY()-N, TODAY()]`, ~36/15/7 bars), not textbook 50/20/10-day SMAs.
  Implemented as `calcs.sma_workbook()`; validated to the cent.
- The workbook EMA seed was broken (seeded from 0; 20/8-EMA had no seed)
  and each `#N/A` price day restarts the EMA from 0. The rebuild seeds
  with an SMA and uses the correct same-day EMA; the workbook's displayed
  EMA is a 1-day-lagged EMA (proven: lag-1 alignment matches EMA20/8 to
  the cent). Current values agree within $1.48 (0.21%).
- Prices: workbook closes are GoogleFinance cached values; 9 equity days
  and 9 VIX days disagree with Yahoo (hand-typed fallbacks / intraday
  captures). yfinance is the price source going forward; the workbook
  values stay in the DB for the historical record.
- Daily breadth/sentiment readings are **manual transcriptions** with no
  API — the dashboard flags staleness rather than pretending a feed exists.

## Refresh

```bash
./venv/bin/python scripts/run_stage2.py [--skip-prices] [--skip-sheets]
```

Re-imports the workbook, re-fetches yfinance closes, re-runs the live
Google Sheet diff and prints the SMA/EMA validation. Idempotent.

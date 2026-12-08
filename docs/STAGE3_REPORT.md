# Stage 3 — Streamlit dashboard: report (2026-11-15)

Stage 3 is complete and verified: **21/21 tests pass** (14 Stage 2 + 7
Stage 3) and every page renders with no exceptions under Streamlit's
headless test harness (`scripts/smoke_test_app.py`).

## What was built

- `app.py` — Streamlit app, dark theme (`.streamlit/config.toml`), sidebar
  navigation across all seven requested sections. No page invents a signal:
  every band, value and rule traces to the workbook.
- `src/market_monitor/dashboard_data.py` — data layer (DB → pivot,
  band status, MA series, extremes, notes, TQQQ log, coverage, staleness).
  No Streamlit imports, so it is unit-tested directly.
- `src/market_monitor/calcs.py` — added `sma_workbook_series()` (the
  calendar-window SMA as a day-by-day series, so charts slide exactly as
  the workbook's TODAY() does).
- `tests/test_stage3.py` — 7 tests on the data layer.
- `scripts/smoke_test_app.py` — renders all 7 pages via AppTest, fails on
  any exception, spot-checks Overview content.

## Pages

1. **Market Overview** — as-of date + staleness; QQQ/SPY/IWM/VIX with day
   % change; sentiment cards (Fear & Greed, NAAIM, T2108, AAII spread,
   Composite Bullish %, $USHL) with band + last-value date; full band-status
   table (30 indicators); MA vs price at a glance. Missing readings show as
   "No reading", never as neutral or zero.
2. **Market Breadth** — per-universe FD/TW/FI/TH charts (Nasdaq-100,
   Composite, S&P 500, Russell 2000) with 20/80 guides, Bullish % charts,
   latest-readings table with 1-week-ago/min/max, plus $USHL/T2108/
   $NAA200R/$MMFI/$SPXA50R chart.
3. **Moving Averages** — QQQ/SPY/IWM price + SMA 50/20/10 + EMA 50/20/8
   (range selector), MA-vs-price table, and a workbook-snapshot vs
   recomputed table. SMA matches to the cent (as-of TODAY()=2026-11-15);
   EMA within $1.48 (workbook's is 1-day lagged — stated on the page).
4. **Extreme Values** — the workbook's min/max table + current reading +
   position-in-range; warns when an indicator is within 10% of an extreme.
5. **Historical Analysis** — indicator multi-select + date range, with
   presets (tariff crash Mar 31–Apr 9 2025, last 3 months, YTD 2026) and
   event markers from the Events column.
6. **Data Explorer** — filterable full table (group/indicator/date),
   CSV download, coverage expander (first/last reading per indicator).
7. **Events & Notes** — Thinking journal, Events calendar, TQQQ holding
   chart + log (2025 only, with the missing 2026-01-02 holding noted).

## Bugs caught by the smoke test (fixed, not shipped)

- **Overview crashed on AAII spread**: `band_status` only covered the 27
  indicators with a band set; AAII spread, Bull-Bear and CPC have *no*
  conditional-formatting rule in the workbook. Fixed by including them with
  band "No band in workbook" instead of hiding them — and added a test.
  (Also corrected a test assumption: Fear & Greed 40 is the top of the
  "Fear" band, inclusive; the neutral gap starts above 40.)
- **`use_container_width` deprecation** (Streamlit 1.67): replaced with
  `width="stretch"` throughout.

## Live read (as of Fri 2026-11-13, the last data day)

- QQQ 679.89 (−1.20%), SPY 754.37 (−0.36%), IWM 277.54 (−0.32%),
  VIX 19.30 (+3.2%). QQQ is below SMA 50/20 and EMA 50/20/8, above SMA 10
  only; SPY below SMA 50/20, above SMA 10 and EMA 8; IWM below all six.
- 2026-11-13 is a partial row: only the S&P breadth set
  (75.94/71.37/72.96, High), $NDFD (49.5 — live-sheet correction of the
  80.19 intraday snapshot, now Neutral) and NAAIM (72.9, High) are filled;
  24 of 30 banded indicators show "No reading" that day. Bull-Bear (last
  2025-11-05) and CPC (last 2025-11-20) are discontinued in the source.

## Run it

```bat
start.bat            :: Windows: refresh + tests + http://localhost:8501
```

```bash
./venv/bin/python -m streamlit run app.py   # Linux/macOS
./venv/bin/python scripts/smoke_test_app.py # headless page check
./venv/bin/python -m pytest tests/ -q       # 21 passed
```

## Stage 4 (remaining)

Validation & documentation: workbook-vs-dashboard comparison report,
logging/error handling, README + `start.bat` finalisation, private-server
deployment notes. The README already documents install/refresh; Stage 4
adds the deployment notes and the comparison report.

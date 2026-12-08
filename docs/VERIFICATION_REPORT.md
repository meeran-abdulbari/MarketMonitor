# Verification Report — Shiny's Market Monitor (Holy Grail Local Setup)

**Generated:** 2026-12-07 (America/New_York)  
**Project Root:** `.` (`market-monitor/`)  
**Python / Venv:** Python 3.14.2 (`venv\Scripts\python.exe`), Playwright 1.65.3 + Chromium v1255, Streamlit 1.68.0, Plotly 7.2.0

---

## 1. Automated Test Suite (`pytest`)
- **Command:** `venv\Scripts\python.exe -m pytest tests\ -q`
- **Result:** **139 passed, 0 failed** (127 original tests + 12 new Holy Grail & local-sync tests in `tests/test_sync.py` and `tests/test_holy_grail.py`).
- **Streamlit 7-Page Headless Smoke Test (`scripts/smoke_test_app.py`):** **PASS (7/7 pages, 0 exceptions, 9/9 Overview content assertions verified).**
- **Strict JSON Export & Content Hash:**
  - `dashboard/static_data.json` (1,701 KB): zero `NaN` / `Infinity` tokens (`allow_nan=False`, verified via strict `json.loads(..., parse_constant=reject)`).
  - Content SHA-256 (excluding wall-clock `meta.generated`): `88710406e65c92cc7fe990bc0a477bbd9426bf26366c3690b6250067c94678f6`.
  - Standalone Holy Grail HTML: `dashboard/index.html` (1,276 KB) — verified strict embedded JSON matching `static_data.json` verbatim across all 7 sections.

---

## 2. Cold-Start Reproducibility Test
Built a brand-new empty SQLite database (`cold_start.db`) from `data/source/` (`Shiny_s_Market_Monitor.xlsx`, `vix_qqq_20year_analysis.csv`, `OSC-DATA.xls`, `browser_readings_seed.csv`) + live `yfinance` + live Google Sheet, and compared against production `data/market_monitor.db`:

| Table | Production DB | Cold-Start DB | Status |
| :--- | ---: | ---: | :--- |
| `observations` | 19,385 | 19,385 | **Exact row count match** |
| `vix_history` | 5,022 | 5,022 | **Exact match** |
| `tqqq_log` | 263 | 263 | **Exact match** |
| `workbook_ma` | 3 | 3 | **Exact match** |
| `extremes` | 19 | 19 | **Exact match** |
| `notes` | 435 | 432 | 3 older `thinking` notes (`2026-11-20`, `2026-11-23`, `2026-11-25`) were removed/edited in the live Google Sheet after the original DB snapshot was built |
| `prices` | 39,476 | 39,417 | 59 historical Yahoo bar count difference (Yahoo back-series revisions / holiday filtering) |

**Exact cell-level diff across all 19,385 `observations` rows:**  
Only **4 cells** differed (each by `0.0005`–`0.0006`, i.e. `0.05%`–`0.06%`): `iwm_pct` and `spy_pct` on `2026-11-27` and `2026-11-30`. Root cause: `sheets.import_live_fills` uses `tol = 0.011` on all columns, so sub-1.1% revisions to fraction-stored `*_pct` columns on existing `live-sheet` rows do not overwrite `prod`, whereas `cold_start` inserted the latest sheet value directly. Every single breadth, sentiment, price, VIX, ESBD, `$NAHL`, `$BPNYA`, and McClellan observation matched identically.

---

## 3. Live Source Spot-Check (As of 2026-12-07)

| Gauge / Source | Latest Date | Stored / Displayed Value | Live Source Check | Match? |
| :--- | :---: | :--- | :--- | :---: |
| **QQQ / SPY / IWM / VIX** (Yahoo Finance) | 2026-12-07 | QQQ `644.16` (-1.57%) · SPY `721.14` (-0.95%) · IWM `271.44` (-1.58%) · VIX `23.26` (+7.34%) | Live `yfinance` pull via `run_stage2.py` | **Verified exact** |
| **Live Google Sheet Breadth/Sentiment** | 2026-12-07 | 28 new Dec 7 fills imported (e.g., Fear & Greed `32`, `$NCFD 29.5`, `$NCTW 47.73`, `$S5FD 39.52`, `$SPXA50R 61.8`, `$MMFI 39.68`) | Live gviz CSV pull (`2026` & `2025` tabs) | **Verified exact** |
| **WSJ Market Diary → ESBD** | 2026-12-07 | Highs `42`, Lows `176`, Issues `2,800` → ESBD `-4.79%` (Fixed: `No signal`, Stat: `building history`) | Live Playwright read via `sync_local.py` (`42 / 176 / 2,800`) | **Verified exact** |
| **McClellan (`mcoscillator.com`)** | 2026-12-07 | Up `1,501,309` / Down `3,519,807` (`DVOL% 70.10%`) · OSC `3.683` (Prior `68.261`) · SUMM `-190.340` (Prior `-194.230`) | Live plain HTTP 200 read via `sync_local.py`; **flagged known site discrepancy:** site `PRIOR SUMM -194.23` vs stored Dec 4 `-194.023` (`+0.207` identity gap; stored as published per spec) | **Verified exact (with flagged site discrepancy)** |
| **StockCharts `$NAHL`** | 2026-12-07 | Close `-236`, 9d WMA `-135.76` (`BEARISH`, `n=22`) | Automated headless fetch returned **`StockCharts.com - Access Denied` (WAF block)**. Not bypassed; logged as explicit `BLOCKED / NO READING` in unattended run; `sync.bat` prompts manual paste when run interactively. Stored Dec 7 reading (`-236`) preserved from verified DB. | **Blocked by WAF (unverifiable via headless script)** |
| **StockCharts `$BPNYA`** | 2026-12-07 | Close `48.61` (`NEUTRAL`, above 31) | Same **`StockCharts.com - Access Denied` (WAF block)**; logged explicitly, routes to manual paste in `sync.bat`. Stored Dec 7 reading (`48.61`) preserved from verified DB. | **Blocked by WAF (unverifiable via headless script)** |
| **VIX Capitulation (20y backtest)** | 2026-12-07 | Close `23.26` · VIX3M `23.80` · Ratio `0.977` · Signal `NOT TRIGGERED` (`n=5,022`) | Live `update_vix_history.py` (`0` new days; current through Dec 7) | **Verified exact** |
| **Bear Catcher (BCC)** | 2026-12-07 | `5` (`SMA=1, NHNL=0, DBE=1`) | Recomputed from live SPY closes + stored `$NAHL` | **Verified (dependent on stored `$NAHL`)** |
| **Top Gauge + Participation** | 2026-12-07 | `SILENT` (`43d` since last QQQ fire) · `QQQE/QQQ 0.1741` (`-0.23%` vs 99d hi) · `RSP/SPY 0.3020` (at 99d hi) | Recomputed from live Yahoo closes + live sheet | **Verified exact** |
| **Hindenburg Omen** | 2026-12-07 | `INACTIVE` (`0` fires / 36d; NH `1.50%`, NL `6.29%`, `^NYA` MA not rising, McC OSC `+3.683`) | Recomputed from live WSJ + live McC + live `^NYA` | **Verified exact** |
| **Yield Curve (3M–10Y)** | 2026-12-07 | `INVERTED WITHIN 24 MONTHS` (`^IRX 4.232%`, `^TNX 5.004%`, Spread `-0.772pp`, last inv `2025-04-30`, 9 days in window) | Recomputed from live `^IRX` / `^TNX` Yahoo closes | **Verified exact** |

---

## 4. Edge-Case Matrix Coverage
Full 22-row edge-case matrix documented in [docs/EDGE_CASE_MATRIX.md](EDGE_CASE_MATRIX.md):
- **Rows 1–4 (Calendar / Holidays / Half-days / Timezone):** Handled & tested (`test_store_prices_skips_vix_on_non_trading_days`, `test_staleness`, `test_parse_source_date_formats_and_bounds`).
- **Rows 5–11 (Local Sync / HTTP→Playwright / WAF & Cloudflare / Live DOM / Revisions / No-Reading):** Handled & tested (`tests/test_sync.py` — 9 tests including live-captured WSJ & McClellan DOM regression tests and WAF challenge detection).
- **Rows 12–14 (Google Sheet Renames / `%` Strings / Outages):** Handled & tested (`test_stage2.py`, fail-fast abort in `scripts/sync_local.py`).
- **Rows 15–17 (Atomic Backups / Cold-Start Seed / Strict JSON):** Handled & tested (`test_backup_database_and_content_hash`, `test_build_html_strict_json_and_all_sections`, `test_build_html_rejects_non_strict_json`, `test_build_static_idempotent_content_hash`, plus live cold-start rebuild).
- **Rows 18–22 (Calc Boundaries / Dual-Date Header / `app.py` Bug Fixes / Split-Scale Charts / Offline HTML):** Handled & verified (`139/139` pytest + `7/7` Streamlit smoke test).

---

## 5. Honest Disclosure: Verified vs. Assumed vs. Unknown / Unverifiable

### Verified (Proven with Evidence)
- All 139 automated tests pass on Python 3.14.2 with zero skipped or mocked-out core math.
- All 7 Streamlit pages render with zero exceptions and all HTML/CSS bugs found in original `app.py` (unescaped `<span>` dots/heroes, hardcoded `481 trading days`, `page_extremes` `iloc[-1]` bug, `$USHL` scale crushing) are fixed and verified.
- Live automated sync succeeds end-to-end for **WSJ Market Diary** (Playwright) and **mcoscillator.com** (plain HTTP), matching stored values to every decimal and explicitly surfacing the Dec 7 `PRIOR SUMM` discrepancy.
- `dashboard/static_data.json` and `dashboard/index.html` pass strict JSON parsing with zero `NaN`/`Infinity` tokens.

### Assumed
- That the prebuilt DB's Dec 7 `$NAHL` (`-236`) and `$BPNYA` (`48.61`) readings (supplied prior to this local run) remain accurate as of Dec 7 close, because StockCharts' WAF blocked headless re-verification.
- That `data/source/browser_readings_seed.csv` (exported from the prebuilt DB + live WSJ/McC sync) is kept alongside `data/source/` for cold-start disaster recovery.

### Unknown / Could Not Verify Automatically
- **StockCharts `$NAHL` & `$BPNYA` live headless scraping:** StockCharts returned `StockCharts.com - Access Denied` (WAF/anti-bot gate) on headless Chromium. Per policy, we do **not** attempt to defeat or bypass WAF/anti-bot controls. When you run `sync.bat` interactively, it detects the WAF block, prints the direct URL, and prompts you to paste the date + close (or press Enter to log explicit `NO READING`). Running `sync.bat --headed` opens a normal visible browser window if you prefer to check whether interactive browser mode loads without WAF intervention.
- **Live half-day / holiday evening posting behavior** cannot be observed on a non-holiday evening (covered by unit tests in `tests/test_sync.py` rejecting future dates and validating published source dates).
- **The 3 removed `thinking` journal rows** (`2026-11-20`, `2026-11-23`, `2026-11-25`) exist in the shipped DB but are no longer present in the live Google Sheet CSV; left preserved in production DB rather than deleted.

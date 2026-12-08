# Stage 1 — Shiny's Market Monitor: Inspection Findings & Implementation Plan

**Source file:** `Shiny_s_Market_Monitor.xlsx` (682 KB, inspected 2026-11-15)
**Google Sheet:** https://docs.google.com/spreadsheets/d/1SV1OvcAWoEieKdS5RaNYR8vr9UPTKbqwZadjkC08FlA/edit?gid=1194112795
**As-of date in the data:** last full row 2026-11-12; partial row 2026-11-13 (QQQ/SPY/IWM/VIX + some breadth filled, sentiment blank). Future rows to 2027-01-08 are formula-generated dates with `#N/A` prices.
**Status:** Stage 1 only. No code built yet. Awaiting approval (see §9).

---

## 1. What the workbook actually is

A **daily manual market-breadth / sentiment log**, not a computed indicator engine. One row per trading day, ~40 manually-entered external readings per day, plus 4 auto-fetched prices (QQQ/SPY/IWM/VIX) and 4 derived %-change columns. There are **no charts, no pivot tables, no named ranges, no composite-score formula, and no market-regime formula** anywhere in the workbook. Regime/threshold interpretation lives entirely in (a) conditional-formatting colour bands, (b) the "Extreme Values observed" table, and (c) the user's free-text "Thinking" notes. The dashboard must therefore reproduce the *log + colour bands*, not invent a regime model.

## 2. Worksheet inventory (10 sheets)

| Sheet | State | Size | Purpose |
|---|---|---|---|
| `2026` | visible | A1:AW722, 264 date rows (3–266), 49 cols | Daily log, 2025-12-22 → 2027-01-08 (future rows pre-generated) |
| `2025` | visible | A1:BA968, 263 date rows (3–265), 53 cols | Daily log, 2024-12-16 → 2026-01-02; + TQQQ trading log (AV:AY) |
| `Moving Averages` | **hidden** | A1:H5, 3 tickers | Current price + SMA 50/20/10 + EMA 50/20/8 for QQQ/SPY/IWM |
| `EMA Calcs` | **hidden** | A1:M461, 460 rows | Rolling price history + EMA recursion for QQQ/SPY/IWM |
| `EMA Calc Base` | **hidden** | A1:D2 | EMA multipliers k = 2/(N+1): 8d = 0.2222, 20d = 0.09524, 50d = 0.03922 |
| `Extreme Values observed` | visible | A1:H26 | Historical min/max per indicator + trading rules in prose (see §5) |
| `Formatting` | visible | A1:H31 + 8 images | Screenshots of the conditional-formatting rules (redundant with the live CF rules extracted in §6); 1 image is a stale FOMC Hawk/Dove table dated 04 Apr 2024 |
| `Tabs Unloaded` | visible | A1:B11 | Notes that tabs `TV Data`, `For Programming`, `T2108/GMI Def`, `2022`, `2023`, `2024` exist in the Google Sheet but were **not** included in this export; links to a second spreadsheet `1uGTca0_6Jxte_j09NhWji6TUIyNyc375sZXRQXyGhvg` |
| `How to use Data` | visible | A1:A12 | "Under Development"; 3 links: breadth-index explainer (X/optiongirl), Bullish % Index explainer, Jeff Sun situational-awareness routine |
| `Legends` | visible | A1:C4 | (I) = Intraday, (L) = Late in evening/after hours, (W) = Weekly |

No charts in any sheet. No VBA/macros. All hyperlinks are per-column source links in row 1/2 (see §4).

## 3. Daily-log columns (identical layout in 2025 and 2026, cols A–AU)

Groups from row 1: **Common** (B–I) · **NDX** (J–R) · **Composite** (S–X) · **S&P** (Y–AH) · **R2K** (AI–AO) · **Misc** (AP–AS). Col B is an empty spacer; group labels sit in row 1, indicator names in row 2, data from row 3.

| Col | Indicator | Freq | Source (row-1/2 hyperlink) |
|---|---|---|---|
| A | Date | daily | Generated: `=A(prev)+IF(WEEKDAY(A(prev))>5,3,1)` — skips Sat/Sun only, **not** market holidays (Dec 25, Jan 1, MLK etc. are simply absent because no row was filled; the formula itself would generate them) |
| C | Fear & Greed (I) | daily | cnn.com/markets/fear-and-greed |
| D | NAAIM (W) | weekly | stockcharts.com `!NAAIM` |
| E | Bull-Bear (W) | weekly | research.investors.com (IBD) — **hidden in 2026, empty in 2026** |
| F | Bull/Bear Ratio | weekly | derived: `=bull/bear` (see §5) — hidden in 2026, empty in 2026 |
| G | !AAIIBULL−!AAIIBEAR (W) | weekly | stockcharts.com |
| H | $USHL (L) | daily | stockcharts.com `$USHL` |
| I | T2108 (L) | daily | stockbee.blogspot.com/p/mm.html |
| K–N | $NDFD / $NDTW / $NDFI / $NDTH (I) | daily | barchart.com interactive charts |
| O | $NAA200R (L) | daily | stockcharts.com |
| P | Nasdaq Bullish % Index (I) | daily | stockcharts.com `$BPNDX` |
| Q / R | QQQ / QQQ % change | daily | GoogleFinance close; R `=Qn/Q(n−1)−1` |
| T–W | $NCFD / $NCTW / $NCFI / $NCTH (I) | daily | barchart.com |
| X | Composite Bullish % Index | daily | stockcharts.com `$BPCOMPQ` |
| Z | $MMFI (I) | daily | barchart.com |
| AA | S&P Bull % (L) | daily | stockcharts.com `$BPSPX` |
| AB | $SPXA50R (L) | daily | stockcharts.com |
| AC–AF | $S5FD / $S5TW / $S5FI / S5TH (I) | daily | barchart.com |
| AG / AH | SPY / SPY % change | daily | GoogleFinance; AH `=AGn/AG(n−1)−1` |
| AJ–AM | $R2FD / $R2TW / $R2FI / R2TH (I) | daily | barchart.com |
| AN / AO | IWM / IWM % change | daily | GoogleFinance; AO `=ANn/AN(n−1)−1` |
| AQ | CPC (I) | daily | barchart.com — **almost entirely empty** (2 values in 2025, 0 in 2026) |
| AR / AS | VIX / VIX % Change | daily | GoogleFinance; AS `=ARn/AR(n−1)−1` |
| AT | Events | daily | Free text: NFP/CPI/PPI/FOMC/Opex/earnings, with times (e.g. "NFP (8:30)", "FOMC* (14)") |
| AU | Thinking | sporadic | Free-text journal (15 notes in 2026, 28 in 2025) |

**2025-only columns AV:AY — TQQQ position log** (not present in 2026): AV TQQQ Close (GoogleFinance), AW TQQQ Action (manual, e.g. −50/+25/−100), AX TQQQ Holding `=IF(AW=" ",AX(prev),AX(prev)+AW)` with manual overrides to 100/0 on some rows (e.g. 2025-04-01, 2025-05-28), AY Comment (9 notes: "Discord", "Already at 100%", "Action?", "Short?"). Starts at 100 on 2024-12-16, ends at 50 on 2026-01-02. 29 action rows.

### Coverage (cached values, real data rows only)

- **2025** (2024-12-16 → 2026-01-02, 263 rows): nearly complete for most columns (262/263). Exceptions: Bull-Bear 83 rows (last 2025-11-05), Composite X only **8 rows, all 2025-03-31 → 04-09** (the tariff-crash week), CPC 2 rows, $NDTH 238, S5TH 235, R2TH 236, $NCTH 227 (+1 text value).
- **2026** (2025-12-22 → 2026-11-13, 226 price rows): Fear/NAAIM/AAII/USHL/T2108 and all breadth groups ~225 rows (last full 2026-11-12). Exceptions: **Bull-Bear and Bull/Bear Ratio: 0 rows** (columns hidden and empty — the IBD input stopped), CPC 0 rows, Composite X 171 rows with a gap (only 1 in Dec, 8 in Jan, **0 in Feb**, 5 in Mar, then near-daily Apr–Nov), NAAIM 200 rows / AAII 229 rows (weekly values carried forward — see §5).
- **Overlap check (8 shared dates 2025-12-22 → 2026-01-02):** all shared columns agree exactly except Composite X (blank in 2025, filled in 2026) and the 2025-only TQQQ columns. The two yearly sheets merge cleanly into one 2024-12-16 → 2026-11-13 series (526 trading days).

## 4. Google Sheet check (2026-11-15, view-only, no sign-in needed)

- Loads without sign-in ("Anyone with the link"). Tab bar shows: 2026, 2025, Tabs Unloaded, How to use Data, Extreme Values observed, Formatting, Legends. The 3 hidden sheets (Moving Averages, EMA Calcs, EMA Calc Base) do not appear as tabs.
- **gid 1194112795 = the 2025 tab.** The 2026 tab is gid 333204666.
- Latest data through 2026-11-13, matching the Excel export's as-of date. Browser-OCR values for 11/13 were internally inconsistent (mixed rows; ticker names garbled, e.g. $USHL read as $JUSH), so **live values must be re-pulled properly in Stage 2** (Sheets gviz CSV export) rather than trusted from the browser read. The live sheet may have filled a few 11/13 cells that are blank in the Excel export — to be verified by diff, not assumed.
- The `Tabs Unloaded` note implies 2022–2024 yearly tabs + TV Data / For Programming / T2108-GMI-Def tabs exist in Google Sheets but are **not in this .xlsx**. Whether to import them is a decision (§9, Q3).

## 5. Calculations actually performed in the workbook (complete list)

There is no hidden calculation engine. The exhaustive formula inventory is:

1. **Date generation:** `=A(prev)+IF(WEEKDAY(A(prev))>5,3,1)` (252× in 2026, 240× in 2025; two rows have a `+1` variant at year boundaries).
2. **Prices (QQQ/SPY/IWM/VIX, +TQQQ in 2025):** Google Sheets `QUERY(GOOGLEFINANCE(ticker,"close",A(date),1),"select Col2 …")` wrapped in `IFERROR(…, <hardcoded fallback>)`. In the .xlsx these survive only as `__xludf.DUMMYFUNCTION(...)` wrappers with **cached fallback values** — the live GoogleFinance value is not recoverable from the file, only the last cached value. Fallbacks for future rows are `"#N/A"`. This is the single most important migration fact: **prices must be re-sourced (yfinance) in Python; the workbook cannot supply a live price feed.**
3. **%-change columns (R/AH/AO/AS):** `=Price(n)/Price(n−1)−1`, 263× each in 2026. First row of each year has no prior row in-sheet (its %-change is a stored value, computed against the prior year's last close — verified: 2026 row 3 QQQ +0.35% vs 2025-12-19 close implied).
4. **Bull-Bear (E, 2025 only):** literal arithmetic, e.g. `=62.3-16.4` (IBD %Bull − %Bear, inputs embedded in the formula, not stored in cells). **The bull/bear inputs themselves are not recoverable except by parsing these formulas** — 89 formulas in 2025, 8 with a different shape (`=54.1-18` etc.). F is `=bull/bear` from the same literals.
5. **AAII spread (G) and $USHL (H), $NDTW (L), $NAA200R (O), $NCFI (V):** mostly stored values, but ~30/22/9/7/2 cells respectively are small literal formulas (`=52.92-1.96`, `=-139+333`, `=-58-67`) — i.e. the user occasionally typed arithmetic instead of a value. These must be evaluated, not treated as text.
6. **TQQQ Holding (AX, 2025):** `=IF(AW="",AX(prev),AX(prev)+AW)` with manual overrides (see §3).
7. **SMA (Moving Averages C:E):** Google Sheets `Round(QUERY(GOOGLEFINANCE(ticker,"price",TODAY()-N,N,"Daily"),"Select Avg(Col2)…"),2)` for N = 50/20/10. Note the window semantics are GoogleFinance's, not a textbook SMA: start = TODAY()−N, count = N. Exact day-count behaviour (inclusive/exclusive, holiday handling) is **not documented in the sheet** and must be pinned by test against cached values (QQQ SMA50 715.53, SMA20 689.26, SMA10 673.67; SPY 764.31/756.53/748.89; IWM 278.15/279.44/278.12 at export).
8. **EMA (EMA Calcs E:M):** standard Wilder-style recursion `EMA(today) = (Price − EMA(prev)) × k + EMA(prev)`, k = 2/(N+1) from EMA Calc Base, N = 50/20/8, for QQQ/SPY/IWM. Rows run **backwards in time**: row 2 = WORKDAY(TODAY(),−1), row 461 = −460 workdays; each row's EMA references the row below (older). Prices in B:D are the same GoogleFinance `QUERY(…Avg…)` single-day price fetch per workday offset.
9. **Composite Bullish % (X):** no formula — externally supplied ($BPCOMPQ). Verified **not** an average of Nasdaq/S&P Bullish %: e.g. 2026-10-06, P=48.51, S&P Bull=35.4, X=52.3 vs mean 41.96.
10. **Everything else:** manually typed values. No other formulas exist.

### Weekly indicators — carry-forward behaviour (observed, not documented)
- **NAAIM:** values repeat in exact runs of 5 in 2026 (e.g. 97.72 for 5 sessions from 2026-01-08). 42 distinct values over 200 filled rows. Consistent with a Thursday release carried forward, but the release weekday is **not stated in the sheet** — confirm from the StockCharts page / user's routine.
- **AAII spread:** 46 distinct values over 229 rows — also weekly, carried forward.
- **Bull-Bear (IBD, weekly):** only 83 of 263 rows in 2025, **not** carried forward (blanks between releases), and abandoned entirely in 2026. Inconsistent handling — dashboard must show blanks as blanks, not forward-fill silently.

### The EMA seed defect (do not replicate blindly — decision needed, §9 Q1)
- The 50-EMA seed is `E411 = AVERAGE(B411:B461)` (oldest 51 closes). It evaluates to **blank** in the cached file because B412 and B456 are `#N/A`, so `AVERAGE` errors and `IFERROR` returns `""`.
- The 20-EMA and 8-EMA columns have **no seed formula at all** (F411/G411 etc. are blank).
- Consequence, verified numerically: E410 = 16.98 = 433.11 × 0.03922, F410 = 41.25 = 433.11 × 0.09524, G410 = 96.25 = 433.11 × 0.2222 — i.e. **all three EMAs effectively seed from 0 at row 411**, then converge upward over ~400 rows. The displayed current EMAs (QQQ 50/20/8 = 709.33/695.42/683.00 at export) are therefore converged values that are *approximately* right despite the broken seed, but the tail of the EMA history is garbage (decaying from 0) and any EMA value within ~100 rows of the seed is materially wrong. A correct rebuild should seed with a proper SMA (or first-price) and **validate the top-of-table values against the cached 709.33/695.42/683.00 etc.** — if a proper seed reproduces them within tolerance, the defect is harmless at the top; if not, the user needs to decide which history to trust.

## 6. Signal/threshold logic — it lives in conditional formatting + prose, not formulas

Conditional formatting is the workbook's only "signal" system. Colours: dark green #274E13 (extreme bullish/buy zone), light green #6AA84F/#93C47D/#34A853, pale red #E1BDB7, red #CC0000, dark red #990000; price up/down is green/red font; %‑change bands are fills. Extracted bands (2026 = 2025 except where noted):

| Indicator | Dark green (extreme low) | Light green | Red | Dark red (extreme high) |
|---|---|---|---|---|
| Fear & Greed (C) | ≤15 | 15.1–25 / 25.1–40 | 65–74 | ≥75 |
| NAAIM (D) | ≤24.99 | 25–40 | 70–79.99 | ≥80 |
| T2108 (I) | ≤10 | 10.01–20 | 70–80 | ≥80.1 |
| $NAA200R (O) | <15.9 | 15.9–20.1 | 45–48.99 | ≥49 |
| Nasdaq Bullish % (P) | ≤14 | 15–23 / 24–30 | — | — |
| $SPXA50R (AB) | ≤7 | 7.001–15 | — | ≥85.01 |
| $MMFI (Z) | <15.1 | 15.1–24.9 | 70–80 | ≥80.1 |
| Bullish-% family: $NDTH/$NCTH/S5TH/R2TH + Composite X (N,W,X,AF,AM) | ≤20 | 20.001–40 (note: band written reversed, 40→20.001) | 68–79.999 | ≥80 |
| Breadth family: $NDFD/$NDTW/$NDFI, $NCFD, $NCTW/$NCFI, $S5FD/$S5TW/$S5FI, $R2FD/$R2TW/$R2FI (K–M, T, U–V, AC–AE, AJ–AL) | ≤10.09 | 10.1–20 | 70–84.99 | ≥85 |
| S&P Bull % (AA) | ≤15 | — | ≥70 | — |
| $USHL (H) | ≤−2250 | −1000 to −2249 | — | ≥720 |
| Bull/Bear Ratio (F, 2025 only) | ≤1 green | ≥3 yellow #FBBC04 | — | — |
| QQQ/SPY/IWM/VIX % change (R/AH/AO/AS) | ≤−2.01% dark green | −1.2% to −2% light green | +1.75% to +2.49% pale red | ≥+2.491% red |
| Price vs prior day (Q/AG/AN/AR) | down = red font, up = green font | — | — | — |
| Moving Averages (C:H) | MA ≤ price = green #34A853; MA > price = yellow #FBBC04 | — | — | — |
| Row highlight (A) | Row tinted #FFE599/#FFF2CC when Thinking (AU) is non-blank | — | — | — |

**Gaps/quirks to confirm:** several bands have holes (e.g. Fear & Greed 40–65 has no band; $NAA200R 20.1–45 has no band; Nasdaq Bullish % has no red bands at all). Whether "no band" means neutral or "undecided" is not stated. The N/W/X/AF/AM green band is written as `between 40 and 20.001` (reversed bounds). The 2025 sheet has extra/duplicate rules (e.g. AG has two conflicting expression rules) and different row extents (AB3:AB258 vs AB3:AB266) — the two years' CF rule sets are **not identical** and need reconciling into one canonical band table.

### "Extreme Values observed" — historical min/max + prose rules (verbatim substance)
Min/max per indicator (full table in the sheet; extremes worth noting): $NDFI 2.94–93.0; T2108 7.08–80.06 (0.99 on 8/18/2011 — outside this file's range, i.e. from longer history); Fear & Greed 4–83 (1 on 2011-08-08, 97 on 2020-01-02 per fear-greed.csv); $MMFI 5.16–85.53; $NAA200R 12.95–54.34; NAAIM 12.61–104.75; Bull-Bear −19.1–46.9; Bull/Bear Ratio 0.8–4.2; $USHL −4002–948; AAII spread −43.2–32.0; $SPXA50R 2.2–91.6; CPC 0.62–2.19; VIX 11.86–52.33; $NCFD 1.9–92.33; R2TW 9.39–94.28; S&P Bullish % 8.6–81.0; $NCTW 2.6–95.95; $NCFI 1.51–92.51; $NDFD 0.01 (2/5/2018) – 100 (3/26/2020, 6/24/2022).
Prose rules: "$NCTW: closer to 10 start buying; under 5 back up the truck; above 80 start getting lighter, under 80 buy puts." "$NCFI: closer to 20 start buying; under 10 back up the truck; above 75 start getting lighter, under 70 buy puts." Bull/Bear: "BBRs below 1.0 work better as contrary buy signals than readings above 3.0 work as sell signals" (Yardeni link). Sector >50-day follow-ups listed: IT, Financials, Energy, Staples (Barchart $SKFI/$SFFI/$SEFI/$SPFI links).

## 7. What is NOT in the source (do not invent)

- No definition of the FD/TW/FI/TH suffixes anywhere in the workbook. Observed: FD is the most volatile / fastest (e.g. 2025-04-09 NDFD 0.01→89.1 in one day while NDTW 31.68, NDFI 14.85, NDTH 36.63); TH has the highest floor (min ~40 in 2026 vs ~11–19 for the others) and is the smoothest. **Likely increasing lookbacks, but the exact MA lengths are undocumented** — resolve from the linked Barchart pages + user confirmation in Stage 2; do not hardcode 5/10/20/50-day guesses as fact.
- No composite score, no regime label, no buy/sell rule combining indicators. The "Market Overview / regime" section in the brief has no source formula to replicate — it must be presented as the CF-band status per indicator, plus the Extreme-Values prose rules, unless the user defines a regime rule.
- No definition of $USHL, T2108, $NAA200R, $MMFI, $SPXA50R beyond their source links. Their meanings come from StockCharts/Barchart, not the sheet.
- No data for 2022–2024 in this file (tabs unloaded). No TV Data / For Programming / T2108-GMI-Def content.
- No update cadence documented. Intraday (I) vs late (L) vs weekly (W) labels imply: breadth + Fear & Greed + CPC intraday, $USHL/T2108/$NAA200R/S&P Bull % late evening, NAAIM/AAII/Bull-Bear weekly.
- "How to use Data" is explicitly "Under Development".

## 8. Data-quality notes for the build

- Cached GoogleFinance values are the only price history in the file; they stop at 2026-11-13 and future rows are `#N/A`. The 2025 sheet's prices are complete; 2026's are complete to 11/13.
- Two `#N/A` price days inside EMA Calcs history (rows 412, 456 — WORKDAY offsets landing on holidays/missing data) poison the 50-EMA seed average (see §5).
- Date rows are pre-generated to 2027-01-08 (2026) / 2026-01-02 (2025); the dashboard must treat rows after the last real observation as *future template*, never as data.
- 2026 Bull-Bear/CPC columns are empty by abandonment, not by missing data — display as "not tracked in 2026", not zero.
- Composite X has month-scale gaps (Feb 2026: zero values) — display gaps as gaps.
- TQQQ log ends 2026-01-02 with holding 50; no 2026 TQQQ data exists.

## 9. Proposed architecture & Stage 2–4 plan (for approval)

**Stack (as briefed):** Python + Streamlit + Plotly + pandas/NumPy + SQLite, modular: `ingest/` (xlsx, CSV, Sheets gviz export, yfinance prices) → `store/` (SQLite, one row per date×indicator, upsert by (date, indicator), source + as-of audit columns) → `calcs/` (pure functions: pct-change, SMA, EMA with seed policy, band classification from a single `bands.yaml` reconciled from CF rules) → `app/` (Streamlit pages: Overview, Breadth, Moving Averages, Extreme Values, Historical Analysis, Data Explorer, Events & Notes) → `tests/` (reference values below). Dark theme, Plotly charts, date-range filters, per-indicator tooltips carrying the source link + (I)/(L)/(W) timing. Windows `start.bat` + `config.example.yaml` + README + private-server notes (Stage 4). No secrets in code; Google Sheets via public gviz export while the sheet stays link-shared, else service-account path.

**Reference values for tests (from cached workbook values, to be asserted in Stage 2):**
- 2026-11-13 closes: QQQ 679.89, SPY 754.37, IWM 277.54, VIX 19.30; 2026-11-12: QQQ 688.17 (−1.20% on 11/13), SPY 757.12, VIX 18.70.
- Moving Averages at export: QQQ SMA 50/20/10 = 715.53/689.26/673.67, EMA 50/20/8 = 709.33/695.42/683.00; SPY SMA 764.31/756.53/748.89, EMA 761.60/758.16/753.98; IWM SMA 278.15/279.44/278.12, EMA 281.68/279.10/279.52. EMA k: 0.039216/0.095238/0.222222.
- 2025-04-08 (crash): NDFD 0.01, VIX 52.33, QQQ 416.06; 2025-04-09: NDFD 89.1, QQQ 466.00.
- TQQQ: 2024-12-17 action −50 → holding 50; 2025-04-09 action +100 → holding 100 (override).

**Stage 2 order:** (1) importer for this .xlsx (cached values + formula evaluation for the literal-arithmetic cells + Bull-Bear literal parsing) into SQLite; (2) yfinance price backfill/refresh for QQQ/SPY/IWM/VIX/TQQQ with a reconciliation report vs cached closes; (3) calcs + band table + tests vs the reference values above; (4) Sheets gviz diff vs the .xlsx.
**Stage 3 order:** Overview → Breadth → Moving Averages → Extreme Values → Historical → Data Explorer → Events & Notes (TQQQ log shown under Historical/Events, clearly labelled 2025-only).
**Stage 4:** workbook-vs-dashboard comparison report, logging/error handling, README + `start.bat` + deploy notes.

## 10. Decisions needed from you before Stage 2 (please answer Q1–Q4)

- **Q1 — EMA seed:** fix the seed properly (SMA of oldest 50 closes; 20/8-EMA seeded the same way) and validate the current EMAs still match 709.33/695.42/683.00 within tolerance — or replicate the workbook's seed-from-0 behaviour exactly? Recommended: fix it, report the delta.
- **Q2 — Prices going forward:** yfinance for QQQ/SPY/IWM/VIX/TQQQ closes (free, no key) — acceptable? Or do you have a preferred source (e.g. Schwab/ThinkorSwim, Tiingo, Polygon)? Note GoogleFinance/QUERY cannot run in Python.
- **Q3 — History scope:** import only 2025+2026 from this file, or also pull the unloaded 2022–2024 yearly tabs (and TV Data / T2108-GMI-Def) from the live Google Sheet? The Extreme-Values table cites pre-2024 extremes (2011, 2018, 2020, 2022), so the longer history exists somewhere.
- **Q4 — FD/TW/FI/TH definitions + regime:** confirm the four breadth suffixes (lookbacks/definitions) and whether you want any composite/regime label at all — or keep Overview as per-indicator band status only, with no invented score. Also confirm the NAAIM release weekday for the carry-forward display.
- **Q5 (minor) — TQQQ:** keep the 2025-only TQQQ position log as a Historical/Events view, or drop it from the dashboard?

**Approval ask:** reply with answers to Q1–Q5 (or "approved as proposed, fix the EMA seed, yfinance OK, 2025+2026 only, no invented regime") and I will start Stage 2.

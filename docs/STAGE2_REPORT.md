# Stage 2 — Foundation: report (2026-11-15)

Stage 2 is complete and verified: **14/14 tests pass**, and a clean
end-to-end re-run (`scripts/run_stage2.py`) reproduces every number below.

## What was built

```
market-monitor/
├── venv/                    project virtualenv (Python 3.12)
├── requirements.txt         openpyxl, pandas, numpy, yfinance, streamlit,
│                            plotly, pytest, pyyaml, requests
├── config/
│   ├── config.example.yaml  paths, Sheet id/gids, price tickers, MA settings
│   ├── config.yaml          (copy of the example; edit paths here)
│   └── bands.yaml           canonical signal bands from the CF rules
├── src/market_monitor/
│   ├── indicators.py        registry: 39 indicators, groups, (I)/(L)/(W),
│   │                        source URLs, workbook column letters
│   ├── store.py             SQLite schema + upserts (never duplicates)
│   ├── import_workbook.py   .xlsx -> SQLite (read-only on the source)
│   ├── prices.py            yfinance fetch + workbook reconciliation
│   ├── sheets.py            live Google Sheet via public gviz CSV export
│   └── calcs.py             pct-change, SMA (textbook + workbook),
│                            EMA (SMA-seeded), band classification
├── scripts/run_stage2.py    idempotent end-to-end runner
├── tests/test_stage2.py     14 tests, all tracing to workbook values
├── data/
│   ├── market_monitor.db    481 trading days, 17,200 observations
│   ├── yf_closes.pkl        yfinance closes 2024-12-02 → 2026-11-13
│   ├── price_reconciliation.csv   workbook vs yfinance, all 2,400 cells
│   ├── live_2025.pkl / live_2026.pkl   gviz snapshots used by the diff test
│   └── sheets_diff_summary.json
└── docs/ (this report; README.md at project root)
```

## Import results

- **2025 sheet:** rows 3–265, 2024-12-16 → 2026-01-02, 263 days, 9,666 upserts.
- **2026 sheet:** rows 3–228, 2025-12-22 → 2026-11-13, 226 days, 7,806 upserts.
  38 future template rows (2026-11-16 → 2027-01-08) excluded — they carry
  only carried-forward NAAIM/AAII placeholders and `#N/A` prices.
- **Distinct observations: 17,200** over **481 trading days** (8 overlap days
  agree exactly). Notes: 368 Events, 43 Thinking, 9 TQQQ comments.
  TQQQ log: 263 rows; EMA Calcs history: 1,380 rows; Extremes: 19 rows.
- **Bull/Bear inputs recovered:** all 83 rows parsed from the literal
  formulas (`=62.3-16.4` → bull 62.3, bear 16.4), including the F-less
  2025-11-05 row (`=57.7-13.5`). Stored as `bull_pct_ibd` / `bear_pct_ibd`.
- **Workbook quirk found:** the last TQQQ row (2026-01-02) has no holding
  formula at all (AX265 empty) — holding is NULL there, 50 through 12/31.
  Recorded honestly, not carried forward.

## Price reconciliation (workbook cached closes vs yfinance, 2,400 cells)

- **2,164 match within $0.02; 18 numeric mismatches.**
- Equities: **9 days** (QQQ 4, SPY 2, IWM 3), max 0.09% (SPY 2025-03-06:
  workbook 572.21 vs yahoo 572.71). None equals the prior/next close, so
  they are not stale copies — they are the workbook's `IFERROR` fallback
  values typed by hand when GoogleFinance failed. yfinance is the more
  reliable source; the dashboard will prefer it for prices and flag these
  9 days.
- VIX: **9 days** differ by up to $3.00 (2025-01-27: workbook 20.90 vs
  Yahoo close 17.90). The workbook VIX is a manually captured (likely
  intraday) reading, not a close, on those days. Workbook VIX stays the
  historical series; Yahoo close is used for new days.
- TQQQ agrees to $0.005 through 2026-01-02 (after that the 2026 sheet has
  no TQQQ column — not a mismatch).
- Holidays: the workbook's date rows skip most market holidays entirely
  (e.g. 2026-05-25, 2026-09-07, 2025-01-09 have no rows), but **2025-06-19
  (Juneteenth, market closed) has a row whose prices repeat the prior
  close** (QQQ 528.99) — a GoogleFinance QUERY artefact. The dashboard
  must not treat it as a trading day.
- yfinance has VIX values on equity holidays (2026-05-25: 16.59) — the
  combined frame keeps those as VIX-only rows.

## Calculation validation — the two Stage 1 open questions, now settled

### SMA: the workbook's "SMA 50/20/10" are calendar-window means, not 50/20/10-day SMAs
Brute-forced over export dates: with `TODAY() = 2026-11-15` (upload day)
and window = closes in `[TODAY()-N, TODAY()]`, all 9 cached values match
**exactly (max error $0.005)**. The windows contain ~36 / 15 / 7 trading
bars for N = 50 / 20 / 10. The textbook trailing-N SMA is off by up to
$6.19 (QQQ SMA20). Implemented as `calcs.sma_workbook()` and used for the
dashboard; the textbook `sma()` is kept for diagnostics only.

### EMA: fixed seed validated, and the workbook's recursion is a 1-day-lagged EMA
- SMA-seeded EMA (Stage 2 fix) vs workbook current values: QQQ
  708.07/693.94/682.31 vs 709.33/695.42/683.00; SPY 761.23/757.80/754.07 vs
  761.60/758.16/753.98; IWM 281.50/278.95/279.08 vs 281.68/279.10/279.52 —
  all within **$1.48 (0.21%)**.
- Stronger proof: lag-1 aligned (workbook EMA at row r uses the row below's
  price, so the displayed EMA is through the *previous* day's close), the
  SMA-seeded EMA reproduces the workbook EMA20/8 **to the cent
  (max diff $0.00–0.01)** over the healthy stretches (offsets −99..−1 and
  −199..−100); EMA50 to $0.03–0.12 (residual seed decay).
- The workbook EMA history also contains **restart-from-0 segments**: each
  `#N/A` price day (offsets −385, −367, −356, −315) blanks one EMA row and
  restarts the next from 0, plus the initial seed-from-0 at −410. Only the
  converged tail is trustworthy. The dashboard uses the correct same-day
  EMA and documents the workbook's 1-day lag.

### %-change
Recomputed from the workbook's own closes, `Price(n)/Price(n-1)-1`
matches the stored R/AH/AO/AS columns to <1e-9 on every row with an
in-sheet prior row.

## Live Google Sheet diff

- gviz CSV export, both tabs, header row is the merged row-1+2
  ("Link Fear & Greed (I)"); dates are M/D/YY.
- **15,262 numeric cells compared, 5 mismatches** (2026: 6,902; 2025: 8,360).
  The live sheet is the same workbook, updated after the .xlsx export, so
  the 5 newer values are applied as corrections with provenance
  (`source='live-sheet'` in the DB): **2026-11-12 $USHL −468 → −469**
  (a late correction), **2026-11-13 $NDFD 80.19 → 49.5** (the intraday
  snapshot revised to the final reading — this moves NDFD out of the High
  band on the latest day), and from the 2026-11-16 refresh three revised
  Nov 13 S&P breadth readings (**$S5FD 75.94 → 51.09, $S5TW 71.37 → 66.99,
  $S5FI 72.96 → 71.37** — intraday snapshots revised down sharply). The
  refresh re-applies them on every run, after the workbook import, so they
  are never lost to a re-import.
- **Partial live-sheet rows are imported** (2026-11-16, at his direction):
  the diff only compares cells where the workbook already has a value, so
  it missed two things — (a) the Nov 13 row, completed in the live sheet
  after the .xlsx export (Fear & Greed 39, $USHL −669, T2108 46.94, $NCFD
  33.46, $NCTW 47.39, $NCFI 46.29, $NCTH 52.7, Composite 46.25, $MMFI
  45.87, S&P Bull 62, $SPXA50R 71.8, S5TH 63.81, $R2FD 29.61, $R2TW 46.26,
  $R2FI 43.69, R2TH 47.38, Nasdaq Bullish 55 — 21 fills), and (b) the Nov 16
  partial row ($NCFD 26.35, $R2FD 24.23, carried NAAIM 72.9 / AAII −20.6,
  prices, Events note — 10 fills). Total 31 fills, all `source='live-sheet'`.
  Only dates ≤ today are imported, so pre-scheduled events and weekly
  carries for days that have not happened stay out. Day % changes are
  stored as fractions (like the workbook importer); Bullish-% levels stay
  as printed. The diff now compares workbook-sourced cells only, so
  `total_compared` stays 15,262 across runs. Two bugs caught by the tests
  during this change: the fill first scaled Bullish-% levels by /100
  (55 → 0.55) and the summary's fills list was per-run, losing 25 fills
  when a buggy run overwrote the file — it is now derived from the DB.
- Future rows after 2026-11-16 contain only carried NAAIM/AAII placeholders
  and pre-scheduled event notes (Nov 17–20, Dec 9 "FOMC* (14)").
- Correction to the Stage 1 browser read: live Fear & Greed is **39** on
  2026-11-13 (the earlier "40" was OCR error, and the .xlsx had it blank).

## Bands

`config/bands.yaml` holds the canonical band table reconciled from the
2026 sheet's conditional formatting (2025 differs only in row extents and
two duplicate rules). Spot-checked in tests: Fear & Greed 10 → Extreme
fear; 57 → neutral (the 40–65 gap is genuinely unbanded); $NAA200R 46 →
High; $USHL −3000 → Extreme low; % change −2.5% → Large down day.
One transcription note: the workbook's breadth-family green band is
`#34A843` in one rule vs `#34A853` elsewhere — a one-digit typo in the
source; normalised to #34A853.

## What Stage 2 deliberately does NOT do (Stage 3/4)

- No Streamlit UI yet (Stage 3). No scheduled refresh, no Windows
  installer (Stage 4). No regime/composite score (none exists in the source).
- FD/TW/FI/TH definitions remain undocumented (Stage 1 open item) — the
  dashboard will label them exactly as the workbook does and link the
  Barchart source pages; definitions are not guessed.
- The 2022–2024 tabs were not imported (approved scope: 2025+2026 only).

## Reproduce

```bash
cd market-monitor
./venv/bin/python scripts/run_stage2.py   # import + prices + validation + sheet diff
./venv/bin/python -m pytest tests/ -q    # 14 passed
```

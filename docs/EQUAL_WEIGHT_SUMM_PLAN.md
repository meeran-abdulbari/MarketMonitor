# Equal-weight ratios + McClellan Summation — plan research (read-only)

Date: 2026-11-23. No code or database modified. yfinance pulls in-memory only.
The mcoscillator Excel file was downloaded to /tmp/OSC-DATA.xls (180,736 bytes,
last saved Nov 20, 2026) and read with a throwaway xlrd install under /tmp/xlpkgs
— nothing was installed into the project venv.

Method mirrors docs/TOP_GAUGE_RESEARCH.md: hit = rule fires at least once in the
10 trading days ending on the event peak (peak day included); false positive =
a fire episode whose start date has >=20 forward sessions and whose index falls
<5% (min close over the next 20 sessions vs the fire-date close).
Known events: Feb 19, 2025 top (SPY $612.93, QQQ $539.52, then −19% to Apr 8);
Oct 28, 2025 pullback peak (SPY $687.06, QQQ $632.92, then SPY −5.03% / QQQ −7.47%
by Nov 20, 2025); Oct 6, 2026 peak (SPY $779.09, QQQ $759.66); Nov 2026 decline
peak (SPY Oct 9, 2026 $778.57; QQQ Oct 7, 2026 $757.73).

---

## Part A — Equal-weight vs cap-weight

Data: yfinance unadjusted closes, 1,255 sessions, 2021-11-22 → 2026-11-20.
Ratios: qqq_ratio = QQQE / QQQ; rsp_ratio = RSP / SPY.
Sanity: index closes at all four peaks reproduce the stored values exactly
(QQQ Oct 6 2026 $759.66, SPY $779.09, QQQ Feb 19 2025 $539.52, SPY $612.93).

### Ratio levels at the two tops — the narrowing is real, as a level

| date | QQQE/QQQ | vs 99d high | vs 50d MA | RSP/SPY | vs 99d high | vs 50d MA |
|---|---|---|---|---|---|---|
| Feb 19, 2025 | 0.1811 | −3.43% | +1.56% | 0.2983 | −4.82% | −0.48% |
| Oct 6, 2026 | 0.1619 | −7.25% | −3.41% | 0.2725 | −7.85% | −3.71% |

At the Oct 6 top both ratios were 7–8% below their 99-day highs and ~3.5% below
their 50-day MAs — the average stock genuinely lagged the cap-weighted index.
At the Feb 19 top they were near their highs and MAs — healthy, like every other
breadth leg at that shock top. Current state (Nov 20, 2026): QQQE/QQQ 0.1732,
only −0.75% below its 99d high and +4.45% vs its 50d MA; RSP/SPY 0.3007, AT its
99d high and +6.37% vs MA. The ratios recovered during the decline (mega-cap tech
fell harder than the average stock) — the narrowing has unwound.

### Rule replay — none of the three rules separates tops from uptrends

| Rule | Ratio | Fire days | Episodes | Hits (4 events) | FP episodes |
|---|---|---|---|---|---|
| R1: ratio new 99d low + index new 99d high | QQQE/QQQ | 54 / 1255 | 29 | Oct 2025 only | 26 |
| R1 | RSP/SPY | 36 | 20 | Oct 2025 only | 19 |
| R2: ratio below 50d MA + index within 2% of 99d high | QQQE/QQQ | 395 (31%) | 51 | 3/4 (miss Feb 2025) | 41 |
| R2 | RSP/SPY | 435 (35%) | 47 | 4/4 | 42 |
| R3: ratio ≥5% below 99d high + index new 99d high | QQQE/QQQ | 97 | 41 | 3/4 (miss Feb 2025) | 35 |
| R3 | RSP/SPY | 89 | 42 | 3/4 (miss Feb 2025) | 41 |

- **R1 fails outright:** it misses the Oct 6, 2026 top entirely on both ratios
  (the ratio was falling but had not printed a fresh 99-day low that week).
- **R2 fails by frequency:** it is on ~1/3 of all days (395–435 of 1,255).
  R2-RSP hits all four events — including Feb 19, 2025, the only rule to do so —
  but with 42 false-positive episodes out of 47 it is noise, not a signal.
- **R3 is the best of the three and still fails:** 35–41 false positives.
  One fact in its favour: R3-QQQ fired Sep 22 and Oct 2–6, 2026 — exactly the
  Top Gauge's fire window. The equal-weight ratio corroborates the Top Gauge; it
  does not add a new signal.
- **Exploratory 7% threshold** (tested after seeing R3, reported as exploratory,
  same caveat as the Top Gauge report's distribution-day thresholds 6–9): R3 at
  ≥7% below the 99d high — QQQ 65 fire days, 26 episodes, 3/4 hits, 22 FPs;
  RSP 50 days, 25 episodes, 3/4 hits, 23 FPs. The stricter cut does not rescue it.
  Context: the ratio sat ≥7% below its 99d high on 264 days (QQQ) / 131 days (RSP)
  in 5 years. Narrowing is common; the new-high conjunction is what is rare, and
  it still fires through strong uptrends (May–Jul 2023, May–Jun 2024, Aug–Sep 2025).

### Recommendation — no fire rule; build the ratios as a display readout

**Do NOT build any of R1/R2/R3 as a signal.** Build the two ratios as a
participation readout in/near the Top Gauge section — the Crescat "average stock
vs index" view, directly comparable with the Top Gauge's own fires.

Exact definitions for the readout (no signal, no band, no score):
- qqq_ratio = QQQE close / QQQ close; rsp_ratio = RSP close / SPY close.
  Unadjusted yfinance closes, the dashboard's standard price source.
- Display per ratio: latest value, % below its 99-day high
  (ratio / max ratio over the prior 99 sessions incl. today − 1), and % vs its
  50-day MA (ratio / mean ratio over the last 50 sessions incl. today − 1).
- History: ratio series (5y available from yfinance; stored QQQE/RSP closes in
  the prices table so the replay is reproducible, same as QQQ/SPY).
- Implementation sketch (for the plan, not built here): extend the prices fetch
  with QQQE/RSP closes; `calcs` ratio helpers; `dashboard_data` ratio series +
  latest; `top` block in the export gains a `participation` sub-block; Overview
  Top Gauge section gains a participation row/chart. No new registry entry, no new
  cron fetch step beyond the prices pull (QQQE/RSP refresh with run_stage2).

---

## Part B — McClellan Summation Index

### The Excel file: yes, it contains SUMM history

- URL (from the page's "Daily Oscillator Data (.xls)" link):
  https://www.mcoscillator.com/data/osc_data/OSC-DATA.xls
- Download works from this machine (curl, HTTP 200, 180,736 bytes) — note the
  HTML page itself blocked this machine's direct requests in the past; the .xls
  endpoint answered on the first try on 2026-11-23. Treat the download as a
  working path to verify, not a committed replacement for the live-browser read.
- Sheet 'A': **164 data rows, 2026-03-31 → 2026-11-20** (blank future template
  rows run to 2027-01-29). Columns: date, NYSE advances, NYSE declines, up/down
  volume (000s), DJIA close, 10%/5% trends, McC A-D OSC, **McC A-D SUMMATION
  INDEX**, McC VOL OSC, **McC VOL SUMMATION INDEX**, DJIA price oscillator.
  No new-highs/new-lows columns — no Hindenburg backfill from this file.
- The file's own header says the free file covers this window and earlier data
  is a paid order (Order Form tab). Last saved Fri Nov 20, 2026 23:17.

### SUMM = running sum of OSC — verified exactly

- Max |SUMM(t) − SUMM(t−1) − OSC(t)| = **0.000000 over 163 days**, for BOTH
  the A-D and the VOL versions. The Summation is exactly the running sum of the
  Oscillator, given a seed that predates the file (Mar 31, 2026: SUMM 85.986,
  OSC −17.555 that day).
- Nov 19/20 file values match the stored DB exactly (up/down volume, OSC
  −193.396 / −241.738, A-D SUMM −283.081 / −524.819). The website crawl's
  "PRIOR SUMM −283.81" is a crawl parsing artifact — the file proves −283.081,
  and the identity holds exactly with −283.081 (−283.081 + −241.738 = −524.819).
- One 1-unit difference: file VOL SUMM Nov 19 −2,193,386 / Nov 20 −2,758,775
  vs website −2,193,387 / −2,758,776. Negligible (0.00004%); the file is
  internally exact, the site rounds the volume figures. A-D version is exact
  on both sources.

### SUMM context (from the file)

- SUMM crossed below zero Sep 18, 2026 (−18.7) and was −1,128.0 at the Oct 6
  top, bottoming Oct 8 at −1,184.3 (file minimum). File maximum +2,294.9 on
  May 8, 2026. Nov 20: −524.8.
- DVOL% recomputed from the file's volumes reproduces the stored values exactly
  (Nov 19: 85.75%; Nov 20: 79.99%).
- The backfill also covers advances/declines issues and up/down volume for the
  same 164 days — i.e. the whole McClellan family (DVOL% history, A/D data,
  OSC history), not just SUMM.

### Plan

1. **One-time backfill** — new `scripts/import_mcc_history.py`: reads the
   downloaded .xls (kept in `data/source/` alongside the VIX backtest file),
   upserts the McClellan family for 2026-03-31 → 2026-11-20 with source
   'mcoscillator': `nyse_advances`, `nyse_declines` (new codes, issues),
   `nyse_up_volume`, `nyse_down_volume`, `mcc_osc`, `mcc_summ` (new code,
   A-D SUMMATION INDEX). `mcc_osc_prior` / `mcc_summ_prior` are derived, not
   imported (prior = previous stored day's value, same as the current card does).
   Include a self-check: recompute DVOL% and the SUMM identity from the imported
   rows and fail loudly on mismatch (mirrors the VIX import self-check).
   VOL OSC/SUMM columns exist in the file but stay out of v1.
2. **store_mcc.py CLI extension** — new args `--summ` and `--prior-summ`;
   upserts (date, 'mcc_summ') and (date, 'mcc_summ_prior') with source
   'mcoscillator'. Add an identity warning if |summ − (prior_summ + osc)| > 0.01
   (the running-sum check, same spirit as the VIX self-check). No other CLI
   behaviour changes; `--date/--up-volume/--down-volume/--osc/--prior-osc`
   unchanged.
3. **Display** — second row on the McClellan card, same styling: SUMM Index |
   PRIOR SUMM | SUMM change (today − prior). The `mcc` block in the static
   export gains `summ`, `prior_summ`, `summ_change`, plus a `summ_history`
   array (164 days after backfill) so a history view can follow. Card only in
   v1: no chart, no new table, no band_status entry.
4. **Rollover reading (no signal rule)** — how to read it, stated, not scored:
   SUMM below zero and falling = breadth deteriorating; SUMM turning up from a
   deep low = breadth improving; the classic "Summation rollover" is SUMM
   turning down after a positive run. **No threshold or signal is proposed:**
   the evidence cannot support one — one top in the backfilled window (SUMM
   crossed zero Sep 18, 2026, was −1,128 at the Oct 6 top) and no second top
   to test against. A rule would be one observation.
5. **Cron** — step 2d extends to pass `--summ/--prior-summ` from the same
   live-browser read; no new fetch step. The .xls download stays a
   verification/backfill path, not the nightly source, until it proves reliable.
6. **History limitation, stated plainly:** stored OSC exists only from Nov 19,
   2026; the Excel backfill extends the McClellan family to Mar 31, 2026
   (164 trading days). Earlier history is a paid order from McClellan Financial
   Publications — not pursued.

### Tests (per the durability pattern)

- Backfill pins: Nov 19/20 file values == stored DB values (volumes, OSC,
  SUMM −283.081 / −524.819); identity max error 0.0 over the imported window.
- Derived-latest checks for the card row; no-rows case returns "No reading".
- `test_observations_shape` grows by the new codes (advances, declines, summ
  — and summ_prior if stored as an observation; prior values are currently
  stored as `mcc_osc_prior`, so `mcc_summ_prior` follows the same pattern).

---

## Caveats (state these in the plan, do not soften them)

1. **Part A: no equal-weight rule works as a top signal.** The ratios are
   informative as levels (Oct 6: −7–8% below 99d highs; Feb 19: −3–5%), but
   every binary rule built on them either misses the Oct 6 top (R1) or fires
   through ordinary uptrends (R2: ~1/3 of days; R3: 35–41 FPs, 22–23 even at
   a stricter 7%). The readout is worth building; a signal is not.
2. **Part B: the SUMM backfill is 8 months, not history.** 164 trading days
   from Mar 31, 2026. It covers one top. Any SUMM rule would be one observation.
3. **The .xls download worked once.** The HTML page blocked this machine before;
   do not replace the live-browser read with the download until it proves
   reliable across runs.

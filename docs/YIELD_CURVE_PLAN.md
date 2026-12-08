# Yield-curve inversion gauge (3-month vs 10-year) — research + plan (read-only)

Date: 2026-11-23. No code or database modified. yfinance pulls in-memory only;
FRED CSVs downloaded to /tmp. Nothing was written to the DB or the code.

Method mirrors docs/TOP_GAUGE_RESEARCH.md (evidence-first replay, known events,
hit/false-positive scoring) and the plan format of docs/EQUAL_WEIGHT_SUMM_PLAN.md.

The user's definition (do not alter): compare the 3-month Treasury bill yield
against the 10-year Treasury bond yield. Inversion occurs when the 3-month yield
exceeds the 10-year yield. The inversion must have occurred within the preceding
24 months. It indicates potentially deteriorating economic and credit conditions.

---

## 1. Data sources — both verified; yfinance primary, FRED fallback

### (a) yfinance ^IRX / ^TNX

- **^IRX:** 1960-01-04 → 2026-11-20, 16,708 rows, 0 null closes, weekdays only,
  0 duplicate dates. Yahoo `longName`: **"13 WEEK TREASURY BILL"** — the series
  identity is confirmed: it is the 13-week bill yield, i.e. the 3-month bill.
- **^TNX:** 1962-01-02 → 2026-11-20, 16,211 rows, 0 null closes, weekdays only,
  0 duplicates. Yahoo `longName`: "CBOE Interest Rate 10 Year T Note".
- Common range for the spread: **1962-01-02 → 2026-11-20 (16,211 sessions)**.
- Latest values: Nov 20, 2026 — ^IRX **4.122**, ^TNX **4.912**; Nov 19 — 4.147 / 5.052.
- Quirks (verified, not assumed):
  - **Use Close only.** OHLC are inconsistently populated for yield indexes:
    High != Low on only ~47% (^IRX) / ~51% (^TNX) of days; Open == Close on
    ~61% of ^IRX days. Yahoo synthesises OHLC for these indexes; Close is the
    field that tracks the official series.
  - **Bond-market holidays get a printed value.** Nov 11, 2026 (Veterans Day,
    bonds closed): ^IRX printed 4.115, exactly the Nov 10 value (carried);
    ^TNX printed 4.998 vs 4.983 on Nov 10 (not an exact carry). FRED leaves the
    same day blank (see below). A holiday print can therefore be a stale value;
    the build stores the printed value as published and documents the quirk.
  - **No weekend rows** (weekday counts Mon–Fri only).

### (b) FRED DTB3 / DGS10 (no-key CSV endpoint)

- Endpoint works from this machine (HTTP 200, first try):
  `https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3` (same for DGS10).
- **DTB3** (3-month Treasury bill, secondary market): 1954-01-04 → 2026-11-19.
  **DGS10** (10-year Treasury constant maturity): 1962-01-02 → 2026-11-19.
  The spread's FRED history is therefore also **1962+** — DTB3's earlier start
  gives no depth advantage for the spread.
- **One-day lag:** latest values are Nov 19, 2026 (DTB3 4.16, DGS10 5.04) while
  yfinance is current through Nov 20.
- **Missing days are blank values, not absent rows.** The CSV carries the date
  with an empty field (parses as NaN) — e.g. Nov 11, 2026 is NaN in both series.
  There are no literal `.` markers. A FRED-based import must drop NaN days.
- Cross-check vs yfinance on 16,164 common dates: mean diff **−0.0015pp**,
  mean |diff| **0.0079pp**, max |diff| **0.53pp on 2008-09-29** (a crisis day;
  intraday-vs-close timing on the two sources). The two sources are the same
  series to within ~1bp on an ordinary day.

### Recommendation

**Primary: yfinance ^IRX / ^TNX.** It fits the existing nightly pipeline
(the run_stage2 yfinance pull, same as ^NYA), is current same-day, covers all 8
NBER recessions since 1969, and agrees with the official series to <1bp on
average. **Fallback + verification: FRED DTB3/DGS10.** Canonical (Fed H.15),
works from this machine, and is the right cross-check — a test should recompute
the spread from FRED in-memory and assert agreement (mean |diff| < 0.02pp on
common dates). FRED is not the nightly source: it lags a day, needs NaN-day
handling, and would add a second fetch step for no depth gain.

---

## 2. Replay — spread = 3-month yield − 10-year yield, in percentage points

Inversion = spread > 0 on a day. Raw runs of spread > 0: **67 episodes**
(yfinance) / 68 (FRED) — mostly 1-day flickers around zero. The honest unit is
the **merged episode: maximal run of inversion days with gaps of ≤ 10 trading
days bridged** (same episode concept as the Top Gauge research; the 10-day
bridge is a stated definition choice, not a market fact). That gives
**24 merged episodes, 1962 → 2026; 2,038 inversion days of 16,211 (12.6%)**.

### All merged episodes (yfinance; FRED agrees on every episode to within days)

| Episode start | Episode end | Span (trading days) | Inverted days | Max spread |
|---|---|---|---|---|
| 1966-01-12 | 1966-01-19 | 6 | 6 | +0.05pp (Jan 12) |
| 1966-09-08 | 1967-02-07 | 103 | 98 | +0.42pp (Oct 18, 1966) |
| 1968-12-19 | 1969-02-07 | 35 | 30 | +0.16pp (Jan 24, 1969) |
| 1969-04-11 | 1969-04-23 | 9 | 9 | +0.12pp (Apr 15) |
| 1969-06-10 | 1969-09-15 | 67 | 57 | +0.45pp (Jul 23) |
| 1969-10-20 | 1970-02-09 | 76 | 63 | +0.34pp (Dec 9, 1969) |
| 1973-06-01 | 1974-09-16 | 322 | 296 | +1.87pp (Sep 10, 1973) |
| 1974-10-28 | 1974-11-04 | 6 | 5 | +0.26pp (Oct 28) |
| 1978-11-01 | 1980-04-29 | 370 | 347 | +2.98pp (Mar 12, 1980) |
| 1980-10-27 | 1981-03-17 | 95 | 95 | +3.73pp (Dec 10, 1980) |
| 1981-04-06 | 1981-09-08 | 108 | 101 | +2.95pp (May 21, 1981) |
| 1982-02-16 | 1982-02-16 | 1 | 1 | +0.04pp |
| 1989-05-31 | 1989-06-12 | 9 | 3 | +0.07pp (Jun 9, 1989) |
| 1989-07-21 | 1989-07-25 | 3 | 3 | +0.05pp (Jul 21) |
| 2000-07-27 | 2001-01-18 | 121 | 117 | +0.76pp (Jan 2, 2001) |
| 2006-08-01 | 2007-05-14 | 196 | 191 | +0.48pp (Feb 27, 2007) |
| 2007-07-31 | 2007-08-07 | 6 | 2 | +0.04pp (Aug 7) |
| 2019-03-27 | 2019-03-27 | 1 | 1 | +0.00pp |
| 2019-05-23 | 2019-10-09 | 97 | 81 | +0.47pp (Aug 28, 2019) |
| 2020-02-20 | 2020-03-02 | 8 | 8 | +0.17pp (Feb 26, 2020) |
| 2022-11-10 | 2024-12-10 | 523 | 517 | +1.70pp (May 4, 2023) |
| 2025-03-03 | 2025-03-03 | 1 | 1 | +0.01pp |
| 2025-04-01 | 2025-04-04 | 4 | 4 | +0.17pp (Apr 4, 2025) |
| 2025-04-29 | 2025-04-30 | 2 | 2 | +0.02pp (Apr 29) |

### Known cases — inversion start → recession start (NBER dates)

| Recession start | Main inversion episode | Lag from episode start | Last inversion day before recession |
|---|---|---|---|
| Dec 1969 | Jun 10 – Sep 15, 1969 (67d, max +0.45pp); inversions intermittent Dec 1968 – Feb 1970 | 5.7 months | Nov 28, 1969 |
| Nov 1973 | Jun 1, 1973 – Sep 16, 1974 (322d, max +1.87pp); inversion ongoing at recession start | 5.0 months | Oct 31, 1973 |
| Jan 1980 | Nov 1, 1978 – Apr 29, 1980 (370d, max +2.98pp); ongoing at recession start | 14.0 months | Dec 31, 1979 |
| Jul 1981 | Oct 27, 1980 – Mar 17, 1981 (95d, max +3.73pp); inversion ongoing at recession start — double-dip: the same inversion cluster covers the 1980 and 1981 recessions | 8.1 months | Jun 30, 1981 |
| Jul 1990 | May 31 – Jun 12, 1989 (9d span, **only 3 inverted days, max +0.07pp**) + Jul 21–25 flicker | 13.0 months | Jul 25, 1989 |
| Mar 2001 | Jul 27, 2000 – Jan 18, 2001 (121d, max +0.76pp) | 7.1 months | Jan 18, 2001 |
| Dec 2007 | Aug 1, 2006 – May 14, 2007 (196d, max +0.48pp) | 16.0 months | Aug 7, 2007 |
| Feb 2020 | May 23 – Oct 9, 2019 (97d, max +0.47pp on **Aug 28, 2019**) | 8.3 months | Oct 9, 2019 |

**Hit record: 8 of 8 NBER recessions since 1969 were preceded by a 3M–10Y
inversion.** Lag from the start of the main inversion episode to the recession
start: **5–16 months** (5.0–16.0 across the eight). The lag is wide and the
sample is eight — report the range, not a point estimate.

### The three cases the user named

- **2022–2023 (in fact 2022–2024):** first inversion day **Nov 10, 2022**
  (both sources agree; the spread hovered −0.01 to −0.14pp in late Oct, so the
  commonly cited "October 2022" start is days off). Merged episode
  Nov 10, 2022 → Dec 10, 2024: **523 trading days span, 517 inverted days,
  max +1.70pp on May 4, 2023** (FRED +1.73pp). It is the longest inversion in
  the 64-year sample — and, so far, the biggest miss (see false positives).
- **Aug 2019:** part of the May 23 – Oct 9, 2019 episode (97d span, 81 inverted
  days, max +0.47pp on Aug 28, 2019). Recession Feb 2020, lag 8.3 months from
  the episode start, ~5 months from the deepest day. (A 1-day flicker on
  Mar 27, 2019 printed +0.00pp — essentially zero, not a real inversion.)
- **2006–2007:** Aug 1, 2006 – May 14, 2007 (196d span, 191 inverted days,
  max +0.48pp Feb 27, 2007). Recession Dec 2007, lag 16.0 months from the
  episode start, 6.6 months from the episode end. Note the depth: under half a
  point at its deepest — the 2006 inversion was long but shallow.

### False positives — stated plainly

Scored mechanically as "no NBER recession starting within 24 months of the
episode start":

- **1966 — the famous miss, confirmed.** Two episodes: Jan 12–19, 1966 (6d,
  +0.05pp) and Sep 8, 1966 – Feb 7, 1967 (103d, max +0.42pp). No recession
  followed; the next recession began Dec 1969, ~3 years later, and it had its
  own preceding inversions. A 24-month rule calls both episodes false positives.
- **2022–2024 — the biggest miss in the sample.** No recession began within 24
  months of the episode start (window closed Nov 10, 2024), and none has been
  declared as of Nov 20, 2026. The "24 months from episode end" window closes
  Dec 10, 2026 — still technically open by 20 days at the latest reading, but
  a recession starting in that window is not a live possibility in any
  practical sense, and NBER dates recessions with a lag of many months anyway.
  The longest, deepest inversion on record has (so far) produced no recession.
- **Flickers during recessions (mechanical FPs, not fresh signals):**
  Oct 28 – Nov 4, 1974 (+0.26pp, during the 1973–75 recession), Feb 16, 1982
  (1 day, +0.04pp, during the 1981–82 recession), Feb 20 – Mar 2, 2020
  (+0.17pp, during the Feb–Apr 2020 recession — the inversion started after
  the recession had begun). These are coincident flickers, not lead signals.
- **2025 flickers — UNRESOLVED, not false positives.** Mar 3 (+0.01pp),
  Apr 1–4 (+0.17pp max, tariff-crash week), Apr 29–30 (+0.02pp): 7 inversion
  days, all under +0.2pp. Their 24-month windows run to Mar–Apr 2027; they
  cannot be scored yet.
- **1995 and 1998: NO inversion in the 3M–10Y series at all.** 1995 max spread
  −0.31pp; 1998 max −0.02pp (Sep 22, 1998; one day within 0.05pp of zero).
  FRED confirms (−0.32pp / −0.04pp). The oft-cited 1998 "inversion" belongs
  to other spreads (e.g. 2Y–10Y), not 3M–10Y — do not list 1998 as a 3M–10Y
  false positive.

### Two more honest notes from the replay

- **The 1990 inversion was marginal.** Before the Jul 1990 recession the 3M–10Y
  spread inverted on only 3 days in the main run (May 31, Jun 9, Jun 12, 1989),
  max +0.07pp, plus a 3-day flicker in July. A gauge built on this spread would
  have barely fired. The 1990 recession is a hit, but a thin one.
- **The spread flickers around zero.** 1969 inversions came in six separate
  runs over 14 months; the raw count (67 episodes) is mostly flicker noise,
  which is why the merged-episode view (gap ≤ 10 trading days) is the right
  presentation. The 10-day bridge is a definition choice — state it on the page.

---

## 3. Current state as of Nov 20, 2026 (yfinance; FRED Nov 19 agrees)

- Latest spread: **−0.79pp** (^IRX 4.122 − ^TNX 4.912). **Not inverted now.**
  One year ago (Nov 20, 2025): −0.33pp. FRED Nov 19: −0.88pp.
- Last inversion day: **Apr 30, 2025** (spread +0.01pp) — **18.7 months ago**.
- Inversion days in the trailing 24 months (from Nov 20, 2024): **20**
  (13 from the Nov 19 – Dec 10, 2024 tail of the 2022 episode + 7 flicker
  days in Mar–Apr 2025). FRED: 21 days.
- **Answer under the user's 24-month rule: YES — an inversion occurred within
  the preceding 24 months.** Status: **INVERTED WITHIN 24 MONTHS** (not
  INVERTED NOW).
- Boundary dates to show on the page: the sustained 2022 episode's end
  (Dec 10, 2024) exits the 24-month window on Dec 10, 2026; the most recent
  inversion day (Apr 30, 2025) exits on Apr 30, 2027. Absent a new inversion,
  the gauge stays INVERTED WITHIN 24 MONTHS until Apr 30, 2027, then flips to
  NO INVERSION IN 24 MONTHS.

---

## 4. Plan — exact definitions for the build

### Definitions (do not alter the user's rule; the rest is the build spec)

- **Series:** ^IRX (13-week Treasury bill yield) and ^TNX (10-year Treasury
  note yield), unadjusted yfinance closes — the dashboard's standard price
  source. FRED DTB3/DGS10 is the fallback/verification source only.
- **Spread:** `spread = ^IRX close − ^TNX close`, in percentage points.
  Computed daily from stored closes at export time.
- **Inversion day:** spread > 0 (strictly; a print of exactly 0.00 is not an
  inversion — the Mar 27, 2019 flicker at +0.00pp rounds to zero and must not
  count; use a 1e-9 epsilon the same way the Hindenburg build did for 2.2%).
- **Episode:** maximal run of inversion days with gaps of ≤ 10 trading days
  bridged. Report start, end, span in trading days, inverted-day count, max
  spread and its date. (24 episodes in 1962–2026.)
- **24-month lookback:** trailing 24 **calendar** months from the latest stored
  date. Any inversion day in that window counts.
- **Status vocabulary (proposed, exact labels):**
  - `INVERTED NOW` — spread > 0 on the latest stored date.
  - `INVERTED WITHIN 24 MONTHS` — spread ≤ 0 today, but ≥ 1 inversion day in
    the trailing 24 calendar months. Show the most recent inversion date and
    the months since it.
  - `NO INVERSION IN 24 MONTHS` — no inversion day in the trailing 24 months.
  - `NO DATA` — fewer than 1 stored day (empty input returns Nones, never raises).
- **Display fields:** latest ^IRX / ^TNX / spread; status; most recent inversion
  date + months since; inversion days in the 24-month window; deepest spread
  in the window; the merged-episode history table (all 24 episodes); a chart of
  the daily spread over the trailing 10 years (~2,500 points) with the zero line.

### Storage

**Prices table, tickers `^IRX` and `^TNX`** — the same pattern as `^NYA`
(Hindenburg build): extend the run_stage2 yfinance pull, store source =
'yfinance', one row per trading day. Reasons: the nightly pull already exists;
the spread is computed from stored closes at export time, so the replay is
reproducible; and the standing rule (never upsert a code that already exists in
observations from a second source) is not triggered — yields are new tickers,
not observation codes. Do **not** put yields in observations. The FRED series
are not stored nightly (verification path only, in tests).

### Export block shape (proposed)

`yield_curve` block in static_data.json:
`{latest{date, irx, tnx, spread, inverted, last_inversion_date,
months_since_last_inversion, inversion_days_in_window, max_spread_in_window,
status}, episodes[{start, end, span_days, inverted_days, max_spread,
max_spread_date}], recent[{date, spread}]}` — `recent` = trailing 10 years of
daily spreads for the chart. Strict-JSON-safe via the existing `_sanitize()`.

### Placement

**Overview, its own section directly below the Hindenburg Omen section and
before ESBD** — the third gauge in the conditions cluster (Top Gauge →
Hindenburg → Yield Curve). Justification: it is the same "conditions
deteriorating" family as Hindenburg, but a macro/credit lens rather than a
breadth lens; it belongs with the other top/conditions gauges, not with the
breadth tables or the sentiment cards. No band_status entry (it is not a
workbook band), no chart in the Streamlit app beyond the spread chart in the
section itself.

### Nightly refresh

- **run_stage2 step 2** (yfinance pull) gains ^IRX and ^TNX — no new cron step.
  On a failed pull: store nothing new; the gauge shows the last stored date
  with its date (never carry a yield forward, never invent a bar) — same rule
  as the other gauges. The status is computed from stored data, so a missed
  night only ages the latest date.
- **FRED fallback (documented, not wired):** if the yfinance pull fails for
  these tickers, a small script (same shape as `scripts/update_vix_history.py`)
  can fetch the two FRED CSVs and upsert into the prices table with
  source='fred', dropping NaN days. Not built in v1; the gauge degrades to the
  last stored date instead.
- No new live-browser read. No new registry entry (computed from stored prices).

### Implementation sketch (for the plan, not built here)

`calcs.py`: pure functions — `yield_spread(irx, tnx)`,
`yield_curve_episodes(spread_series, gap=10)`,
`yield_curve_status(spread_series, lookback_months=24)`; constants
`YIELD_CURVE_GAP_DAYS = 10`, `YIELD_CURVE_LOOKBACK_MONTHS = 24`.
`dashboard_data.py`: `_yield_curve_rows()` (single replay path),
`yield_curve_history()`, `yield_curve_latest()` — full replay from stored
data, no state file. `build_static.py`: `yield_curve` block + meta note.
`app.py`: "Yield Curve (3M–10Y)" Overview section below Hindenburg, before
ESBD. `docs/STATIC_BUILD_SPEC.md`: verbatim-embedding rule for the block.
`scripts/smoke_test_app.py`: "Yield Curve" needle.

### Tests (per the durability pattern)

- Pinned settled episodes (sliced, exact): 2022 episode start Nov 10, 2022 /
  max +1.70pp May 4, 2023 / end Dec 10, 2024; 2019 max +0.47pp Aug 28, 2019;
  2006 episode Aug 1, 2006 → May 14, 2007; 1966-09 episode Sep 8, 1966 →
  Feb 7, 1967; last inversion day Apr 30, 2025; 20 inversion days in the
  trailing 24 months as of Nov 20, 2026.
- Derived-latest checks: status INVERTED WITHIN 24 MONTHS, spread −0.79pp,
  last inversion Apr 30, 2025, months since ~18.7 — recomputed from the stored
  series at test time, not hardcoded as a calendar date.
- Episode-merge tests: synthetic gaps of 10 vs 11 trading days (bridge / no
  bridge); the +0.00pp flicker does not count as an inversion day.
- 24-month window boundary tests: synthetic inversion day exactly 24 months
  ago (in) vs 24 months + 1 day ago (out).
- FRED cross-check test: recompute the spread from the FRED CSVs in-memory,
  assert mean |diff| < 0.02pp vs the yfinance spread on common dates (the
  2008-09-29 0.53pp day is excluded or bounded separately).
- No-rows case: empty prices input returns status NO DATA, never raises.
- `test_observations_shape` unchanged (no new registry entry; yields live in
  the prices table).

---

## 5. Caveats (state these on the page and in the plan, do not soften them)

1. **A conditions gauge, not a timing signal.** The lag from inversion start
   to recession was 5–16 months across eight recessions, and the inversion
   says nothing about the depth or timing of a downturn.
2. **8 of 8 recessions were preceded by an inversion — and so were two
   non-recessions.** 1966 (no recession for ~3 years) and 2022–2024 (the
   longest, deepest inversion on record, no recession so far) are real false
   positives under the user's 24-month rule. The record is strong, not perfect.
3. **The 1990 inversion was marginal** (+0.07pp max, 3 inverted days). The
   gauge would have barely fired before that recession.
4. **1995 and 1998 had no 3M–10Y inversion.** Do not cite them as false
   positives for this spread; they belong to other curve measures.
5. **The 24-month rule is the user's definition**, not a statistically
   optimised window. A different window would score the 2022 episode
   differently (24 months from its end closes Dec 10, 2026).
6. **NBER recession dates are declared with a lag** of many months, so the
   "no recession yet" verdict on the 2022 episode is provisional in the strict
   sense — but no recession has begun as of Nov 20, 2026, and the start-based
   24-month window has already closed.
7. **Holiday prints are stale by construction** (Yahoo carries a value on bond
   holidays; FRED leaves the day blank). The build stores the published value
   and dates the latest reading honestly.

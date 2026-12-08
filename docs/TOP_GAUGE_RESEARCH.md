# Top Gauge — evidence-first selection (research only, no build)

Date: 2026-11-22. Read-only replay over stored Market Monitor history.
DB opened read-only (`mode=ro`); yfinance SPY/QQQ price+volume pulled in-memory only
(the `prices` table stores closes, not volume). Nothing was written to the DB or the code.

## Method and definitions

- **Sessions:** 495 trading days, 2024-12-02 → 2026-11-20 (dates with a stored
  yfinance SPY close). Breadth observations cover 2024-12-16 → 2026-11-20 (486 days).
- **New 99-day closing high:** close strictly above the highest close of the prior
  99 trading sessions. Needs 99 prior sessions, so the first testable day in-sample
  is ~2025-04-28. (The Feb 2025 price leg was resolved separately with extended
  yfinance history — see §4.)
- **Hit:** a rule fires at least once in the 10 trading days ending on the event peak,
  peak day included.
- **False positive (FP):** a fire *episode* (run of consecutive fire days) whose
  start date has ≥20 forward sessions and whose index falls less than 5% (min close
  over the next 20 sessions vs the fire-date close). Episodes starting <20 sessions
  before 2026-11-20 are "unresolved", not FPs.
- **Known events** (from stored yfinance closes):
  - Feb 19, 2025 top: SPY $612.93, QQQ $539.52 — then −19.0% to the Apr 8 trough
    (SPY $496.48). Tariff crash window Mar 31–Apr 9, 2025. The Feb 2025 top and the
    tariff-crash peak are the same date, so they are one event for hit-testing.
  - Oct 6, 2026 peak: SPY $779.09, QQQ $759.66 — then SPY −11.5% / QQQ −19.9% by
    Nov 20. QQQ's last 99-day high before Nov 20 is Oct 6.
  - Nov 16–20, 2026 acute decline: last local high before it SPY Oct 9, 2026
    ($778.57); QQQ Oct 7, 2026 ($757.73).
  - **Fifth event found in the data (not in the original list):** Oct 28 → Nov 20,
    2025 pullback — SPY $687.06 → $652.53 = −5.03%; QQQ $632.92 → $585.67 = −7.47%.
    Three rules fired just before it; it is scored separately below.
- **Base rate:** of 64 SPY new-99-day-high days, only 2 were followed by a >5% fall
  within 20 sessions; of 58 QQQ new-high days, 13 were. New highs usually keep working.

## Results

### 1. Distribution days (IBD-style: down day on higher volume; count in rolling 25 sessions)

| Rule | Fire days | Episodes | Hits (4 named events) | FP episodes (20d) |
|---|---|---|---|---|
| SPY count ≥ 4 | 457 / 495 | 3 | 4/4 | 3 |
| SPY count ≥ 5 | 435 | 9 | 4/4 | 8 |
| QQQ count ≥ 4 | 459 | 5 | 4/4 | 4 |
| QQQ count ≥ 5 | 444 | 5 | 4/4 | 4 |
| SPY count ≥ 6 (exploratory) | 384 | 12 | 3/4 | 10 |
| SPY count ≥ 9 (exploratory) | 121 | 20 | 2/4 | 13 |
| QQQ count ≥ 9 (exploratory) | 78 | 20 | 1/4 | 15 |

**Verdict: fails at every threshold 4–9.** The count is ≥4 on 92% of all days
(SPY max count 11, count distribution peaks at 7–8). Hitting all four event windows
is meaningless when the rule is on nearly every day, and it stays on through the
whole 2025–2026 uptrend. The count was 4 (SPY) / 5 (QQQ) at the Feb 19, 2025 peak
and 9 / 4 at the Oct 6, 2026 peak — no level separates tops from uptrends. It
measures churn, not tops. (Higher thresholds were tested after seeing 4/5 — they
do not rescue it; QQQ ≥9 even misses Oct 6, when the count was only 4.)

### 2. $USHL divergence — index new 99-day high while $USHL < 0 (variant A) or below its reading at the prior index high (variant B)

| Rule | Fire days | Episodes | Hits | FP episodes (20d) |
|---|---|---|---|---|
| **2A SPY new high & $USHL < 0** | **1** | **1 (Oct 6, 2026)** | **Oct 6 (peak day)** | **1\*** |
| **2A QQQ new high & $USHL < 0** | **4** | **2 (Sep 22; Oct 2–6, 2026)** | **Oct 6, lead to 10 sessions** | **0** |
| 2B SPY below prior-high reading | 30 | 27 | Oct 6 only | 26 |
| 2B QQQ below prior-high reading | 27 | 21 | Oct 6 only | 16 |

\* SPY 2A's single fire (Oct 6) counts as an FP only under the 20-session rule:
SPY's min close in the 20 sessions after Oct 6 was $752.10 (Nov 2) = −3.46%.
The decline was slow-then-acute: −11.46% by Nov 20 (33 sessions). QQQ's fires are
confirmed under the 20-session rule: Sep 22 close $747.46 → min $709.80 (Oct 16)
= −5.04%; Oct 2 $749.58 → $690.49 (Oct 30) = −7.88%; Oct 6 $759.66 → $681.09
(Nov 2) = −10.34%.

$USHL values on the QQQ fires: Sep 22 −150, Oct 2 −266, Oct 5 −393, Oct 6 −107.
On SPY's fire (Oct 6): −107. The median $USHL on a new-99-day-high day is +358
(SPY) / +296 (QQQ); $USHL is negative on only 1 of 64 SPY new-high days (1.6%)
and 4 of 58 QQQ new-high days (6.9%). In 2025 it was never negative on a SPY
new-high day (range +53 to +673).

**Verdict: 2A is the best single rule in the sample — and the only one with zero
false positives (QQQ version).** Variant B fails: "lower than at the prior high"
fires on ~half of all new highs (breadth meanders down as rallies age), 16–26 FPs.
The level (< 0) is what matters, not the lower-high comparison.

### 3. % above 50-day MA divergence — index new 99-day high while the breadth % is below 50 (variant A) or below its reading at the prior index high (variant B)

| Rule | Fire days | Episodes | Hits | FP episodes (20d) |
|---|---|---|---|---|
| **3A SPY new high & $SPXA50R < 50** | **6** | **4** | **Oct 6 + Oct 2025 pullback** | **3\*** |
| 3A QQQ new high & $NAA200R < 50 | 55 | 25 | Oct 6 only | 20 |
| 3B SPY below prior-high reading | 34 | 27 | Oct 6 only | 26 |
| 3B QQQ below prior-high reading | 27 | 21 | Oct 6 only | 17 |

\* SPY 3A's 4 episodes: Oct 28–29, 2025 (hit on the Oct 2025 pullback: SPY −5.03%
in 20 sessions); May 11 and May 13–14, 2026 (clean FPs, forward drawdowns −0.8%
and −2.3%); Oct 6, 2026 (peak day; FP only under the 20-session rule, −3.46%,
−11.46% in 33 sessions). $SPXA50R was 30.8 at the Oct 6 peak vs 59.8 at the
Feb 19, 2025 peak.

**Verdict: 3A-SPY is the runner-up — genuinely selective (6 days in 495) and it
caught both the Oct 2026 top and the Oct 2025 pullback.** Its QQQ twin is useless:
$NAA200R's whole stored range is 12.95–51.13, so "< 50" is true on nearly every
new high (55 days, 20 FPs). Variant B fails the same way as 2B (26/17 FPs).

### 4. Sentiment extremes — NAAIM ≥ 100 (also ≥ 90) and/or Fear & Greed ≥ 75 while the index is within 2% of its 99-day high

| Rule | Fire days | Episodes | Hits (4 named events) | FP episodes |
|---|---|---|---|---|
| SPY NAAIM ≥ 100 | 14 | 4 | 0/4 | 4 |
| SPY NAAIM ≥ 90 | 99 | 18 | 0/4 | 18 |
| SPY Fear & Greed ≥ 75 | 10 | 4 | 0/4 | 4 |
| SPY NAAIM ≥ 90 or F&G ≥ 75 | 106 | 20 | 0/4 | 20 |
| QQQ NAAIM ≥ 100 | 5 | 3 | 0/4 named | 1 |
| QQQ NAAIM ≥ 90 or F&G ≥ 75 | 73 | 20 | 0/4 | 14 |

**Verdict: fails as top signals.** They never fired before any named top. At the
Feb 19, 2025 peak NAAIM was 75.62 and Fear & Greed 48; at the Oct 6, 2026 peak
Fear & Greed was 47 and NAAIM had **no reading that day** (NaN — weekly value
missing in the sheet Oct 2–6, 2026). Sentiment fires in strong uptrends
(Jul 2025, Dec 2025, Aug–Sep 2026). One partial credit: QQQ NAAIM ≥ 100 fired
Oct 30–Nov 5, 2025, just before the Oct 2025 pullback (QQQ −7.47%), but with
4–8 FP episodes each, the family is noise as a top call. Tops in this sample
arrived with sentiment merely middling.

### 5. The user's example — QQQ fresh 99-day high in the last 0–4 trading days AND 9-day WMA of $NAHL < 0

**Cannot be backtested — $NAHL history is 12 closes (Nov 5–20, 2026).** What it
shows for Nov 2026: WMA9($NAHL) was negative on all four computable days
(Nov 17 −412.53, Nov 18 −455.53, Nov 19 −531.31, Nov 20 −690.84), but QQQ made
no new 99-day high in November (last one Oct 6), so the rule never fired. That is
correct behaviour — the top had already passed — but it is not evidence for or
against the rule. The $USHL version (candidate 2A) is the testable proxy for the
same idea until $NAHL history accumulates, and it fired Sep 22 – Oct 6, 2026.

### 6. Hindenburg Omen

Not replayed: WSJ diary highs/lows/issues exist only from Nov 16, 2026 (5 days).
No backtest is possible until that history builds.

### Composite (BCC-style, same-day sum: breadth bit + distribution bit [count ≥ 4] + sentiment bit [NAAIM ≥ 90 or F&G ≥ 75 near high])

| Composite | Fire days | Episodes | Hits | FP episodes |
|---|---|---|---|---|
| Score ≥ 2, breadth = 2A ($USHL) | 107 | 21 | Oct 6 only | 21 |
| Score ≥ 3, breadth = 2A ($USHL) | 0 | 0 | none | 0 |
| Score ≥ 2, breadth = 3A ($SPXA50R) | 108 | 21 | Oct 6 only | 21 |
| Score ≥ 3, breadth = 3A ($SPXA50R) | 4 | 3 | 0/4 named (caught Oct 2025 pullback) | 2 |

**Verdict: the composite does NOT beat the best single leg.** Score ≥ 2 inherits
the distribution bit (on 92% of days) and the sentiment bit (fires in uptrends),
so it has 21 FP episodes against 2A-QQQ's 0. Score ≥ 3 never fires with the $USHL
leg and misses Oct 6 with the $SPXA50R leg. The composite dilutes the one good
leg with two bad ones.

## The Feb 2025 top — what the extended-history check shows

The in-sample 99-day lookback cannot test the price leg before ~Apr 28, 2025, so
the Feb 2025 "misses" above are window artefacts, not evidence. Resolved with
extended yfinance history (from 2024-09-01): **Feb 19, 2025 WAS a new 99-day
closing high for both indexes** (SPY $612.93 vs prior-99 max $611.49 on Feb 18;
QQQ $539.52 vs $539.37 on Feb 18). The breadth legs at that peak were healthy:
$USHL **+64**, $SPXA50R **59.8**, NAAIM 75.62, Fear & Greed 48
($NAA200R 44.46 was below 50, but that variant fires constantly — see §3).
So candidate 2A would **not** have fired at Feb 19, and neither would 3A-SPY.
The Feb 2025 top was a policy-shock top, not a breadth-narrowing top — breadth
divergence rules miss shock tops by design. No rule in this set catches it;
that is a stated limitation, not a fixable miss.

## What the gauge says today (Nov 20, 2026)

Silent — correctly. No new 99-day high for either index since Oct 6; $USHL −1822;
$SPXA50R 49.6 (Nov 19, latest). The last 2A fires were Oct 2–6 (QQQ) / Oct 6 (SPY).
A top gauge goes quiet after the top; it is not a decline tracker.

## Recommendation — the single most effective approach

**Build candidate 2A as the "Top Gauge": QQQ new 99-day closing high AND $USHL < 0
on the same day, with the SPY version as a confirming leg in the same section.
Do not build a composite score.**

Evidence: QQQ 2A — 4 fire days in 495 sessions, 2 episodes, 0 false positives
(20-session rule), hit the Oct 6, 2026 top with up to 10 sessions of lead
(Sep 22 fire: QQQ −5.04% in 20 sessions, −13.43% in 33; Oct 2 fire: −7.88% in 20;
Oct 6 fire: −10.34% in 20, −19.90% in 33). The condition is rare by construction:
$USHL is negative on only 4 of 58 QQQ new-high days. SPY 2A fired once, on the
peak day itself (Oct 6, $USHL −107), and SPY's slower decline (−3.46% in 20
sessions, −11.46% in 33) is why the QQQ leg leads. Runner-up 3A-SPY
($SPXA50R < 50) is worth showing as a secondary readout in the same section
(6 days, caught Oct 6 and the Oct 2025 pullback, 2 clean FPs).

Exact rule definitions for the plan:

- **Price leg (QQQ, primary):** QQQ close strictly above the highest QQQ close of
  the prior 99 trading sessions (unadjusted yfinance closes, the dashboard's
  standard price source).
- **Breadth leg:** $USHL < 0 on the same day, from the stored observation. If no
  $USHL reading exists that day, the leg is false — never carried forward.
- **Fire:** both legs true on the same day. Display each fire with date, QQQ close,
  $USHL value, and the forward 20-session drawdown once known. Keep a full history
  table (all fires, currently: Sep 22, Oct 2, Oct 5, Oct 6, 2026) and the current
  state (firing / silent + days since last fire).
- **Confirming leg (SPY, same section, no score):** SPY new 99-day closing high
  AND $USHL < 0 on the same day. Fired once: Oct 6, 2026 ($779.09, $USHL −107).
- **Secondary readout (same section, no score):** SPY new 99-day closing high AND
  $SPXA50R < 50. Fires: Oct 28, 2025 ($SPXA50R 47.8) and Oct 29, 2025 (41.8);
  May 11, 2026 (49.0) and May 13–14, 2026 (45.6, 47.0) — both FPs; Oct 6, 2026
  ($SPXA50R 30.8).
- **Not built:** distribution-day counts (fail at thresholds 4–9), sentiment
  extremes (never fired before a named top), "below prior-high reading" variants
  (16–26 FPs each), the 3-bit composite (21 FPs at ≥ 2; misses Oct 6 at ≥ 3),
  the user's $NAHL example as a live rule (untestable until $NAHL history grows;
  revisit the same way once ~3 months of $NAHL closes exist), Hindenburg Omen
  (no diary history yet).

## Caveats (state these in the plan, do not soften them)

1. **One top in the testable window.** "0 false positives" rests on a single major
   top (Oct 6, 2026) plus one −5% pullback (Oct 2025). The evidence is the rarity
   of the condition (5 fire days in 495), not a large sample of tops. Do not present
   it as a proven edge.
2. **Shock tops are missed by design.** Feb 2025 (breadth healthy: $USHL +64)
   would not have fired. A top gauge catches narrowing tops, not exogenous shocks.
3. **The 20-session FP window understates slow declines for SPY.** Oct 6: −3.46%
   in 20 sessions but −11.46% in 33. QQQ's declines were faster (−10.34% in 20).
   The forward window is a scoring choice, not a market fact.
4. **$USHL is NYSE + Nasdaq combined**, not Nasdaq-only. The gauge is "QQQ highs
   vs broad-market net new highs". The Nasdaq-only version is the user's $NAHL
   example (candidate 5) — untestable until its history grows.
5. **Thresholds 6–9 for distribution days were tested after seeing 4/5** — reported
   as exploratory, not as the pre-registered test.

"""Pure calculation functions — no I/O, no data-source knowledge.

Workbook formulas reproduced exactly:
- pct_change: Price(n)/Price(n-1) - 1  (cols R/AH/AO/AS)
- SMA: simple mean of the last N closes (Moving Averages sheet, via
  GOOGLEFINANCE QUERY Avg — see note in sma() about window semantics)
- EMA: EMA(t) = (Price(t) - EMA(t-1)) * k + EMA(t-1), k = 2/(N+1)
  (EMA Calcs sheet; EMA Calc Base sheet). Seed policy is the Stage 2 fix:
  seed each EMA with the SMA of the oldest `seed_window` closes instead
  of the workbook's broken seed (which evaluated to blank/0 — see
  STAGE1_FINDINGS.md section 5).
- Band classification from config/bands.yaml.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


def pct_change(prices: pd.Series) -> pd.Series:
    """Price(n)/Price(n-1) - 1, first value NaN. Workbook cols R/AH/AO/AS."""
    return prices / prices.shift(1) - 1


def sma(prices: pd.Series, period: int) -> pd.Series:
    """Textbook trailing simple moving average of the last `period` closes.

    NOTE: this is NOT what the workbook's Moving Averages sheet computes
    (see sma_workbook). It is kept for comparison/diagnostics only.
    """
    return prices.rolling(window=period, min_periods=period).mean()


def sma_workbook_series(prices: pd.Series, period: int) -> pd.Series:
    """Calendar-window SMA series: for each date d, the mean of closes in
    [d - period days, d]. This is the day-by-day generalisation of the
    workbook's Moving Averages formula (see sma_workbook); it slides only
    when new closes arrive, exactly as TODAY() does in the sheet.
    """
    out = pd.Series(index=prices.index, dtype=float)
    vals = prices.to_numpy(dtype=float)
    idx = prices.index
    for i, d in enumerate(idx):
        lo = d - pd.Timedelta(days=period)
        mask = np.asarray((idx >= lo) & (idx <= d))
        window = vals[mask]
        window = window[~np.isnan(window)]
        out.iloc[i] = float(np.mean(window)) if len(window) else np.nan
    return out


def sma_workbook(prices: pd.Series, asof: pd.Timestamp, period: int) -> float:
    """The workbook's SMA: mean of closes in the CALENDAR window
    [asof - period days, asof].

    Workbook formula (Moving Averages C:E):
      Round(QUERY(GOOGLEFINANCE(ticker,"price",TODAY()-N,N,"Daily"),
            "Select Avg(Col2)..."),2)
    GOOGLEFINANCE with (start=TODAY()-N, num_days=N) returns daily bars
    over the calendar span [TODAY()-N, TODAY()], so the average covers
    ~N*5/7 trading bars, not N: N=50 -> 36 bars, N=20 -> 15 bars,
    N=10 -> 7 bars (as of 2026-11-15). Validated exactly (max error $0.005
    across all 9 cached SMA values, all 3 tickers) — see tests.
    `prices` is a DatetimeIndex series of closes; `asof` is the workbook's
    TODAY() at export (2026-11-15 for this file).
    """
    window = prices[(prices.index >= asof - pd.Timedelta(days=period))
                    & (prices.index <= asof)]
    if window.empty:
        return float("nan")
    return float(window.mean())


def ema_multiplier(period: int) -> float:
    """k = 2/(N+1). EMA Calc Base sheet: 8->0.2222, 20->0.09524, 50->0.03922."""
    return 2.0 / (period + 1)


def ema(prices: pd.Series, period: int, seed_window: int | None = None) -> pd.Series:
    """Wilder-style EMA with an SMA seed (the Stage 2 fix).

    `prices` must be in chronological order (oldest first). The EMA is
    seeded with the SMA of the first `seed_window` closes (default =
    `period`), placed at the end of the seed window, then recursed forward
    with EMA(t) = (P(t) - EMA(t-1)) * k + EMA(t-1). Values before the seed
    point are NaN. This replaces the workbook behaviour where the seed
    evaluated to blank (AVERAGE over a range containing #N/A) and the
    20/8-EMA columns had no seed at all, i.e. an effective seed of 0.
    """
    if seed_window is None:
        seed_window = period
    k = ema_multiplier(period)
    vals = prices.to_numpy(dtype=float)
    out = np.full(len(vals), np.nan)
    if len(vals) < seed_window:
        return pd.Series(out, index=prices.index)
    seed_idx = seed_window - 1
    # Seed window must be free of NaN; if not, use the first clean window.
    window = vals[:seed_window]
    if np.isnan(window).any():
        # Find first index where a full clean window ends.
        good = ~np.isnan(vals)
        seed_idx = None
        for i in range(seed_window - 1, len(vals)):
            if good[i - seed_window + 1: i + 1].all():
                seed_idx = i
                break
        if seed_idx is None:
            return pd.Series(out, index=prices.index)
        window = vals[seed_idx - seed_window + 1: seed_idx + 1]
    out[seed_idx] = float(np.mean(window))
    for i in range(seed_idx + 1, len(vals)):
        if math.isnan(vals[i]):
            # Missing close (e.g. a #N/A day in the workbook history):
            # carry the previous EMA forward, do not poison the series.
            out[i] = out[i - 1]
        elif math.isnan(out[i - 1]):
            out[i] = np.nan
        else:
            out[i] = (vals[i] - out[i - 1]) * k + out[i - 1]
    return pd.Series(out, index=prices.index)


def ema_workbook_seed_zero(prices: pd.Series, period: int) -> pd.Series:
    """Reproduction of the workbook's *broken* seed (seed = 0) for diagnosis.

    Only used by tests to demonstrate the defect: with seed 0 at the oldest
    row, early EMA values decay from 0 (e.g. QQQ 50-EMA = 16.98 at the row
    above the seed). Never used for dashboard values.
    """
    k = ema_multiplier(period)
    vals = prices.to_numpy(dtype=float)
    out = np.full(len(vals), np.nan)
    if len(vals) == 0:
        return pd.Series(out, index=prices.index)
    prev = 0.0
    # Workbook recurses backwards in sheet order (newest row references the
    # row below / older). In chronological order that is: EMA(oldest) = 0,
    # then forward recursion. We emulate that here.
    for i, v in enumerate(vals):
        if math.isnan(v):
            out[i] = np.nan
        else:
            prev = (v - prev) * k + prev if i > 0 else 0.0
            out[i] = prev
    return pd.Series(out, index=prices.index)


def wma(values, period: int = 9) -> float | None:
    """Linear weighted moving average of the last `period` values.

    Most recent value gets weight `period`, oldest weight 1; divisor is
    period*(period+1)/2. `values` oldest-first. Returns None when fewer
    than `period` values exist — never a partial-window average (the
    9-day WMA shows "building history" until 9 $NAHL closes exist).
    Unlike an EMA it needs no seed and no convergence period.
    """
    vals = [float(v) for v in list(values)[-period:]]
    if len(vals) < period:
        return None
    weights = list(range(1, period + 1))
    return sum(w * v for w, v in zip(weights, vals)) / sum(weights)


BPNYA_ARM_BELOW = 31.0  # user-specified: arm when the close is below 31
BPNYA_RISE_PCT = 0.06    # user-specified: 6% rise from the low, RELATIVE


def bpnya_signal(closes) -> dict:
    """NYSE Bullish Percent ($BPNYA) reversal signal from daily closes.

    `closes` is an oldest-first sequence of (date, close) pairs (a
    pandas Series works: its index is the date). States:
      neutral — close at/above 31 with no armed low.
      armed   — close went below 31; tracks the running low since then.
      bullish — close reached low * (1 + 6%) after arming. The 6% is a
        RELATIVE rise from the low (the user's rule, corrected
        2026-11-19 — NOT the ChartSchool 6-point / 3-box reading): it
        can fire while the close is still below 31. Stays bullish
        until the close falls below 31 again, which re-arms with a
        fresh low.
    Returns {state, low, trigger, armed_since, triggered_today}.
    `low`/`trigger`/`armed_since` are None while neutral with no
    armed low. `triggered_today` is True only when the trigger fired
    on the latest close.
    """
    pairs = closes.items() if hasattr(closes, "items") else closes
    state = "neutral"
    low = None
    armed_since = None
    triggered_date = None
    last_date = None
    for date, close in pairs:
        last_date = date
        close = float(close)
        if state == "bullish":
            if close < BPNYA_ARM_BELOW:
                state, low, armed_since = "armed", close, date
                triggered_date = None
        elif state == "armed":
            low = min(low, close)
            if close >= low * (1 + BPNYA_RISE_PCT):
                state = "bullish"
                triggered_date = date
        else:  # neutral
            if close < BPNYA_ARM_BELOW:
                state, low, armed_since = "armed", close, date
    trigger = None if low is None else low * (1 + BPNYA_RISE_PCT)
    return {"state": state, "low": low, "trigger": trigger,
            "armed_since": armed_since,
            "triggered_today": (triggered_date is not None
                                and triggered_date == last_date)}


def dvol_pct(up_volume: float, down_volume: float) -> float:
    """Down-volume share of NYSE volume, in percent.

    DVOL% = Down / (Up + Down) * 100, from the NYSE up/down volumes
    published on mcoscillator.com (volumes in 000s; the units cancel).
    Raises ValueError when the total is not positive.
    """
    total = float(up_volume) + float(down_volume)
    if total <= 0:
        raise ValueError(f"up+down volume must be positive, got {total}")
    return float(down_volume) / total * 100


# --- VIX capitulation (user's 20y backtest) ---
# Definitions verified exact against the bundled backtest file
# (data/source/vix_qqq_20year_analysis.csv, 5,011 rows): 10d SMA is
# the rolling 10-day mean of closes; "% change from 21d low" is vs
# the lowest CLOSE of the last 21 trading days (the column name says
# "low" but the file computes it off closes — max error 0.0 over the
# whole file); Ratio is VIX close / VIX3M close.
VIX_EPISODE_GAP = 59  # trading days. Recovered from the user's
# best-day lists: the unique gap that reproduces all six top-10
# episode lists exactly (a calendar-day gap of 85 also reproduces
# them; the trading-day form is used so new peaks are judged the
# same way as the rest of this project).
VIX_SIGNAL_RISE_PCT = 0.10  # close >= 10d SMA * 1.10


def vix_sma10(closes) -> "pd.Series":
    """10-day simple moving average of VIX closes."""
    import pandas as pd

    return pd.Series(closes).rolling(10).mean()


def vix_pct_vs_sma(close: float, sma10: float) -> float:
    """% the close sits above (or below) its 10-day SMA."""
    return (float(close) / float(sma10) - 1) * 100


def vix_pct_vs_21d_low(close: float, low21: float) -> float:
    """% the close sits above the 21-day low (lowest CLOSE, last 21d)."""
    return (float(close) / float(low21) - 1) * 100


def vix_rank_desc(values, value: float) -> int:
    """Rank of `value` among `values`, rank 1 = highest.

    Ties share the rank of the first strictly-greater count + 1, i.e.
    rank = (# values strictly greater than `value`) + 1.
    """
    import pandas as pd

    s = pd.Series(values).dropna()
    return int((s > float(value)).sum()) + 1


def vix_top_episodes(values, gap: int = VIX_EPISODE_GAP, k: int = 10):
    """Best day per separate episode: walk values highest-first and
    keep a day only if no already-kept day is within `gap` trading
    days of it. Returns [(index_label, value), ...] in value order.
    `values` is a pandas Series indexed by date (or any label).
    """
    order = values.dropna().sort_values(ascending=False).index.tolist()
    kept = []
    for label in order:
        pos = values.index.get_loc(label)
        if all(abs(pos - values.index.get_loc(p)) > gap for p, _ in kept):
            kept.append((label, float(values.loc[label])))
        if len(kept) == k:
            break
    return kept


def vix_signal(low: float, close: float, open_: float,
               sma10: float) -> dict:
    """The user's bullish capitulation signal (10d SMA of closes,
    per his 2026-11-20 confirmation). All three must hold:
    1. daily low above the 10d SMA; 2. close >= 10% above the 10d
    SMA; 3. close below the open.
    """
    sma10 = float(sma10)
    cond1 = float(low) > sma10
    cond2 = float(close) >= sma10 * (1 + VIX_SIGNAL_RISE_PCT)
    cond3 = float(close) < float(open_)
    return {"cond_low_above_sma": cond1,
            "cond_close_10pct_above_sma": cond2,
            "cond_close_below_open": cond3,
            "triggered": cond1 and cond2 and cond3}


def classify_band(value: float | None, bands: list[dict]) -> dict | None:
    """Return the first band whose [low, high] (inclusive, null = open) contains value.

    Returns None when the value matches no band (neutral in the workbook).
    """
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    for b in bands:
        low, high = b.get("low"), b.get("high")
        if low is not None and value < low:
            continue
        if high is not None and value > high:
            continue
        return b
    return None


def ma_vs_price(price: float | None, ma: float | None) -> str | None:
    """Moving Averages sheet rule: MA <= price -> green (above MA);
    MA > price -> yellow (below MA). Returns 'above' / 'below' / None."""
    if price is None or ma is None:
        return None
    if isinstance(price, float) and math.isnan(price):
        return None
    if isinstance(ma, float) and math.isnan(ma):
        return None
    return "above" if ma <= price else "below"


# ---------------------------------------------------------------- ESBD
# Extremely Simple Bottom Detector (user-specified, NOT a workbook
# calculation): ESBD = (NYSE new highs - NYSE new lows) / NYSE issues
# traded, as a percentage. Source: WSJ Market Diary
# (https://www.wsj.com/market-data/stocks/marketsdiary).
ESBD_FIXED_MINOR = -16.67  # 1/6 net new lows
ESBD_FIXED_MAJOR = -33.33  # 1/3 net new lows
ESBD_MIN_HISTORY = 30      # statistical version needs >= 30 ESBD days


def esbd_value(highs: float, lows: float, issues: float) -> float:
    """(new highs - new lows) / issues traded, as a percentage."""
    if issues <= 0:
        raise ValueError("issues traded must be > 0")
    if highs < 0 or lows < 0:
        raise ValueError("new highs / new lows must be >= 0")
    return (highs - lows) / issues * 100.0


def classify_esbd_fixed(value: float | None) -> str:
    """Original (fixed-threshold) ESBD: strictly below -16.67% is a Minor
    Bottom, strictly below -33.33% a Major Bottom. No Extreme level."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "No reading"
    if value < ESBD_FIXED_MAJOR:
        return "Major Bottom"
    if value < ESBD_FIXED_MINOR:
        return "Minor Bottom"
    return "No signal"


def esbd_stats(values) -> tuple[float | None, float | None, int]:
    """(mean, sample SD, n) over stored ESBD values (expanding window).

    None/NaN entries are dropped. SD is the sample SD (ddof=1); it is None
    when fewer than 2 values exist, and the mean is None with no values.
    """
    clean = [float(v) for v in values
             if v is not None and not (isinstance(v, float) and math.isnan(v))]
    n = len(clean)
    if n == 0:
        return None, None, 0
    mean = float(np.mean(clean))
    sd = float(np.std(clean, ddof=1)) if n >= 2 else None
    return mean, sd, n


def classify_esbd_statistical(value: float | None, mean: float | None,
                              sd: float | None, n: int) -> str:
    """Current (statistical) ESBD: Minor = mean - 2 SD, Major = mean - 4 SD,
    Extreme = mean - 8 SD (strictly below each line). "building history"
    until ESBD_MIN_HISTORY values exist."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "No reading"
    if n < ESBD_MIN_HISTORY or mean is None or sd is None:
        return "building history"
    if value < mean - 8 * sd:
        return "Extreme Bottom"
    if value < mean - 4 * sd:
        return "Major Bottom"
    if value < mean - 2 * sd:
        return "Minor Bottom"
    return "No signal"


# ---------------------------------------------------------------- BCC
# Bear Catcher Combined (Shrewd'm Mechanical Investing board):
# BCC = SMA slope (bit 1) + Nasdaq NH/NL breadth (bit 2) + DBE
# 99-day high (bit 4). The multipliers are binary bit positions, not
# weights. Definitions approved 2026-11-22; verified against the
# board's published 2026-11-20 table (Signal 5, SMA Bull, NH/NL
# Bear, DBE Bull). All three components are pure functions of
# passed-in close series — no DB access, no yfinance calls.
BCC_SMA_PERIOD = 200       # 200-day SMA of SPY closes
BCC_SMA_SLOPE_LAG = 10     # vs the SMA 10 trading days ago
BCC_DBE_WINDOW = 99        # a new 99-day high within the last 99 trading days
BCC_NHNL_WMA_PERIOD = 9    # 9-day WMA of $NAHL closes (same as the card)

BCC_INTERPRETATIONS = {
    0: "All three bearish",
    1: "Only SMA bullish",
    2: "Only NHNL bullish",
    3: "SMA and NHNL bullish",
    4: "Only DBE bullish",
    5: "SMA and DBE bullish",
    6: "NHNL and DBE bullish",
    7: "All three bullish",
}


def bcc_interpretation(value: int | None) -> str | None:
    """Interpretation string for a BCC value 0-7; None when no value."""
    if value is None:
        return None
    return BCC_INTERPRETATIONS[int(value)]


def bcc_value(sma_bit, nhnl_bit, dbe_bit) -> int | None:
    """BCC = SMA*1 + NHNL*2 + DBE*4. None when any bit is unknown."""
    if sma_bit is None or nhnl_bit is None or dbe_bit is None:
        return None
    return int(sma_bit) * 1 + int(nhnl_bit) * 2 + int(dbe_bit) * 4


def sma_slope_bit(closes) -> dict:
    """SMA-slope bit from a series of SPY closes (oldest first).

    200-day SMA on the latest close vs the 200-day SMA 10 trading
    days ago: 1 when today's is strictly greater, else 0. Needs 210
    closes (200 for today's SMA + 10 of lag); fewer -> bit None.
    Returns {bit, sma_today, sma_lag, lag_date}.
    """
    s = pd.Series(closes).dropna()
    if len(s) < BCC_SMA_PERIOD + BCC_SMA_SLOPE_LAG:
        return {"bit": None, "sma_today": None, "sma_lag": None,
                "lag_date": None}
    sma = s.rolling(BCC_SMA_PERIOD).mean()
    lag_date = s.index[-1 - BCC_SMA_SLOPE_LAG]
    today = float(sma.iloc[-1])
    lag = float(sma.iloc[-1 - BCC_SMA_SLOPE_LAG])
    return {"bit": 1 if today > lag else 0, "sma_today": today,
            "sma_lag": lag, "lag_date": lag_date}


def dbe_flag(closes) -> dict:
    """DBE bit from a series of SPY closes (oldest first).

    A day prints a new 99-day high when its CLOSE is strictly above
    the highest close of the prior 99 trading days (close-based, as
    approved — NOT the intraday high). DBE is 1 when such a day
    occurred at least once in the last 99 trading days (including
    today), else 0. Needs 100 closes to evaluate even one day (99
    prior + today); fewer -> bit None.
    Returns {bit, last_new_high, days_since, count_in_window}.
    `last_new_high` is the date of the most recent new 99-day high
    inside the window (None when there is none); `days_since` is the
    trading-day distance from that day to the latest close.
    """
    s = pd.Series(closes).dropna()
    if len(s) < BCC_DBE_WINDOW + 1:
        return {"bit": None, "last_new_high": None, "days_since": None,
                "count_in_window": None}
    new_high = s > s.shift(1).rolling(BCC_DBE_WINDOW).max()
    window = new_high.iloc[-BCC_DBE_WINDOW:]
    hits = np.where(window.to_numpy())[0]
    count = int(len(hits))
    if count == 0:
        return {"bit": 0, "last_new_high": None, "days_since": None,
                "count_in_window": 0}
    last_rel = int(hits[-1])
    last_date = window.index[last_rel]
    days_since = (len(window) - 1) - last_rel
    return {"bit": 1, "last_new_high": last_date,
            "days_since": int(days_since), "count_in_window": count}


def nhnl_bit(wma9: float | None) -> int | None:
    """NHNL breadth bit from the 9-day WMA of $NAHL closes: 1 when
    the WMA is strictly above zero, else 0. None while the WMA is
    unknown (fewer than 9 closes)."""
    if wma9 is None or (isinstance(wma9, float) and math.isnan(wma9)):
        return None
    return 1 if float(wma9) > 0 else 0


# ---------------------------------------------------------------- Top Gauge
# Market-top gauge (evidence-first selection, docs/TOP_GAUGE_RESEARCH.md):
# QQQ closes at a new 99-day high while $USHL (NYSE + Nasdaq net new
# highs) is negative on the same day. The replay over 495 sessions
# (Dec 2024 - Nov 2026) found 4 fire days, 2 episodes, 0 false
# positives, and it caught the Oct 6, 2026 top with up to 10 sessions
# of lead. The SPY version is a confirming leg; SPY new high with
# $SPXA50R below 50 is a secondary readout (6 fires, 2 clean false
# positives). No composite score: the replay showed a 3-bit composite
# dilutes the one good leg (21 false-positive episodes at score >= 2).
# Caveats (do not soften): one major top in the testable window, so
# "0 false positives" is rarity evidence, not a proven edge; shock
# tops are missed by design (Feb 19, 2025 had healthy breadth:
# $USHL +64); $USHL is NYSE + Nasdaq combined, not Nasdaq-only.
TOP_NEW_HIGH_WINDOW = 99   # new 99-day closing high
TOP_DRAWDOWN_WINDOW = 20   # forward sessions for the drawdown


def is_new_high(closes, window: int = TOP_NEW_HIGH_WINDOW) -> "pd.Series":
    """True on days whose close is strictly above the highest close
    of the prior `window` trading sessions. The first `window` days
    are False — a new high needs `window` prior sessions, never
    fewer. NaN closes never count as new highs."""
    s = pd.Series(closes)
    prior_max = s.shift(1).rolling(window).max()
    return (s > prior_max).fillna(False).astype(bool)


def forward_drawdown(closes, date,
                     window: int = TOP_DRAWDOWN_WINDOW) -> float | None:
    """Forward drawdown from `date`: min close over the next `window`
    trading sessions vs the close on `date`, as a fraction (negative
    when the index fell). None when fewer than `window` forward
    sessions exist yet, or the date is not in the series."""
    s = pd.Series(closes).dropna().sort_index()
    if date not in s.index:
        return None
    pos = s.index.get_loc(date)
    fwd = s.iloc[pos + 1: pos + 1 + window]
    if len(fwd) < window:
        return None
    return float(fwd.min() / float(s.loc[date]) - 1)


# ---------------------------------------------------------------- Participation
# Equal-weight vs cap-weight participation readout (docs/
# EQUAL_WEIGHT_SUMM_PLAN.md, Part A). Display ONLY — the replay proved
# no rule built on these ratios works as a top signal (R1 misses the
# Oct 6, 2026 top; R2 fires ~1/3 of days; R3 has 35-41 false-positive
# episodes), so there is no fire rule, no band, no score here. The
# ratios are the Crescat "average stock vs index" view, directly
# comparable with the Top Gauge's own fires: at the Oct 6, 2026 top
# both ratios were 7-8% below their 99-day highs; by Nov 20, 2026
# they had recovered (QQQE/QQQ -0.75%, RSP/SPY at its 99-day high).
PARTICIPATION_HIGH_WINDOW = 99  # same window as the Top Gauge
PARTICIPATION_MA_WINDOW = 50


def ratio_series(numerator, denominator) -> "pd.Series":
    """Element-wise ratio of two close series, aligned on dates.

    Days where either close is missing stay NaN — never forward-filled
    or carried. Both series are unadjusted yfinance closes, the
    dashboard's standard price source."""
    num = pd.Series(numerator).dropna().sort_index()
    den = pd.Series(denominator).dropna().sort_index()
    return num / den


def pct_below_99d_high(ratio,
                       window: int = PARTICIPATION_HIGH_WINDOW) -> "pd.Series":
    """% a ratio sits below its `window`-day high, per day.

    high = max ratio over the last `window` sessions INCLUDING today
    (the Top Gauge's window definition — the Nov 20, 2026 RSP/SPY
    pin discriminates: including today gives 0.00%, "at its 99-day
    high"; excluding today would give +1.64%). A full window is
    required — the first `window - 1` days are NaN, never a partial
    window (a partial window understates the high: with only the 53
    sessions the standard price start holds before Feb 19, 2025, the
    QQQE/QQQ pin would read -2.14% instead of the true -3.43%).
    Returns percent units (-7.25 means 7.25% below the high)."""
    s = pd.Series(ratio).dropna().sort_index()
    high = s.rolling(window, min_periods=window).max()
    return (s / high - 1) * 100


def pct_vs_50d_ma(ratio,
                  window: int = PARTICIPATION_MA_WINDOW) -> "pd.Series":
    """% a ratio sits vs its `window`-day moving average, per day.

    MA = mean ratio over the last `window` sessions INCLUDING today.
    A full window is required — the first `window - 1` days are NaN.
    Returns percent units (+4.45 means 4.45% above the MA)."""
    s = pd.Series(ratio).dropna().sort_index()
    ma = s.rolling(window, min_periods=window).mean()
    return (s / ma - 1) * 100


# ---------------------------------------------------------------- Hindenburg Omen
# Hindenburg Omen (canonical Miekka definition) — a live gauge, NOT a
# workbook calculation. The user authorized building it with no history
# to backtest: diary readings start 2026-11-16, McClellan OSC starts
# 2026-11-19, so the gauge has ZERO fires in stored history — that is
# the correct result, not an error. History builds forward. Classic
# success rate is low and disputed (~25% per published estimates):
# a warning gauge, not a sell signal. Do NOT add the 30-trading-day
# active window as extra logic — status is the three states below.
HINDENBURG_THRESHOLD_PCT = 2.2  # C1: NH% and NL% each >= 2.2% of issues
HINDENBURG_HIGH_CAP = 2.0       # C4: new highs <= 2x new lows
HINDENBURG_CONFIRM_DAYS = 36    # calendar days: 2+ fires inside = CONFIRMED
HINDENBURG_MA_WINDOW = 50       # C2: 10-week (50 trading day) MA of ^NYA
HINDENBURG_MA_LAG = 50          # ... vs the same MA 50 trading days earlier


def ma50_rising(closes, window: int = HINDENBURG_MA_WINDOW,
                lag: int = HINDENBURG_MA_LAG) -> "pd.Series":
    """True on days whose `window`-day MA is strictly above the same MA
    `lag` trading days earlier. The first `window + lag` days are False
    — the lagged MA needs `window` prior sessions of its own. NaN closes
    never count as rising."""
    s = pd.Series(closes)
    ma = s.rolling(window).mean()
    return (ma > ma.shift(lag)).fillna(False).astype(bool)


def hindenburg_conditions(highs, lows, issues, ma_rising,
                          mcc_osc) -> dict:
    """The four Hindenburg Omen conditions for one day.

    highs/lows/issues: WSJ diary NYSE counts. ma_rising: C2 boolean
    (^NYA 50-day MA above its value 50 trading days earlier).
    mcc_osc: McClellan Oscillator, or None when missing.
    Returns {nh_pct, nl_pct, c1, c2, c3, c4, fire} — percentages in
    percent units (1.39 means 1.39%). Any missing/invalid input makes
    the dependent condition False, never carried forward."""
    if (highs is None or lows is None or issues is None
            or (isinstance(issues, float) and math.isnan(issues))
            or float(issues) <= 0):
        return {"nh_pct": None, "nl_pct": None, "c1": False,
                "c2": bool(ma_rising), "c3": False, "c4": False,
                "fire": False}
    nh_pct = float(highs) / float(issues) * 100.0
    nl_pct = float(lows) / float(issues) * 100.0
    # The 1e-9 epsilon absorbs float noise at the exact 2.2% boundary
    # (22/1000*100 computes a hair below 2.2 in binary floating
    # point); the rule itself is >= 2.2%, unchanged.
    c1 = (nh_pct >= HINDENBURG_THRESHOLD_PCT - 1e-9
          and nl_pct >= HINDENBURG_THRESHOLD_PCT - 1e-9)
    c2 = bool(ma_rising)
    c3 = (mcc_osc is not None
          and not (isinstance(mcc_osc, float) and math.isnan(mcc_osc))
          and float(mcc_osc) < 0)
    c4 = float(highs) <= HINDENBURG_HIGH_CAP * float(lows)
    return {"nh_pct": nh_pct, "nl_pct": nl_pct, "c1": c1, "c2": c2,
            "c3": c3, "c4": c4, "fire": bool(c1 and c2 and c3 and c4)}


def hindenburg_status(fire_dates, latest) -> str:
    """INACTIVE / UNCONFIRMED / CONFIRMED from fire dates and the latest
    evaluation date. Counts fires within the last 36 calendar days
    (inclusive, fire date <= latest): 0 -> INACTIVE, 1 -> UNCONFIRMED,
    2+ -> CONFIRMED. `latest` None -> INACTIVE. `fire_dates` may be
    empty."""
    if latest is None:
        return "INACTIVE"
    latest = pd.Timestamp(latest)
    n = sum(1 for f in fire_dates
            if 0 <= (latest - pd.Timestamp(f)).days
            <= HINDENBURG_CONFIRM_DAYS)
    if n >= 2:
        return "CONFIRMED"
    if n == 1:
        return "UNCONFIRMED"
    return "INACTIVE"


# ---------------------------------------------------------------- Yield curve
# 3-month vs 10-year Treasury yield inversion gauge (user-specified,
# docs/YIELD_CURVE_PLAN.md — NOT a workbook calculation). Spread =
# ^IRX (13-week Treasury bill yield) minus ^TNX (10-year Treasury
# note yield), in percentage points, from unadjusted Yahoo closes.
# Inversion = spread strictly above zero. The user's rule: an
# inversion must have occurred within the preceding 24 months. The
# replay (1962-2026, 16,211 sessions) found 24 merged episodes and
# that 8 of 8 NBER recessions since 1969 were preceded by an
# inversion (lag 5-16 months) — and so were two non-recessions
# (1966; 2022-2024, the longest/deepest inversion on record, no
# recession so far). A conditions gauge, not a timing signal.
# NOTE on Yahoo prints: bond-market holidays get a printed (carried)
# value on Yahoo while FRED leaves the day blank — the build stores
# the printed value as published and dates the latest reading
# honestly; it never invents or carries a yield itself.
YIELD_CURVE_GAP_DAYS = 10        # merge inversion runs split by <= 10
# trading days (a stated definition choice, not a market fact — the
# raw count is 67 runs, mostly 1-day flickers around zero)
YIELD_CURVE_LOOKBACK_MONTHS = 24  # trailing calendar months (user's rule)
YIELD_CURVE_EPSILON = 1e-9       # a print of exactly 0.00 is not an
# inversion; absorbs float noise at the zero boundary (same pattern
# as the Hindenburg 2.2% epsilon)


def yield_spread(irx, tnx) -> "pd.Series":
    """Spread series: ^IRX close minus ^TNX close, in percentage
    points, aligned on the dates where BOTH closes exist.

    `irx`/`tnx` are oldest-first close series (a pandas Series
    works: its index is the date). Days where either close is
    missing stay out — never forward-filled or carried. Empty input
    returns an empty series."""
    a = pd.Series(irx).dropna().sort_index()
    b = pd.Series(tnx).dropna().sort_index()
    return (a - b).dropna().sort_index()


def _inversion_days(spread) -> list:
    """Dates (index labels) where the spread is inverted, oldest first.

    Strictly above zero with the epsilon: a print of exactly 0.00 is
    not an inversion (the Mar 27, 2019 flicker rounds to +0.00pp at
    2dp but its stored spread is +0.004pp, so it DOES count — the
    epsilon only excludes a true 0.0 print)."""
    s = pd.Series(spread).dropna().sort_index()
    return [d for d in s.index if float(s.loc[d]) > YIELD_CURVE_EPSILON]


def yield_curve_episodes(spread, gap: int = YIELD_CURVE_GAP_DAYS) -> list[dict]:
    """Merged inversion episodes from a spread series.

    Raw runs of inversion days are merged across gaps of at most
    `gap` trading days (gap = non-inverted trading days between two
    runs, counted in positions on the spread series' own index).
    Each episode: {start, end, span_days (trading days from start to
    end inclusive), inverted_days, max_spread, max_spread_date}.
    Returns [] when the series has no inversion day."""
    s = pd.Series(spread).dropna().sort_index()
    inv = _inversion_days(s)
    if not inv:
        return []
    pos = {d: i for i, d in enumerate(s.index)}
    # Raw runs: consecutive inversion days (adjacent positions).
    runs = []
    run = [inv[0]]
    for d in inv[1:]:
        if pos[d] == pos[run[-1]] + 1:
            run.append(d)
        else:
            runs.append(run)
            run = [d]
    runs.append(run)
    # Merge runs split by at most `gap` non-inverted trading days.
    merged = [runs[0]]
    for run in runs[1:]:
        prev = merged[-1]
        gap_days = pos[run[0]] - pos[prev[-1]] - 1
        if gap_days <= gap:
            merged[-1] = prev + run
        else:
            merged.append(run)
    out = []
    for days in merged:
        vals = [float(s.loc[d]) for d in days]
        i_max = int(np.argmax(vals))
        start, end = days[0], days[-1]
        out.append({
            "start": start,
            "end": end,
            "span_days": pos[end] - pos[start] + 1,
            "inverted_days": len(days),
            "max_spread": vals[i_max],
            "max_spread_date": days[i_max],
        })
    return out


def yield_curve_status(spread,
                       lookback_months: int = YIELD_CURVE_LOOKBACK_MONTHS) -> dict:
    """Latest yield-curve state from a spread series.

    Returns {date, irx, tnx, spread, inverted, last_inversion_date,
    months_since_last_inversion, inversion_days_in_window,
    max_spread_in_window, status}. `irx`/`tnx` are NOT derivable
    from the spread alone — they are None here; the data layer fills
    them from the stored closes. Status: INVERTED NOW (spread > 0
    on the latest date) / INVERTED WITHIN 24 MONTHS (spread <= 0
    today, >= 1 inversion day in the trailing 24 calendar months) /
    NO INVERSION IN 24 MONTHS / NO DATA (empty series). The window
    is [latest - lookback_months, latest], inclusive at both ends.
    `months_since_last_inversion` is calendar days / 30.4375 (mean
    month). Empty input returns NO DATA, never raises."""
    s = pd.Series(spread).dropna().sort_index()
    empty = {"date": None, "irx": None, "tnx": None, "spread": None,
             "inverted": None, "last_inversion_date": None,
             "months_since_last_inversion": None,
             "inversion_days_in_window": 0,
             "max_spread_in_window": None, "status": "NO DATA"}
    if len(s) == 0:
        return empty
    latest = s.index[-1]
    latest_spread = float(s.iloc[-1])
    inverted = latest_spread > YIELD_CURVE_EPSILON
    inv = _inversion_days(s)
    window_start = latest - pd.DateOffset(months=lookback_months)
    in_window = [d for d in inv if window_start <= d <= latest]
    last_inv = inv[-1] if inv else None
    if inverted:
        status = "INVERTED NOW"
    elif in_window:
        status = "INVERTED WITHIN 24 MONTHS"
    else:
        status = "NO INVERSION IN 24 MONTHS"
    window_spreads = ([float(s.loc[d]) for d in in_window]
                      if in_window else [])
    return {
        "date": latest,
        "irx": None,
        "tnx": None,
        "spread": latest_spread,
        "inverted": inverted,
        "last_inversion_date": last_inv,
        "months_since_last_inversion": (
            None if last_inv is None
            else (latest - pd.Timestamp(last_inv)).days / 30.4375),
        "inversion_days_in_window": len(in_window),
        "max_spread_in_window": (max(window_spreads)
                                 if window_spreads else None),
        "status": status,
    }

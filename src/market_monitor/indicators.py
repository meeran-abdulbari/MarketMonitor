"""Shiny's Market Monitor — indicator registry.

One entry per daily-log column. Column letters are identical in the 2025
and 2026 sheets. `freq` follows the workbook Legends sheet:
(I) intraday, (L) late in evening/after hours, (W) weekly.
Source URLs are the row-1/row-2 hyperlinks from the workbook.
"""
from __future__ import annotations

# code -> dict. `col` is the Excel column letter in the 2025/2026 sheets.
INDICATORS = {
    "fear_greed": dict(label="Fear & Greed", group="Common", freq="I", col="C",
                       source="https://www.cnn.com/markets/fear-and-greed", unit="0-100",
                       description="CNN Fear & Greed Index, 0-100 sentiment gauge"),
    "naaim": dict(label="NAAIM", group="Common", freq="W", col="D",
                  source="https://stockcharts.com/sc3/ui/?s=%21NAAIM", unit="%",
                  description="NAAIM Exposure Index: average % equity exposure of active investment managers"),
    "bull_bear": dict(label="Bull-Bear (IBD)", group="Common", freq="W", col="E",
                      source="https://research.investors.com/psychological-market-indicators/chart?type=bullsbears",
                      unit="pp",
                      description="Investors' Business Daily: % bulls minus % bears"),
    "bull_bear_ratio": dict(label="Bull/Bear Ratio", group="Common", freq="W", col="F",
                            source="https://research.investors.com/psychological-market-indicators/chart?type=bullsbears",
                            unit="ratio",
                            description="IBD: % bulls divided by % bears"),
    "aaii_spread": dict(label="!AAIIBULL-!AAIIBEAR", group="Common", freq="W", col="G",
                        source="https://stockcharts.com/h-sc/ui?s=!AAIIBULL-!AAIIBEAR", unit="pp",
                        description="AAII survey: % bulls minus % bears among individual investors"),
    "ushl": dict(label="$USHL", group="Common", freq="L", col="H",
                 source="https://stockcharts.com/h-sc/ui?s=$USHL", unit="net highs/lows",
                 description="US net new highs: NYSE + Nasdaq new 52-week highs minus new lows"),
    "t2108": dict(label="T2108", group="Common", freq="L", col="I",
                  source="https://stockbee.blogspot.com/p/mm.html", unit="%",
                  description="% of NYSE stocks above their 40-day moving average"),
    "ndfd": dict(label="$NDFD", group="NDX", freq="I", col="K",
                 source="https://www.barchart.com/stocks/quotes/$NDFD/interactive-chart", unit="%",
                 description="Nasdaq 100 Stocks Above 5-Day Average"),
    "ndtw": dict(label="$NDTW", group="NDX", freq="I", col="L",
                 source="https://www.barchart.com/stocks/quotes/$NDTW/interactive-chart", unit="%",
                 description="Nasdaq 100 Stocks Above 20-Day Average"),
    "ndfi": dict(label="$NDFI", group="NDX", freq="I", col="M",
                 source="https://www.barchart.com/stocks/quotes/$NDFI/interactive-chart", unit="%",
                 description="Nasdaq 100 Stocks Above 50-Day Average"),
    "ndth": dict(label="$NDTH", group="NDX", freq="I", col="N",
                 source="https://www.barchart.com/stocks/quotes/$NDTH/interactive-chart", unit="%",
                 description="Nasdaq 100 Stocks Above 200-Day Average"),
    "naa200r": dict(label="$NAA200R", group="NDX", freq="L", col="O",
                    source="https://stockcharts.com/h-sc/ui?s=$NAA200R", unit="%",
                    description="Nasdaq Percent of Stocks Above 200-Day Moving Average"),
    "nasdaq_bullish_pct": dict(label="Nasdaq Bullish % Index", group="NDX", freq="I", col="P",
                               source="https://stockcharts.com/h-sc/ui?s=$BPNDX", unit="%",
                               description="% of Nasdaq stocks on point-and-figure buy signals ($BPNDX)"),
    # $NAHL: Nasdaq Net New Highs — NOT a workbook column. Daily close read
    # from its StockCharts page by the refresh cron's live browser
    # (source='stockcharts'); no `col`, so the workbook import skips it.
    "nahl": dict(label="$NAHL", group="NDX", freq="L",
                 source="https://stockcharts.com/sc3/ui/?s=%24NAHL",
                 unit="net highs/lows",
                 description="Nasdaq Net New Highs: Nasdaq new 52-week highs minus new lows"),
    # $BPNYA: NYSE Bullish Percent Index — NOT a workbook column. Daily
    # close read from its StockCharts page by the refresh cron's live
    # browser (source='stockcharts'); no `col`, so the workbook import
    # skips it. Card only — no workbook band, not in the band table.
    "bpnya": dict(label="$BPNYA", group="NYSE", freq="L",
                  source="https://stockcharts.com/sc3/ui/?s=%24BPNYA",
                  unit="%",
                  description="NYSE Bullish Percent Index: % of NYSE stocks on point-and-figure buy signals ($BPNYA)"),
    # McClellan card (mcoscillator.com) — NOT workbook columns. Daily
    # NYSE readings read from the site's breadth table by the refresh
    # cron's live browser (source='mcoscillator'); no `col`, so the
    # workbook import skips them. Card only — no band, not in the band
    # table. DVOL% is computed from the two volumes, never published
    # by the site; McC OSC is stored as published, never recomputed.
    "nyse_up_volume": dict(label="NYSE Up Volume", group="NYSE", freq="L",
                           source="https://www.mcoscillator.com/market_breadth_data",
                           unit="000s",
                           description="NYSE advancing volume, thousands of shares (mcoscillator.com)"),
    "nyse_down_volume": dict(label="NYSE Down Volume", group="NYSE", freq="L",
                             source="https://www.mcoscillator.com/market_breadth_data",
                             unit="000s",
                             description="NYSE declining volume, thousands of shares (mcoscillator.com)"),
    "dvol_pct": dict(label="DVOL%", group="NYSE", freq="L",
                     source="https://www.mcoscillator.com/market_breadth_data",
                     unit="%",
                     description="NYSE down volume as % of total NYSE volume: Down ÷ (Up + Down) × 100"),
    "mcc_osc": dict(label="McC OSC", group="NYSE", freq="L",
                    source="https://www.mcoscillator.com/market_breadth_data",
                    unit="",
                    description="NYSE McClellan Oscillator, as published by mcoscillator.com"),
    "mcc_osc_prior": dict(label="PRIOR McC OSC", group="NYSE", freq="L",
                          source="https://www.mcoscillator.com/market_breadth_data",
                          unit="",
                          description="Prior day NYSE McClellan Oscillator, as published by mcoscillator.com"),
    # McClellan Summation Index (A-D) + advances/declines — same
    # mcoscillator.com source, no `col` (not workbook columns).
    # Backfilled 2026-03-31 -> 2026-11-20 from the site's OSC-DATA.xls
    # (scripts/import_mcc_history.py); the nightly read stores them
    # via store_mcc.py --summ / --prior-summ. SUMM is the running sum
    # of OSC; priors are derived (previous stored day's value), never
    # imported. Card only — no band, not in the band table, no signal.
    "nyse_advances": dict(label="NYSE Advances", group="NYSE", freq="L",
                          source="https://www.mcoscillator.com/market_breadth_data",
                          unit="issues",
                          description="NYSE advancing issues (mcoscillator.com)"),
    "nyse_declines": dict(label="NYSE Declines", group="NYSE", freq="L",
                          source="https://www.mcoscillator.com/market_breadth_data",
                          unit="issues",
                          description="NYSE declining issues (mcoscillator.com)"),
    "mcc_summ": dict(label="McC SUMM", group="NYSE", freq="L",
                     source="https://www.mcoscillator.com/market_breadth_data",
                     unit="",
                     description="NYSE McClellan Summation Index (A-D), the running sum of the McClellan Oscillator, as published by mcoscillator.com"),
    "mcc_summ_prior": dict(label="PRIOR McC SUMM", group="NYSE", freq="L",
                           source="https://www.mcoscillator.com/market_breadth_data",
                           unit="",
                           description="Prior day NYSE McClellan Summation Index (A-D), as published by mcoscillator.com"),
    # NOTE: the VIX capitulation series (^VIX OHLC + ^VIX3M close,
    # 2006-12-19 onward, from the user's 20y backtest file) deliberately
    # has NO registry entry: it lives in its own vix_history table,
    # not in observations. Its 2006-2026 range would corrupt the
    # observations pivot's date range, day counts and latest-date
    # logic, which are workbook concepts (2024-12-16 onward) — and
    # the code vix_close is already the workbook's VIX column AR plus
    # the yfinance closes series, so a registry entry here would
    # shadow it. See scripts/import_vix_history.py and
    # market_monitor.dashboard_data.vix_frame.
    "qqq_close": dict(label="QQQ", group="NDX", freq="I", col="Q",
                      source="https://finance.yahoo.com/quote/qqq", unit="price"),
    "qqq_pct": dict(label="QQQ % change", group="NDX", freq="I", col="R",
                    source="https://finance.yahoo.com/quote/qqq", unit="fraction"),
    "ncfd": dict(label="$NCFD", group="Composite", freq="I", col="T",
                 source="https://www.barchart.com/stocks/quotes/$NCFD/interactive-chart", unit="%",
                 description="Nasdaq Composite Stocks Above 5-Day Average"),
    "nctw": dict(label="$NCTW", group="Composite", freq="I", col="U",
                 source="https://www.barchart.com/stocks/quotes/$NCTW/interactive-chart", unit="%",
                 description="Nasdaq Composite Stocks Above 20-Day Average"),
    "ncfi": dict(label="$NCFI", group="Composite", freq="I", col="V",
                 source="https://www.barchart.com/stocks/quotes/$NCFI/interactive-chart", unit="%",
                 description="Nasdaq Composite Stocks Above 50-Day Average"),
    "ncth": dict(label="$NCTH", group="Composite", freq="I", col="W",
                 source="https://www.barchart.com/stocks/quotes/$NCTH/interactive-chart", unit="%",
                 description="Nasdaq Composite Stocks Above 200-Day Average"),
    "composite_bullish_pct": dict(label="Composite Bullish % Index", group="Composite", freq="I", col="X",
                                  source="https://stockcharts.com/sc3/ui/?s=%24BPCOMPQ", unit="%",
                                  description="% of Nasdaq Composite stocks on point-and-figure buy signals ($BPCOMPQ)"),
    "mmfi": dict(label="$MMFI", group="S&P", freq="I", col="Z",
                 source="https://www.barchart.com/stocks/quotes/$MMFI/interactive-chart", unit="%",
                 description="Percent of NYSE Stocks Above 50-Day Simple Moving Average"),
    "sp_bull_pct": dict(label="S&P Bull %", group="S&P", freq="L", col="AA",
                        source="https://stockcharts.com/h-sc/ui?s=$BPSPX", unit="%",
                        description="% of S&P 500 stocks on point-and-figure buy signals ($BPSPX)"),
    "spxa50r": dict(label="$SPXA50R", group="S&P", freq="L", col="AB",
                    source="https://stockcharts.com/h-sc/ui?s=$SPXA50R", unit="%",
                    description="% of S&P 500 Stocks Above 50-Day Moving Average"),
    "s5fd": dict(label="$S5FD", group="S&P", freq="I", col="AC",
                 source="https://www.barchart.com/stocks/quotes/$S5FD/interactive-chart", unit="%",
                 description="S&P 500 Stocks Above 5-Day Average"),
    "s5tw": dict(label="$S5TW", group="S&P", freq="I", col="AD",
                 source="https://www.barchart.com/stocks/quotes/$S5TW/interactive-chart", unit="%",
                 description="S&P 500 Stocks Above 20-Day Average"),
    "s5fi": dict(label="$S5FI", group="S&P", freq="I", col="AE",
                 source="https://www.barchart.com/stocks/quotes/$S5FI/interactive-chart", unit="%",
                 description="S&P 500 Stocks Above 50-Day Average"),
    "s5th": dict(label="S5TH", group="S&P", freq="I", col="AF",
                 source="https://www.barchart.com/stocks/quotes/$S5TH/interactive-chart", unit="%",
                 description="S&P 500 Stocks Above 200-Day Average"),
    "spy_close": dict(label="SPY", group="S&P", freq="I", col="AG",
                      source="https://finance.yahoo.com/quote/spy", unit="price"),
    "spy_pct": dict(label="SPY % change", group="S&P", freq="I", col="AH",
                    source="https://finance.yahoo.com/quote/spy", unit="fraction"),
    "r2fd": dict(label="$R2FD", group="R2K", freq="I", col="AJ",
                 source="https://www.barchart.com/stocks/quotes/$R2FD/interactive-chart", unit="%",
                 description="Russell 2000 Stocks Above 5-Day Average"),
    "r2tw": dict(label="$R2TW", group="R2K", freq="I", col="AK",
                 source="https://www.barchart.com/stocks/quotes/$R2TW/interactive-chart", unit="%",
                 description="Russell 2000 Stocks Above 20-Day Average"),
    "r2fi": dict(label="$R2FI", group="R2K", freq="I", col="AL",
                 source="https://www.barchart.com/stocks/quotes/$R2FI/interactive-chart", unit="%",
                 description="Russell 2000 Stocks Above 50-Day Average"),
    "r2th": dict(label="R2TH", group="R2K", freq="I", col="AM",
                 source="https://www.barchart.com/stocks/quotes/$R2TH/interactive-chart", unit="%",
                 description="Russell 2000 Stocks Above 200-Day Average"),
    "iwm_close": dict(label="IWM", group="R2K", freq="I", col="AN",
                      source="https://finance.yahoo.com/quote/iwm", unit="price"),
    "iwm_pct": dict(label="IWM % change", group="R2K", freq="I", col="AO",
                    source="https://finance.yahoo.com/quote/iwm", unit="fraction"),
    "cpc": dict(label="CPC", group="Misc", freq="I", col="AQ",
                source="https://www.barchart.com/stocks/quotes/$CPC/interactive-chart", unit="ratio",
                description="CBOE Total Put/Call Ratio: puts traded divided by calls traded"),
    "vix_close": dict(label="VIX", group="Misc", freq="I", col="AR",
                      source="https://finance.yahoo.com/quote/%5EVIX", unit="index"),
    "vix_pct": dict(label="VIX % Change", group="Misc", freq="I", col="AS",
                    source="https://finance.yahoo.com/quote/%5EVIX", unit="fraction"),
    # Text columns (stored in `notes`, not `observations`).
    "events": dict(label="Events", group="Misc", freq="daily", col="AT", unit="text"),
    "thinking": dict(label="Thinking", group="Misc", freq="daily", col="AU", unit="text"),
    # 2025-only TQQQ log (cols AV:AY).
    "tqqq_close": dict(label="TQQQ Close", group="TQQQ", freq="I", col="AV",
                       source="https://finance.yahoo.com/quote/tqqq", unit="price"),
    "tqqq_action": dict(label="TQQQ Action", group="TQQQ", freq="daily", col="AW", unit="shares"),
    "tqqq_holding": dict(label="TQQQ Holding", group="TQQQ", freq="daily", col="AX", unit="shares"),
    "tqqq_comment": dict(label="TQQQ Comment", group="TQQQ", freq="daily", col="AY", unit="text"),
    # ESBD (Extremely Simple Bottom Detector): NYSE diary readings from the
    # WSJ Market Diary — not workbook columns. NYSE diary data gets its
    # own "NYSE" group (it is not Nasdaq breadth — do not file it under
    # "NDX"); freq "D" = daily diary reading.
    "nyse_new_highs": dict(label="NYSE New Highs", group="NYSE", freq="D",
                           source="https://www.wsj.com/market-data/stocks/marketsdiary",
                           unit="issues"),
    "nyse_new_lows": dict(label="NYSE New Lows", group="NYSE", freq="D",
                          source="https://www.wsj.com/market-data/stocks/marketsdiary",
                          unit="issues"),
    "nyse_issues_traded": dict(label="NYSE Issues Traded", group="NYSE", freq="D",
                               source="https://www.wsj.com/market-data/stocks/marketsdiary",
                               unit="issues"),
    "esbd": dict(label="ESBD", group="NYSE", freq="D",
                 source="https://www.wsj.com/market-data/stocks/marketsdiary",
                 unit="%"),
}

# Numeric indicators stored in `observations` (excludes pure-text columns).
NUMERIC_INDICATORS = [k for k, v in INDICATORS.items()
                      if k not in ("events", "thinking", "tqqq_comment")]

# Workbook price columns: indicator code -> yfinance ticker.
# QQQE (Nasdaq-100 equal weight) and RSP (S&P 500 equal weight) are
# price-only: they have no workbook column and no registry entry
# (same as ^NYA) — they exist only for the equal-weight participation
# readout (docs/EQUAL_WEIGHT_SUMM_PLAN.md, Part A). ^IRX (13-week
# Treasury bill yield) and ^TNX (10-year Treasury note yield) are
# price-only too — they exist only for the yield-curve inversion
# gauge (docs/YIELD_CURVE_PLAN.md): Close only, never OHLC (Yahoo
# synthesises OHLC for yield indexes and it is inconsistently
# populated). The reconcile step never compares any of these four.
PRICE_TICKERS = {
    "qqq_close": "QQQ",
    "spy_close": "SPY",
    "iwm_close": "IWM",
    "vix_close": "^VIX",
    "tqqq_close": "TQQQ",
    "nya_close": "^NYA",
    "qqqe_close": "QQQE",
    "rsp_close": "RSP",
    "irx_close": "^IRX",
    "tnx_close": "^TNX",
}

# Per-ticker fetch starts (overrides fetch_closes' default start).
# QQQE/RSP start 2024-09-01, not 2024-12-01: the participation
# readout's 99-day high needs 99 sessions before its earliest pinned
# date (Feb 19, 2025 — the 99-day window opens ~Sep 30, 2024). The
# standard start leaves only 53 sessions before that date and
# understates the 99-day high (verified: QQQE/QQQ -2.14% vs the true
# -3.43%; RSP/SPY -3.79% vs -4.82%). Other tickers keep the standard
# start — extending them would move the Top Gauge's replay window.
# ^IRX/^TNX start at the beginning of Yahoo's history (1960 / 1962):
# the yield-curve gauge replays inversion episodes back to 1962, and
# the 24-month lookback is judged against the full series, so a
# 2024-12-01 start would truncate the episode history to nothing.
PRICE_STARTS = {
    "qqqe_close": "2024-09-01",
    "rsp_close": "2024-09-01",
    "irx_close": "1960-01-01",
    "tnx_close": "1962-01-01",
}

FREQ_LABELS = {"I": "Intraday", "L": "Late in evening / after hours", "W": "Weekly"}

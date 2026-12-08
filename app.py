"""Shiny's Market Monitor — Holy Grail Streamlit Command Center.

Faithful to the workbook and docs/STATIC_BUILD_SPEC.md:
- Daily breadth/sentiment log with the workbook's conditional-formatting bands.
- Workbook-semantics SMA (calendar window) and SMA-seeded same-day EMA.
- Full suite of user-specified gauges: VIX Capitulation, $NAHL, $BPNYA,
  McClellan DVOL%/OSC/SUMM, Bear Catcher (BCC), Top Gauge + Equal-Weight
  Participation, Hindenburg Omen, Yield Curve 3M-10Y, and ESBD.
- No invented composite score or overall market bullish/bearish verdict.
- Missing readings always display explicitly as "No reading" / "—", never zero.

Run:  venv\\Scripts\\python.exe -m streamlit run app.py
   or sync.bat / start.bat (Windows)
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from market_monitor import dashboard_data as dd  # noqa: E402
from market_monitor.calcs import BCC_INTERPRETATIONS, sma_workbook, wma  # noqa: E402
from market_monitor.indicators import INDICATORS  # noqa: E402

st.set_page_config(
    page_title="Shiny's Market Monitor",
    layout="wide",
    page_icon="📈",
    initial_sidebar_state="expanded",
)

PAGES = [
    "Market Overview",
    "Market Breadth",
    "Moving Averages",
    "Extreme Values",
    "Historical Analysis",
    "Data Explorer",
    "Events & Notes",
]
DARK = "plotly_dark"
PALETTE = ["#5B8DEF", "#34A853", "#E8B33D", "#E05252", "#B07FE8", "#4ECDC4", "#F08C4A"]

CUSTOM_CSS = """
<style>
  .block-container { padding-top: 1.2rem; padding-bottom: 2.5rem; }
  [data-testid="stMetricValue"] { font-family: ui-monospace, "SF Mono", Consolas, monospace; font-variant-numeric: tabular-nums; }
  .hg-strip {
    background: #141821; border: 1px solid #242A36; border-radius: 10px;
    padding: 10px 14px; margin: 6px 0 14px 0; display: flex; flex-wrap: wrap;
    gap: 8px; align-items: center; font-size: 13px;
  }
  .hg-pill {
    display: inline-flex; align-items: center; gap: 5px; padding: 2px 9px;
    border-radius: 99px; font-size: 12px; font-weight: 600; white-space: nowrap;
    font-family: ui-monospace, "SF Mono", Consolas, monospace;
  }
  .hg-cockpit-card {
    background: #141821; border: 1px solid #242A36; border-radius: 10px;
    padding: 12px 14px; height: 100%;
  }
  .hg-cockpit-title {
    font-size: 11px; text-transform: uppercase; letter-spacing: .06em;
    color: #687385; font-weight: 700; border-bottom: 1px solid #242A36;
    padding-bottom: 5px; margin-bottom: 8px;
  }
  .hg-row {
    display: flex; justify-content: space-between; align-items: center;
    padding: 3px 0; font-size: 13px;
  }
  .hg-row .k { color: #9AA4B2; }
  .hg-row .v { font-family: ui-monospace, "SF Mono", Consolas, monospace; font-weight: 600; }
  .hg-hero {
    background: #141821; border: 1px solid #242A36; border-radius: 10px;
    padding: 12px 16px; display: flex; align-items: center; gap: 18px;
    flex-wrap: wrap; margin-bottom: 10px;
  }
  .hg-hero-val {
    font-family: ui-monospace, "SF Mono", Consolas, monospace;
    font-size: 38px; font-weight: 800; line-height: 1.05;
  }
  .hg-card {
    background: #141821; border: 1px solid #242A36; border-radius: 9px;
    padding: 10px 12px; margin-bottom: 6px;
  }
</style>
"""


# ---------------------------------------------------------------- data
@st.cache_data(ttl=300)
def load_all():
    conn = dd.connect()
    obs = dd.observations(conn)
    closes = dd.yf_closes(conn)
    pcloses = dd.participation_closes(conn)
    bands = dd.band_status(obs)
    extr = dd.extremes(conn)
    events = dd.notes(conn, "events")
    thinking = dd.notes(conn, "thinking")
    tqqq = dd.tqqq_log(conn)
    wb_ma = dd.workbook_ma_snapshot(conn)
    coverage = dd.data_coverage(obs)
    vf = dd.vix_frame(conn)
    conn.close()
    return obs, closes, pcloses, bands, extr, events, thinking, tqqq, wb_ma, coverage, vf


@st.cache_data(ttl=300)
def load_ma(ticker: str):
    conn = dd.connect()
    ma = dd.ma_frame(conn, ticker)
    conn.close()
    return ma


def load_last_sync() -> dict | None:
    p = ROOT / "logs" / "last_sync_report.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def band_dot(color: str) -> str:
    return f"<span style='color:{color}; font-size:15px'>●</span>"


def pill_html(text: str, color: str) -> str:
    return (
        f"<span class='hg-pill' style='background:{color}22;color:{color};"
        f"border:1px solid {color}66'>{text}</span>"
    )


def _style_fig(fig: go.Figure, title: str, y_title: str = "", height: int = 380) -> go.Figure:
    fig.update_layout(
        template=DARK,
        title=dict(text=title, font=dict(size=14)),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="#141821",
        yaxis_title=y_title,
        height=height,
        hovermode="x unified",
        margin=dict(l=12, r=12, t=42, b=16),
        legend=dict(orientation="h", y=-0.16),
    )
    fig.update_xaxes(gridcolor="#1F2533")
    fig.update_yaxes(gridcolor="#1F2533")
    return fig


def line_chart(df: pd.DataFrame, cols: list[str], title: str,
               hlines: list[tuple[float, str, str]] | None = None,
               y_title: str = "", spy_series: pd.Series | None = None,
               height: int = 390) -> go.Figure:
    fig = make_subplots(specs=[[{"secondary_y": spy_series is not None}]])
    for i, c in enumerate(cols):
        if c not in df.columns:
            continue
        s = df[c].dropna()
        fig.add_trace(
            go.Scatter(
                x=s.index, y=s.values, mode="lines",
                name=INDICATORS.get(c, {}).get("label", c),
                line=dict(color=PALETTE[i % len(PALETTE)], width=1.7),
            ),
            secondary_y=False,
        )
    if spy_series is not None and len(spy_series):
        s_spy = spy_series.dropna()
        if len(df):
            s_spy = s_spy.loc[(s_spy.index >= df.index.min()) & (s_spy.index <= df.index.max())]
        fig.add_trace(
            go.Scatter(
                x=s_spy.index, y=s_spy.values, mode="lines",
                name="SPY (right)",
                line=dict(color="rgba(232,234,237,0.38)", width=1.2),
            ),
            secondary_y=True,
        )
        fig.update_yaxes(title_text="SPY", showgrid=False, secondary_y=True)
    for y, label, color in (hlines or []):
        fig.add_hline(y=y, line_dash="dash", line_color=color,
                      annotation_text=label, annotation_position="right",
                      secondary_y=False)
    _style_fig(fig, title, y_title=y_title, height=height)
    return fig


def fmt(v, nd=2):
    return "—" if v is None or pd.isna(v) else f"{v:,.{nd}f}"


# ---------------------------------------------------------------- pages
def page_overview(obs, closes, pcloses, bands, extr, wb_ma, vf):
    last = dd.latest_date(obs)
    stale = dd.staleness(obs)
    price_date = closes.dropna(how="all").index.max()
    diverged = last.date() != price_date.date()

    # Dual-date header (never merge breadth as-of and prices as-of)
    div_badge = pill_html("Dates diverged", "#E8B33D") if diverged else pill_html("Dates aligned", "#34A853")
    age_col = "#E8B33D" if stale["calendar_days_old"] >= 4 else "#34A853"
    age_lbl = f"{stale['calendar_days_old']}d old"
    price_lbl = f"Prices: {price_date.strftime('%Y-%m-%d')}"
    st.markdown(
        f"### As of **{last.strftime('%A, %B %d, %Y')}** &nbsp; "
        f"{pill_html(age_lbl, age_col)} &nbsp; "
        f"{pill_html(price_lbl, '#5B8DEF')} &nbsp; {div_badge}",
        unsafe_allow_html=True,
    )
    st.caption(
        "Breadth and sentiment readings are manually transcribed (Barchart / StockCharts / CNN / "
        "NAAIM / AAII). Prices come from Yahoo Finance. Signals are the workbook's conditional-formatting "
        "bands and your explicit gauges only — no composite market-regime score is invented."
    )

    # Precompute gauges once for both Cockpit & Detail sections
    vl = dd.vix_latest(vf)
    nl = dd.nahl_latest(obs)
    bl = dd.bpnya_latest(obs)
    ml = dd.mcc_latest(obs)
    bcc = dd.bcc_latest(closes["spy_close"], obs)
    tg = dd.top_gauge_latest(closes["qqq_close"], closes["spy_close"], obs)
    part = dd.participation_latest(
        pcloses["qqqe_close"], pcloses["qqq_close"],
        pcloses["rsp_close"], pcloses["spy_close"],
    )
    nya = closes["nya_close"] if "nya_close" in closes.columns else pd.Series(dtype=float)
    hb = dd.hindenburg_latest(nya, obs)
    irx = closes["irx_close"] if "irx_close" in closes.columns else pd.Series(dtype=float)
    tnx = closes["tnx_close"] if "tnx_close" in closes.columns else pd.Series(dtype=float)
    yc = dd.yield_curve_latest(irx, tnx)
    esbd = dd.esbd_latest(obs)

    # --- Active Highlights Strip (pure facts, zero invented verdict)
    alerts = []
    if not tg["building_history"] and tg["firing"]:
        alerts.append(pill_html("TOP GAUGE FIRING", "#E05252"))
    if not hb["building_history"] and hb["status"] != "INACTIVE":
        alerts.append(pill_html(f"HINDENBURG: {hb['status']}", "#E05252" if hb["status"] == "CONFIRMED" else "#E8B33D"))
    if vl["close"] is not None and vl["signal"]["triggered"]:
        alerts.append(pill_html("VIX CAPITULATION TRIGGERED", "#34A853"))
    if bl["close"] is not None and bl["state"] != "neutral":
        alerts.append(pill_html(f"$BPNYA {bl['state'].upper()}", "#34A853" if bl["state"] == "bullish" else "#E8B33D"))
    if esbd["value"] is not None and esbd["fixed"] != "No signal":
        alerts.append(pill_html(f"ESBD: {esbd['fixed']}", "#E8B33D"))
    if nl["fresh_cross"]:
        alerts.append(pill_html("$NAHL CROSSED ABOVE 9d WMA", "#34A853"))
    for _, r in bands.iterrows():
        if "extreme" in str(r["band"]).lower():
            alerts.append(pill_html(f"{r['label']}: {r['band']} ({fmt(r['value'])})", r["color"]))
    # Extremes within 10% (excluding discontinued)
    disc_codes = set(stale["discontinued"].keys())
    for _, er in extr.iterrows():
        code = er["indicator"]
        if code in disc_codes or code not in obs.columns:
            continue
        s_non = obs[code].dropna()
        if not len(s_non):
            continue
        cur_v = float(s_non.iloc[-1])
        lo, hi = er["min_value"], er["max_value"]
        if pd.notna(lo) and pd.notna(hi) and hi > lo:
            pos = (cur_v - lo) / (hi - lo) * 100
            if pos <= 10 or pos >= 90:
                alerts.append(pill_html(f"Range extreme: {INDICATORS.get(code, {}).get('label', code)} @ {pos:.0f}%", "#E8B33D"))

    st.markdown(
        "<div class='hg-strip'><strong style='color:#9AA4B2;text-transform:uppercase;font-size:11px;letter-spacing:.05em'>Active Highlights</strong>"
        + (" ".join(alerts) if alerts else f"<span style='color:#9AA4B2'>No extreme bands or active trigger signals on {last.strftime('%Y-%m-%d')}.</span>")
        + "</div>",
        unsafe_allow_html=True,
    )

    # --- Prices
    st.subheader("Prices")
    price_defs = [("QQQ", "qqq_close"), ("SPY", "spy_close"), ("IWM", "iwm_close"), ("VIX", "vix_close")]
    pcols = st.columns(4)
    for c, (name, pc) in zip(pcols, price_defs):
        s = closes[pc].dropna()
        v = float(s.iloc[-1])
        ch = float(s.iloc[-1] / s.iloc[-2] - 1)
        c.metric(f"{name} ({s.index[-1].strftime('%m/%d')})", fmt(v), f"{ch * 100:+.2f}%")

    # --- 4-Column Command Cockpit (above the fold)
    ma_counts = {}
    for tk in ("QQQ", "SPY", "IWM"):
        st_df = dd.ma_status(load_ma(tk))
        ma_counts[tk] = int((st_df["vs_price"] == "above").sum())

    dark_red_n = int(bands["band"].str.lower().str.contains("extreme high|extreme greed", na=False).sum())
    dark_grn_n = int(bands["band"].str.lower().str.contains("extreme low|extreme fear", na=False).sum())
    bcc_col = "#34A853" if (bcc["bcc"] is not None and bcc["bcc"] >= 5) else ("#E8B33D" if (bcc["bcc"] is not None and bcc["bcc"] >= 3) else "#E05252")
    tg_col = "#E05252" if (not tg["building_history"] and tg["firing"]) else "#34A853"
    hb_col = {"CONFIRMED": "#E05252", "UNCONFIRMED": "#E8B33D", "INACTIVE": "#34A853"}.get(hb["status"], "#9AA0A6")
    yc_col = {"INVERTED NOW": "#E05252", "INVERTED WITHIN 24 MONTHS": "#E8B33D", "NO INVERSION IN 24 MONTHS": "#34A853"}.get(yc["status"], "#9AA0A6")
    v_held = sum(vl["signal"][k] for k in ("cond_low_above_sma", "cond_close_10pct_above_sma", "cond_close_below_open")) if vl["close"] is not None else 0

    ck = st.columns(4)
    ck[0].markdown(
        "<div class='hg-cockpit-card'><div class='hg-cockpit-title'>Trend &amp; Structure</div>"
        f"<div class='hg-row'><span class='k'>Bear Catcher (BCC)</span><span class='v' style='color:{bcc_col}'>{bcc['bcc'] if bcc['bcc'] is not None else '—'} / 7</span></div>"
        f"<div class='hg-row'><span class='k'>QQQ / SPY / IWM &gt; MAs</span><span class='v'>{ma_counts['QQQ']}/6 · {ma_counts['SPY']}/6 · {ma_counts['IWM']}/6</span></div>"
        f"<div class='hg-row'><span class='k'>$NAHL vs WMA9</span><span class='v' style='color:{'#34A853' if nl['bullish'] else '#E05252'}'>{'BULLISH' if nl['bullish'] else ('BEARISH' if nl['bullish'] is False else '—')}</span></div>"
        "</div>",
        unsafe_allow_html=True,
    )
    ck[1].markdown(
        "<div class='hg-cockpit-card'><div class='hg-cockpit-title'>Top &amp; Exhaustion Warnings</div>"
        f"<div class='hg-row'><span class='k'>Top Gauge (QQQ)</span><span class='v' style='color:{tg_col}'>{'FIRING' if tg['firing'] else 'SILENT'} ({tg['days_since_last_fire'] if tg['days_since_last_fire'] is not None else '—'}d)</span></div>"
        f"<div class='hg-row'><span class='k'>Hindenburg Omen</span><span class='v' style='color:{hb_col}'>{hb['status']}</span></div>"
        f"<div class='hg-row'><span class='k'>QQQE/QQQ · RSP/SPY vs 99d</span><span class='v'>{fmt(part['qqq']['pct_below_99d_high'],1)}% · {fmt(part['rsp']['pct_below_99d_high'],1)}%</span></div>"
        f"<div class='hg-row'><span class='k'>Extreme High Bands</span><span class='v'>{dark_red_n} / 30</span></div>"
        "</div>",
        unsafe_allow_html=True,
    )
    ck[2].markdown(
        "<div class='hg-cockpit-card'><div class='hg-cockpit-title'>Bottom &amp; Capitulation</div>"
        f"<div class='hg-row'><span class='k'>VIX Capitulation</span><span class='v'>{'TRIGGERED' if (vl['close'] and vl['signal']['triggered']) else 'OFF'} ({v_held}/3)</span></div>"
        f"<div class='hg-row'><span class='k'>$BPNYA State</span><span class='v'>{bl['state'].upper() if bl['close'] is not None else '—'} ({fmt(bl['close'])})</span></div>"
        f"<div class='hg-row'><span class='k'>ESBD (Fixed)</span><span class='v'>{fmt(esbd['value'])}% · {esbd['fixed']}</span></div>"
        f"<div class='hg-row'><span class='k'>Extreme Low Bands</span><span class='v'>{dark_grn_n} / 30</span></div>"
        "</div>",
        unsafe_allow_html=True,
    )
    ck[3].markdown(
        "<div class='hg-cockpit-card'><div class='hg-cockpit-title'>Macro &amp; Internals</div>"
        f"<div class='hg-row'><span class='k'>Yield Curve 3M–10Y</span><span class='v' style='color:{yc_col}'>{fmt(yc['spread'])}pp</span></div>"
        f"<div class='hg-row'><span class='k'>24m Regime</span><span class='v' style='font-size:11px;color:{yc_col}'>{yc['status']}</span></div>"
        f"<div class='hg-row'><span class='k'>McC OSC · DVOL%</span><span class='v'>{fmt(ml['mcc_osc'],1)} · {fmt(ml['dvol_pct'],1)}%</span></div>"
        f"<div class='hg-row'><span class='k'>McC SUMM</span><span class='v'>{fmt(ml['mcc_summ'],1)}</span></div>"
        "</div>",
        unsafe_allow_html=True,
    )

    # --- Sentiment
    st.subheader("Sentiment — latest reading and band")
    sent = ["fear_greed", "naaim", "t2108", "aaii_spread", "composite_bullish_pct", "ushl"]
    scols = st.columns(len(sent))
    bmap = bands.set_index("indicator")
    for c, code in zip(scols, sent):
        row = bmap.loc[code]
        v = row["value"]
        label = INDICATORS[code]["label"]
        band = row["band"]
        c.markdown(f"**{label}**")
        c.markdown(f"## {fmt(v, 1 if code != 'ushl' else 0)}")
        c.markdown(f"{band_dot(row['color'])} {band}", unsafe_allow_html=True)
        if pd.notna(row["last_date"]):
            c.caption(f"last {row['last_date'].strftime('%Y-%m-%d')}")

    # --- VIX Capitulation
    st.subheader("VIX Capitulation")
    if vl["close"] is None:
        st.write("**VIX Capitulation** — No reading — no VIX history stored yet.")
    else:
        vcols = st.columns(6)
        _vix_cells = [
            ("VIX close", f"{vl['close']:.2f}", "vix_close"),
            ("10d SMA", f"{vl['sma10']:.2f}", "sma10"),
            ("% vs 10d SMA", f"{vl['pct_vs_sma']:+.1f}%", "pct_vs_sma"),
            ("% vs 21d low", f"{vl['pct_vs_21d_low']:+.1f}%", "pct_vs_21d_low"),
            ("VIX3M", f"{vl['vix3m']:.2f}", "vix3m"),
            ("Ratio VIX/VIX3M", f"{vl['ratio']:.3f}", "ratio"),
        ]
        for c, (label, val, key) in zip(vcols, _vix_cells):
            c.markdown(f"**{label}**")
            c.markdown(f"## {val}")
            c.caption(f"rank {vl['ranks'][key]} · top {vl['top_pct'][key]}%")
        sig = vl["signal"]
        _cond_keys = ("cond_low_above_sma", "cond_close_10pct_above_sma", "cond_close_below_open")
        _marks = ["✓" if sig[k] else "✗" for k in _cond_keys]
        st.markdown(
            f"**Bullish signal: {'TRIGGERED' if sig['triggered'] else 'not triggered'}** "
            f"({v_held} of 3) — low > 10d SMA {_marks[0]} · "
            f"close ≥ SMA +10% {_marks[1]} · close < open {_marks[2]}"
        )
        # VIX trailing 1-year chart (close vs 10d SMA + VIX/VIX3M ratio)
        vf_plot = vf.copy()
        vf_plot["sma10"] = vf_plot["vix_close"].rolling(10).mean()
        vf_plot["ratio"] = vf_plot["vix_close"] / vf_plot["vix3m_close"]
        vf_tail = vf_plot.tail(252)
        if len(vf_tail):
            vfig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.65, 0.35], vertical_spacing=0.06)
            vfig.add_trace(go.Scatter(x=vf_tail.index, y=vf_tail["vix_close"], name="^VIX close", line=dict(color="#E05252", width=1.8)), row=1, col=1)
            vfig.add_trace(go.Scatter(x=vf_tail.index, y=vf_tail["sma10"], name="10d SMA", line=dict(color="#5B8DEF", width=1.4)), row=1, col=1)
            vfig.add_trace(go.Scatter(x=vf_tail.index, y=vf_tail["sma10"] * 1.10, name="SMA +10%", line=dict(color="#E8B33D", dash="dash", width=1.2)), row=1, col=1)
            vfig.add_trace(go.Scatter(x=vf_tail.index, y=vf_tail["ratio"], name="VIX / VIX3M", line=dict(color="#B07FE8", width=1.5)), row=2, col=1)
            vfig.add_hline(y=1.0, line_dash="dash", line_color="#E05252", row=2, col=1)
            _style_fig(vfig, "VIX Capitulation — Trailing 1 Year (^VIX vs 10d SMA & VIX/VIX3M)", height=400)
            vfig.update_yaxes(title_text="VIX", row=1, col=1)
            vfig.update_yaxes(title_text="Ratio", row=2, col=1)
            st.plotly_chart(vfig, width="stretch")

    # --- $NAHL + chart
    st.subheader("$NAHL — Nasdaq Net New Highs vs 9-day WMA")
    if nl["close"] is None:
        st.write("**$NAHL** — No reading — no $NAHL close stored yet.")
    else:
        ncols = st.columns(4)
        ncols[0].markdown("**$NAHL close**")
        ncols[0].markdown(f"## {nl['close']:+.0f}")
        ncols[0].caption(f"{nl['date'].strftime('%Y-%m-%d')} · Nasdaq NH − NL")
        ncols[1].markdown("**9-day WMA**")
        ncols[1].markdown("## —" if nl["wma9"] is None else f"## {nl['wma9']:+.2f}")
        ncols[1].caption(f"{nl['n']} closes stored" if nl["wma9"] is not None else f"building — {nl['n']}/9")
        ncols[2].markdown("**Signal vs WMA**")
        ncols[2].markdown("## —" if nl["bullish"] is None else f"## {'BULLISH' if nl['bullish'] else 'BEARISH'}")
        ncols[2].caption("turned bullish today" if nl["fresh_cross"] else ("above WMA" if nl["bullish"] else "below WMA"))
        near = nl["nearest"]
        ncols[3].markdown("**Nearest bottom**")
        ncols[3].markdown(f"## {near['value']:+.0f}")
        d = near["distance"]
        ncols[3].caption(f"{near['label']} · {abs(d):.0f} {'above' if d >= 0 else 'below'}")

        n_s = obs["nahl"].dropna().sort_index()
        if len(n_s):
            w_vals = [wma(n_s.values[: i + 1], 9) for i in range(len(n_s))]
            nfig = go.Figure()
            nfig.add_trace(go.Scatter(x=n_s.index, y=n_s.values, mode="lines+markers", name="$NAHL close", line=dict(color="#5B8DEF", width=2)))
            nfig.add_trace(go.Scatter(x=n_s.index, y=w_vals, mode="lines", name="9-day WMA", line=dict(color="#E8B33D", width=2)))
            for ex in nl["extremes"]:
                nfig.add_hline(y=ex["value"], line_dash="dash", line_color="#E05252",
                               annotation_text=f"{ex['label']} ({ex['value']})", annotation_position="right")
            _style_fig(nfig, "$NAHL Close vs 9-Day WMA (saved bottoms dashed)", y_title="net highs − lows", height=320)
            st.plotly_chart(nfig, width="stretch")

    # --- $BPNYA
    st.subheader("$BPNYA — NYSE Bullish Percent Index")
    if bl["close"] is None:
        st.write("**$BPNYA** — No reading — no $BPNYA close stored yet.")
    else:
        bcols = st.columns(4)
        bcols[0].markdown("**$BPNYA close**")
        bcols[0].markdown(f"## {bl['close']:.2f}")
        bcols[0].caption(f"{bl['date'].strftime('%Y-%m-%d')} · NYSE Bullish %")
        bcols[1].markdown("**Signal**")
        bcols[1].markdown(f"## {bl['state'].upper()}")
        bcols[1].caption("reversed +6% from low" if bl["state"] == "bullish" else ("below 31 — armed" if bl["state"] == "armed" else "above 31, not armed"))
        bcols[2].markdown("**Low since below 31**")
        bcols[2].markdown("## —" if bl["low"] is None else f"## {bl['low']:.2f}")
        bcols[2].caption("not armed" if bl["low"] is None else f"armed {bl['armed_since'].strftime('%Y-%m-%d')}")
        bcols[3].markdown("**Trigger (low +6%)**")
        bcols[3].markdown("## —" if bl["trigger"] is None else f"## {bl['trigger']:.2f}")
        if bl["pct_above_low"] is not None:
            bcols[3].caption(f"close is {bl['pct_above_low']:+.1f}% above low")

    # --- McClellan + Dual-Panel Chart
    st.subheader("McClellan (NYSE) — DVOL%, Oscillator & Summation Index")
    if ml["mcc_osc"] is None:
        st.write("**McClellan (NYSE)** — No reading — no McClellan data stored yet.")
    else:
        mcols = st.columns(4)
        mcols[0].markdown("**DVOL% (NYSE)**")
        mcols[0].markdown(f"## {ml['dvol_pct']:.2f}%")
        mcols[0].caption(f"Up {ml['up_volume']:,.0f} · Down {ml['down_volume']:,.0f} (000s)")
        mcols[1].markdown("**McC OSC**")
        mcols[1].markdown(f"## {ml['mcc_osc']:+.2f}")
        mcols[1].caption(f"{ml['date'].strftime('%Y-%m-%d')} · as published")
        mcols[2].markdown("**PRIOR McC OSC**")
        mcols[2].markdown(f"## {ml['prior_mcc_osc']:+.2f}")
        mcols[2].caption("prior day")
        mcols[3].markdown("**McC OSC change**")
        mcols[3].markdown(f"## {ml['change']:+.2f}")
        mcols[3].caption("today minus prior")

        scols = st.columns(3)
        scols[0].markdown("**SUMM Index**")
        scols[0].markdown("## —" if ml["mcc_summ"] is None else f"## {ml['mcc_summ']:+.2f}")
        scols[0].caption(f"{ml['date'].strftime('%Y-%m-%d')} · NYSE A-D Summation")
        scols[1].markdown("**PRIOR SUMM**")
        scols[1].markdown("## —" if ml["prior_mcc_summ"] is None else f"## {ml['prior_mcc_summ']:+.2f}")
        scols[1].caption("prior day")
        scols[2].markdown("**SUMM change**")
        scols[2].markdown("## —" if ml["summ_change"] is None else f"## {ml['summ_change']:+.2f}")
        scols[2].caption("today minus prior")

        summ_hist = dd.mcc_summ_history(obs)
        osc_s = obs["mcc_osc"].dropna().sort_index()
        if len(summ_hist) or len(osc_s):
            mfig = make_subplots(
                rows=2, cols=1, shared_xaxes=True, row_heights=[0.45, 0.55], vertical_spacing=0.06,
                specs=[[{}], [{"secondary_y": True}]],
            )
            if len(osc_s):
                mfig.add_trace(
                    go.Bar(x=osc_s.index, y=osc_s.values, name="McC OSC",
                           marker_color=["#34A853" if v >= 0 else "#E05252" for v in osc_s.values]),
                    row=1, col=1,
                )
            if len(summ_hist):
                mfig.add_trace(
                    go.Scatter(x=summ_hist.index, y=summ_hist["summ"], mode="lines", name="McC SUMM",
                               line=dict(color="#5B8DEF", width=2), fill="tozeroy", fillcolor="rgba(91,141,239,0.10)"),
                    row=2, col=1, secondary_y=False,
                )
                spy_ov = closes["spy_close"].dropna()
                spy_ov = spy_ov.loc[spy_ov.index >= summ_hist.index.min()]
                mfig.add_trace(
                    go.Scatter(x=spy_ov.index, y=spy_ov.values, mode="lines", name="SPY (right)",
                               line=dict(color="rgba(232,234,237,0.40)", width=1.2)),
                    row=2, col=1, secondary_y=True,
                )
                mfig.add_hline(y=0, line_dash="dash", line_color="#E05252", row=2, col=1, secondary_y=False)
            _style_fig(mfig, "McClellan Oscillator (top) & Summation Index vs SPY (bottom)", height=420)
            mfig.update_yaxes(title_text="OSC", row=1, col=1)
            mfig.update_yaxes(title_text="SUMM", row=2, col=1, secondary_y=False)
            mfig.update_yaxes(title_text="SPY", showgrid=False, row=2, col=1, secondary_y=True)
            st.plotly_chart(mfig, width="stretch")

    # --- Bear Catcher (BCC)
    st.subheader("Bear Catcher (BCC)")
    if bcc["bcc"] is None:
        st.write(f"No reading — building history: {bcc['n_nahl']} of 9 $NAHL closes stored.")
    else:
        _bull = sum(1 for b in (bcc["sma"], bcc["nhnl"], bcc["dbe"]) if b == 1)
        st.markdown(
            f"<div class='hg-hero'><div class='hg-hero-val' style='color:{bcc_col}'>{bcc['bcc']}</div>"
            f"<div><div style='font-size:18px;font-weight:700'>{bcc['interpretation']}</div>"
            f"<div style='color:#9AA4B2;font-size:13px'>{bcc['date'].strftime('%Y-%m-%d')} · {_bull} of 3 components bullish · "
            f"SMA {bcc['sma']}×1 + NHNL {bcc['nhnl']}×2 + DBE {bcc['dbe']}×4</div></div></div>",
            unsafe_allow_html=True,
        )
        ccols = st.columns(3)
        ccols[0].markdown("**SMA slope — SPY 200-day**")
        ccols[0].markdown(f"## {'BULLISH' if bcc['sma'] == 1 else 'BEARISH'}")
        ccols[0].caption(f"SMA200 ${bcc['sma200_today']:,.2f} vs ${bcc['sma200_lag']:,.2f} ({bcc['sma200_lag_date'].strftime('%Y-%m-%d')})")
        ccols[1].markdown("**NH/NL breadth — Nasdaq**")
        ccols[1].markdown(f"## {'BULLISH' if bcc['nhnl'] == 1 else 'BEARISH'}")
        ccols[1].caption(f"9-day WMA {bcc['nahl_wma9']:+,.2f} (close {bcc['nahl_close']:+,.0f})")
        ccols[2].markdown("**DBE — 99-day high**")
        ccols[2].markdown(f"## {'BULLISH' if bcc['dbe'] == 1 else 'BEARISH'}")
        ccols[2].caption(
            "no new 99-day high in last 99 days" if bcc["last_new_high"] is None
            else f"last high {bcc['last_new_high'].strftime('%Y-%m-%d')} ({bcc['days_since_new_high']}d ago · {bcc['new_highs_in_window']} in 99d)"
        )
        with st.expander("BCC 0–7 Scale Reference & Daily History"):
            _interp = pd.DataFrame([
                {"BCC": v, "Interpretation": label, "": "◀ current" if v == bcc["bcc"] else ""}
                for v, label in BCC_INTERPRETATIONS.items()
            ])
            st.dataframe(_interp, width="stretch", hide_index=True)
            _hist = dd.bcc_history(closes["spy_close"], obs)
            if len(_hist):
                _h = _hist.reset_index().copy()
                _h["Date"] = _h["date"].dt.strftime("%Y-%m-%d")
                for _col, _name in (("sma", "SMA"), ("nhnl", "NH/NL"), ("dbe", "DBE")):
                    _h[_name] = _h[_col].map(lambda b: "Bull" if b == 1 else "Bear")
                st.dataframe(_h[["Date", "bcc", "SMA", "NH/NL", "DBE"]].rename(columns={"bcc": "BCC"}).sort_values("Date", ascending=False),
                             width="stretch", hide_index=True)

    # --- Top Gauge + Equal-Weight Participation
    st.subheader("Top Gauge")
    if tg["building_history"]:
        st.write("No reading — building history: a new 99-day high needs 99 prior closes.")
    else:
        _since = "today" if tg["days_since_last_fire"] == 0 else (
            f"{tg['days_since_last_fire']} trading days ago" if tg["days_since_last_fire"] is not None else "never fired"
        )
        _ushl_txt = f"$USHL {tg['ushl']:+.0f}" if tg["ushl"] is not None else "$USHL no reading"
        st.markdown(
            f"<div class='hg-hero'><div class='hg-hero-val' style='color:{tg_col}'>{'FIRING' if tg['firing'] else 'SILENT'}</div>"
            f"<div><div style='font-size:17px;font-weight:700'>QQQ new 99-day high with $USHL below zero</div>"
            f"<div style='color:#9AA4B2;font-size:13px'>{tg['date'].strftime('%Y-%m-%d')} · last fire {_since} · "
            f"QQQ ${tg['qqq_close']:,.2f} · {_ushl_txt}</div></div></div>",
            unsafe_allow_html=True,
        )
        st.markdown("**Equal-weight participation — average stock vs index (display only)**")
        _pcols = st.columns(2)
        for _col, _key, _label in ((_pcols[0], "qqq", "QQQE / QQQ"), (_pcols[1], "rsp", "RSP / SPY")):
            _r = part[_key]
            if _r["value"] is None:
                _col.write(f"{_label}: no reading")
                continue
            _below = "—" if _r["pct_below_99d_high"] is None else (
                "at 99-day high" if _r["pct_below_99d_high"] == 0 else f"{abs(_r['pct_below_99d_high']):.2f}% below 99d high"
            )
            _vsma = "—" if _r["pct_vs_50d_ma"] is None else f"{_r['pct_vs_50d_ma']:+.2f}% vs 50d MA"
            _col.write(f"{_label}: **{_r['value']:.4f}** · {_below} · {_vsma}")

        ph = dd.participation_history(
            pcloses["qqqe_close"], pcloses["qqq_close"],
            pcloses["rsp_close"], pcloses["spy_close"],
        )
        if len(ph):
            pfig = go.Figure()
            pfig.add_trace(go.Scatter(x=ph.index, y=ph["qqq_pct_below_99d_high"], name="QQQE/QQQ % below 99d high", line=dict(color="#5B8DEF", width=1.7)))
            pfig.add_trace(go.Scatter(x=ph.index, y=ph["rsp_pct_below_99d_high"], name="RSP/SPY % below 99d high", line=dict(color="#34A853", width=1.7)))
            _style_fig(pfig, "Equal-Weight Participation — % Below 99-Day High (corroboration only)", y_title="%", height=290)
            st.plotly_chart(pfig, width="stretch")

        with st.expander("Top Gauge Fire History (QQQ, SPY Confirming, Secondary Readout)"):
            for title, fn_df, price_col, br_col, br_lbl in (
                ("QQQ Fires", dd.top_gauge_history(closes["qqq_close"], obs), "QQQ close", "ushl", "$USHL"),
                ("SPY Confirming Leg", dd.top_gauge_spy_history(closes["spy_close"], obs), "SPY close", "ushl", "$USHL"),
                ("Secondary Readout (SPY + $SPXA50R < 50)", dd.top_gauge_secondary_history(closes["spy_close"], obs), "SPY close", "spxa50r", "$SPXA50R"),
            ):
                st.markdown(f"**{title}**")
                if len(fn_df):
                    t = fn_df.reset_index().copy()
                    t["Date"] = t["date"].dt.strftime("%Y-%m-%d")
                    t[price_col] = t["close"].map(lambda v: f"${v:,.2f}")
                    t[br_lbl] = t[br_col].map(lambda v: f"{v:+.0f}" if br_col == "ushl" else f"{v:.1f}")
                    t["Drawdown (20 sessions)"] = t["drawdown_20"].map(lambda v: "—" if pd.isna(v) else f"{v * 100:+.2f}%")
                    st.dataframe(t[["Date", price_col, br_lbl, "Drawdown (20 sessions)"]], width="stretch", hide_index=True)
                else:
                    st.write("No fires yet.")

    # --- Hindenburg Omen
    st.subheader("Hindenburg Omen")
    if hb["building_history"]:
        st.write("No reading — building history.")
    else:
        _since = "never fired" if hb["days_since_last_fire"] is None else (
            "today" if hb["days_since_last_fire"] == 0 else f"{hb['days_since_last_fire']} days ago"
        )
        st.markdown(
            f"<div class='hg-hero'><div class='hg-hero-val' style='color:{hb_col}'>{hb['status']}</div>"
            f"<div><div style='font-size:17px;font-weight:700'>NYSE new highs and lows both ≥ 2.2% of issues traded</div>"
            f"<div style='color:#9AA4B2;font-size:13px'>{hb['date'].strftime('%Y-%m-%d')} · last fire {_since} · "
            f"{hb['fires_in_window']} fire(s) in last 36 days</div></div></div>",
            unsafe_allow_html=True,
        )
        _c = hb["conditions"]
        _cond = pd.DataFrame([
            {"Condition": "New highs & lows each ≥ 2.2%", "Latest": f"NH {fmt(_c['nh_pct'])}% · NL {fmt(_c['nl_pct'])}%", "Met": "✓" if _c["c1"] else "✗"},
            {"Condition": "^NYA 50-day MA rising", "Latest": "—" if _c["ma_rising"] is None else ("Rising" if _c["ma_rising"] else "Not rising"), "Met": "✓" if _c["c2"] else "✗"},
            {"Condition": "McClellan Oscillator < 0", "Latest": fmt(_c["mcc_osc"], 3), "Met": "✓" if _c["c3"] else "✗"},
            {"Condition": "New highs ≤ 2 × new lows", "Latest": "—" if hb["highs"] is None or hb["lows"] is None else f"{hb['highs']:.0f} ≤ {2 * hb['lows']:.0f}", "Met": "✓" if _c["c4"] else "✗"},
        ])
        st.dataframe(_cond, width="stretch", hide_index=True)
        with st.expander("Hindenburg Omen Fire History"):
            _hh = dd.hindenburg_history(nya, obs)
            if len(_hh):
                _h = _hh.reset_index().copy()
                _h["Date"] = _h["date"].dt.strftime("%Y-%m-%d")
                st.dataframe(_h, width="stretch", hide_index=True)
            else:
                st.write("No fires in stored history — history builds from Nov 16, 2026.")

    # --- Yield Curve
    st.subheader("Yield Curve (3M–10Y)")
    if yc["date"] is None:
        st.write("No reading — no ^IRX / ^TNX closes stored yet.")
    else:
        _last_inv = "never" if yc["last_inversion_date"] is None else f"{yc['last_inversion_date'].strftime('%Y-%m-%d')} ({yc['months_since_last_inversion']:.1f} months ago)"
        st.markdown(
            f"<div class='hg-hero'><div class='hg-hero-val' style='color:{yc_col};font-size:28px'>{yc['status']}</div>"
            f"<div><div style='font-size:15px;font-weight:600'>^IRX {yc['irx']:.3f}% · ^TNX {yc['tnx']:.3f}% · Spread {yc['spread']:+.2f}pp</div>"
            f"<div style='color:#9AA4B2;font-size:13px'>{yc['date'].strftime('%Y-%m-%d')} · last inversion {_last_inv} · "
            f"{yc['inversion_days_in_window']} inversion days in trailing 24m</div></div></div>",
            unsafe_allow_html=True,
        )
        _ycr = dd.yield_curve_recent(irx, tnx)
        if len(_ycr):
            _yfig = go.Figure()
            _yfig.add_trace(go.Scatter(x=_ycr.index, y=_ycr["spread"].values, mode="lines", name="Spread (3M − 10Y)",
                                       line=dict(color="#5B8DEF", width=1.6), fill="tozeroy", fillcolor="rgba(91,141,239,0.08)"))
            _yfig.add_hline(y=0, line_dash="dash", line_color="#E05252", annotation_text="inversion > 0", annotation_position="right")
            _style_fig(_yfig, "3M–10Y Spread — Trailing 10 Years (pp)", y_title="pp", height=320)
            st.plotly_chart(_yfig, width="stretch")
        with st.expander("Yield Curve Merged Inversion Episodes (1962–Present)"):
            _yh = dd.yield_curve_history(irx, tnx)
            if len(_yh):
                _e = _yh.reset_index().copy()
                _e["Start"] = _e["start"].dt.strftime("%Y-%m-%d")
                _e["End"] = _e["end"].dt.strftime("%Y-%m-%d")
                _e["Max spread"] = _e["max_spread"].map(lambda v: f"{v:+.2f}pp")
                _e["Max spread date"] = _e["max_spread_date"].dt.strftime("%Y-%m-%d")
                st.dataframe(_e[["Start", "End", "span_days", "inverted_days", "Max spread", "Max spread date"]].rename(
                    columns={"span_days": "Span (days)", "inverted_days": "Inverted days"}), width="stretch", hide_index=True)

    # --- ESBD overview
    st.subheader("Extremely Simple Bottom Detector (ESBD)")
    if esbd["value"] is None:
        st.write("No reading — no WSJ diary data stored yet.")
    else:
        ecols = st.columns(3)
        ecols[0].metric(f"ESBD ({esbd['date'].strftime('%Y-%m-%d')})", f"{esbd['value']:+.2f}%")
        ecols[1].metric("Original (fixed)", esbd["fixed"])
        ecols[2].metric("Current (statistical)", esbd["statistical"])

    # --- VIX 20y episodes (collapsible so Overview stays tight)
    with st.expander("VIX Capitulation — 20-Year Episode Tables & Bullish Triggers"):
        _ve = dd.vix_episodes(vf)
        _vix_labels = {
            "vix_close": "VIX Close", "sma10": "10d SMA", "pct_vs_sma": "% vs 10d SMA",
            "pct_vs_21d_low": "% vs 21d low", "vix3m": "VIX3M", "ratio": "Ratio VIX/VIX3M",
        }
        v_grid = st.columns(3)
        for i, (key, label) in enumerate(_vix_labels.items()):
            _rows = _ve.get(key, [])
            if _rows:
                with v_grid[i % 3]:
                    st.markdown(f"**{label}**")
                    st.dataframe(pd.DataFrame(_rows, columns=["Date", label]), width="stretch", hide_index=True)
        _vt = dd.vix_trigger_episodes(vf)
        if _vt:
            st.markdown("**Bullish-signal episodes (all 3 conditions held)**")
            _tdf = pd.DataFrame(_vt)
            _tdf.columns = ["First", "Last", "Trigger days", "Max VIX close"]
            st.dataframe(_tdf, width="stretch", hide_index=True)

    # --- Band status table with filter
    st.subheader("Signal bands — every indicator, latest reading")
    b_filter = st.radio("Filter bands", ["All (30)", "Extremes only", "Active (non-neutral)", "No reading"], horizontal=True)
    show = bands[["label", "description", "group", "freq", "value", "band", "last_date"]].copy()
    if b_filter == "Extremes only":
        show = show[show["band"].str.lower().str.contains("extreme", na=False)]
    elif b_filter == "Active (non-neutral)":
        show = show[~show["band"].isin(["Neutral", "No reading", "No band in workbook"])]
    elif b_filter == "No reading":
        show = show[show["band"] == "No reading"]
    show["value"] = show["value"].map(lambda v: fmt(v))
    show["last_date"] = show["last_date"].dt.strftime("%Y-%m-%d")
    show.columns = ["Indicator", "What it is", "Group", "Freq", "Value", "Band", "Last value"]
    st.dataframe(show, width="stretch", hide_index=True)

    # --- Moving averages at a glance
    st.subheader("Moving averages vs price")
    mcols = st.columns(3)
    for col, ticker in zip(mcols, ("QQQ", "SPY", "IWM")):
        ma = load_ma(ticker)
        status = dd.ma_status(ma)
        last_close = ma["close"].iloc[-1]
        lines = [f"<div class='hg-cockpit-card'><div class='hg-cockpit-title'>{ticker} — Close {last_close:,.2f}</div>"]
        for _, r in status.iterrows():
            above = r["vs_price"] == "above"
            c_hex = "#34A853" if above else "#E05252"
            arrow = "▲" if above else "▼"
            lines.append(
                f"<div class='hg-row'><span class='k'>{r['average']}</span>"
                f"<span class='v' style='color:{c_hex}'>{r['value']:,.2f} ({arrow} {r['distance_pct']:+.1f}%)</span></div>"
            )
        lines.append("</div>")
        col.markdown("".join(lines), unsafe_allow_html=True)
    st.caption("SMA uses the workbook's calendar-window definition ([TODAY()−N, TODAY()]); EMA is SMA-seeded and same-day.")


def page_breadth(obs, closes, bands):
    st.markdown("### Market breadth & Cross-Universe Heatmap")
    # Cross-Universe Breadth Heatmap
    bmap = bands.set_index("indicator")
    hm_rows = []
    for u, codes in dd.UNIVERSES.items():
        row = {"Universe": u}
        for col_lbl, c in zip(("FD (5d)", "TW (20d)", "FI (50d)", "TH (200d)", "Bullish %"), codes):
            if c is None or c not in obs.columns:
                row[col_lbl] = "—"
            else:
                s = obs[c].dropna()
                val = fmt(float(s.iloc[-1]), 1) + "%" if len(s) else "—"
                b_lbl = bmap.at[c, "band"] if c in bmap.index else ""
                row[col_lbl] = f"{val} ({b_lbl})" if b_lbl and b_lbl not in ("Neutral", "No band in workbook") else val
        hm_rows.append(row)
    st.dataframe(pd.DataFrame(hm_rows), width="stretch", hide_index=True)

    c1, c2 = st.columns([2, 1])
    universe = c1.selectbox("Universe", list(dd.UNIVERSES), index=0)
    ov_spy = c2.checkbox("Overlay SPY close", value=True)
    fd, tw, fi, th, bp = dd.UNIVERSES[universe]
    spy_s = closes["spy_close"] if ov_spy else None
    fig = line_chart(
        obs, [fd, tw, fi, th], f"{universe} breadth — FD / TW / FI / TH",
        hlines=[(20, "20", "#34A853"), (80, "80", "#E05252")],
        y_title="% of stocks", spy_series=spy_s,
    )
    st.plotly_chart(fig, width="stretch")
    if bp:
        fig2 = line_chart(
            obs, [bp], f"{universe} — {INDICATORS[bp]['label']}",
            hlines=[(20, "20", "#34A853"), (80, "80", "#E05252")],
            y_title="%", spy_series=spy_s, height=320,
        )
        st.plotly_chart(fig2, width="stretch")

    st.subheader("Latest breadth readings")
    rows = []
    for code in (fd, tw, fi, th, bp):
        if code is None:
            continue
        v = obs[code].dropna()
        rows.append({
            "Indicator": INDICATORS[code]["label"],
            "Value": fmt(v.iloc[-1]) if len(v) else "—",
            "Date": v.index[-1].strftime("%Y-%m-%d") if len(v) else "—",
            "1-wk ago": fmt(v.iloc[-6]) if len(v) > 5 else "—",
            "Min (history)": fmt(v.min()),
            "Max (history)": fmt(v.max()),
        })
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    # Fixed Split-Scale Other Breadth Gauges ($USHL on top, 0-100% below)
    st.subheader("Other breadth gauges (split-scale: $USHL vs 0–100%)")
    gfig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.42, 0.58], vertical_spacing=0.06)
    u_s = obs["ushl"].dropna()
    gfig.add_trace(
        go.Bar(x=u_s.index, y=u_s.values, name="$USHL (net highs-lows)",
               marker_color=["rgba(52,168,83,0.75)" if v >= 0 else "rgba(224,82,82,0.75)" for v in u_s.values]),
        row=1, col=1,
    )
    for i, code in enumerate(["t2108", "naa200r", "mmfi", "spxa50r"]):
        s = obs[code].dropna()
        gfig.add_trace(
            go.Scatter(x=s.index, y=s.values, mode="lines", name=INDICATORS[code]["label"],
                       line=dict(color=PALETTE[i % len(PALETTE)], width=1.6)),
            row=2, col=1,
        )
    _style_fig(gfig, "$USHL (top) vs Percentage Breadth Gauges (bottom)", height=470)
    gfig.update_yaxes(title_text="$USHL", row=1, col=1)
    gfig.update_yaxes(title_text="% (0–100)", range=[0, 100], row=2, col=1)
    st.plotly_chart(gfig, width="stretch")

    # ESBD
    st.subheader("Extremely Simple Bottom Detector (ESBD)")
    esbd = dd.esbd_latest(obs)
    series = dd.esbd_series(obs)
    if esbd["value"] is None:
        st.write("No reading — no WSJ diary data stored yet.")
    else:
        st.markdown(
            f"**Latest — {esbd['date'].strftime('%Y-%m-%d')}: {esbd['value']:+.2f}%** "
            f"({esbd['highs']:.0f} highs, {esbd['lows']:.0f} lows, {esbd['issues']:.0f} issues) · "
            f"Fixed: **{esbd['fixed']}** · Statistical: **{esbd['statistical']}**"
        )
        if len(series):
            fig4 = go.Figure()
            s = series["esbd"]
            fig4.add_trace(go.Scatter(x=s.index, y=s.values, mode="lines+markers", name="ESBD %", line=dict(color="#5B8DEF", width=2)))
            fig4.add_hline(y=-16.67, line_dash="dash", line_color="#E8B33D", annotation_text="Minor −16.67%", annotation_position="right")
            fig4.add_hline(y=-33.33, line_dash="dash", line_color="#E05252", annotation_text="Major −33.33%", annotation_position="right")
            _style_fig(fig4, "ESBD History — Fixed Bottom Lines", y_title="%", height=350)
            st.plotly_chart(fig4, width="stretch")
            hist = series.reset_index().rename(columns={"date": "Date", "highs": "New highs", "lows": "New lows", "issues": "Issues traded", "esbd": "ESBD %"})
            hist["Date"] = pd.to_datetime(hist["Date"]).dt.strftime("%Y-%m-%d")
            st.dataframe(hist.sort_values("Date", ascending=False), width="stretch", hide_index=True)


def page_ma(obs, closes, wb_ma):
    st.markdown("### Moving averages — QQQ / SPY / IWM")
    st.caption("SMA 50/20/10 use the workbook's calendar-window mean [TODAY()−N, TODAY()] (~36/15/7 bars). EMA 50/20/8 are SMA-seeded and same-day.")
    c1, c2 = st.columns(2)
    ticker = c1.selectbox("Ticker", ["QQQ", "SPY", "IWM"], index=0)
    span = c2.selectbox("Range", ["3 months", "6 months", "1 year", "All history"], index=1)
    ma = load_ma(ticker)
    days = {"3 months": 92, "6 months": 183, "1 year": 365, "All history": 10_000}[span]
    view = ma[ma.index >= ma.index.max() - pd.Timedelta(days=days)]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=view.index, y=view["close"], mode="lines", name=f"{ticker} close", line=dict(color="#E8EAED", width=2.2)))
    for col, color, dash in (
        ("sma50", "#5B8DEF", "solid"), ("sma20", "#5B8DEF", "dash"), ("sma10", "#5B8DEF", "dot"),
        ("ema50", "#E8B33D", "solid"), ("ema20", "#E8B33D", "dash"), ("ema8", "#E8B33D", "dot"),
    ):
        s = view[col].dropna()
        fig.add_trace(go.Scatter(x=s.index, y=s.values, mode="lines", name=col.upper(), line=dict(color=color, dash=dash, width=1.4)))
    _style_fig(fig, f"{ticker} — Price, Calendar-Window SMA & Same-Day EMA", y_title="Price", height=450)
    st.plotly_chart(fig, width="stretch")

    st.subheader("Latest averages vs price")
    status = dd.ma_status(ma)
    status["vs_price"] = status["vs_price"].map({"above": "▲ Price above", "below": "▼ Price below"})
    status.columns = ["Average", "Value", "Position", "Distance %"]
    st.dataframe(status, width="stretch", hide_index=True)

    with st.expander("Audit: Workbook snapshot vs recomputed (as of 2026-11-13)"):
        wb = wb_ma.set_index("ticker").loc[ticker]
        asof = pd.Timestamp("2026-11-15")
        calc_close = ma.loc[ma.index <= "2026-11-13", "close"].iloc[-1]
        calc_sma = {p: sma_workbook(ma["close"], asof, p) for p in (50, 20, 10)}
        calc_ema = {p: ma.loc[ma.index <= "2026-11-13", f"ema{p}"].iloc[-1] for p in (50, 20, 8)}
        rows = [
            {"Average": lbl, "Workbook": fmt(wb_v), "Recomputed": fmt(calc_v), "Diff": fmt(calc_v - wb_v)}
            for lbl, wb_v, calc_v in (
                ("Price", wb["price"], calc_close),
                ("SMA 50", wb["sma50"], calc_sma[50]),
                ("SMA 20", wb["sma20"], calc_sma[20]),
                ("SMA 10", wb["sma10"], calc_sma[10]),
                ("EMA 50", wb["ema50"], calc_ema[50]),
                ("EMA 20", wb["ema20"], calc_ema[20]),
                ("EMA 8", wb["ema8"], calc_ema[8]),
            )
        ]
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        st.caption("SMA matches to the cent. EMA differs by ≤$1.48 (0.21%) due to workbook 1-day lag and zero seed.")


def page_extremes(obs, extr):
    st.markdown("### Extreme values observed")
    st.caption(
        "Hand-maintained min/max table from the workbook, showing each indicator's most recent "
        "stored reading and its reading date. Discontinued series (Bull-Bear, CPC) are flagged "
        "and excluded from current extreme warnings."
    )
    stale = dd.staleness(obs)
    disc_codes = set(stale["discontinued"].keys())
    rows = []
    near_labels = []
    for _, r in extr.iterrows():
        code = r["indicator"]
        s = obs[code].dropna() if code in obs.columns else pd.Series(dtype=float)
        cur = float(s.iloc[-1]) if len(s) else None
        rdate = s.index[-1].strftime("%Y-%m-%d") if len(s) else "—"
        lo, hi = r["min_value"], r["max_value"]
        pos = None
        if cur is not None and pd.notna(lo) and pd.notna(hi) and hi > lo:
            pos = (cur - lo) / (hi - lo) * 100
        label = INDICATORS.get(code, {}).get("label", code)
        if code in disc_codes:
            label = f"{label} [discontinued]"
        elif pos is not None and (pos <= 10 or pos >= 90):
            near_labels.append(f"{label} ({pos:.0f}%)")
        rows.append({
            "Indicator": label,
            "Min": fmt(lo),
            "Max": fmt(hi),
            "Latest": fmt(cur),
            "Reading date": rdate,
            "Position in range": f"{pos:.1f}%" if pos is not None else "—",
            "Notes": r["notes"] or "",
        })
    if near_labels:
        st.warning("Near a historical extreme: " + " · ".join(near_labels))
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)


def page_historical(obs, events):
    st.markdown("### Historical Lab")
    st.caption("Compare indicators across regimes with scale normalization and macro calendar markers.")
    all_codes = [c for c in obs.columns if c not in ("qqq_pct", "spy_pct", "iwm_pct", "vix_pct")]
    bundles = {
        "Default": ["ndfd", "composite_bullish_pct", "fear_greed", "vix_close"],
        "Capitulation Bundle": ["vix_close", "nctw", "ndfd", "esbd", "nahl"],
        "Narrowing Top Bundle": ["qqq_close", "ushl", "spxa50r", "mcc_summ"],
        "Sentiment Extremes": ["fear_greed", "naaim", "aaii_spread", "t2108"],
    }
    b_col, s_col = st.columns(2)
    bundle = b_col.selectbox("Quick bundle", list(bundles.keys()), index=0)
    scale_mode = s_col.selectbox("Scale mode", ["Indexed to 100 (start = 100)", "Z-Score (Std Dev)", "Raw values"], index=0)

    codes = st.multiselect(
        "Indicators", all_codes,
        default=[c for c in bundles[bundle] if c in all_codes],
        format_func=lambda c: INDICATORS.get(c, {}).get("label", c),
    )
    col1, col2, col3 = st.columns([1, 1, 1.3])
    start = col1.date_input("From", value=pd.Timestamp("2025-04-01").date(), min_value=obs.index.min().date(), max_value=obs.index.max().date())
    end = col2.date_input("To", value=obs.index.max().date(), min_value=obs.index.min().date(), max_value=obs.index.max().date())
    preset = col3.selectbox("Or jump to", ["Custom range", "Tariff crash — Mar 31 to Apr 9, 2025", "Last 3 months", "Year to date 2026", "All history"])
    if preset.startswith("Tariff"):
        start, end = pd.Timestamp("2025-03-31").date(), pd.Timestamp("2025-04-09").date()
    elif preset == "Last 3 months":
        start, end = (obs.index.max() - pd.Timedelta(days=92)).date(), obs.index.max().date()
    elif preset.startswith("Year to date"):
        start, end = pd.Timestamp("2026-01-02").date(), obs.index.max().date()
    elif preset == "All history":
        start, end = obs.index.min().date(), obs.index.max().date()

    view = obs.loc[str(start):str(end)].copy()
    if codes:
        plot_df = pd.DataFrame(index=view.index)
        for c in codes:
            s = view[c].dropna()
            if not len(s):
                continue
            if scale_mode.startswith("Indexed"):
                base = abs(float(s.iloc[0])) or 1.0
                plot_df[c] = (s / base) * 100.0
            elif scale_mode.startswith("Z-Score"):
                sd = float(s.std(ddof=1)) if len(s) > 1 else 1.0
                plot_df[c] = (s - float(s.mean())) / (sd or 1.0)
            else:
                plot_df[c] = s
        fig = line_chart(plot_df, codes, f"Historical Comparison — {scale_mode}", y_title=scale_mode, height=430)
        ev = events[(events["date"] >= pd.Timestamp(start)) & (events["date"] <= pd.Timestamp(end))]
        for _, e in ev.head(20).iterrows():
            fig.add_vline(x=e["date"], line_dash="dot", line_color="#687385",
                          annotation_text=str(e["text"])[:24], annotation_position="top")
        st.plotly_chart(fig, width="stretch")

    st.subheader("Events in range")
    ev = events[(events["date"] >= pd.Timestamp(start)) & (events["date"] <= pd.Timestamp(end))]
    if len(ev):
        ev_show = ev.copy()
        ev_show["date"] = ev_show["date"].dt.strftime("%Y-%m-%d")
        st.dataframe(ev_show, width="stretch", hide_index=True)
    else:
        st.write("No events recorded in this range.")


def page_explorer(obs, coverage):
    st.markdown("### Data explorer")
    st.caption("Every observation in the store, filterable. Blank means no reading that day — never zero.")
    groups = st.multiselect("Groups", sorted(coverage["group"].unique()), default=sorted(coverage["group"].unique()))
    codes = coverage[coverage["group"].isin(groups)]["indicator"].tolist()
    sel = st.multiselect("Indicators", codes, default=codes[:8], format_func=lambda c: INDICATORS.get(c, {}).get("label", c))
    col1, col2 = st.columns(2)
    start = col1.date_input("From", value=obs.index.min().date(), min_value=obs.index.min().date(), max_value=obs.index.max().date())
    end = col2.date_input("To", value=obs.index.max().date(), min_value=obs.index.min().date(), max_value=obs.index.max().date())
    view = obs.loc[str(start):str(end), sel].sort_index(ascending=False) if sel else pd.DataFrame()
    st.dataframe(view, width="stretch")
    st.download_button("Download filtered CSV", view.to_csv().encode(), "market_monitor.csv", "text/csv")
    with st.expander("Coverage — first/last reading per indicator"):
        cov = coverage.copy()
        for c in ("first", "last"):
            cov[c] = cov[c].dt.strftime("%Y-%m-%d")
        st.dataframe(cov, width="stretch", hide_index=True)


def page_events(thinking, events, tqqq):
    st.markdown("### Events & notes")
    st.subheader("Thinking — the market journal")
    th = thinking.sort_values("date", ascending=False)
    if len(th):
        th_show = th.copy()
        th_show["date"] = th_show["date"].dt.strftime("%Y-%m-%d")
        st.dataframe(th_show[["date", "text"]], width="stretch", hide_index=True)
    else:
        st.write("No Thinking notes.")

    st.subheader("Events — macro calendar")
    q = st.text_input("Filter macro events", placeholder="FOMC, CPI, PMI, NFP…")
    ev = events.sort_values("date", ascending=False)
    if q.strip():
        ev = ev[ev["text"].str.contains(q.strip(), case=False, na=False)]
    ev_show = ev.copy()
    ev_show["date"] = ev_show["date"].dt.strftime("%Y-%m-%d")
    st.dataframe(ev_show[["date", "text"]], width="stretch", hide_index=True)

    st.subheader("TQQQ position log (2025 sheet only)")
    st.caption("Discretionary log seeded at 100 on 2024-12-16. No TQQQ log exists for 2026.")
    if len(tqqq):
        fig = go.Figure()
        h = tqqq.dropna(subset=["holding"])
        fig.add_trace(go.Scatter(x=h["date"], y=h["holding"], mode="lines", name="Holding", line=dict(color="#5B8DEF", width=1.8)))
        _style_fig(fig, "TQQQ Holding Over Time", y_title="Shares", height=300)
        st.plotly_chart(fig, width="stretch")
        tq_show = tqqq.sort_values("date", ascending=False).copy()
        tq_show["date"] = tq_show["date"].dt.strftime("%Y-%m-%d")
        st.dataframe(tq_show, width="stretch", hide_index=True)


# ---------------------------------------------------------------- shell
def main():
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    obs, closes, pcloses, bands, extr, events, thinking, tqqq, wb_ma, coverage, vf = load_all()

    st.sidebar.title("Shiny's Market Monitor")
    page = st.sidebar.radio("Section", PAGES)
    st.sidebar.markdown("---")

    last = dd.latest_date(obs)
    first = obs.index.min()
    price_last = closes.dropna(how="all").index.max()
    st.sidebar.markdown(f"**Breadth through {last.strftime('%Y-%m-%d')}**")
    st.sidebar.caption(
        f"{len(obs)} trading days · {first.strftime('%Y-%m-%d')} → {last.strftime('%Y-%m-%d')} · "
        f"Prices through {price_last.strftime('%Y-%m-%d')}"
    )

    # Last local sync audit
    sync_rep = load_last_sync()
    if sync_rep:
        st.sidebar.markdown(
            f"**Last sync:** {'PASS' if sync_rep.get('ok') else 'FAILED'} "
            f"(`{str(sync_rep.get('finished_at', ''))[:16]}`)"
        )
        for k, s in (sync_rep.get("sources") or {}).items():
            st.sidebar.caption(f"· {k.upper()}: {s.get('status')} ({s.get('method')})")

    skip_sheets = st.sidebar.checkbox("Offline refresh (skip live sheet)", value=False)
    if st.sidebar.button("Refresh data"):
        with st.spinner("Refreshing workbook, prices, VIX, and static HTML…"):
            cmd = [sys.executable, str(ROOT / "scripts" / "sync_local.py"),
                   "--skip-scrape", "--no-prompt", "--skip-tests"]
            if skip_sheets:
                cmd.append("--skip-sheets")
            r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT))
        if r.returncode == 0:
            st.cache_data.clear()
            st.sidebar.success("Refreshed + rebuilt static HTML.")
            st.rerun()
        else:
            st.sidebar.error("Refresh failed — see output below.")
            st.sidebar.code((r.stderr or r.stdout)[-2000:])

    st.sidebar.markdown("---")
    st.sidebar.caption(
        "Run `sync.bat` for full 4-source Playwright sync + pytest verification + rebuild. "
        "Static HTML saved to `dashboard/index.html`."
    )
    st.title("Shiny's Market Monitor")

    if page == "Market Overview":
        page_overview(obs, closes, pcloses, bands, extr, wb_ma, vf)
    elif page == "Market Breadth":
        page_breadth(obs, closes, bands)
    elif page == "Moving Averages":
        page_ma(obs, closes, wb_ma)
    elif page == "Extreme Values":
        page_extremes(obs, extr)
    elif page == "Historical Analysis":
        page_historical(obs, events)
    elif page == "Data Explorer":
        page_explorer(obs, coverage)
    else:
        page_events(thinking, events, tqqq)


if __name__ == "__main__":
    main()

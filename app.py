"""Meeran's Market Monitor — Quantitative Macro & Regime Terminal.

Faithful to the workbook and docs/STATIC_BUILD_SPEC.md:
- Daily breadth/sentiment log with the workbook's conditional-formatting bands.
- Workbook-semantics SMA (calendar window) and SMA-seeded same-day EMA.
- Full suite of user-specified gauges: VIX Capitulation, $NAHL, $BPNYA,
  McClellan DVOL%/OSC/SUMM, Bear Catcher (BCC), Top Gauge + Equal-Weight
  Participation, Hindenburg Omen, Yield Curve 3M-10Y, and ESBD.
- Full 6-pillar Macro & Regime suite: Credit Spreads (HY OAS, HYG/IEF, LQD/IEF),
  Cross-Asset Leadership, Volatility/Chop/Correlation, Fed Liquidity/Dollar/Rates,
  Breadth Thrusts & Distribution Days, and Structural 200d SMA / 52w Drawdown.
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

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from market_monitor import dashboard_data as dd  # noqa: E402
from market_monitor.calcs import BCC_INTERPRETATIONS, sma_workbook, wma  # noqa: E402
from market_monitor.indicators import INDICATORS  # noqa: E402
from market_monitor.macro import build_daily_changes, build_macro_payload, build_timing_payload  # noqa: E402

st.set_page_config(
    page_title="Meeran's Market Monitor — Quant Terminal",
    layout="wide",
    page_icon="📈",
    initial_sidebar_state="expanded",
)

PAGES = [
    "Market Overview",
    "Macro & Regime",
    "Market Breadth",
    "Moving Averages",
    "Extreme Values",
    "Historical Analysis",
    "Data Explorer",
]
DARK = "plotly_dark"
PALETTE = ["#3B82F6", "#10B981", "#F59E0B", "#EF4444", "#A78BFA", "#06B6D4", "#F97316"]
GRID_RGBA = "rgba(148,163,184,0.08)"
SLATE_BAR = "rgba(100,116,139,0.42)"

CUSTOM_CSS = """
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600;700&display=swap');
  html, body, [class*="css"] {
    font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-variant-numeric: tabular-nums;
  }
  .block-container { padding-top: 1.1rem; padding-bottom: 2.5rem; }
  [data-testid="stMetricValue"] {
    font-family: "JetBrains Mono", ui-monospace, "SF Mono", Consolas, monospace;
    font-variant-numeric: tabular-nums;
  }
  .hg-strip {
    background: #0B0F17; border: 1px solid #1C2433; border-radius: 8px;
    padding: 9px 13px; margin: 6px 0 12px 0; display: flex; flex-wrap: wrap;
    gap: 7px; align-items: center; font-size: 12.5px;
  }
  .hg-pill {
    display: inline-flex; align-items: center; gap: 4px; padding: 1px 8px;
    border-radius: 5px; font-size: 11px; font-weight: 600; white-space: nowrap;
    font-family: "JetBrains Mono", ui-monospace, Consolas, monospace;
  }
  .hg-cockpit-card {
    background: #0E131C; border: 1px solid #1C2433; border-radius: 8px;
    padding: 11px 13px; height: 100%;
  }
  .hg-cockpit-title {
    font-size: 10.5px; text-transform: uppercase; letter-spacing: .07em;
    color: #64748B; font-weight: 700; border-bottom: 1px solid #1C2433;
    padding-bottom: 5px; margin-bottom: 7px;
  }
  .hg-row {
    display: flex; justify-content: space-between; align-items: center;
    padding: 2.5px 0; font-size: 12.5px; gap: 8px;
  }
  .hg-row .k { color: #94A3B8; }
  .hg-row .v { font-family: "JetBrains Mono", ui-monospace, Consolas, monospace; font-weight: 600; text-align: right; font-size: 12px; }
  .hg-hero {
    background: #0E131C; border: 1px solid #1C2433; border-radius: 8px;
    padding: 12px 16px; display: flex; align-items: center; gap: 18px;
    flex-wrap: wrap; margin-bottom: 10px;
  }
  .hg-hero-val {
    font-family: "JetBrains Mono", ui-monospace, Consolas, monospace;
    font-size: 34px; font-weight: 800; line-height: 1.05;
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
    wb_ma = dd.workbook_ma_snapshot(conn)
    coverage = dd.data_coverage(obs)
    vf = dd.vix_frame(conn)
    macro = build_macro_payload(conn, obs, closes)
    timing = build_timing_payload(conn, obs, closes)
    changes = build_daily_changes(obs, closes, macro, timing)
    conn.close()
    return obs, closes, pcloses, bands, extr, wb_ma, coverage, vf, macro, timing, changes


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
        title=dict(text=title, font=dict(family="Inter, sans-serif", size=13, color="#E2E8F0"), x=0.006, y=0.975, xanchor="left", yanchor="top"),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="#0E131C",
        font=dict(family="Inter, sans-serif", color="#94A3B8", size=11),
        height=height,
        hovermode="x unified",
        hoverlabel=dict(
            bgcolor="rgba(8,11,17,0.95)", bordercolor="#283347",
            font=dict(family="JetBrains Mono, monospace", size=11, color="#F1F5F9"),
        ),
        margin=dict(l=18, r=56, t=54, b=28),
        legend=dict(
            orientation="h", x=0.995, xanchor="right", y=1.02, yanchor="bottom",
            bgcolor="rgba(0,0,0,0)", font=dict(size=10.5, color="#94A3B8"),
        ),
    )
    fig.update_xaxes(
        gridcolor=GRID_RGBA, zeroline=False, showline=False,
        tickfont=dict(family="JetBrains Mono, monospace", size=10, color="#64748B"),
        showspikes=True, spikemode="across", spikesnap="cursor",
        spikecolor="rgba(148,163,184,0.35)", spikethickness=1, spikedash="dot",
    )
    fig.update_yaxes(
        side="right", gridcolor=GRID_RGBA, zeroline=False, showline=False,
        title_font=dict(family="JetBrains Mono, monospace", size=10, color="#64748B"),
        tickfont=dict(family="JetBrains Mono, monospace", size=10, color="#64748B"),
    )
    if y_title:
        fig.update_layout(yaxis_title=y_title)
    fig.add_annotation(
        text="Meeran's Market Monitor", xref="paper", yref="paper", x=0.005, y=0.015,
        xanchor="left", yanchor="bottom", showarrow=False,
        font=dict(family="JetBrains Mono, monospace", size=9.5, color="rgba(148,163,184,0.18)"),
    )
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
                line=dict(color=PALETTE[i % len(PALETTE)], width=1.8),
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
                name="SPY (left)",
                line=dict(color="rgba(241,245,249,0.34)", width=1.3),
            ),
            secondary_y=True,
        )
    for y, label, color in (hlines or []):
        fig.add_hline(y=y, line_dash="dash", line_color=color, line_width=1.15,
                      annotation_text=f" {label} ", annotation_position="top left",
                      annotation_bgcolor="rgba(8,11,17,0.85)",
                      annotation_font=dict(family="JetBrains Mono, monospace", size=9.5, color=color),
                      secondary_y=False)
    _style_fig(fig, title, y_title=y_title, height=height)
    if spy_series is not None and len(spy_series):
        fig.update_layout(margin=dict(l=54, r=56, t=54, b=28))
        fig.update_yaxes(title_text="SPY", side="left", showgrid=False, secondary_y=True)
    return fig


def fmt(v, nd=2):
    return "—" if v is None or pd.isna(v) else f"{v:,.{nd}f}"


def fmt_sign(v, nd=2, suffix=""):
    return "—" if v is None or pd.isna(v) else f"{v:+,.{nd}f}{suffix}"


# ---------------------------------------------------------------- pages
def page_overview(obs, closes, pcloses, bands, extr, wb_ma, vf, macro, timing, changes):
    last = dd.latest_date(obs)
    stale = dd.staleness(obs)
    price_date = closes.dropna(how="all").index.max()
    diverged = last.date() != price_date.date()

    div_badge = pill_html("Dates diverged", "#E8B33D") if diverged else pill_html("Dates aligned", "#34A853")
    age_col = "#E8B33D" if stale["calendar_days_old"] >= 4 else "#34A853"
    age_lbl = f"{stale['calendar_days_old']}d old"
    price_lbl = f"Prices: {price_date.strftime('%Y-%m-%d')}"
    macro_lbl = f"Macro: {macro.get('as_of') or 'No data'}"
    st.markdown(
        f"### As of **{last.strftime('%A, %B %d, %Y')}** &nbsp; "
        f"{pill_html(age_lbl, age_col)} &nbsp; "
        f"{pill_html(price_lbl, '#5B8DEF')} &nbsp; "
        f"{pill_html(macro_lbl, '#B07FE8')} &nbsp; {div_badge}",
        unsafe_allow_html=True,
    )
    st.caption(
        "Breadth and sentiment readings are manually transcribed (Barchart / StockCharts / CNN / "
        "NAAIM / AAII). Prices & cross-asset macro series come from Yahoo Finance and FRED. "
        "Signals are transparent, independent gauges only — no composite market-regime score is invented."
    )

    # Precompute gauges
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

    # Macro shortcuts
    m_cred = macro.get("credit", {})
    m_oas = m_cred.get("hy_oas", {})
    m_hyg = m_cred.get("hyg_ief", {})
    m_vol = macro.get("vol_regime", {})
    m_liq = macro.get("liquidity_rates", {})
    m_thr = macro.get("thrusts", {})
    m_zbt = m_thr.get("zbt", {})
    m_v90 = m_thr.get("volume_90pct", {})
    m_dist = m_thr.get("distribution", {})
    m_spy_d = m_dist.get("SPY", {})
    m_qqq_d = m_dist.get("QQQ", {})
    m_struct = {r["ticker"]: r for r in macro.get("structural", [])}
    m_qf = macro.get("quant_fragility", {})
    m_ar = m_qf.get("absorption_ratio", {})
    m_sv = m_qf.get("semivariance", {})
    absm = timing.get("abs_momentum", {})
    bsig = timing.get("bottom_signals", {})
    nl_w = bsig.get("nyse_new_lows", {})
    rsma = bsig.get("nasdaq_rsma42", {})
    gld_eq = timing.get("gold_equities", {})

    # --- Active Highlights Strip (pure facts, zero composite score)
    alerts = []
    if absm.get("long_spy") is False:
        alerts.append(pill_html(f"ABS MOMENTUM (SPY): CASH ({fmt_sign(absm.get('spread_pp'),2,'pp')})", "#E05252"))
    if gld_eq.get("long_spy") is False:
        alerts.append(pill_html(f"GOLD VS EQUITIES: LONG GLD ({fmt_sign(gld_eq.get('pct_vs_sma20'),1,'%')})", "#E8B33D"))
    elif gld_eq.get("flip_pending"):
        alerts.append(pill_html(f"SPY/GLD MONTH-END FLIP PENDING → {gld_eq.get('live_signal')}", "#E8B33D"))
    if nl_w.get("washout") is True:
        alerts.append(pill_html(f"NYSE NEW LOWS WASHOUT ({fmt(nl_w.get('pct'),2)}%)", "#E8B33D"))
    if rsma.get("in_market") is False:
        alerts.append(pill_html(f"NASDAQ RSMA42: CASH ({fmt(rsma.get('rsma42'),4)})", "#E05252"))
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
    # Macro alerts
    if m_zbt.get("triggered"):
        alerts.append(pill_html("ZWEIG BREADTH THRUST TRIGGERED", "#34A853"))
    elif m_zbt.get("armed"):
        alerts.append(pill_html("ZBT ARMED (< 40% in 10d)", "#E8B33D"))
    if (m_spy_d.get("active_count") or 0) >= 5:
        alerts.append(pill_html(f"SPY HEAVY DISTRIBUTION ({m_spy_d['active_count']}d)", "#E05252"))
    if (m_qqq_d.get("active_count") or 0) >= 5:
        alerts.append(pill_html(f"QQQ HEAVY DISTRIBUTION ({m_qqq_d['active_count']}d)", "#E05252"))
    if m_oas.get("bps") is not None and m_oas["bps"] >= 450:
        alerts.append(pill_html(f"HY OAS {m_oas['bps']:.0f} bps ({m_oas['tier']})", "#E05252" if m_oas["bps"] >= 600 else "#E8B33D"))
    if (m_vol.get("one_pct_days_20d") or 0) >= 5:
        alerts.append(pill_html(f"CHOPPY VOL: {m_vol['one_pct_days_20d']} × 1% DAYS (20d)", "#E8B33D"))
    tnx_v = (m_liq.get("tnx_velocity") or {}).get("vel_20d_bps")
    if tnx_v is not None and abs(tnx_v) >= 40:
        alerts.append(pill_html(f"10Y YIELD VELOCITY {tnx_v:+.0f} bps (20d)", "#E8B33D"))
    if m_ar.get("triggered"):
        alerts.append(pill_html(f"SECTOR FRAGILITY ΔAR {m_ar['delta_ar']:+.2f}σ", "#E05252"))
    if m_sv.get("triggered"):
        alerts.append(pill_html(f"BAD VOL DOMINANT (ASVR {m_sv['asvr_21d']:+.2f})", "#E05252"))

    for _, r in bands.iterrows():
        if "extreme" in str(r["band"]).lower():
            alerts.append(pill_html(f"{r['label']}: {r['band']} ({fmt(r['value'])})", r["color"]))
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
        + (" ".join(alerts) if alerts else f"<span style='color:#9AA4B2'>No extreme bands or active regime alerts on {last.strftime('%Y-%m-%d')}.</span>")
        + "</div>",
        unsafe_allow_html=True,
    )

    # --- What Changed Today? Diff Strip
    dc_flips = changes.get("flips") or []
    dc_bands = changes.get("band_changes") or []
    dc_movers = changes.get("movers") or []
    sev_col = {"alert": "#E05252", "warn": "#E8B33D", "bull": "#34A853", "info": "#5B8DEF"}
    chg_lines = [
        "<div class='hg-cockpit-card' style='margin:0 0 12px'>"
        "<div class='hg-cockpit-title' style='color:#5B8DEF;display:flex;justify-content:space-between'>"
        "<span>What Changed Today?</span>"
        f"<span style='color:#9AA4B2;font-weight:500'>{len(dc_flips)} regime/threshold · {len(dc_bands)} band transition(s)</span></div>"
    ]
    if dc_flips or dc_bands:
        for f in dc_flips:
            c_hex = sev_col.get(f["severity"], "#5B8DEF")
            chg_lines.append(
                f"<div style='font-size:12.5px;margin:3px 0'>{pill_html(f['category'], c_hex)} "
                f"<b>{f['title']}</b> <span style='color:#9AA4B2;font-family:monospace;font-size:11.8px'>{f['detail']}</span> "
                f"<span style='color:#687385;font-size:11px'>({f.get('date') or ''})</span></div>"
            )
        for b in dc_bands:
            chg_lines.append(
                f"<div style='font-size:12.5px;margin:3px 0'>{pill_html('Band', b['color'])} "
                f"<b>{b['label']}</b>: {b['from_band']} → {pill_html(b['to_band'], b['color'])} "
                f"<span style='color:#9AA4B2;font-family:monospace;font-size:11.8px'>{b['from_val']} → {b['to_val']}</span> "
                f"<span style='color:#687385;font-size:11px'>({b['date']})</span></div>"
            )
    else:
        chg_lines.append("<div style='color:#9AA4B2;font-size:12.5px'>No timing flips, macro threshold crossovers, or workbook band transitions on the latest session.</div>")
    if dc_movers:
        chips = " ".join(
            f"<span style='font-family:monospace;font-size:11.5px;padding:2px 7px;border-radius:6px;background:#1A202C;border:1px solid #242B3A;color:#9AA4B2'>"
            f"<b style='color:#E8EAED'>{m['label']}</b> "
            f"<span style='color:{'#34A853' if m['direction']=='up' else ('#E05252' if m['direction']=='down' else '#9AA4B2')}'>{m['delta_txt']}</span></span>"
            for m in dc_movers
        )
        chg_lines.append(f"<div style='display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;padding-top:7px;border-top:1px dashed #242B3A'>{chips}</div>")
    chg_lines.append("</div>")
    st.markdown("".join(chg_lines), unsafe_allow_html=True)

    # --- Prices
    st.subheader("Prices")
    price_defs = [("QQQ", "qqq_close"), ("SPY", "spy_close"), ("IWM", "iwm_close"), ("VIX", "vix_close")]
    pcols = st.columns(4)
    for c, (name, pc) in zip(pcols, price_defs):
        s = closes[pc].dropna()
        v = float(s.iloc[-1])
        ch = float(s.iloc[-1] / s.iloc[-2] - 1)
        c.metric(f"{name} ({s.index[-1].strftime('%m/%d')})", fmt(v), f"{ch * 100:+.2f}%")

    # --- 4-Column Macro + Breadth Command Cockpit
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
    spy_st = m_struct.get("SPY", {})
    oas_col = "#34A853" if (m_oas.get("bps") is not None and m_oas["bps"] < 350) else ("#E8B33D" if (m_oas.get("bps") is not None and m_oas["bps"] < 600) else "#E05252")
    fed_liq = m_liq.get("fed_liquidity", {})

    absm_col = "#34A853" if absm.get("long_spy") is True else ("#E05252" if absm.get("long_spy") is False else "#9AA0A6")
    nlw_col = "#E8B33D" if nl_w.get("washout") is True else ("#34A853" if nl_w.get("washout") is False else "#9AA0A6")
    rsma_col = "#34A853" if rsma.get("in_market") is True else ("#E05252" if rsma.get("in_market") is False else "#9AA0A6")
    gld_col = "#34A853" if gld_eq.get("long_spy") is True else ("#E8B33D" if gld_eq.get("long_spy") is False else "#9AA0A6")

    ck = st.columns(4)
    ck[0].markdown(
        "<div class='hg-cockpit-card'><div class='hg-cockpit-title'>Trend &amp; Structure</div>"
        f"<div class='hg-row'><span class='k'>Bear Catcher (BCC)</span><span class='v' style='color:{bcc_col}'>{bcc['bcc'] if bcc['bcc'] is not None else '—'} / 7</span></div>"
        f"<div class='hg-row'><span class='k'>Abs. Momentum (SPY)</span><span class='v' style='color:{absm_col}'>{absm.get('signal','—')} ({fmt_sign(absm.get('ret_252d_pct'),1,'%')} vs {fmt(absm.get('irx_pct'),2)}%)</span></div>"
        f"<div class='hg-row'><span class='k'>Gold vs Equities (20M)</span><span class='v' style='color:{gld_col}'>{gld_eq.get('signal','—')} ({fmt_sign(gld_eq.get('pct_vs_sma20'),1,'%')})</span></div>"
        f"<div class='hg-row'><span class='k'>QQQ / SPY / IWM &gt; MAs</span><span class='v'>{ma_counts['QQQ']}/6 · {ma_counts['SPY']}/6 · {ma_counts['IWM']}/6</span></div>"
        f"<div class='hg-row'><span class='k'>SPY vs 200d / 52w DD</span><span class='v'>{fmt_sign(spy_st.get('pct_vs_sma200'),1,'%')} · {fmt_sign(spy_st.get('dd_52w_pct'),1,'%')}</span></div>"
        f"<div class='hg-row'><span class='k'>$NAHL vs WMA9</span><span class='v' style='color:{'#34A853' if nl['bullish'] else '#E05252'}'>{'BULLISH' if nl['bullish'] else ('BEARISH' if nl['bullish'] is False else '—')}</span></div>"
        "</div>",
        unsafe_allow_html=True,
    )
    ck[1].markdown(
        "<div class='hg-cockpit-card'><div class='hg-cockpit-title'>Top &amp; Distribution</div>"
        f"<div class='hg-row'><span class='k'>Top Gauge (QQQ)</span><span class='v' style='color:{tg_col}'>{'FIRING' if tg['firing'] else 'SILENT'} ({tg['days_since_last_fire'] if tg['days_since_last_fire'] is not None else '—'}d)</span></div>"
        f"<div class='hg-row'><span class='k'>Hindenburg Omen</span><span class='v' style='color:{hb_col}'>{hb['status']}</span></div>"
        f"<div class='hg-row'><span class='k'>Dist. Days (SPY / QQQ)</span><span class='v'>{m_spy_d.get('active_count','—')} · {m_qqq_d.get('active_count','—')} (25d)</span></div>"
        f"<div class='hg-row'><span class='k'>QQQE · RSP vs 99d Hi</span><span class='v'>{fmt(part['qqq']['pct_below_99d_high'],1)}% · {fmt(part['rsp']['pct_below_99d_high'],1)}%</span></div>"
        f"<div class='hg-row'><span class='k'>Extreme High Bands</span><span class='v'>{dark_red_n} / 30</span></div>"
        "</div>",
        unsafe_allow_html=True,
    )
    ck[2].markdown(
        "<div class='hg-cockpit-card'><div class='hg-cockpit-title'>Bottom &amp; Thrusts</div>"
        f"<div class='hg-row'><span class='k'>VIX Capitulation</span><span class='v'>{'TRIGGERED' if (vl['close'] and vl['signal']['triggered']) else 'OFF'} ({v_held}/3)</span></div>"
        f"<div class='hg-row'><span class='k'>$BPNYA · ESBD</span><span class='v'>{bl['state'].upper() if bl['close'] is not None else '—'} · {fmt(esbd['value'],1)}%</span></div>"
        f"<div class='hg-row'><span class='k'>ZBT EMA(10)</span><span class='v'>{fmt(m_zbt.get('ema10_pct'),1)}%{' (ARMED)' if m_zbt.get('armed') else ''}</span></div>"
        f"<div class='hg-row'><span class='k'>90% Up / Dn Vol (20d)</span><span class='v'>{m_v90.get('up_90_last_20d',0)} Up · {m_v90.get('down_90_last_20d',0)} Dn</span></div>"
        f"<div class='hg-row'><span class='k'>NYSE NL · RSMA42</span><span class='v'><span style='color:{nlw_col}'>{nl_w.get('status','—')}</span> · <span style='color:{rsma_col}'>{rsma.get('status','—')}</span></span></div>"
        f"<div class='hg-row'><span class='k'>Extreme Low Bands</span><span class='v'>{dark_grn_n} / 30</span></div>"
        "</div>",
        unsafe_allow_html=True,
    )
    ck[3].markdown(
        "<div class='hg-cockpit-card'><div class='hg-cockpit-title'>Macro &amp; Credit Regime</div>"
        f"<div class='hg-row'><span class='k'>HY OAS · HYG/IEF 50d</span><span class='v' style='color:{oas_col}'>{fmt(m_oas.get('bps'),0)} bps · {fmt_sign(m_hyg.get('pct_vs_50d_ma'),1,'%')}</span></div>"
        f"<div class='hg-row'><span class='k'>3M–10Y · 10Y 20d Vel</span><span class='v' style='color:{yc_col}'>{fmt(yc['spread'])}pp · {fmt_sign(tnx_v,0,'bp')}</span></div>"
        f"<div class='hg-row'><span class='k'>HV20 · 1% Days (20d)</span><span class='v'>{fmt(m_vol.get('hv20'),1)}% · {m_vol.get('one_pct_days_20d','—')}d</span></div>"
        f"<div class='hg-row'><span class='k'>Corr(SPY,TLT) 60d</span><span class='v'>{fmt_sign((m_vol.get('spy_tlt_corr') or {}).get('value'),2)}</span></div>"
        f"<div class='hg-row'><span class='k'>Fed Net Liq · DXY</span><span class='v'>${fmt(fed_liq.get('net_bn'),0)}B · {fmt((m_liq.get('dxy') or {}).get('value'),1)}</span></div>"
        f"<div class='hg-row'><span class='k'>ΔAR (15d/1y) · ASVR 21d</span><span class='v'><span style='color:{'#E05252' if m_ar.get('triggered') else '#E8EAED'}'>{fmt_sign(m_ar.get('delta_ar'),2,'σ')}</span> · <span style='color:{'#E05252' if m_sv.get('triggered') else ('#34A853' if (m_sv.get('asvr_21d') or 0) > 0.35 else '#E8EAED')}'>{fmt_sign(m_sv.get('asvr_21d'),2)}</span></span></div>"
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

    # --- $NAHL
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

    # --- 1. Absolute Momentum (SPY) — 252-day return vs ^IRX T-bill rate
    st.subheader("Absolute Momentum (SPY) — 252-day return vs the T-bill rate")
    st.caption(
        "Gary Antonacci's absolute momentum (daily 252-bar SPY return vs ^IRX 13-week T-bill yield, unadjusted Yahoo closes). "
        "Return strictly above ^IRX = LONG SPY; at or below = CASH (exit to T-bills, not a short). Not a workbook band."
    )
    if absm.get("building_history") or absm.get("ret_252d_pct") is None:
        st.write("No reading — waiting for 252 prior SPY closes and ^IRX.")
    else:
        _lc = absm.get("last_cross")
        _lc_txt = (
            f"last cross {_lc['date']} ({_lc['from_state']} → {_lc['to_state']})"
            if _lc else "no cross in the scored window"
        )
        st.markdown(
            f"<div class='hg-hero'><div class='hg-hero-val' style='color:{absm_col};font-size:32px'>{absm['signal']}</div>"
            f"<div><div style='font-size:16px;font-weight:700'>{absm['headline']}</div>"
            f"<div style='color:#9AA4B2;font-size:13px'>Absolute Momentum (SPY) as of {absm['date']} · {_lc_txt}</div>"
            f"<div style='color:#E8EAED;font-size:13px;margin-top:4px;font-family:monospace'>"
            f"SPY 252d {absm['ret_252d_pct']:+.2f}% · ^IRX {absm['irx_pct']:.2f}% · "
            f"Spread {absm['spread_pp']:+.2f}pp · SPY ${absm['spy_close']:,.2f} · "
            f"Scored days {absm['scored_days']} (LONG {absm['long_days']} / CASH {absm['cash_days']})</div></div></div>",
            unsafe_allow_html=True,
        )
        _ah = absm.get("history") or []
        if _ah:
            _adf = pd.DataFrame(_ah)
            _adf["date"] = pd.to_datetime(_adf["date"])
            _afig = go.Figure()
            _afig.add_trace(go.Scatter(
                x=_adf["date"], y=_adf["ret_252d_pct"], mode="lines",
                name="SPY 252-day return (%)", line=dict(color="#5B8DEF", width=2),
            ))
            _afig.add_trace(go.Scatter(
                x=_adf["date"], y=_adf["irx_pct"], mode="lines",
                name="^IRX 13-week T-bill (%)", line=dict(color="#E8B33D", dash="dash", width=1.6),
            ))
            _style_fig(_afig, "Absolute Momentum (SPY) — 252-Trading-Day Return vs ^IRX T-Bill Rate", y_title="%", height=320)
            st.plotly_chart(_afig, width="stretch")
        with st.expander(f"Absolute Momentum Cross History ({len(absm.get('crosses') or [])} crosses in scored window)"):
            _cx = absm.get("crosses") or []
            if _cx:
                st.dataframe(pd.DataFrame(list(reversed(_cx))), width="stretch", hide_index=True)
            else:
                st.caption("No LONG SPY ↔ CASH crosses in the scored window.")

    # --- 2. Bottom Signals — NYSE washout and Nasdaq trend exit (side by side, NEVER combined)
    st.subheader("Bottom Signals — NYSE washout and Nasdaq trend exit")
    st.caption(
        "Two unrelated gauges from the Shrewd'm Mechanical Investing board, shown side by side and never combined into one signal. "
        "NYSE New Lows is a contrarian washout warning (>20% of WSJ issues traded); Nasdaq RSMA42 (^IXIC) is a trend exit to cash (<0.90). "
        "Neither is a workbook band."
    )
    bs_left, bs_right = st.columns(2)
    with bs_left:
        if nl_w.get("pct") is None:
            st.write("**NYSE New Lows** — No reading — no WSJ Market Diary rows stored yet.")
        else:
            _lw_txt = (
                f"Last washout {nl_w['last_washout_date']} · Days since {nl_w['days_since_washout']}"
                if nl_w.get("last_washout_date") else "No washout in stored history"
            )
            st.markdown(
                f"<div class='hg-hero' style='flex-direction:column;align-items:flex-start;gap:6px'>"
                f"<div style='display:flex;align-items:center;gap:12px'>"
                f"<div class='hg-hero-val' style='color:{nlw_col};font-size:32px'>{nl_w['status']}</div>"
                f"<div style='font-size:15px;font-weight:700'>{nl_w['headline']}</div></div>"
                f"<div style='color:#9AA4B2;font-size:12.5px'>NYSE New Lows as of {nl_w['date']}</div>"
                f"<div style='color:#E8EAED;font-size:12.5px;font-family:monospace'>"
                f"New lows {nl_w['pct']:.2f}% of issues · Washout line {nl_w['threshold_pct']:.0f}% · {_lw_txt}</div>"
                f"</div>",
                unsafe_allow_html=True,
            )
            _nh = nl_w.get("history") or []
            if _nh:
                _ndf = pd.DataFrame(_nh)
                _ndf["date"] = pd.to_datetime(_ndf["date"])
                _nfig = go.Figure()
                _nfig.add_trace(go.Bar(
                    x=_ndf["date"], y=_ndf["pct"], name="NYSE New Lows %",
                    marker_color=["#EF4444" if w else SLATE_BAR for w in _ndf["washout"]],
                ))
                _nfig.add_hline(y=20.0, line_dash="dash", line_color="#EF4444", line_width=1.15,
                                annotation_text=" Washout 20% ", annotation_position="top left",
                                annotation_bgcolor="rgba(8,11,17,0.85)")
                _style_fig(_nfig, "NYSE 52-Week New Lows (% of WSJ Issues Traded)", y_title="%", height=290)
                st.plotly_chart(_nfig, width="stretch")

    with bs_right:
        if rsma.get("building_history") or rsma.get("rsma42") is None:
            st.write("**Nasdaq RSMA42 (^IXIC)** — No reading — waiting for 252 ^IXIC closes.")
        else:
            _rc = rsma.get("last_cross")
            _rc_txt = (
                f"last cross {_rc['date']} ({_rc['from_state']} → {_rc['to_state']})"
                if _rc else "no cross in the scored window"
            )
            st.markdown(
                f"<div class='hg-hero' style='flex-direction:column;align-items:flex-start;gap:6px'>"
                f"<div style='display:flex;align-items:center;gap:12px'>"
                f"<div class='hg-hero-val' style='color:{rsma_col};font-size:32px'>{rsma['status']}</div>"
                f"<div style='font-size:15px;font-weight:700'>{rsma['headline']}</div></div>"
                f"<div style='color:#9AA4B2;font-size:12.5px'>Nasdaq RSMA42 (^IXIC) as of {rsma['date']} · {_rc_txt}</div>"
                f"<div style='color:#E8EAED;font-size:12.5px;font-family:monospace'>"
                f"RSMA42 {rsma['rsma42']:.4f} · Sell line {rsma['sell_line']:.2f} · "
                f"^IXIC close {rsma['close']:,.2f} · Scored days {rsma['scored_days']}</div>"
                f"</div>",
                unsafe_allow_html=True,
            )
            _rh = rsma.get("history") or []
            if _rh:
                _rdf = pd.DataFrame(_rh)
                _rdf["date"] = pd.to_datetime(_rdf["date"])
                _rfig = go.Figure()
                _rfig.add_trace(go.Scatter(
                    x=_rdf["date"], y=_rdf["rsma42"], mode="lines",
                    name="Nasdaq RSMA42 (^IXIC)", line=dict(color="#34A853", width=1.9),
                ))
                _rfig.add_hline(y=0.90, line_dash="dash", line_color="#E05252",
                                annotation_text="Sell line 0.90", annotation_position="right")
                _rfig.add_hline(y=1.00, line_dash="dot", line_color="#687385")
                _style_fig(_rfig, "Nasdaq Composite (^IXIC) RSMA42 (42d MA ÷ 42d MA 210 Bars Ago)", y_title="Ratio", height=290)
                st.plotly_chart(_rfig, width="stretch")

    # --- 3. Gold vs. Equities Rotation (SPY / GLD — 20-Month SMA)
    st.subheader("Gold vs. Equities Rotation (SPY / GLD) — 20-Month SMA")
    st.caption(
        "QuantifiedStrategies month-end rotation: if SPY ÷ GLD closes a calendar month above its 20-month SMA, hold SPY for the coming month; "
        "if at or below, rotate to GLD. Active position locks on completed month-ends; live mid-month preview tracks whether a switch is pending. Not a workbook band."
    )
    if gld_eq.get("building_history") or gld_eq.get("ratio") is None:
        st.write("No reading — waiting for 20 completed months of SPY & GLD closes.")
    else:
        _gsw = gld_eq.get("last_switch")
        _gsw_txt = (
            f"last switch {_gsw['date']} ({_gsw['from_state']} → {_gsw['to_state']})"
            if _gsw else "no switch in scored window"
        )
        _live_note = (
            f"Live preview ({gld_eq['live_date']}): SPY/GLD {gld_eq['live_ratio']:.4f} vs proj 20M SMA {gld_eq['live_proj_sma20']:.4f} "
            f"({gld_eq['live_pct_vs_sma20']:+.2f}%) · {'⚠ FLIP PENDING → ' + gld_eq['live_signal'] if gld_eq.get('flip_pending') else 'on track to HOLD ' + gld_eq['signal']}"
        )
        _perf = gld_eq.get("perf") or {}
        st.markdown(
            f"<div class='hg-hero'><div class='hg-hero-val' style='color:{gld_col};font-size:32px'>{gld_eq['signal']}</div>"
            f"<div><div style='font-size:16px;font-weight:700'>{gld_eq['headline']}</div>"
            f"<div style='color:#9AA4B2;font-size:13px'>Active signal locked on month-end {gld_eq['month_end_date']} · {_gsw_txt} · "
            f"{gld_eq['scored_months']} scored months ({gld_eq['spy_months']} SPY / {gld_eq['gld_months']} GLD)</div>"
            f"<div style='color:#E8EAED;font-size:12.5px;margin-top:4px;font-family:monospace'>"
            f"Month-end SPY/GLD {gld_eq['ratio']:.4f} · 20M SMA {gld_eq['sma20']:.4f} ({gld_eq['pct_vs_sma20']:+.2f}%) · "
            f"Backtest ({gld_eq['scored_months']}m): Rotation {fmt_sign(_perf.get('strategy_pct'),1,'%')} vs SPY {fmt_sign(_perf.get('spy_pct'),1,'%')} vs GLD {fmt_sign(_perf.get('gld_pct'),1,'%')}</div>"
            f"<div style='color:#9AA4B2;font-size:12px;margin-top:3px'>{_live_note}</div></div></div>",
            unsafe_allow_html=True,
        )
        _gh = gld_eq.get("history") or []
        if _gh:
            _gdf = pd.DataFrame(_gh)
            _gdf["date"] = pd.to_datetime(_gdf["date"])
            gc1, gc2 = st.columns(2)
            with gc1:
                _grfig = go.Figure()
                _grfig.add_trace(go.Scatter(x=_gdf["date"], y=_gdf["ratio"], mode="lines+markers",
                                            name="SPY / GLD (Month-End)", line=dict(color="#5B8DEF", width=2), marker=dict(size=4)))
                _grfig.add_trace(go.Scatter(x=_gdf["date"], y=_gdf["sma20"], mode="lines",
                                            name="20-Month SMA", line=dict(color="#E8B33D", dash="dash", width=1.8)))
                _style_fig(_grfig, "SPY / GLD Month-End Ratio vs 20-Month SMA", y_title="SPY ÷ GLD", height=320)
                st.plotly_chart(_grfig, width="stretch")
            with gc2:
                _gefig = go.Figure()
                _gefig.add_trace(go.Scatter(x=_gdf["date"], y=_gdf["strategy_idx"], mode="lines",
                                            name="Rotation Strategy", line=dict(color="#34A853", width=2.2)))
                _gefig.add_trace(go.Scatter(x=_gdf["date"], y=_gdf["spy_idx"], mode="lines",
                                            name="Buy & Hold SPY", line=dict(color="#5B8DEF", dash="dash", width=1.5)))
                _gefig.add_trace(go.Scatter(x=_gdf["date"], y=_gdf["gld_idx"], mode="lines",
                                            name="Buy & Hold GLD", line=dict(color="#E8B33D", dash="dot", width=1.5)))
                _style_fig(_gefig, "SPY / GLD Rotation Equity Curve vs Buy & Hold (Indexed = 100)", y_title="Index (Start = 100)", height=320)
                st.plotly_chart(_gefig, width="stretch")
        with st.expander(f"Gold vs. Equities Month-End Switch History ({len(gld_eq.get('switches') or [])} switches)"):
            _gsws = gld_eq.get("switches") or []
            if _gsws:
                st.dataframe(pd.DataFrame(list(reversed(_gsws))), width="stretch", hide_index=True)
            else:
                st.caption("No switches in scored window.")

    # --- VIX 20y episodes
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

    # --- Band status table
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


def page_macro_regime(macro):
    st.markdown("### Macro & Regime Cockpit")
    st.caption(
        f"Macro series as of **{macro.get('as_of') or 'No reading'}** · 100% automated from Yahoo Finance & FRED public CSVs. "
        "Six independent institutional regime pillars — no black-box composite score."
    )

    # 1. CREDIT STRESS
    st.subheader("1. Credit Spreads & Systemic Stress")
    cred = macro.get("credit", {})
    oas = cred.get("hy_oas", {})
    hyg = cred.get("hyg_ief", {})
    lqd = cred.get("lqd_ief", {})
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(f"US High-Yield OAS ({oas.get('date') or '—'})", f"{fmt(oas.get('bps'), 0)} bps",
              fmt_sign(oas.get("change_20d_bps"), 0, " bps (20d)"), delta_color="inverse")
    c2.metric("HY OAS Tier & 5y Rank", oas.get("tier", "No reading"),
              f"5y pct rank: {fmt(oas.get('pct_rank_5y'), 0)}%" if oas.get("pct_rank_5y") is not None else None)
    c3.metric(f"HYG / IEF ({hyg.get('date') or '—'})", fmt(hyg.get("value"), 4),
              f"{fmt_sign(hyg.get('pct_vs_50d_ma'), 2, '%')} vs 50d MA")
    c4.metric(f"LQD / IEF ({lqd.get('date') or '—'})", fmt(lqd.get("value"), 4),
              f"{fmt_sign(lqd.get('pct_vs_50d_ma'), 2, '%')} vs 50d MA")

    ch_l, ch_r = st.columns(2)
    if oas.get("history"):
        of = pd.DataFrame(oas["history"])
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=of["date"], y=of["bps"], name="HY OAS (bps)", line=dict(color="#E05252", width=1.8), fill="tozeroy", fillcolor="rgba(224,82,82,0.08)"))
        fig.add_hline(y=350, line_dash="dash", line_color="#34A853", annotation_text="350 Benign")
        fig.add_hline(y=450, line_dash="dash", line_color="#E8B33D", annotation_text="450 Elevated")
        fig.add_hline(y=600, line_dash="dash", line_color="#E05252", annotation_text="600 Stress")
        _style_fig(fig, "ICE BofA US High-Yield OAS (FRED BAMLH0A0HYM2)", y_title="bps", height=340)
        ch_l.plotly_chart(fig, width="stretch")
    if hyg.get("history"):
        hf = pd.DataFrame(hyg["history"])
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=hf["date"], y=hf["value"], name="HYG / IEF", line=dict(color="#5B8DEF", width=1.8)))
        fig.add_trace(go.Scatter(x=hf["date"], y=hf["ma50"], name="50d MA", line=dict(color="#E8B33D", dash="dash", width=1.4)))
        _style_fig(fig, "HYG / IEF High-Yield Credit Ratio vs 50d MA", y_title="Ratio", height=340)
        ch_r.plotly_chart(fig, width="stretch")

    # 2. CROSS-ASSET LEADERSHIP
    st.subheader("2. Cross-Asset Risk-On / Risk-Off Leadership")
    ratios = (macro.get("leadership") or {}).get("ratios", [])
    if ratios:
        ldf = pd.DataFrame([
            {
                "Ratio": r["label"],
                "What It Measures": r["description"],
                "Latest": fmt(r["value"], 4),
                "20d % Chg": fmt_sign(r["pct_20d"], 2, "%"),
                "% vs 50d MA": fmt_sign(r["pct_vs_50d_ma"], 2, "%"),
                "% vs 99d High": fmt_sign(r["pct_below_99d_high"], 2, "%"),
                "Trend": "▲ Above 50d MA" if r["above_50d_ma"] else ("▼ Below 50d MA" if r["above_50d_ma"] is False else "No reading"),
            }
            for r in ratios
        ])
        st.dataframe(ldf, width="stretch", hide_index=True)

        lfig = go.Figure()
        for i, r in enumerate(ratios):
            h = r.get("history") or []
            if len(h) >= 2:
                base = h[0]["value"] or 1.0
                lfig.add_trace(go.Scatter(
                    x=[x["date"] for x in h],
                    y=[(x["value"] / base) * 100.0 for x in h],
                    mode="lines", name=r["label"],
                    line=dict(color=PALETTE[i % len(PALETTE)], width=1.7),
                ))
        lfig.add_hline(y=100, line_dash="dot", line_color="#687385")
        _style_fig(lfig, "Leadership Ratios — Trailing 1 Year (Indexed to 100)", y_title="Index (start = 100)", height=360)
        st.plotly_chart(lfig, width="stretch")

    # 3. VOLATILITY, CHOP & STOCK-BOND CORRELATION
    st.subheader("3. Volatility, Chop & Stock–Bond Correlation")
    vr = macro.get("vol_regime", {})
    corr = vr.get("spy_tlt_corr", {})
    v1, v2, v3, v4, v5, v6 = st.columns(6)
    v1.metric("SPY HV20 (Realized)", f"{fmt(vr.get('hv20'), 1)}%")
    v2.metric("VRP (VIX − HV20)", fmt_sign(vr.get("vrp"), 1, " pt"))
    v3.metric("1% Days (20d Chop)", f"{vr.get('one_pct_days_20d', '—')} / 20", vr.get("chop_tier", ""))
    v4.metric("^VVIX (Vol-of-Vol)", fmt((vr.get("vvix") or {}).get("value"), 1),
              f"20d avg {fmt((vr.get('vvix') or {}).get('avg_20d'), 1)}")
    v5.metric("^SKEW (Tail Risk)", fmt((vr.get("skew") or {}).get("value"), 1),
              f"20d avg {fmt((vr.get('skew') or {}).get('avg_20d'), 1)}")
    v6.metric("60d Corr(SPY, TLT)", fmt_sign(corr.get("value"), 2), corr.get("regime", ""))

    vc1, vc2 = st.columns(2)
    if vr.get("history"):
        vh = pd.DataFrame(vr["history"])
        vfig = go.Figure()
        vfig.add_trace(go.Scatter(x=vh["date"], y=vh["vix"], name="^VIX (Implied)", line=dict(color="#E05252", width=1.7)))
        vfig.add_trace(go.Scatter(x=vh["date"], y=vh["hv20"], name="SPY HV20 (Realized)", line=dict(color="#5B8DEF", width=1.7)))
        _style_fig(vfig, "Implied (^VIX) vs 20-Day Realized Volatility (SPY HV20)", y_title="Annualized Vol %", height=330)
        vc1.plotly_chart(vfig, width="stretch")
    if corr.get("history"):
        cf = pd.DataFrame(corr["history"])
        cfig = go.Figure()
        cfig.add_trace(go.Scatter(x=cf["date"], y=cf["corr"], name="60d Corr(SPY, TLT)", line=dict(color="#B07FE8", width=1.8)))
        cfig.add_hline(y=0.15, line_dash="dash", line_color="#E05252", annotation_text="+0.15 Rate Shock")
        cfig.add_hline(y=-0.15, line_dash="dash", line_color="#34A853", annotation_text="−0.15 Bond Hedge")
        cfig.add_hline(y=0, line_color="#687385", line_width=1)
        _style_fig(cfig, "60-Day Rolling Stock–Bond Correlation (SPY vs TLT)", y_title="Correlation", height=330)
        vc2.plotly_chart(cfig, width="stretch")

    # 4. LIQUIDITY, DOLLAR & RATE VELOCITY
    st.subheader("4. Macro Liquidity, Dollar & Rate Velocity")
    lr = macro.get("liquidity_rates", {})
    fl = lr.get("fed_liquidity", {})
    tv = lr.get("tnx_velocity", {})
    dxy = lr.get("dxy", {})
    mv = lr.get("move", {})
    l1, l2, l3, l4 = st.columns(4)
    l1.metric(f"Fed Net Liquidity ({fl.get('date') or '—'})", f"${fmt(fl.get('net_bn'), 0)}B",
              f"4w {fmt_sign(fl.get('change_4w_bn'), 0, 'B')} · 13w {fmt_sign(fl.get('change_13w_bn'), 0, 'B')}")
    l2.metric("10Y Yield (^TNX) 20d Vel", fmt_sign(tv.get("vel_20d_bps"), 1, " bps"), tv.get("flag", ""))
    l3.metric(f"US Dollar Index (DXY)", fmt(dxy.get("value"), 2),
              f"{fmt_sign(dxy.get('pct_vs_50d_ma'), 2, '%')} vs 50d MA")
    l4.metric("Bond Volatility (^MOVE)", fmt(mv.get("value"), 1), mv.get("tier", ""))
    if fl.get("walcl_bn") is not None:
        st.caption(
            f"Fed Net Liquidity = WALCL (${fl['walcl_bn']:,.1f}B) − TGA (${fl['tga_bn']:,.1f}B) "
            f"− ON RRP (${fl['rrp_bn']:,.1f}B) = ${fl['net_bn']:,.1f}B (FRED weekly Wednesday dates)."
        )

    lc1, lc2 = st.columns(2)
    if fl.get("history"):
        ff = pd.DataFrame(fl["history"])
        ffig = go.Figure()
        ffig.add_trace(go.Scatter(x=ff["date"], y=ff["net_bn"], name="Fed Net Liquidity ($B)", line=dict(color="#34A853", width=1.8), fill="tozeroy", fillcolor="rgba(52,168,83,0.08)"))
        _style_fig(ffig, "Fed Net Liquidity (WALCL − TGA − RRP, $ Billions)", y_title="$ Billions", height=320)
        lc1.plotly_chart(ffig, width="stretch")
    if dxy.get("history"):
        df_d = pd.DataFrame(dxy["history"])
        dfig = go.Figure()
        dfig.add_trace(go.Scatter(x=df_d["date"], y=df_d["value"], name="DXY", line=dict(color="#5B8DEF", width=1.8)))
        dfig.add_trace(go.Scatter(x=df_d["date"], y=df_d["ma50"], name="50d MA", line=dict(color="#E8B33D", dash="dash", width=1.4)))
        _style_fig(dfig, "US Dollar Index (DXY) vs 50-Day MA", y_title="DXY", height=320)
        lc2.plotly_chart(dfig, width="stretch")

    # 5. BREADTH THRUSTS & INSTITUTIONAL DISTRIBUTION
    st.subheader("5. Breadth Thrusts & Institutional Distribution")
    th = macro.get("thrusts", {})
    zbt = th.get("zbt", {})
    v90 = th.get("volume_90pct", {})
    dist = th.get("distribution", {})
    d_spy, d_qqq = dist.get("SPY", {}), dist.get("QQQ", {})
    t1, t2, t3, t4 = st.columns(4)
    t1.metric("Zweig Breadth Thrust EMA(10)", f"{fmt(zbt.get('ema10_pct'), 1)}%",
              "TRIGGERED!" if zbt.get("triggered") else (f"ARMED since {zbt.get('armed_since')}" if zbt.get("armed") else "Not armed"))
    t2.metric("90% Volume Days (20d)", f"{v90.get('up_90_last_20d', 0)} Up · {v90.get('down_90_last_20d', 0)} Down",
              f"Latest DVOL% {fmt(v90.get('latest_dvol_pct'), 1)}%")
    t3.metric("SPY Dist. Days (25d)", f"{d_spy.get('active_count', '—')}", d_spy.get("status", ""))
    t4.metric("QQQ Dist. Days (25d)", f"{d_qqq.get('active_count', '—')}", d_qqq.get("status", ""))

    if zbt.get("history"):
        zf = pd.DataFrame(zbt["history"])
        zfig = go.Figure()
        zfig.add_trace(go.Scatter(x=zf["date"], y=zf["ema10_pct"], name="ZBT 10d EMA %", line=dict(color="#5B8DEF", width=1.8)))
        zfig.add_hline(y=61.5, line_dash="dash", line_color="#34A853", annotation_text="61.5% Thrust Trigger")
        zfig.add_hline(y=40.0, line_dash="dash", line_color="#E8B33D", annotation_text="40.0% Arming Line")
        _style_fig(zfig, "Zweig Breadth Thrust — 10-Day EMA of NYSE Adv / (Adv + Dec)", y_title="%", height=300)
        st.plotly_chart(zfig, width="stretch")

    dt1, dt2 = st.columns(2)
    with dt1:
        st.markdown("**Active SPY Distribution Days (trailing 25d)**")
        if d_spy.get("active_days"):
            st.dataframe(pd.DataFrame(d_spy["active_days"])[["date", "close", "pct", "vol_chg_pct", "sessions_ago"]], width="stretch", hide_index=True)
        else:
            st.write("No active SPY distribution days.")
    with dt2:
        st.markdown("**Active QQQ Distribution Days (trailing 25d)**")
        if d_qqq.get("active_days"):
            st.dataframe(pd.DataFrame(d_qqq["active_days"])[["date", "close", "pct", "vol_chg_pct", "sessions_ago"]], width="stretch", hide_index=True)
        else:
            st.write("No active QQQ distribution days.")

    if v90.get("events"):
        with st.expander("Recent 90% Up / 90% Down Volume Days (Lowry's, from stored DVOL%)"):
            st.dataframe(pd.DataFrame(list(reversed(v90["events"]))), width="stretch", hide_index=True)

    # 6. STRUCTURAL TREND & DRAWDOWN
    st.subheader("6. Structural Trend (200-Day SMA) & 52-Week Drawdown")
    struct = macro.get("structural", [])
    if struct:
        sdf = pd.DataFrame([
            {
                "Ticker": r["ticker"],
                "Date": r["date"] or "—",
                "Close": fmt(r["close"], 2),
                "200d SMA": fmt(r["sma200"], 2),
                "% vs 200d SMA": fmt_sign(r["pct_vs_sma200"], 2, "%"),
                "52w High": fmt(r["high_52w"], 2),
                "52w Drawdown": fmt_sign(r["dd_52w_pct"], 2, "%"),
                "Days Since 52w High": r["days_since_52w_high"] if r["days_since_52w_high"] is not None else "—",
            }
            for r in struct
        ])
        st.dataframe(sdf, width="stretch", hide_index=True)

    # 7. Upstream Quant Fragility (Sector Absorption Ratio & Volatility Asymmetry)
    st.subheader("7. Upstream Quant Fragility — Sector Absorption Ratio & Volatility Asymmetry")
    st.caption(
        "Institutional upstream fragility gauges: (1) Sector Absorption Ratio (ΔAR) uses rolling 252-day PCA across all 11 S&P SPDR sectors "
        "(top 2 eigenvectors ÷ total variance); ΔAR 15d vs 1y Z-score > +1.0σ signals tightly coupled systemic fragility. "
        "(2) Asymmetric Semi-Variance Ratio (ASVR) decomposes SPY realized variance into Good Vol (upside) vs Bad Vol (downside); "
        "ASVR(21d) < −0.35 signals Bad Vol dominance (>67.5% downside variance)."
    )
    qf = macro.get("quant_fragility", {})
    ar = qf.get("absorption_ratio", {})
    sv = qf.get("semivariance", {})
    qcols = st.columns(4)
    qcols[0].metric(
        "Sector Absorption Ratio (AR)",
        "No reading" if ar.get("ar_pct") is None else f"{ar['ar_pct']:.1f}%",
        None if ar.get("ar_1y_pct") is None else f"1y avg {ar['ar_1y_pct']:.1f}%",
    )
    qcols[1].metric(
        "ΔAR Z-Score (15d vs 1y)",
        "No reading" if ar.get("delta_ar") is None else f"{ar['delta_ar']:+.2f}σ",
        ar.get("tier") or "—",
    )
    qcols[2].metric(
        "ASVR (21d / 63d)",
        "No reading" if sv.get("asvr_21d") is None else f"{sv['asvr_21d']:+.2f}",
        None if sv.get("asvr_63d") is None else f"63d {sv['asvr_63d']:+.2f} · {sv.get('status','')}",
    )
    qcols[3].metric(
        "Good Vol vs Bad Vol (21d)",
        "No reading" if sv.get("good_vol_21d") is None else f"{sv['good_vol_21d']:.1f}% / {sv['bad_vol_21d']:.1f}%",
        None if sv.get("bad_vol_share_pct") is None else f"Bad Vol share {sv['bad_vol_share_pct']:.0f}%",
    )
    qch1, qch2 = st.columns(2)
    with qch1:
        ar_h = ar.get("history") or []
        if ar_h:
            adf = pd.DataFrame(ar_h)
            adf["date"] = pd.to_datetime(adf["date"])
            afig = make_subplots(specs=[[{"secondary_y": True}]])
            afig.add_trace(
                go.Scatter(x=adf["date"], y=adf["delta_ar"], name="ΔAR Z-Score (15d vs 1y)",
                           line=dict(color="#E05252", width=1.9)),
                secondary_y=False,
            )
            afig.add_trace(
                go.Scatter(x=adf["date"], y=adf["ar_pct"], name="AR % (right)",
                           line=dict(color="rgba(91,141,239,0.55)", width=1.3)),
                secondary_y=True,
            )
            afig.add_hline(y=1.0, line_dash="dash", line_color="#E05252",
                           annotation_text="Fragile (+1.0σ)", annotation_position="right", secondary_y=False)
            afig.add_hline(y=0.0, line_dash="dot", line_color="#687385", secondary_y=False)
            _style_fig(afig, "Sector Absorption Ratio — ΔAR Shift (11 SPDR Sectors, PCA Top 2)", y_title="ΔAR (σ)", height=320)
            afig.update_yaxes(title_text="AR %", showgrid=False, secondary_y=True)
            st.plotly_chart(afig, width="stretch")
    with qch2:
        sv_h = sv.get("history") or []
        if sv_h:
            svdf = pd.DataFrame(sv_h)
            svdf["date"] = pd.to_datetime(svdf["date"])
            sfig = go.Figure()
            sfig.add_trace(go.Scatter(x=svdf["date"], y=svdf["asvr_21d"], name="ASVR 21d", line=dict(color="#5B8DEF", width=1.9)))
            sfig.add_trace(go.Scatter(x=svdf["date"], y=svdf["asvr_63d"], name="ASVR 63d", line=dict(color="#B07FE8", dash="dash", width=1.5)))
            sfig.add_hline(y=-0.35, line_dash="dash", line_color="#E05252", annotation_text="Bad Vol (−0.35)", annotation_position="right")
            sfig.add_hline(y=0.35, line_dash="dash", line_color="#34A853", annotation_text="Good Vol (+0.35)", annotation_position="right")
            sfig.add_hline(y=0.0, line_dash="dot", line_color="#687385")
            _style_fig(sfig, "SPY Asymmetric Semi-Variance Ratio (Good Vol vs Bad Vol)", y_title="ASVR (−1 to +1)", height=320)
            st.plotly_chart(sfig, width="stretch")


def page_breadth(obs, closes, bands):
    st.markdown("### Market breadth & Cross-Universe Heatmap")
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


def page_historical(obs):
    st.markdown("### Historical Lab")
    st.caption("Compare breadth, volatility, and sentiment indicators across regimes with scale normalization.")
    all_codes = [
        c for c in obs.columns
        if c not in ("qqq_pct", "spy_pct", "iwm_pct", "vix_pct") and not str(c).startswith("tqqq_")
    ]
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
        fig = line_chart(plot_df, codes, f"Historical Comparison — {scale_mode}", y_title=scale_mode, height=450)
        st.plotly_chart(fig, width="stretch")


def page_explorer(obs, coverage):
    st.markdown("### Data explorer")
    st.caption("Every indicator observation in the store, filterable. Blank means no reading that day — never zero.")
    cov_clean = coverage[~coverage["indicator"].str.startswith("tqqq_")].copy()
    groups = st.multiselect("Groups", sorted(cov_clean["group"].unique()), default=sorted(cov_clean["group"].unique()))
    codes = cov_clean[cov_clean["group"].isin(groups)]["indicator"].tolist()
    sel = st.multiselect("Indicators", codes, default=codes[:8], format_func=lambda c: INDICATORS.get(c, {}).get("label", c))
    col1, col2 = st.columns(2)
    start = col1.date_input("From", value=obs.index.min().date(), min_value=obs.index.min().date(), max_value=obs.index.max().date())
    end = col2.date_input("To", value=obs.index.max().date(), min_value=obs.index.min().date(), max_value=obs.index.max().date())
    view = obs.loc[str(start):str(end), sel].sort_index(ascending=False) if sel else pd.DataFrame()
    st.dataframe(view, width="stretch")
    st.download_button("Download filtered CSV", view.to_csv().encode(), "market_monitor.csv", "text/csv")
    with st.expander("Coverage — first/last reading per indicator"):
        cov = cov_clean.copy()
        for c in ("first", "last"):
            cov[c] = cov[c].dt.strftime("%Y-%m-%d")
        st.dataframe(cov, width="stretch", hide_index=True)


# ---------------------------------------------------------------- shell
def main():
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    obs, closes, pcloses, bands, extr, wb_ma, coverage, vf, macro, timing, changes = load_all()

    st.sidebar.title("Meeran's Market Monitor")
    page = st.sidebar.radio("Section", PAGES)
    st.sidebar.markdown("---")

    last = dd.latest_date(obs)
    first = obs.index.min()
    price_last = closes.dropna(how="all").index.max()
    st.sidebar.markdown(f"**Breadth through {last.strftime('%Y-%m-%d')}**")
    st.sidebar.caption(
        f"{len(obs)} trading days · {first.strftime('%Y-%m-%d')} → {last.strftime('%Y-%m-%d')} · "
        f"Prices {price_last.strftime('%Y-%m-%d')} · Macro {macro.get('as_of') or '—'}"
    )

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
        with st.spinner("Refreshing workbook, prices, VIX, Macro, and static HTML…"):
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
        "Run `sync.bat` for full 4-source Playwright sync + Macro refresh + pytest verification + rebuild."
    )
    st.title("Meeran's Market Monitor — Quantitative Macro & Regime Terminal")

    if page == "Market Overview":
        page_overview(obs, closes, pcloses, bands, extr, wb_ma, vf, macro, timing, changes)
    elif page == "Macro & Regime":
        page_macro_regime(macro)
    elif page == "Market Breadth":
        page_breadth(obs, closes, bands)
    elif page == "Moving Averages":
        page_ma(obs, closes, wb_ma)
    elif page == "Extreme Values":
        page_extremes(obs, extr)
    elif page == "Historical Analysis":
        page_historical(obs)
    else:
        page_explorer(obs, coverage)


if __name__ == "__main__":
    main()

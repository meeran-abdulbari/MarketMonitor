"""Build the Holy Grail standalone HTML dashboard from dashboard/static_data.json.

Strict rules (docs/STATIC_BUILD_SPEC.md):
- Never recompute workbook SMAs, EMAs, bands, ratios, spreads, or episodes.
- Embed dashboard/static_data.json verbatim as minified strict JSON
  (`allow_nan=False`, rejecting any bare NaN/Infinity tokens).
- Never invent a composite score or overall market bullish/bearish verdict.
- Missing readings always display as "No reading" / "—", never zero.

Run: venv\\Scripts\\python.exe scripts\\build_html.py
Output: dashboard/index.html
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC_JSON = ROOT / "dashboard" / "static_data.json"
OUT_HTML = ROOT / "dashboard" / "index.html"
LAST_SYNC = ROOT / "logs" / "last_sync_report.json"


def _load_strict_json(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")

    def _reject_const(c: str):
        raise ValueError(f"non-standard JSON constant in {path}: {c}")

    return json.loads(raw, parse_constant=_reject_const)


def _escape_script_json(serialized: str) -> str:
    """Prevent premature </script> closing inside inline <script type=application/json>."""
    return serialized.replace("</", "<\\/")


def build_html(json_path: Path = STATIC_JSON, out_path: Path = OUT_HTML,
               sync_report_path: Path = LAST_SYNC) -> Path:
    data = _load_strict_json(json_path)
    # Content hash excluding wall-clock meta.generated
    hash_obj = dict(data)
    if isinstance(hash_obj.get("meta"), dict):
        hash_obj["meta"] = {k: v for k, v in hash_obj["meta"].items()
                            if k != "generated"}
    canonical = json.dumps(hash_obj, sort_keys=True, separators=(",", ":"),
                           allow_nan=False)
    content_sha = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]

    minified_data = _escape_script_json(
        json.dumps(data, separators=(",", ":"), allow_nan=False)
    )
    sync_obj = None
    if sync_report_path.exists():
        try:
            raw_sync = _load_strict_json(sync_report_path)
            if isinstance(raw_sync, dict):
                # Embed only non-sensitive status fields (never local paths).
                sync_obj = {
                    "ok": raw_sync.get("ok"),
                    "finished_at": raw_sync.get("finished_at"),
                    "content_hash": raw_sync.get("content_hash"),
                    "sources": {
                        k: {
                            "status": v.get("status"),
                            "method": v.get("method"),
                            "date": (v.get("data") or {}).get("date"),
                        }
                        for k, v in (raw_sync.get("sources") or {}).items()
                        if isinstance(v, dict)
                    },
                }
        except Exception:
            sync_obj = None
    minified_sync = _escape_script_json(
        json.dumps(sync_obj, separators=(",", ":"), allow_nan=False)
    )

    html = HTML_TEMPLATE.replace("__DATA_JSON__", minified_data)
    html = html.replace("__SYNC_JSON__", minified_sync)
    html = html.replace("__CONTENT_SHA__", content_sha)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    print(f"wrote {out_path} ({out_path.stat().st_size / 1024:.0f} KB), "
          f"as_of={data['meta']['as_of']}, prices_as_of={data['meta']['prices_as_of']}, "
          f"sha={content_sha}")
    return out_path


HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="color-scheme" content="dark" />
<link rel="icon" href="data:," />
<title>Shiny's Market Monitor — Command Center</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js" charset="utf-8"></script>
<style>
  :root{
    --bg:#0B0E14; --panel:#141821; --panel2:#10141C; --panel3:#1B202C;
    --line:#242A36; --line2:#2F3747;
    --text:#E8EAED; --muted:#9AA4B2; --faint:#687385;
    --green:#34A853; --red:#E05252; --amber:#E8B33D; --blue:#5B8DEF; --purple:#B07FE8;
    --mono:ui-monospace,"SF Mono","Cascadia Mono",Menlo,Consolas,monospace;
    --radius:10px;
  }
  *{box-sizing:border-box}
  html{scroll-behavior:smooth}
  body{margin:0;background:var(--bg);color:var(--text);
    font-family:system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
    font-size:14.5px;line-height:1.45;font-variant-numeric:tabular-nums}
  a{color:var(--blue);text-decoration:none}
  a:hover{text-decoration:underline}
  .wrap{max-width:1360px;margin:0 auto;padding:0 16px 72px}

  /* sticky top bar + tabs */
  header.topbar{position:sticky;top:0;z-index:60;background:rgba(11,14,20,.94);
    backdrop-filter:blur(10px);border-bottom:1px solid var(--line)}
  .topbar-inner{max-width:1360px;margin:0 auto;padding:8px 16px 0}
  .telemetry{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;padding-bottom:6px}
  .brand{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
  .brand h1{font-size:16.5px;margin:0;letter-spacing:-.01em;font-weight:700}
  .badges{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
  .badge{display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:99px;
    font-size:12px;font-family:var(--mono);background:var(--panel);border:1px solid var(--line);color:var(--muted)}
  .badge b{color:var(--text);font-weight:600}
  .badge.warn{border-color:#6B5518;background:#261E0E;color:#F2D38A}
  .badge.ok{border-color:#1E4E2B;background:#102216;color:#7CD992}
  .badge.err{border-color:#6B2020;background:#2A1214;color:#F29B9B}
  .top-actions{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
  .btn{background:var(--panel);color:var(--text);border:1px solid var(--line);
    border-radius:7px;padding:5px 11px;font-size:12.5px;font-weight:600;cursor:pointer;
    display:inline-flex;align-items:center;gap:5px;min-height:32px;transition:border-color .15s,background .15s}
  .btn:hover{border-color:var(--blue);background:var(--panel3)}
  .btn.on{background:var(--green);border-color:var(--green);color:#08110A}
  .btn.sm{padding:3px 8px;font-size:12px;min-height:26px}

  nav.tabs{display:flex;gap:2px;overflow-x:auto;scrollbar-width:none;border-top:1px solid #1A1F2B;margin-top:2px}
  nav.tabs::-webkit-scrollbar{display:none}
  nav.tabs button{background:transparent;border:none;border-bottom:2px solid transparent;
    color:var(--muted);font-size:13px;font-weight:600;padding:10px 12px;cursor:pointer;
    white-space:nowrap;min-height:40px;display:inline-flex;align-items:center;gap:6px;border-radius:0}
  nav.tabs button:hover{color:var(--text)}
  nav.tabs button.active{color:var(--text);border-bottom-color:var(--green)}
  nav.tabs .kbd{font-family:var(--mono);font-size:10px;color:var(--faint);border:1px solid var(--line);
    padding:0 4px;border-radius:4px}

  /* collapsible methodology drawer */
  .meth-drawer{background:var(--panel2);border:1px solid var(--line);border-radius:var(--radius);
    padding:12px 16px;margin:12px 0 0;font-size:12.5px;color:var(--muted);display:none}
  .meth-drawer.open{display:block}
  .meth-drawer ul{margin:6px 0 0;padding-left:18px}
  .meth-drawer li{margin:4px 0}

  /* alerts strip */
  .alerts-strip{display:flex;flex-wrap:wrap;gap:6px;align-items:center;
    background:var(--panel2);border:1px solid var(--line);border-radius:var(--radius);
    padding:9px 12px;margin:14px 0 12px;font-size:12.5px}
  .alerts-strip .alabel{font-weight:700;color:var(--muted);margin-right:4px;text-transform:uppercase;
    font-size:11px;letter-spacing:.05em}

  /* sections & headings */
  section.tab-sec{padding-top:16px}
  body.tab-mode section.tab-sec{display:none}
  body.tab-mode section.tab-sec.active{display:block}
  .sec-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin:18px 0 8px}
  .sec-head h2{font-size:18px;margin:0;letter-spacing:-.01em}
  .sec-head h3{font-size:15px;margin:0}
  .cap{color:var(--muted);font-size:12.5px;margin:0 0 10px;max-width:105ch}
  .info-toggle{background:transparent;border:1px solid var(--line);color:var(--muted);
    border-radius:99px;padding:2px 8px;font-size:11.5px;cursor:pointer;font-weight:600}
  .info-toggle:hover{color:var(--text);border-color:var(--blue)}
  .info-box{display:none;background:var(--panel2);border:1px solid var(--line);border-radius:8px;
    padding:10px 14px;margin:0 0 12px;font-size:12.5px;color:var(--muted)}
  .info-box.open{display:block}

  /* cockpit 4-column signal matrix */
  .cockpit{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:12px 0 16px}
  @media(max-width:1100px){.cockpit{grid-template-columns:repeat(2,minmax(0,1fr))}}
  @media(max-width:640px){.cockpit{grid-template-columns:1fr}}
  .cockpit-col{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:12px 14px;display:flex;flex-direction:column;gap:8px}
  .cockpit-col .ctitle{font-size:11.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--faint);font-weight:700;
    border-bottom:1px solid var(--line);padding-bottom:6px;display:flex;justify-content:space-between;align-items:center}
  .sig-row{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:13px;padding:2px 0}
  .sig-row .k{color:var(--muted)}
  .sig-row .v{font-family:var(--mono);font-weight:600;text-align:right}
  .bit-pills{display:inline-flex;gap:4px}
  .bit{font-family:var(--mono);font-size:11px;padding:1px 6px;border-radius:4px;font-weight:700}
  .bit.on{background:#122B19;color:#57D179;border:1px solid #245B33}
  .bit.off{background:#2D1315;color:#F07171;border:1px solid #632428}

  /* cards + sparklines */
  .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:10px}
  .card{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:11px 13px;position:relative}
  .card.click{cursor:pointer;transition:border-color .15s}
  .card.click:hover{border-color:var(--blue)}
  .card-top{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}
  .card .name{font-size:12px;color:var(--muted);font-weight:600}
  .card .val{font-family:var(--mono);font-size:22px;font-weight:700;margin:2px 0 0;letter-spacing:-.02em}
  .card .delta{font-family:var(--mono);font-size:12.5px;margin-top:2px}
  .card .bandline{font-size:12.5px;margin-top:4px;display:flex;align-items:center;gap:6px}
  .card .lastd{font-size:11.5px;color:var(--faint);margin-top:3px;font-family:var(--mono)}
  .card .detail{font-size:12px;color:var(--muted);margin-top:3px;font-family:var(--mono)}
  .spark{display:block;flex:none;margin-top:2px}
  .up{color:var(--green)} .down{color:var(--red)} .amber{color:var(--amber)}
  .dot{width:9px;height:9px;border-radius:50%;display:inline-block;flex:none}

  /* unified hero card */
  .hero{display:flex;align-items:center;gap:18px;flex-wrap:wrap;background:var(--panel);
    border:1px solid var(--line);border-radius:var(--radius);padding:14px 18px;margin-bottom:10px}
  .hero .hstate{font-family:var(--mono);font-size:34px;font-weight:800;line-height:1.05;letter-spacing:.01em}
  .hero .hinterp{font-size:15.5px;font-weight:600}
  .hero .hsub{color:var(--muted);font-size:12.5px;margin-top:2px}
  .hero .hbits{font-family:var(--mono);font-size:12.5px;color:var(--muted);margin-top:5px}
  .hero .hbits b{color:var(--text)}

  /* tables */
  .tblwrap{overflow-x:auto;border:1px solid var(--line);border-radius:var(--radius);background:var(--panel)}
  .tblwrap.tall{max-height:520px;overflow-y:auto}
  table{border-collapse:collapse;width:100%;font-size:13px}
  th{text-align:left;color:var(--muted);font-size:11.5px;font-weight:700;text-transform:uppercase;
    letter-spacing:.03em;padding:8px 10px;border-bottom:1px solid var(--line);white-space:nowrap;
    position:sticky;top:0;background:var(--panel);z-index:2}
  th.sort{cursor:pointer;user-select:none}
  th.sort:hover{color:var(--text)}
  td{padding:6px 10px;border-bottom:1px solid #1C212B;vertical-align:middle}
  tr:last-child td{border-bottom:none}
  tr.row-click{cursor:pointer}
  tr.row-click:hover td{background:#1A202D}
  tr.cur-row td{background:#212836}
  td.num,th.num{font-family:var(--mono);text-align:right;white-space:nowrap}
  td.desc{color:var(--muted);min-width:200px}
  td.date{font-family:var(--mono);white-space:nowrap;color:var(--muted)}
  .pill{display:inline-flex;align-items:center;gap:5px;padding:1px 8px;border-radius:99px;
    font-size:11.5px;font-weight:600;white-space:nowrap}

  /* breadth heatmap */
  .hmap td.hcell{text-align:center;font-family:var(--mono);font-weight:700;border-radius:4px;cursor:pointer}

  /* controls */
  .controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 10px}
  .controls label{font-size:12.5px;color:var(--muted);font-weight:600}
  select,input[type="date"],input[type="search"]{background:var(--panel);color:var(--text);
    border:1px solid var(--line);border-radius:7px;padding:6px 10px;font-size:13px;min-height:34px}
  .seg{display:flex;gap:5px;flex-wrap:wrap}
  .chart{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:6px;min-height:100px}
  .chart-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
  @media(max-width:960px){.chart-grid{grid-template-columns:1fr}}
  .chartfail{color:var(--muted);font-size:13px;padding:18px}

  /* checkbox pickers */
  .picker{background:var(--panel2);border:1px solid var(--line);border-radius:var(--radius);
    padding:9px 12px;max-height:175px;overflow-y:auto;margin-bottom:10px}
  .picker .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:1px 12px}
  .picker label{display:flex;align-items:center;gap:7px;font-size:12.5px;padding:4px 3px;cursor:pointer}
  .picker input[type="checkbox"]{width:15px;height:15px;accent-color:var(--green);flex:none}
  .picker .ptitle{font-size:11.5px;color:var(--faint);font-weight:700;text-transform:uppercase;letter-spacing:.05em;margin-bottom:4px}

  /* upgraded extremes gauge */
  .posbar{position:relative;height:9px;border-radius:99px;min-width:120px;display:inline-block;vertical-align:middle;
    background:linear-gradient(90deg, rgba(52,168,83,.45) 0%, rgba(52,168,83,.18) 18%, #262C38 25%, #262C38 75%, rgba(224,82,82,.18) 82%, rgba(224,82,82,.45) 100%)}
  .posbar i.cur{position:absolute;top:-3px;width:4px;height:15px;background:#fff;border-radius:2px;box-shadow:0 0 4px rgba(0,0,0,.8)}
  .posbar i.prev{position:absolute;top:-1px;width:2px;height:11px;background:rgba(255,255,255,.35);border-radius:2px}

  /* details / collapsibles */
  details{background:var(--panel2);border:1px solid var(--line);border-radius:var(--radius);padding:8px 13px;margin-top:10px}
  summary{cursor:pointer;font-weight:600;font-size:13.5px;min-height:30px;display:flex;align-items:center;gap:6px;color:var(--text)}
  .warn-box{background:#2A2010;border:1px solid #6B5518;color:#F2D38A;border-radius:var(--radius);
    padding:9px 13px;font-size:13px;margin:0 0 12px}
  .rowcount{color:var(--faint);font-size:12px;margin:4px 0 6px}
  .tblgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:12px}
  .tblgrid h4{font-size:13px;margin:0 0 6px;color:var(--muted)}
  .journal td.text{white-space:pre-wrap;min-width:280px}

  /* slide-over indicator inspector */
  .drawer-backdrop{position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:90;display:none}
  .drawer-backdrop.open{display:block}
  .drawer{position:fixed;top:0;right:0;bottom:0;width:min(680px,96vw);background:var(--bg);
    border-left:1px solid var(--line2);z-index:100;padding:18px;overflow-y:auto;
    transform:translateX(100%);transition:transform .2s ease}
  .drawer.open{transform:translateX(0)}
  .drawer-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;
    border-bottom:1px solid var(--line);padding-bottom:10px;margin-bottom:12px}

  footer{color:var(--faint);font-size:12px;margin-top:42px;border-top:1px solid var(--line);padding-top:12px}
</style>
</head>
<body class="tab-mode">

<header class="topbar">
  <div class="topbar-inner">
    <div class="telemetry">
      <div class="brand">
        <h1>Shiny's Market Monitor</h1>
        <div class="badges" id="header-badges"></div>
      </div>
      <div class="top-actions">
        <button class="btn" type="button" id="btn-copy-brief" title="Copy morning briefing markdown">Copy Briefing</button>
        <button class="btn" type="button" id="btn-view-mode" title="Toggle Tabbed vs All-in-One Scroll">All-in-One Scroll</button>
        <button class="btn" type="button" id="btn-meth">Methodology &amp; Provenance</button>
      </div>
    </div>
    <nav class="tabs" id="topnav">
      <button type="button" data-tab="overview" class="active">Command Center <span class="kbd">1</span></button>
      <button type="button" data-tab="breadth">Breadth &amp; ESBD <span class="kbd">2</span></button>
      <button type="button" data-tab="moving-averages">Moving Averages <span class="kbd">3</span></button>
      <button type="button" data-tab="extremes">Extreme Values <span class="kbd">4</span></button>
      <button type="button" data-tab="historical">Historical Lab <span class="kbd">5</span></button>
      <button type="button" data-tab="explorer">Data Explorer <span class="kbd">6</span></button>
      <button type="button" data-tab="events-notes">Journal &amp; Events <span class="kbd">7</span></button>
    </nav>
  </div>
</header>

<div class="wrap">
  <div class="meth-drawer" id="meth-drawer">
    <div id="sync-banner" style="margin-bottom:8px"></div>
    <strong>Methodology, Data Provenance &amp; Non-Negotiable Rules</strong>
    <ul id="notes"></ul>
  </div>

  <!-- 1. COMMAND CENTER -->
  <section id="overview" class="tab-sec active">
    <div class="alerts-strip" id="alerts-strip"></div>

    <div class="cards" id="price-cards"></div>

    <div class="cockpit" id="cockpit-grid"></div>

    <div class="sec-head">
      <h3>Sentiment — Latest Reading &amp; Workbook Band</h3>
      <button class="info-toggle" type="button" data-info="info-sent">ⓘ Rules</button>
    </div>
    <div class="info-box" id="info-sent">Breadth and sentiment readings are manually transcribed (Barchart / StockCharts / CNN / NAAIM / AAII). Signals are the workbook's conditional-formatting bands only; no overall market composite score exists. Click any card to inspect its history.</div>
    <div class="cards" id="sentiment-cards"></div>

    <div class="sec-head">
      <h3>McClellan Suite — DVOL%, Oscillator &amp; Summation Index</h3>
      <div class="seg">
        <label style="font-size:12px;color:var(--muted);display:inline-flex;align-items:center;gap:5px">
          <input type="checkbox" id="mcc-spy-ov" checked /> Overlay SPY
        </label>
        <button class="info-toggle" type="button" data-info="info-mcc">ⓘ Rules</button>
      </div>
    </div>
    <div class="info-box" id="info-mcc">NYSE up/down volume, McClellan Oscillator, and Summation Index from mcoscillator.com (display only — no signal, no band, no score). Stored as published, never recomputed. SUMM below zero and falling = breadth deteriorating; turning up from a deep low = improving.</div>
    <div class="cards" id="mcc-cards"></div>
    <div class="cards" id="mcc-summ-cards" style="margin-top:8px"></div>
    <div class="chart" id="mcc-chart" style="margin-top:10px"></div>

    <div class="sec-head">
      <h3>$NAHL — Nasdaq Net New Highs vs 9-Day WMA</h3>
      <button class="info-toggle" type="button" data-info="info-nahl">ⓘ Rules</button>
    </div>
    <div class="info-box" id="info-nahl">Nasdaq new 52-week highs minus new lows (StockCharts). WMA(9) weights newest close ×9 down to oldest ×1, divided by 45. Close above WMA = BULLISH; fresh cross flagged on crossover day. Dashed red lines show saved historical bottoms.</div>
    <div class="chart" id="nahl-chart"></div>
    <details>
      <summary>$NAHL History &amp; Saved Bottoms Distance</summary>
      <div class="chart-grid" style="margin-top:10px">
        <div class="tblwrap tall"><table id="nahl-history"></table></div>
        <div class="tblwrap"><table id="nahl-extremes"></table></div>
      </div>
    </details>

    <div class="sec-head">
      <h3>VIX Capitulation — 20-Year Backtest Ranks &amp; Trigger</h3>
      <button class="info-toggle" type="button" data-info="info-vix">ⓘ Rules</button>
    </div>
    <div class="info-box" id="info-vix">^VIX and ^VIX3M ranked against 20-year history (rank 1 = highest). Bullish signal requires all 3: daily low &gt; 10d SMA, close ≥ 10% above 10d SMA, close &lt; open. 21d low = lowest VIX close of last 21 trading days. Full episode tables are in Breadth &amp; ESBD.</div>
    <div class="cards" id="vix-cards"></div>
    <div id="vix-signal" style="margin-top:8px"></div>
    <div class="chart" id="vix-chart" style="margin-top:10px"></div>

    <div class="sec-head">
      <h3>$BPNYA — NYSE Bullish Percent Arm-and-Reversal</h3>
      <button class="info-toggle" type="button" data-info="info-bpnya">ⓘ Rules</button>
    </div>
    <div class="info-box" id="info-bpnya">Close below 31 arms the signal and tracks the lowest close since arming. Turns BULLISH once close ≥ low × 1.06 (6% relative rise — can trigger while still below 31). Re-arms if close drops below 31 again.</div>
    <div class="cards" id="bpnya-cards"></div>
    <div class="chart" id="bpnya-chart" style="margin-top:10px"></div>

    <div class="sec-head">
      <h3>Bear Catcher Combined (BCC) — 0–7 Bitmask</h3>
      <button class="info-toggle" type="button" data-info="info-bcc">ⓘ Rules</button>
    </div>
    <div class="info-box" id="info-bcc">Shrewd'm Mechanical Investing combined signal: BCC = SMA×1 + NHNL×2 + DBE×4 (binary bit positions). SMA: SPY 200d SMA today &gt; 10 trading days ago. NHNL: $NAHL 9d WMA &gt; 0. DBE: SPY closed at a new 99-day high at least once in last 99 trading days.</div>
    <div id="bcc-hero"></div>
    <div class="cards" id="bcc-cards"></div>
    <details>
      <summary>BCC 0–7 Scale Reference &amp; Daily History</summary>
      <div class="chart-grid" style="margin-top:10px">
        <div class="tblwrap"><table id="bcc-scale"></table></div>
        <div class="tblwrap tall"><table id="bcc-history"></table></div>
      </div>
    </details>

    <div class="sec-head">
      <h3>Top Gauge &amp; Equal-Weight Participation</h3>
      <button class="info-toggle" type="button" data-info="info-top">ⓘ Rules</button>
    </div>
    <div class="info-box" id="info-top">Primary: QQQ closes at a new 99-day high AND $USHL &lt; 0 on the same day (SPY confirming leg uses same rule; secondary readout uses $SPXA50R &lt; 50). Missing breadth reading never carries forward. Equal-weight participation (QQQE/QQQ, RSP/SPY) is display-only corroboration with no signal rule.</div>
    <div id="top-hero"></div>
    <div class="tblwrap" style="margin-bottom:10px"><table id="top-participation"></table></div>
    <div class="chart" id="part-chart"></div>
    <details>
      <summary>Top Gauge Fire History (QQQ, SPY Confirming, Secondary Readout)</summary>
      <div style="margin-top:10px;display:grid;gap:12px">
        <div><strong style="font-size:13px">QQQ Fires</strong><div class="tblwrap" style="margin-top:4px"><table id="top-history"></table></div></div>
        <div><strong style="font-size:13px">SPY Confirming Leg</strong><div class="tblwrap" style="margin-top:4px"><table id="top-spy"></table></div></div>
        <div><strong style="font-size:13px">Secondary Readout (SPY new high + $SPXA50R &lt; 50)</strong><div class="tblwrap" style="margin-top:4px"><table id="top-secondary"></table></div></div>
      </div>
    </details>

    <div class="sec-head">
      <h3>Hindenburg Omen — Canonical Miekka Live Gauge</h3>
      <button class="info-toggle" type="button" data-info="info-hb">ⓘ Rules</button>
    </div>
    <div class="info-box" id="info-hb">Fires when all 4 hold same day: (1) NYSE NH and NL each ≥ 2.2% of issues traded; (2) ^NYA 50d MA rising vs 50 trading days ago; (3) McClellan Oscillator &lt; 0; (4) NH ≤ 2× NL. Second fire within 36 calendar days confirms. Warning gauge (~25% historical hit rate), not a sell signal.</div>
    <div id="hb-hero"></div>
    <div class="tblwrap"><table id="hb-conditions"></table></div>
    <details>
      <summary>Hindenburg Omen Fire History</summary>
      <div class="tblwrap" style="margin-top:10px"><table id="hb-history"></table></div>
    </details>

    <div class="sec-head">
      <h3>Yield Curve (3M–10Y) — Trailing 24-Month Inversion Gauge</h3>
      <button class="info-toggle" type="button" data-info="info-yc">ⓘ Rules</button>
    </div>
    <div class="info-box" id="info-yc">Spread = ^IRX (3M) − ^TNX (10Y) in percentage points. Inversion = spread strictly &gt; 0 (1e-9 epsilon). Conditions gauge (8/8 recessions since 1969 preceded by inversion, plus 1966 &amp; 2022–2024 non-recessions), not a timing signal.</div>
    <div id="yc-hero"></div>
    <div class="cards" id="yc-cards"></div>
    <div class="chart" id="yc-chart" style="margin-top:10px"></div>
    <details>
      <summary>Yield Curve Merged Inversion Episodes (1962–Present)</summary>
      <div class="tblwrap tall" style="margin-top:10px"><table id="yc-episodes"></table></div>
    </details>

    <div class="sec-head">
      <h3>Extremely Simple Bottom Detector (ESBD)</h3>
      <button class="btn sm" type="button" onclick="window.__switchTab('breadth')">Open Full ESBD View →</button>
    </div>
    <div class="cards" id="esbd-overview"></div>

    <div class="sec-head">
      <h3>Signal Bands — All 30 Workbook Indicators</h3>
      <div class="seg" id="band-filters">
        <input type="search" id="band-search" placeholder="Filter indicator / group…" style="min-height:30px;padding:4px 9px" />
        <button class="btn sm on" type="button" data-bf="all">All</button>
        <button class="btn sm" type="button" data-bf="extreme">Extremes</button>
        <button class="btn sm" type="button" data-bf="active">Banded</button>
        <button class="btn sm" type="button" data-bf="missing">No Reading</button>
      </div>
    </div>
    <p class="cap">Click any column header to sort; click any row to inspect its full time-series chart &amp; source link.</p>
    <div class="tblwrap tall"><table id="band-table"></table></div>

    <div class="sec-head">
      <h3>Moving Averages vs Price</h3>
      <button class="btn sm" type="button" onclick="window.__switchTab('moving-averages')">Open MA Charts →</button>
    </div>
    <div class="cards" id="ma-glance"></div>
  </section>

  <!-- 2. BREADTH & ESBD -->
  <section id="breadth" class="tab-sec">
    <div class="sec-head"><h2>Market Breadth &amp; Cross-Universe Heatmap</h2></div>
    <p class="cap">Latest readings across all 4 universes colored by workbook bands. Click any row to load its time-series below.</p>
    <div class="tblwrap" style="margin-bottom:14px"><table class="hmap" id="breadth-heatmap"></table></div>

    <div class="controls">
      <label for="universe-sel">Universe</label>
      <select id="universe-sel"></select>
      <label style="display:inline-flex;align-items:center;gap:5px"><input type="checkbox" id="breadth-spy-ov" checked /> Overlay SPY</label>
    </div>
    <div class="chart" id="breadth-chart"></div>
    <div class="chart" id="bullish-chart" style="margin-top:10px"></div>

    <div class="sec-head"><h3>Latest Universe Breadth Readings</h3></div>
    <div class="tblwrap"><table id="breadth-table"></table></div>

    <div class="sec-head"><h3>Other Breadth Gauges (Split-Scale: $USHL vs 0–100% Series)</h3></div>
    <p class="cap">$USHL (net highs minus lows) sits in its own synchronized top panel so it never flattens the 0–100% percentage gauges below.</p>
    <div class="chart" id="gauges-chart"></div>

    <div class="sec-head"><h3>Extremely Simple Bottom Detector (ESBD)</h3></div>
    <p class="cap">ESBD = (NYSE new highs − NYSE new lows) ÷ NYSE issues traded (WSJ Market Diary). Fixed lines: Minor &lt; −16.67%, Major &lt; −33.33%. Statistical lines stay hidden until 30 stored readings exist.</p>
    <div class="cards" id="esbd-cards"></div>
    <div class="chart" id="esbd-chart" style="margin-top:10px"></div>
    <div class="chart-grid" style="margin-top:10px">
      <div class="tblwrap"><table id="esbd-compare"></table></div>
      <div class="tblwrap tall"><table id="esbd-history"></table></div>
    </div>
    <p class="cap" id="esbd-stat-note" style="margin-top:6px"></p>

    <div class="sec-head" id="vix-details"><h3>VIX Capitulation — 20-Year Episode Tables</h3></div>
    <div class="tblgrid" id="vix-episodes"></div>
    <div class="sec-head"><h3>Bullish-Signal Episodes (All 3 Conditions Held)</h3></div>
    <div class="tblwrap"><table id="vix-triggers"></table></div>
  </section>

  <!-- 3. MOVING AVERAGES -->
  <section id="moving-averages" class="tab-sec">
    <div class="sec-head"><h2>Moving Averages — Workbook Calendar-Window SMA &amp; Same-Day EMA</h2></div>
    <p class="cap">SMA 50/20/10 use the workbook's calendar-window mean [TODAY()−N, TODAY()] (≈36/15/7 bars). EMA 50/20/8 are SMA-seeded and same-day.</p>
    <div class="controls">
      <label for="ma-ticker">Ticker</label>
      <select id="ma-ticker"><option>QQQ</option><option>SPY</option><option>IWM</option></select>
      <label for="ma-range">Range</label>
      <select id="ma-range">
        <option value="92">3 months</option>
        <option value="183" selected>6 months</option>
        <option value="365">1 year</option>
        <option value="100000">All history</option>
      </select>
    </div>
    <div class="chart" id="ma-chart"></div>
    <div class="sec-head"><h3>Latest Averages vs Price</h3></div>
    <div class="tblwrap"><table id="ma-table"></table></div>
    <details style="margin-top:12px">
      <summary>Audit: Workbook Snapshot vs Recomputed (as of 2026-11-13)</summary>
      <div class="tblwrap" style="margin-top:10px"><table id="ma-compare"></table></div>
      <p class="cap" style="margin-top:6px">SMA matches to the cent. EMA differs by ≤$1.48 (0.21%) due to the workbook's 1-day lag and zero seed.</p>
    </details>
  </section>

  <!-- 4. EXTREME VALUES -->
  <section id="extremes" class="tab-sec">
    <div class="sec-head"><h2>Extreme Values &amp; Historical Range Gauges</h2></div>
    <p class="cap">Hand-maintained min/max table from the workbook. Bright bar = latest reading; subtle tick = 1 week ago (shows direction). Click any row to inspect its chart.</p>
    <div id="extremes-warn"></div>
    <div class="tblwrap"><table id="extremes-table"></table></div>
  </section>

  <!-- 5. HISTORICAL LAB -->
  <section id="historical" class="tab-sec">
    <div class="sec-head">
      <h2>Historical Lab</h2>
      <div class="seg" id="hist-bundles">
        <button class="btn sm" type="button" data-bundle="default">Default</button>
        <button class="btn sm" type="button" data-bundle="cap">Capitulation Bundle</button>
        <button class="btn sm" type="button" data-bundle="top">Narrowing Top Bundle</button>
        <button class="btn sm" type="button" data-bundle="sent">Sentiment Extremes</button>
      </div>
    </div>
    <div class="picker"><div class="ptitle">Indicators</div><div class="grid" id="hist-picker"></div></div>
    <div class="controls">
      <label for="hist-scale">Scale</label>
      <select id="hist-scale">
        <option value="raw">Raw values</option>
        <option value="idx" selected>Indexed to 100 (start = 100)</option>
        <option value="zscore">Z-Score (Std Dev)</option>
      </select>
      <label for="hist-from">From</label><input type="date" id="hist-from" />
      <label for="hist-to">To</label><input type="date" id="hist-to" />
      <div class="seg">
        <button class="btn sm" type="button" data-preset="tariff">Tariff crash</button>
        <button class="btn sm" type="button" data-preset="3m">3M</button>
        <button class="btn sm" type="button" data-preset="ytd26">YTD 2026</button>
        <button class="btn sm" type="button" data-preset="all">All</button>
      </div>
    </div>
    <div class="chart" id="hist-chart"></div>
    <div class="sec-head"><h3>Macro Events in Range</h3></div>
    <div class="rowcount" id="hist-events-count"></div>
    <div class="tblwrap tall"><table id="hist-events"></table></div>
  </section>

  <!-- 6. DATA EXPLORER -->
  <section id="explorer" class="tab-sec">
    <div class="sec-head"><h2>Data Explorer</h2></div>
    <p class="cap">Every observation in the store, filterable. Blank means no reading that day — never zero.</p>
    <div class="picker"><div class="ptitle">Groups</div><div class="grid" id="exp-groups" style="grid-template-columns:repeat(auto-fill,minmax(140px,1fr))"></div></div>
    <div class="picker"><div class="ptitle">Indicators</div><div class="grid" id="exp-picker"></div></div>
    <div class="controls">
      <label for="exp-from">From</label><input type="date" id="exp-from" />
      <label for="exp-to">To</label><input type="date" id="exp-to" />
      <button class="btn" type="button" id="exp-csv">Download Filtered CSV</button>
    </div>
    <div class="rowcount" id="exp-count"></div>
    <div class="tblwrap tall"><table id="exp-table"></table></div>
    <details>
      <summary>Coverage — First / Last Reading per Indicator</summary>
      <div class="tblwrap tall" style="margin-top:10px"><table id="coverage-table"></table></div>
    </details>
  </section>

  <!-- 7. JOURNAL & EVENTS -->
  <section id="events-notes" class="tab-sec">
    <div class="sec-head"><h2>Market Journal, Macro Events &amp; TQQQ Log</h2></div>
    <div class="sec-head"><h3>Thinking — Market Journal</h3></div>
    <div class="tblwrap tall"><table id="thinking-table" class="journal"></table></div>
    <div class="sec-head"><h3>Events — Macro Calendar</h3></div>
    <div class="controls">
      <label for="ev-search">Filter</label>
      <input type="search" id="ev-search" placeholder="FOMC, CPI, PMI, NFP…" />
    </div>
    <div class="rowcount" id="ev-count"></div>
    <div class="tblwrap tall"><table id="events-table"></table></div>
    <div class="sec-head"><h3>TQQQ Position Log (2025 Sheet Only)</h3></div>
    <p class="cap">Discretionary log seeded at 100 on 2024-12-16. No TQQQ log exists for 2026.</p>
    <div class="chart" id="tqqq-chart"></div>
    <div class="tblwrap tall" style="margin-top:10px"><table id="tqqq-table"></table></div>
  </section>

  <footer id="footer"></footer>
</div>

<!-- Slide-over Indicator Inspector Drawer -->
<div class="drawer-backdrop" id="drawer-bg"></div>
<aside class="drawer" id="drawer">
  <div class="drawer-head">
    <div>
      <h2 id="drawer-title" style="margin:0;font-size:18px">Indicator</h2>
      <div id="drawer-sub" style="font-size:12.5px;color:var(--muted);margin-top:2px"></div>
    </div>
    <button class="btn sm" type="button" id="drawer-close">Close (Esc)</button>
  </div>
  <div class="cards" id="drawer-stats" style="margin-bottom:10px"></div>
  <div class="chart" id="drawer-chart"></div>
  <div id="drawer-link" style="margin-top:10px;font-size:12.5px"></div>
</aside>

<script id="data" type="application/json">__DATA_JSON__</script>
<script id="sync-data" type="application/json">__SYNC_JSON__</script>
<script>
(function(){
"use strict";
var DATA = JSON.parse(document.getElementById('data').textContent);
var SYNC = JSON.parse(document.getElementById('sync-data').textContent);
var CONTENT_SHA = "__CONTENT_SHA__";
var META = DATA.meta, IND = DATA.indicators;
var PALETTE = ['#5B8DEF','#34A853','#E8B33D','#E05252','#B07FE8','#4ECDC4','#F08C4A','#9AA0A6','#7FB069','#E56399'];
var hasPlotly = typeof Plotly !== 'undefined';

function isNum(v){ return v !== null && v !== undefined && typeof v === 'number' && isFinite(v); }
function fmt(v, nd){ if(!isNum(v)) return '—'; if(nd===undefined) nd=2; return v.toLocaleString('en-US',{minimumFractionDigits:nd, maximumFractionDigits:nd}); }
function fmtSmart(v){ if(!isNum(v)) return '—'; return Number.isInteger(v) ? v.toLocaleString('en-US') : fmt(v, Math.abs(v)<1?4:2); }
function fmtInd(code, v){
  if(!isNum(v)) return '—';
  var u = (IND[code]||{}).unit;
  if(u==='fraction') return (v*100).toFixed(2)+'%';
  if(u==='price') return fmt(v,2);
  return fmtSmart(v);
}
function esc(s){ return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
function el(id){ return document.getElementById(id); }
function tableHTML(headers, rows){
  var h = '<thead><tr>'+headers.map(function(x,i){
    var cls = (x.c||'') + (x.sort?' sort':'');
    return '<th class="'+cls+'"'+(x.sort?' data-col="'+i+'"':'')+'>'+esc(x.t)+'</th>';
  }).join('')+'</tr></thead>';
  return h+'<tbody>'+rows+'</tbody>';
}
function plotLayout(title, yTitle, h){
  return {
    template:'plotly_dark', title:{text:title, font:{size:13.5, color:'#E8EAED'}, x:0.01},
    paper_bgcolor:'rgba(0,0,0,0)', plot_bgcolor:'#141821',
    font:{color:'#C8D0DC', size:11.5}, height:h||370,
    margin:{l:52,r:48,t:38,b:32}, hovermode:'x unified',
    legend:{orientation:'h', y:-0.16, font:{size:11}},
    xaxis:{gridcolor:'#1F2533', zeroline:false},
    yaxis:{title:yTitle||'', gridcolor:'#1F2533', zeroline:false}
  };
}
function draw(id, traces, layout){
  var node = el(id); if(!node) return;
  if(!hasPlotly){ node.innerHTML = '<div class="chartfail">Offline mode: Plotly CDN unavailable — all tables and cards carry exact values.</div>'; return; }
  Plotly.newPlot(node, traces, layout, {responsive:true, displaylogo:false, modeBarButtonsToRemove:['lasso2d','select2d']});
}
function seriesFrom(obj, code){
  var dates = Object.keys(obj).sort(), xs=[], ys=[];
  dates.forEach(function(d){ var v = (obj[d]||{})[code]; if(isNum(v)){ xs.push(d); ys.push(v); } });
  return {x:xs, y:ys};
}
function sparkSVG(vals, color, w, h){
  w=w||76; h=h||24;
  var clean = vals.filter(isNum);
  if(clean.length < 2) return '';
  var mn = Math.min.apply(null, clean), mx = Math.max.apply(null, clean);
  var span = (mx - mn) || 1;
  var pts = clean.map(function(v, i){
    var x = (i / (clean.length - 1)) * (w - 4) + 2;
    var y = h - 3 - ((v - mn) / span) * (h - 6);
    return x.toFixed(1)+','+y.toFixed(1);
  }).join(' ');
  var last = clean[clean.length-1], first = clean[0];
  var col = color || (last >= first ? '#34A853' : '#E05252');
  return '<svg class="spark" width="'+w+'" height="'+h+'" viewBox="0 0 '+w+' '+h+'"><polyline fill="none" stroke="'+col+'" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" points="'+pts+'"/></svg>';
}
function tailHistory(code, n){
  n = n || 20;
  var ds = Object.keys(DATA.history || {}).sort();
  var out = [];
  for(var i = ds.length - 1; i >= 0 && out.length < n; i--){
    var v = (DATA.history[ds[i]]||{})[code];
    if(isNum(v)) out.push(v);
  }
  return out.reverse();
}
function tailMA(ticker, n){
  n = n || 20;
  var s = (DATA.ma[ticker]||{}).series || {};
  var ds = Object.keys(s).sort();
  return ds.slice(-n).map(function(d){ return s[d].close; }).filter(isNum);
}
function pill(txt, color){
  return '<span class="pill" style="background:'+color+'22;color:'+color+';border:1px solid '+color+'66">'+esc(txt)+'</span>';
}

/* ---------- Header Telemetry (both dates + live age) ---------- */
(function(){
  var now = new Date();
  var asofD = new Date(META.as_of + 'T12:00:00');
  var liveAge = Math.max(0, Math.floor((now - asofD) / 86400000));
  var diverged = META.as_of !== META.prices_as_of;
  var ageCls = liveAge >= 4 ? 'warn' : 'ok';
  var syncHtml = '';
  if(SYNC){
    syncHtml = '<span class="badge '+(SYNC.ok?'ok':'err')+'">Sync: <b>'+(SYNC.ok?'PASS':'FAIL')+'</b></span>';
  }
  el('header-badges').innerHTML =
    '<span class="badge">Breadth: <b>'+esc(META.as_of)+'</b></span>' +
    '<span class="badge '+(diverged?'warn':'')+'">Prices: <b>'+esc(META.prices_as_of)+'</b>'+(diverged?' (diverged)':'')+'</span>' +
    '<span class="badge '+ageCls+'">Age: <b>'+liveAge+'d</b></span>' +
    '<span class="badge"><b>'+META.trading_days+'</b> sessions</span>' +
    syncHtml;
  el('notes').innerHTML = (META.notes||[]).map(function(n){ return '<li>'+esc(n)+'</li>'; }).join('');
  if(SYNC && SYNC.sources){
    var parts = Object.keys(SYNC.sources).map(function(k){
      var s = SYNC.sources[k];
      return k.toUpperCase()+': '+s.status+' ('+s.method+')';
    }).join(' · ');
    el('sync-banner').innerHTML = '<div class="badge '+(SYNC.ok?'ok':'err')+'" style="border-radius:6px;padding:6px 10px">Last Local Sync ('+esc((SYNC.finished_at||'').slice(0,19))+'): '+esc(parts || 'No browser sources run')+'</div>';
  }
  el('footer').textContent = 'Shiny\'s Market Monitor · Content SHA '+CONTENT_SHA+' · Built '+META.generated+' · Data '+META.first_date+' → '+META.as_of+' (Prices '+META.prices_as_of+'). Sources: Barchart, StockCharts, CNN Fear & Greed, NAAIM, AAII, IBD, Yahoo Finance, WSJ Market Diary, mcoscillator.com. No composite regime score is invented.';
})();

/* ---------- Tab & View Mode Navigation ---------- */
var renderedTabs = {};
function resizeVisibleCharts(){
  if(!hasPlotly) return;
  document.querySelectorAll('.js-plotly-plot').forEach(function(n){
    if(n.offsetParent !== null){ try{ Plotly.Plots.resize(n); }catch(e){} }
  });
}
function switchTab(id){
  document.querySelectorAll('#topnav button').forEach(function(b){
    b.classList.toggle('active', b.getAttribute('data-tab') === id);
  });
  document.querySelectorAll('section.tab-sec').forEach(function(s){
    s.classList.toggle('active', s.id === id);
  });
  if(!renderedTabs[id]){ renderTab(id); renderedTabs[id] = true; }
  setTimeout(resizeVisibleCharts, 40);
  window.scrollTo({top:0, behavior:'instant'});
}
window.__switchTab = switchTab;
document.querySelectorAll('#topnav button').forEach(function(b){
  b.addEventListener('click', function(){ switchTab(b.getAttribute('data-tab')); });
});
el('btn-view-mode').addEventListener('click', function(){
  var isTab = document.body.classList.toggle('tab-mode');
  this.textContent = isTab ? 'All-in-One Scroll' : 'Tabbed View';
  this.classList.toggle('on', !isTab);
  if(!isTab){
    ['overview','breadth','moving-averages','extremes','historical','explorer','events-notes'].forEach(function(t){
      if(!renderedTabs[t]){ renderTab(t); renderedTabs[t] = true; }
    });
  }
  setTimeout(resizeVisibleCharts, 60);
});
el('btn-meth').addEventListener('click', function(){
  el('meth-drawer').classList.toggle('open');
  this.classList.toggle('on', el('meth-drawer').classList.contains('open'));
});
document.querySelectorAll('.info-toggle').forEach(function(btn){
  btn.addEventListener('click', function(){
    var target = el(btn.getAttribute('data-info'));
    if(target) target.classList.toggle('open');
  });
});

/* Keyboard shortcuts: 1-7 tabs, / search, Esc close drawer */
var tabOrder = ['overview','breadth','moving-averages','extremes','historical','explorer','events-notes'];
document.addEventListener('keydown', function(e){
  if(e.key === 'Escape'){ closeDrawer(); return; }
  if(e.target && /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return;
  if(e.key >= '1' && e.key <= '7'){ switchTab(tabOrder[parseInt(e.key,10)-1]); }
  if(e.key === '/'){ e.preventDefault(); switchTab('overview'); var bs = el('band-search'); if(bs){ bs.focus(); bs.scrollIntoView({behavior:'smooth', block:'center'}); } }
});

/* ---------- Derived $NAHL helper ---------- */
var NAHL = DATA.nahl || null;
var nahlDates = [], nahlWMA = [], nahlInfo = null;
function wma9At(vals, i){
  if(i < 8) return null;
  var s = 0; for(var k=0;k<9;k++) s += vals[i-8+k]*(k+1);
  return s/45;
}
(function(){
  var hist = {};
  Object.keys(DATA.history||{}).sort().forEach(function(d){
    var v = (DATA.history[d]||{}).nahl; if(isNum(v)) hist[d] = v;
  });
  nahlDates = Object.keys(hist).sort();
  if(!nahlDates.length) return;
  var vals = nahlDates.map(function(d){ return hist[d]; });
  nahlWMA = vals.map(function(_,i){ return wma9At(vals,i); });
  var li = vals.length - 1, lw = nahlWMA[li], pw = li>0?nahlWMA[li-1]:null;
  var bull = isNum(lw) && vals[li] > lw;
  var cUp = bull && isNum(pw) && vals[li-1] <= pw;
  var cDn = !bull && isNum(lw) && isNum(pw) && vals[li-1] > pw;
  var dists = ((NAHL||{}).extremes||[]).map(function(e){
    return {label:e.label, value:e.value, dist:isNum(e.distance)?e.distance:vals[li]-e.value};
  });
  var near = (NAHL&&NAHL.nearest) || null;
  nahlInfo = {date:nahlDates[li], close:vals[li], wma:lw, bullish:bull, crossedUp:cUp, crossedDown:cDn,
    n:vals.length, hist:hist, dists:dists, nearest:near};
})();

/* ---------- Slide-over Indicator Inspector Drawer ---------- */
function closeDrawer(){
  el('drawer').classList.remove('open');
  el('drawer-bg').classList.remove('open');
}
el('drawer-close').addEventListener('click', closeDrawer);
el('drawer-bg').addEventListener('click', closeDrawer);
function inspectIndicator(code){
  var meta = IND[code] || {label:code, group:'', unit:'', source:''};
  var s = seriesFrom(DATA.history||{}, code);
  var bandRow = (DATA.band_status||[]).filter(function(r){ return r.code === code; })[0];
  el('drawer-title').textContent = meta.label + ' (' + code + ')';
  el('drawer-sub').textContent = (bandRow && bandRow.description ? bandRow.description + ' · ' : '') + 'Group: ' + (meta.group||'—') + ' · Freq: ' + (meta.freq||'—');
  var lastV = s.y.length ? s.y[s.y.length-1] : null;
  var lastD = s.x.length ? s.x[s.x.length-1] : '—';
  var mn = s.y.length ? Math.min.apply(null, s.y) : null;
  var mx = s.y.length ? Math.max.apply(null, s.y) : null;
  var pctRank = null;
  if(isNum(lastV) && s.y.length > 1){
    var le = s.y.filter(function(v){ return v <= lastV; }).length;
    pctRank = (le / s.y.length) * 100;
  }
  el('drawer-stats').innerHTML =
    '<div class="card"><div class="name">Latest ('+esc(lastD)+')</div><div class="val">'+fmtInd(code, lastV)+'</div>'+(bandRow?'<div class="bandline"><span class="dot" style="background:'+esc(bandRow.color)+'"></span>'+esc(bandRow.band)+'</div>':'')+'</div>' +
    '<div class="card"><div class="name">Stored Min / Max</div><div class="val" style="font-size:17px">'+fmtInd(code,mn)+' / '+fmtInd(code,mx)+'</div><div class="lastd">'+s.y.length+' observations</div></div>' +
    '<div class="card"><div class="name">Percentile (Stored)</div><div class="val">'+(isNum(pctRank)?fmt(pctRank,0)+'%':'—')+'</div><div class="lastd">within stored history</div></div>';
  el('drawer-link').innerHTML = meta.source ? 'Source: <a href="'+esc(meta.source)+'" target="_blank" rel="noopener">'+esc(meta.source)+'</a>' : '';
  el('drawer').classList.add('open');
  el('drawer-bg').classList.add('open');
  var spy = seriesFrom((DATA.ma.SPY||{}).series||{}, 'close');
  var traces = [{x:s.x, y:s.y, mode:'lines', name:meta.label, line:{color:'#5B8DEF', width:1.8}}];
  var lay = plotLayout(meta.label + ' vs SPY', meta.unit||'', 360);
  if(spy.x.length && code !== 'spy_close'){
    traces.push({x:spy.x, y:spy.y, mode:'lines', name:'SPY', yaxis:'y2', line:{color:'rgba(232,234,237,.35)', width:1.2}});
    lay.yaxis2 = {overlaying:'y', side:'right', showgrid:false, title:'SPY', tickfont:{color:'#687385'}};
  }
  setTimeout(function(){ draw('drawer-chart', traces, lay); }, 40);
}

/* ---------- Copy Morning Briefing Markdown ---------- */
el('btn-copy-brief').addEventListener('click', function(){
  var lines = ['# Shiny\'s Market Monitor — Briefing (' + META.as_of + ')',
    'Prices through: ' + META.prices_as_of + ' · Content SHA: ' + CONTENT_SHA, ''];
  lines.push('## Prices');
  ['QQQ','SPY','IWM','VIX'].forEach(function(t){
    var p = DATA.prices[t]; if(p) lines.push('- **'+t+'**: '+fmt(p.value,2)+' ('+(p.pct>=0?'+':'')+fmt(p.pct,2)+'%) ['+p.date+']');
  });
  var BC = (DATA.bcc||{}).latest;
  if(BC && isNum(BC.bcc)) lines.push('\n## Core Gauges\n- **BCC**: '+BC.bcc+' ('+BC.interpretation+') [SMA '+BC.sma+', NHNL '+BC.nhnl+', DBE '+BC.dbe+']');
  var TL = (DATA.top||{}).latest;
  if(TL) lines.push('- **Top Gauge**: '+(TL.firing?'FIRING':'SILENT')+' ('+fmt(TL.days_since_last_fire,0)+'d since last fire)');
  var HL = (DATA.hindenburg||{}).latest;
  if(HL) lines.push('- **Hindenburg Omen**: '+HL.status+' ('+HL.fires_in_window+' fires / 36d)');
  var YL = (DATA.yield_curve||{}).latest;
  if(YL) lines.push('- **Yield Curve (3M-10Y)**: '+YL.status+' (spread '+fmt(YL.spread,2)+'pp)');
  var VL = (DATA.vix||{}).latest;
  if(VL) lines.push('- **VIX Capitulation**: '+(VL.signal.triggered?'TRIGGERED':'not triggered')+' (VIX '+fmt(VL.close,2)+', top '+fmt(VL.top_pct.vix_close,1)+'%)');
  var BL = (DATA.bpnya||{}).latest;
  if(BL) lines.push('- **$BPNYA**: '+fmt(BL.close,2)+' ('+String(BL.state||'').toUpperCase()+')');
  var EL = (DATA.esbd||{}).latest;
  if(EL) lines.push('- **ESBD**: '+fmt(EL.value,2)+'% (Fixed: '+EL.fixed+', Stat: '+EL.statistical+')');
  var ML = (DATA.mcc||{}).latest;
  if(ML) lines.push('- **McClellan**: OSC '+fmt(ML.mcc_osc,2)+' · SUMM '+fmt(ML.summ,2)+' · DVOL% '+fmt(ML.dvol_pct,2)+'%');
  var md = lines.join('\n');
  if(navigator.clipboard){
    navigator.clipboard.writeText(md).then(function(){
      var b = el('btn-copy-brief'); b.textContent = 'Copied!'; setTimeout(function(){ b.textContent='Copy Briefing'; }, 1500);
    });
  }
});

/* ---------- Helper: Make any table sortable ---------- */
function makeSortable(tableEl){
  var ths = tableEl.querySelectorAll('th.sort');
  ths.forEach(function(th){
    th.addEventListener('click', function(){
      var idx = parseInt(th.getAttribute('data-col'), 10);
      var asc = th.getAttribute('data-dir') !== 'asc';
      ths.forEach(function(x){ x.removeAttribute('data-dir'); });
      th.setAttribute('data-dir', asc ? 'asc' : 'desc');
      var tb = tableEl.querySelector('tbody');
      var rows = Array.prototype.slice.call(tb.querySelectorAll('tr'));
      rows.sort(function(a,b){
        var av = (a.children[idx]||{}).textContent.trim();
        var bv = (b.children[idx]||{}).textContent.trim();
        var an = parseFloat(av.replace(/[^0-9.\-]/g,''));
        var bn = parseFloat(bv.replace(/[^0-9.\-]/g,''));
        var cmp = (!isNaN(an) && !isNaN(bn) && !/^\d{4}-\d{2}-\d{2}$/.test(av)) ? (an - bn) : av.localeCompare(bv);
        return asc ? cmp : -cmp;
      });
      rows.forEach(function(r){ tb.appendChild(r); });
    });
  });
}

/* ================================================================
   TAB RENDERERS (Lazy-rendered on first visit)
   ================================================================ */
function renderTab(id){
  if(id==='overview') renderOverview();
  else if(id==='breadth') renderBreadthTab();
  else if(id==='moving-averages') renderMATab();
  else if(id==='extremes') renderExtremesTab();
  else if(id==='historical') renderHistoricalTab();
  else if(id==='explorer') renderExplorerTab();
  else if(id==='events-notes') renderEventsTab();
}

/* ---------- 1. OVERVIEW / COMMAND CENTER ---------- */
function renderOverview(){
  // Alerts strip (facts only — no composite score)
  var alerts = [];
  var covLast = {}; (DATA.coverage||[]).forEach(function(r){ covLast[r.code]=r.last; });
  var BC = (DATA.bcc||{}).latest, TL = (DATA.top||{}).latest, HL = (DATA.hindenburg||{}).latest;
  var VL = (DATA.vix||{}).latest, BL = (DATA.bpnya||{}).latest, EL = (DATA.esbd||{}).latest;
  var YL = (DATA.yield_curve||{}).latest, ML = (DATA.mcc||{}).latest;

  if(TL && TL.firing) alerts.push(pill('TOP GAUGE FIRING', '#E05252'));
  if(HL && HL.status !== 'INACTIVE') alerts.push(pill('HINDENBURG: '+HL.status, HL.status==='CONFIRMED'?'#E05252':'#E8B33D'));
  if(VL && VL.signal && VL.signal.triggered) alerts.push(pill('VIX CAPITULATION TRIGGERED', '#34A853'));
  if(BL && BL.state && BL.state !== 'neutral') alerts.push(pill('$BPNYA '+BL.state.toUpperCase(), BL.state==='bullish'?'#34A853':'#E8B33D'));
  if(EL && EL.fixed && EL.fixed !== 'No signal') alerts.push(pill('ESBD: '+EL.fixed, '#E8B33D'));
  if(nahlInfo && nahlInfo.crossedUp) alerts.push(pill('$NAHL CROSSED ABOVE 9d WMA', '#34A853'));
  if(nahlInfo && nahlInfo.crossedDown) alerts.push(pill('$NAHL CROSSED BELOW 9d WMA', '#E05252'));
  var extBands = (DATA.band_status||[]).filter(function(r){ return /extreme/i.test(r.band); });
  extBands.forEach(function(r){ alerts.push(pill(r.label+': '+r.band+' ('+fmtInd(r.code,r.value)+')', r.color)); });
  var nearExt = (DATA.extremes||[]).filter(function(e){ return isNum(e.position_pct)&&(e.position_pct<=10||e.position_pct>=90)&&!META.discontinued[e.code]; });
  nearExt.forEach(function(e){ alerts.push(pill('Range extreme: '+e.label+' @ '+fmt(e.position_pct,0)+'%', '#E8B33D')); });
  el('alerts-strip').innerHTML = '<span class="alabel">Active Highlights</span>' +
    (alerts.length ? alerts.join('') : '<span style="color:var(--muted)">No extreme bands or active trigger alerts on '+esc(META.as_of)+'.</span>');

  // Price cards with 20d sparklines
  el('price-cards').innerHTML = ['QQQ','SPY','IWM','VIX'].map(function(t){
    var p = DATA.prices[t]; if(!p) return '';
    var cls = p.pct > 0 ? 'up' : (p.pct < 0 ? 'down' : '');
    var arrow = p.pct > 0 ? '▲' : (p.pct < 0 ? '▼' : '·');
    var sp = (t==='VIX') ? tailHistory('vix_close', 20) : tailMA(t, 20);
    return '<div class="card click" data-inspect="'+(t.toLowerCase()+'_close')+'"><div class="card-top"><div><div class="name">'+t+'</div>' +
      '<div class="val">'+fmt(p.value,2)+'</div></div>'+sparkSVG(sp, null, 82, 26)+'</div>' +
      '<div class="delta '+cls+'">'+arrow+' '+(p.pct>=0?'+':'')+fmt(p.pct,2)+'% on the day</div>' +
      '<div class="lastd">'+esc(p.date)+'</div></div>';
  }).join('');

  // 4-column Signal Matrix (pure display grouping, zero invented score)
  var maSummary = ['QQQ','SPY','IWM'].map(function(t){
    var st = (DATA.ma[t]||{}).status || [];
    var ab = st.filter(function(x){ return x.vs_price==='above'; }).length;
    var col = ab===6?'#34A853':(ab>=3?'#E8B33D':'#E05252');
    return '<span class="pill" style="background:'+col+'22;color:'+col+';border:1px solid '+col+'55">'+t+' '+ab+'/6</span>';
  }).join(' ');
  var bccCol = BC && isNum(BC.bcc) ? (BC.bcc>=5?'#34A853':(BC.bcc>=3?'#E8B33D':'#E05252')) : '#9AA0A6';
  var PL = ((DATA.top||{}).participation||{}).latest;
  var darkRed = (DATA.band_status||[]).filter(function(r){ return /extreme high|extreme greed/i.test(r.band); }).length;
  var darkGrn = (DATA.band_status||[]).filter(function(r){ return /extreme low|extreme fear/i.test(r.band); }).length;
  var vMet = VL && VL.signal ? [VL.signal.cond_low_above_sma, VL.signal.cond_close_10pct_above_sma, VL.signal.cond_close_below_open].filter(Boolean).length : 0;
  var ycCol = YL ? (YL.status==='INVERTED NOW'?'#E05252':(YL.status==='INVERTED WITHIN 24 MONTHS'?'#E8B33D':'#34A853')) : '#9AA0A6';

  el('cockpit-grid').innerHTML =
    '<div class="cockpit-col"><div class="ctitle"><span>Trend &amp; Structure</span><span>BCC · MAs</span></div>' +
      '<div class="sig-row"><span class="k">Bear Catcher (BCC)</span><span class="v" style="color:'+bccCol+'">'+(BC&&isNum(BC.bcc)?BC.bcc+' / 7':'—')+'</span></div>' +
      (BC&&isNum(BC.bcc)?'<div class="sig-row"><span class="k">BCC Bits</span><span class="bit-pills"><span class="bit '+(BC.sma?'on':'off')+'">SMA '+BC.sma+'</span><span class="bit '+(BC.nhnl?'on':'off')+'">NHNL '+BC.nhnl+'</span><span class="bit '+(BC.dbe?'on':'off')+'">DBE '+BC.dbe+'</span></span></div>':'') +
      '<div class="sig-row"><span class="k">Price &gt; MAs</span><span>'+maSummary+'</span></div>' +
      '<div class="sig-row"><span class="k">$NAHL vs WMA9</span><span class="v" style="color:'+(nahlInfo&&nahlInfo.bullish?'#34A853':'#E05252')+'">'+(nahlInfo?(nahlInfo.bullish?'BULLISH':'BEARISH')+' ('+fmt(nahlInfo.close,0)+')':'—')+'</span></div>' +
    '</div>' +

    '<div class="cockpit-col"><div class="ctitle"><span>Top &amp; Exhaustion</span><span>Warnings</span></div>' +
      '<div class="sig-row"><span class="k">Top Gauge (QQQ)</span><span class="v" style="color:'+(TL&&TL.firing?'#E05252':'#34A853')+'">'+(TL?(TL.firing?'FIRING':'SILENT')+' ('+fmt(TL.days_since_last_fire,0)+'d)':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">Hindenburg Omen</span><span class="v" style="color:'+(HL?(HL.status==='CONFIRMED'?'#E05252':(HL.status==='UNCONFIRMED'?'#E8B33D':'#34A853')):'#9AA0A6')+'">'+(HL?esc(HL.status):'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">QQQE/QQQ vs 99d Hi</span><span class="v">'+(PL&&PL.qqq?fmt(PL.qqq.pct_below_99d_high,2)+'%':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">RSP/SPY vs 99d Hi</span><span class="v">'+(PL&&PL.rsp?fmt(PL.rsp.pct_below_99d_high,2)+'%':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">Extreme High Bands</span><span class="v" style="color:'+(darkRed?'#E05252':'var(--muted)')+'">'+darkRed+' of 30</span></div>' +
    '</div>' +

    '<div class="cockpit-col"><div class="ctitle"><span>Bottom &amp; Capitulation</span><span>Vol · Breadth</span></div>' +
      '<div class="sig-row"><span class="k">VIX Signal</span><span class="v" style="color:'+(VL&&VL.signal.triggered?'#34A853':'var(--muted)')+'">'+(VL?(VL.signal.triggered?'TRIGGERED':'OFF')+' ('+vMet+'/3)':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">VIX / VIX3M</span><span class="v">'+(VL?fmt(VL.ratio,3)+' (top '+fmt(VL.top_pct.ratio,0)+'%)':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">$BPNYA Signal</span><span class="v" style="color:'+(BL?(BL.state==='bullish'?'#34A853':(BL.state==='armed'?'#E8B33D':'var(--muted)')):'var(--muted)')+'">'+(BL?esc(BL.state).toUpperCase()+' ('+fmt(BL.close,2)+')':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">ESBD (Fixed)</span><span class="v">'+(EL?fmt(EL.value,2)+'% · '+esc(EL.fixed):'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">Extreme Low Bands</span><span class="v" style="color:'+(darkGrn?'#34A853':'var(--muted)')+'">'+darkGrn+' of 30</span></div>' +
    '</div>' +

    '<div class="cockpit-col"><div class="ctitle"><span>Macro &amp; Internals</span><span>Conditions</span></div>' +
      '<div class="sig-row"><span class="k">Yield Curve 3M–10Y</span><span class="v" style="color:'+ycCol+'">'+(YL?fmt(YL.spread,2)+'pp':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">24m Status</span><span class="v" style="font-size:11.5px;color:'+ycCol+'">'+(YL?esc(YL.status):'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">McC OSC / DVOL%</span><span class="v">'+(ML?fmt(ML.mcc_osc,1)+' · '+fmt(ML.dvol_pct,1)+'%':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">McC SUMM</span><span class="v">'+(ML?fmt(ML.summ,1):'—')+'</span></div>' +
    '</div>';

  // Sentiment cards with sparklines + click to inspect
  var sentimentList = DATA.sentiment.slice();
  if(nahlInfo && !sentimentList.some(function(s){ return s.code==='nahl'; })){
    sentimentList.push({code:'nahl', label:'$NAHL', value:nahlInfo.close, band:(nahlInfo.bullish?'BULLISH vs WMA9':'BEARISH vs WMA9'), color:(nahlInfo.bullish?'#34A853':'#E05252'), last_date:nahlInfo.date});
  }
  el('sentiment-cards').innerHTML = sentimentList.map(function(s){
    var val = isNum(s.value) ? fmtSmart(s.value) : '—';
    var sp = tailHistory(s.code, 20);
    return '<div class="card click" data-inspect="'+esc(s.code)+'"><div class="card-top"><div><div class="name">'+esc(s.label)+'</div>' +
      '<div class="val">'+val+'</div></div>'+sparkSVG(sp, s.color==='#9AA0A6'?'#5B8DEF':s.color, 72, 24)+'</div>' +
      '<div class="bandline"><span class="dot" style="background:'+esc(s.color)+'"></span>'+esc(s.band)+'</div>' +
      '<div class="lastd">last '+esc(s.last_date||'—')+'</div></div>';
  }).join('');

  // McClellan cards + Dual-Panel OSC & SUMM chart
  var MCC = DATA.mcc || null;
  if(MCC && MCC.latest && isNum(MCC.latest.dvol_pct)){
    el('mcc-cards').innerHTML =
      '<div class="card"><div class="name">DVOL% (NYSE)</div><div class="val">'+fmt(ML.dvol_pct,2)+'%</div><div class="detail">Up '+fmt(ML.up_volume,0)+' · Down '+fmt(ML.down_volume,0)+' (000s)</div><div class="lastd">'+esc(ML.date)+'</div></div>' +
      '<div class="card"><div class="name">McC OSC</div><div class="val '+(ML.mcc_osc>=0?'up':'down')+'">'+fmt(ML.mcc_osc,2)+'</div><div class="lastd">as published</div></div>' +
      '<div class="card"><div class="name">PRIOR McC OSC</div><div class="val">'+fmt(ML.prior_mcc_osc,2)+'</div><div class="lastd">prior session</div></div>' +
      '<div class="card"><div class="name">McC OSC Change</div><div class="val '+(ML.change>=0?'up':'down')+'">'+(ML.change>=0?'+':'')+fmt(ML.change,2)+'</div><div class="lastd">today minus prior</div></div>';
    el('mcc-summ-cards').innerHTML =
      '<div class="card"><div class="name">SUMM Index</div><div class="val '+(ML.summ>=0?'up':'down')+'">'+fmt(ML.summ,2)+'</div><div class="lastd">running sum · '+esc(ML.date)+'</div></div>' +
      '<div class="card"><div class="name">PRIOR SUMM</div><div class="val">'+fmt(ML.prior_summ,2)+'</div><div class="lastd">prior session</div></div>' +
      '<div class="card"><div class="name">SUMM Change</div><div class="val '+(ML.summ_change>=0?'up':'down')+'">'+(ML.summ_change>=0?'+':'')+fmt(ML.summ_change,2)+'</div><div class="lastd">equals today\'s McC OSC</div></div>';
    renderMccChart();
  }
  el('mcc-spy-ov').addEventListener('change', renderMccChart);

  // $NAHL chart + tables
  if(nahlInfo){
    var nx = nahlDates.slice(), nClose = nx.map(function(d){ return nahlInfo.hist[d]; });
    var ntraces = [
      {x:nx, y:nClose, mode:'lines+markers', name:'$NAHL close', line:{color:'#5B8DEF', width:2}, marker:{size:6}},
      {x:nx, y:nahlWMA, mode:'lines', name:'9-day WMA', line:{color:'#E8B33D', width:2}}
    ];
    (NAHL.extremes||[]).forEach(function(e){
      ntraces.push({x:[nx[0], nx[nx.length-1]], y:[e.value, e.value], mode:'lines', name:e.label+' '+fmt(e.value,0),
        line:{color:'#E05252', dash:'dash', width:1}, hoverinfo:'skip'});
    });
    draw('nahl-chart', ntraces, plotLayout('$NAHL Close vs 9-Day WMA (saved bottoms dashed)', 'net highs − lows', 330));
    el('nahl-history').innerHTML = tableHTML([{t:'Date'},{t:'Close',c:'num'},{t:'WMA 9',c:'num'},{t:'Gap',c:'num'},{t:'Signal'}],
      nahlDates.slice().reverse().map(function(d, ri){
        var i = nahlDates.length-1-ri, c = nahlInfo.hist[d], w = nahlWMA[i];
        var sig = !isNum(w)?'building ('+(i+1)+'/9)':(c>w?'BULLISH':'BEARISH');
        var col = !isNum(w)?'#E8B33D':(c>w?'#34A853':'#E05252');
        return '<tr><td class="date">'+esc(d)+'</td><td class="num">'+fmt(c,0)+'</td><td class="num">'+(isNum(w)?fmt(w,2):'—')+'</td>' +
          '<td class="num">'+(isNum(w)?(c-w>=0?'+':'')+fmt(c-w,2):'—')+'</td><td>'+pill(sig,col)+'</td></tr>';
      }).join(''));
    el('nahl-extremes').innerHTML = tableHTML([{t:'Saved Bottom'},{t:'Value',c:'num'},{t:'Distance',c:'num'},{t:''}],
      nahlInfo.dists.map(function(d){
        var isN = nahlInfo.nearest && d.label===nahlInfo.nearest.label;
        return '<tr><td>'+esc(d.label)+'</td><td class="num">'+fmt(d.value,0)+'</td><td class="num">'+(d.dist>=0?fmt(d.dist,0)+' above':fmt(-d.dist,0)+' below')+'</td><td>'+(isN?pill('nearest','#E8B33D'):'')+'</td></tr>';
      }).join(''));
  }

  // VIX cards + signal + trailing VIX vs 10d SMA chart
  if(VL && isNum(VL.close)){
    var VR = VL.ranks||{}, VT = VL.top_pct||{};
    function vcell(name, val, rk, tp, sub){
      return '<div class="card"><div class="name">'+esc(name)+'</div><div class="val">'+val+'</div>' +
        '<div class="detail">rank '+fmt(rk,0)+' · top '+fmt(tp,1)+'%</div>'+(sub?'<div class="lastd">'+esc(sub)+'</div>':'')+'</div>';
    }
    function ptxt(v){ return (v>=0?'+':'')+fmt(v,1)+'%'; }
    el('vix-cards').innerHTML =
      vcell('VIX Close', fmt(VL.close,2), VR.vix_close, VT.vix_close, VL.date) +
      vcell('10d SMA', fmt(VL.sma10,2), VR.sma10, VT.sma10, '10d simple mean') +
      vcell('% vs 10d SMA', ptxt(VL.pct_vs_sma), VR.pct_vs_sma, VT.pct_vs_sma, '≥ +10% to arm') +
      vcell('% vs 21d Low', ptxt(VL.pct_vs_21d_low), VR.pct_vs_21d_low, VT.pct_vs_21d_low, 'lowest close / 21d') +
      vcell('VIX3M Close', fmt(VL.vix3m,2), VR.vix3m, VT.vix3m, '3-month vol') +
      vcell('VIX / VIX3M', fmt(VL.ratio,3), VR.ratio, VT.ratio, '> 1.0 = backwardation');
    var VS = VL.signal||{};
    var conds = [['low > 10d SMA',!!VS.cond_low_above_sma],['close ≥ SMA +10%',!!VS.cond_close_10pct_above_sma],['close < open',!!VS.cond_close_below_open]];
    var sc = VS.triggered ? '#34A853' : '#E8B33D';
    el('vix-signal').innerHTML = '<div class="card" style="display:flex;flex-wrap:wrap;gap:10px;align-items:center">' +
      pill('BULLISH SIGNAL: '+(VS.triggered?'TRIGGERED':'NOT TRIGGERED')+' ('+vMet+'/3)', sc) +
      '<span style="font-family:var(--mono);font-size:12.5px;color:var(--muted)">'+conds.map(function(c){
        return esc(c[0])+' <b style="color:'+(c[1]?'#34A853':'#E05252')+'">'+(c[1]?'✓':'✗')+'</b>';
      }).join(' · ')+'</span></div>';
    // Plot VIX close + 10d SMA + +10% band from history
    var vs = seriesFrom(DATA.history||{}, 'vix_close');
    var sma10 = vs.y.map(function(_,i){ if(i<9) return null; var s=0; for(var k=0;k<10;k++) s+=vs.y[i-k]; return s/10; });
    var band10 = sma10.map(function(v){ return isNum(v)?v*1.1:null; });
    draw('vix-chart', [
      {x:vs.x, y:vs.y, mode:'lines', name:'^VIX close', line:{color:'#E05252', width:1.8}},
      {x:vs.x, y:sma10, mode:'lines', name:'10d SMA', line:{color:'#5B8DEF', width:1.5}},
      {x:vs.x, y:band10, mode:'lines', name:'10d SMA +10%', line:{color:'#E8B33D', dash:'dash', width:1.2}}
    ], plotLayout('^VIX Close vs 10-Day SMA & +10% Capitulation Band', 'VIX', 320));
  }

  // $BPNYA cards + chart
  if(BL && isNum(BL.close)){
    var bs = String(BL.state||'neutral').toUpperCase();
    var bc = bs==='BULLISH'?'#34A853':(bs==='ARMED'?'#E8B33D':'#9AA0A6');
    el('bpnya-cards').innerHTML =
      '<div class="card"><div class="name">$BPNYA Close</div><div class="val">'+fmt(BL.close,2)+'</div><div class="lastd">'+esc(BL.date)+'</div></div>' +
      '<div class="card"><div class="name">Signal State</div><div class="val" style="font-size:19px;color:'+bc+'">'+esc(bs)+'</div><div class="lastd">'+(BL.triggered_today?'Triggered today!':(bs==='ARMED'?'Watching for low × 1.06':'Arms on close < 31'))+'</div></div>' +
      '<div class="card"><div class="name">Low Since &lt; 31</div><div class="val">'+fmt(BL.low,2)+'</div><div class="lastd">'+(BL.armed_since?'armed '+esc(BL.armed_since):'not armed')+'</div></div>' +
      '<div class="card"><div class="name">Trigger (Low × 1.06)</div><div class="val">'+fmt(BL.trigger,2)+'</div><div class="lastd">'+(isNum(BL.pct_above_low)?fmt(BL.pct_above_low,1)+'% above low':'set when armed')+'</div></div>';
    var bp = seriesFrom(DATA.history||{}, 'bpnya');
    if(bp.x.length){
      var bpt = [{x:bp.x, y:bp.y, mode:'lines+markers', name:'$BPNYA', line:{color:'#5B8DEF', width:2}, marker:{size:6}}];
      var bpl = plotLayout('$BPNYA Stored Closes (Arming Zone < 31)', '%', 270);
      bpl.shapes = [{type:'line', x0:bp.x[0], x1:bp.x[bp.x.length-1], y0:31, y1:31, line:{color:'#E8B33D', dash:'dash', width:1.3}}];
      if(isNum(BL.trigger)) bpl.shapes.push({type:'line', x0:bp.x[0], x1:bp.x[bp.x.length-1], y0:BL.trigger, y1:BL.trigger, line:{color:'#34A853', dash:'dot', width:1.3}});
      draw('bpnya-chart', bpt, bpl);
    } else { el('bpnya-chart').style.display='none'; }
  }

  // Bear Catcher (BCC)
  if(BC && isNum(BC.bcc)){
    el('bcc-hero').innerHTML = '<div class="hero"><div class="hstate" style="color:'+bccCol+';font-size:48px">'+BC.bcc+'</div>' +
      '<div><div class="hinterp">'+esc(BC.interpretation)+'</div><div class="hsub">As of '+esc(BC.date)+'</div>' +
      '<div class="hbits">SMA <b>'+BC.sma+'</b>×1 + NHNL <b>'+BC.nhnl+'</b>×2 + DBE <b>'+BC.dbe+'</b>×4 = <b>'+BC.bcc+'</b></div></div></div>';
    function bcard(n, bit, m, st, det, sub){
      var c = bit ? '#34A853' : '#E05252';
      return '<div class="card"><div class="name">'+esc(n)+'</div><div class="val" style="color:'+c+'">'+bit+' <span style="font-size:13px;color:var(--muted)">×'+m+'</span></div>' +
        '<div class="bandline"><span class="dot" style="background:'+c+'"></span>'+esc(st)+'</div><div class="detail">'+det+'</div><div class="lastd">'+esc(sub)+'</div></div>';
    }
    el('bcc-cards').innerHTML =
      bcard('SMA Slope (SPY 200d)', BC.sma, 1, BC.sma?'BULLISH — rising':'BEARISH — falling', 'SMA200 '+fmt(BC.sma200_today,2)+' vs '+fmt(BC.sma200_lag,2), 'lag '+esc(BC.sma200_lag_date)) +
      bcard('NH/NL ($NAHL WMA9)', BC.nhnl, 2, BC.nhnl?'BULLISH — WMA > 0':'BEARISH — WMA ≤ 0', 'WMA9 '+fmt(BC.nahl_wma9,2)+' · close '+fmt(BC.nahl_close,0), BC.n_nahl+' closes stored') +
      bcard('DBE (SPY 99d High)', BC.dbe, 4, BC.dbe?'BULLISH — high in 99d':'BEARISH — no high', 'Last high '+esc(BC.last_new_high||'—')+' ('+fmt(BC.days_since_new_high,0)+'d ago)', BC.new_highs_in_window+' highs in 99d');
    var interp = DATA.bcc.interpretations||{};
    el('bcc-scale').innerHTML = tableHTML([{t:'BCC',c:'num'},{t:'SMA',c:'num'},{t:'NHNL',c:'num'},{t:'DBE',c:'num'},{t:'Interpretation'},{t:''}],
      [0,1,2,3,4,5,6,7].map(function(v){
        var cur = v===BC.bcc;
        return '<tr'+(cur?' class="cur-row"':'')+'><td class="num"><b>'+v+'</b></td><td class="num">'+(v&1)+'</td><td class="num">'+((v>>1)&1)+'</td><td class="num">'+((v>>2)&1)+'</td><td>'+esc(interp[String(v)]||'')+'</td><td>'+(cur?pill('current',bccCol):'')+'</td></tr>';
      }).join(''));
    el('bcc-history').innerHTML = tableHTML([{t:'Date'},{t:'BCC',c:'num'},{t:'SMA',c:'num'},{t:'NHNL',c:'num'},{t:'DBE',c:'num'},{t:'Interpretation'}],
      (DATA.bcc.history||[]).slice().reverse().map(function(r){
        return '<tr><td class="date">'+esc(r.date)+'</td><td class="num"><b>'+r.bcc+'</b></td><td class="num">'+r.sma+'</td><td class="num">'+r.nhnl+'</td><td class="num">'+r.dbe+'</td><td>'+esc(interp[String(r.bcc)]||'')+'</td></tr>';
      }).join(''));
  }

  // Top Gauge + Equal-Weight Participation Chart
  if(TL){
    var tc = TL.firing ? '#E05252' : '#34A853';
    var tSpy = (DATA.top.spy||{}).latest;
    el('top-hero').innerHTML = '<div class="hero"><div class="hstate" style="color:'+tc+'">'+(TL.firing?'FIRING':'SILENT')+'</div>' +
      '<div><div class="hinterp">'+fmt(TL.days_since_last_fire,0)+' trading days since last QQQ fire</div>' +
      '<div class="hsub">As of '+esc(TL.date)+'</div>' +
      '<div class="hbits">QQQ <b>$'+fmt(TL.qqq_close,2)+'</b> · $USHL <b>'+fmt(TL.ushl,0)+'</b>'+(tSpy?' · SPY leg <b>'+(tSpy.firing?'FIRING':'silent')+'</b> ('+fmt(tSpy.days_since_last_fire,0)+'d)':'')+'</div></div></div>';
    function fmtDD(v){ return isNum(v)?(v*100).toFixed(2)+'%':'—'; }
    el('top-history').innerHTML = tableHTML([{t:'Date'},{t:'QQQ',c:'num'},{t:'$USHL',c:'num'},{t:'20d DD',c:'num'}],
      (DATA.top.history||[]).slice().reverse().map(function(r){ return '<tr><td class="date">'+esc(r.date)+'</td><td class="num">$'+fmt(r.qqq_close,2)+'</td><td class="num">'+fmt(r.ushl,0)+'</td><td class="num">'+fmtDD(r.drawdown_20)+'</td></tr>'; }).join(''));
    el('top-spy').innerHTML = tableHTML([{t:'Date'},{t:'SPY',c:'num'},{t:'$USHL',c:'num'},{t:'20d DD',c:'num'}],
      ((DATA.top.spy||{}).history||[]).slice().reverse().map(function(r){ return '<tr><td class="date">'+esc(r.date)+'</td><td class="num">$'+fmt(r.spy_close,2)+'</td><td class="num">'+fmt(r.ushl,0)+'</td><td class="num">'+fmtDD(r.drawdown_20)+'</td></tr>'; }).join(''));
    el('top-secondary').innerHTML = tableHTML([{t:'Date'},{t:'SPY',c:'num'},{t:'$SPXA50R',c:'num'},{t:'20d DD',c:'num'}],
      ((DATA.top.secondary||{}).history||[]).slice().reverse().map(function(r){ return '<tr><td class="date">'+esc(r.date)+'</td><td class="num">$'+fmt(r.spy_close,2)+'</td><td class="num">'+fmt(r.spxa50r,1)+'</td><td class="num">'+fmtDD(r.drawdown_20)+'</td></tr>'; }).join(''));
    if(PL){
      function prow(name, leg){
        if(!leg) return '';
        var b = isNum(leg.pct_below_99d_high)?(leg.pct_below_99d_high===0?'0.00% (at 99d high)':fmt(leg.pct_below_99d_high,2)+'%'):'—';
        var m = isNum(leg.pct_vs_50d_ma)?(leg.pct_vs_50d_ma>=0?'+':'')+fmt(leg.pct_vs_50d_ma,2)+'%':'—';
        return '<tr><td><b>'+name+'</b></td><td class="num">'+fmt(leg.value,4)+'</td><td class="num">'+b+'</td><td class="num">'+m+'</td></tr>';
      }
      el('top-participation').innerHTML = tableHTML([{t:'Equal-Weight Ratio ('+PL.date+')'},{t:'Latest',c:'num'},{t:'% Below 99d High',c:'num'},{t:'% vs 50d MA',c:'num'}],
        prow('QQQE / QQQ', PL.qqq)+prow('RSP / SPY', PL.rsp));
      var ph = ((DATA.top.participation||{}).history||[]);
      if(ph.length){
        draw('part-chart', [
          {x:ph.map(function(r){return r.date;}), y:ph.map(function(r){return r.qqq_pct_below_99d_high;}), mode:'lines', name:'QQQE/QQQ % below 99d high', line:{color:'#5B8DEF', width:1.7}},
          {x:ph.map(function(r){return r.date;}), y:ph.map(function(r){return r.rsp_pct_below_99d_high;}), mode:'lines', name:'RSP/SPY % below 99d high', line:{color:'#34A853', width:1.7}}
        ], plotLayout('Equal-Weight Participation — % Below 99-Day High (display only)', '% vs 99d high', 300));
      }
    }
  }

  // Hindenburg Omen
  if(HL){
    var hc = HL.conditions||{}, hcol = HL.status==='CONFIRMED'?'#E05252':(HL.status==='UNCONFIRMED'?'#E8B33D':'#34A853');
    el('hb-hero').innerHTML = '<div class="hero"><div class="hstate" style="color:'+hcol+'">'+esc(HL.status)+'</div>' +
      '<div><div class="hinterp">'+HL.fires_in_window+' fire(s) in trailing 36 days</div><div class="hsub">As of '+esc(HL.date)+(isNum(HL.days_since_last_fire)?' · '+HL.days_since_last_fire+'d since last fire':' · no fires in stored history')+'</div></div></div>';
    var esl = (DATA.esbd||{}).latest||{};
    el('hb-conditions').innerHTML = tableHTML([{t:'Condition'},{t:'Rule'},{t:'Latest ('+esc(HL.date)+')',c:'num'},{t:'Status'}],
      '<tr><td>1 · Highs &amp; Lows elevated</td><td>NH% and NL% ≥ 2.2%</td><td class="num">NH '+fmt(hc.nh_pct,2)+'% · NL '+fmt(hc.nl_pct,2)+'%</td><td>'+pill(isNum(hc.nh_pct)&&isNum(hc.nl_pct)&&hc.nh_pct>=2.2&&hc.nl_pct>=2.2?'Met':'Not met', isNum(hc.nh_pct)&&isNum(hc.nl_pct)&&hc.nh_pct>=2.2&&hc.nl_pct>=2.2?'#34A853':'#E05252')+'</td></tr>' +
      '<tr><td>2 · ^NYA 50d MA rising</td><td>Above 50 trading days ago</td><td class="num">'+(hc.ma_rising?'Rising':'Not rising')+'</td><td>'+pill(hc.ma_rising?'Met':'Not met', hc.ma_rising?'#34A853':'#E05252')+'</td></tr>' +
      '<tr><td>3 · McClellan Oscillator &lt; 0</td><td>McC OSC negative</td><td class="num">'+fmt(hc.mcc_osc,3)+'</td><td>'+pill(isNum(hc.mcc_osc)&&hc.mcc_osc<0?'Met':'Not met', isNum(hc.mcc_osc)&&hc.mcc_osc<0?'#34A853':'#E05252')+'</td></tr>' +
      '<tr><td>4 · Highs cap</td><td>NH ≤ 2 × NL</td><td class="num">'+(isNum(esl.highs)?fmt(esl.highs,0)+' ≤ '+fmt(2*esl.lows,0):'—')+'</td><td>'+pill(hc.highs_cap_ok?'Met':'Not met', hc.highs_cap_ok?'#34A853':'#E05252')+'</td></tr>');
    var hbh = DATA.hindenburg.history||[];
    el('hb-history').innerHTML = tableHTML([{t:'Date'},{t:'NH%',c:'num'},{t:'NL%',c:'num'},{t:'MA Rising'},{t:'McC OSC',c:'num'},{t:'Highs',c:'num'},{t:'Lows',c:'num'},{t:'Issues',c:'num'}],
      hbh.length ? hbh.slice().reverse().map(function(r){ return '<tr><td class="date">'+esc(r.date)+'</td><td class="num">'+fmt(r.nh_pct,2)+'</td><td class="num">'+fmt(r.nl_pct,2)+'</td><td>'+(r.ma_rising?'Yes':'No')+'</td><td class="num">'+fmt(r.mcc_osc,3)+'</td><td class="num">'+fmt(r.highs,0)+'</td><td class="num">'+fmt(r.lows,0)+'</td><td class="num">'+fmt(r.issues,0)+'</td></tr>'; }).join('')
      : '<tr><td colspan="8">No fires in stored history — history builds from Nov 16, 2026.</td></tr>');
  }

  // Yield Curve
  if(YL){
    el('yc-hero').innerHTML = '<div class="hero"><div class="hstate" style="color:'+ycCol+';font-size:28px">'+esc(YL.status)+'</div>' +
      '<div><div class="hinterp">Last inversion '+esc(YL.last_inversion_date||'—')+(isNum(YL.months_since_last_inversion)?' ('+fmt(YL.months_since_last_inversion,1)+' months ago)':'')+'</div>' +
      '<div class="hsub">As of '+esc(YL.date)+' · '+fmt(YL.inversion_days_in_window,0)+' inversion days in trailing 24m</div></div></div>';
    el('yc-cards').innerHTML =
      '<div class="card"><div class="name">^IRX (3M)</div><div class="val">'+fmt(YL.irx,3)+'%</div></div>' +
      '<div class="card"><div class="name">^TNX (10Y)</div><div class="val">'+fmt(YL.tnx,3)+'%</div></div>' +
      '<div class="card"><div class="name">Spread (3M − 10Y)</div><div class="val" style="color:'+ycCol+'">'+(YL.spread>=0?'+':'')+fmt(YL.spread,2)+'pp</div></div>' +
      '<div class="card"><div class="name">Deepest (24m)</div><div class="val">'+(isNum(YL.max_spread_in_window)?(YL.max_spread_in_window>=0?'+':'')+fmt(YL.max_spread_in_window,3)+'pp':'—')+'</div></div>';
    var ycr = DATA.yield_curve.recent||[];
    if(ycr.length){
      var yl = plotLayout('3M–10Y Spread — Trailing 10 Years (inversion > 0)', 'pp', 310);
      yl.shapes = [{type:'line', x0:ycr[0].date, x1:ycr[ycr.length-1].date, y0:0, y1:0, line:{color:'#E05252', dash:'dash', width:1.3}}];
      draw('yc-chart', [{x:ycr.map(function(r){return r.date;}), y:ycr.map(function(r){return r.spread;}), mode:'lines', name:'3M − 10Y (pp)', line:{color:'#5B8DEF', width:1.5}, fill:'tozeroy', fillcolor:'rgba(91,141,239,.08)'}], yl);
    }
    el('yc-episodes').innerHTML = tableHTML([{t:'Start'},{t:'End'},{t:'Span (days)',c:'num'},{t:'Inverted Days',c:'num'},{t:'Max Spread',c:'num'},{t:'Peak Date'}],
      (DATA.yield_curve.episodes||[]).slice().reverse().map(function(e){
        return '<tr><td class="date">'+esc(e.start)+'</td><td class="date">'+esc(e.end)+'</td><td class="num">'+fmt(e.span_days,0)+'</td><td class="num">'+fmt(e.inverted_days,0)+'</td><td class="num">+'+fmt(e.max_spread,2)+'pp</td><td class="date">'+esc(e.max_spread_date)+'</td></tr>';
      }).join(''));
  }

  // ESBD overview card
  if(EL && isNum(EL.value)){
    var S = (DATA.esbd||{}).statistical||{};
    el('esbd-overview').innerHTML =
      '<div class="card"><div class="name">ESBD ('+esc(EL.date)+')</div><div class="val">'+fmt(EL.value,2)+'%</div><div class="detail">'+fmt(EL.highs,0)+' highs − '+fmt(EL.lows,0)+' lows ÷ '+fmt(EL.issues,0)+' issues</div></div>' +
      '<div class="card"><div class="name">Fixed Signal</div><div class="val" style="font-size:19px">'+esc(EL.fixed)+'</div><div class="lastd">Minor &lt; −16.67% · Major &lt; −33.33%</div></div>' +
      '<div class="card"><div class="name">Statistical Signal</div><div class="val" style="font-size:19px">'+esc(EL.statistical)+'</div><div class="lastd">'+(S.building_history?S.n+' of 30 days stored':'mean '+fmt(S.mean,2)+'% · SD '+fmt(S.sd,2))+'</div></div>';
  }

  // Interactive Signal Bands table
  var bandFilter = 'all';
  function renderBandTable(){
    var q = (el('band-search').value||'').trim().toLowerCase();
    var rows = (DATA.band_status||[]).filter(function(r){
      if(bandFilter==='extreme' && !/extreme/i.test(r.band)) return false;
      if(bandFilter==='active' && (r.band==='Neutral'||r.band==='No reading'||r.band==='No band in workbook')) return false;
      if(bandFilter==='missing' && r.band!=='No reading') return false;
      if(q && (r.label+' '+r.group+' '+(r.description||'')+' '+r.band).toLowerCase().indexOf(q)===-1) return false;
      return true;
    });
    el('band-table').innerHTML = tableHTML(
      [{t:'Indicator',sort:true},{t:'What It Is'},{t:'Group',sort:true},{t:'Freq',sort:true},{t:'Value',c:'num',sort:true},{t:'Band',sort:true},{t:'Last Date',sort:true}],
      rows.map(function(r){
        return '<tr class="row-click" data-inspect="'+esc(r.code)+'"><td><b>'+esc(r.label)+'</b></td><td class="desc">'+esc(r.description||'')+'</td><td>'+esc(r.group)+'</td><td>'+esc(r.freq)+'</td>' +
          '<td class="num">'+(isNum(r.value)?fmtInd(r.code,r.value):'—')+'</td>' +
          '<td>'+pill(r.band, r.color)+'</td><td class="date">'+esc(r.last_date||'—')+'</td></tr>';
      }).join('') || '<tr><td colspan="7">No indicators match filter.</td></tr>');
    makeSortable(el('band-table'));
    el('band-table').querySelectorAll('tr.row-click').forEach(function(tr){
      tr.addEventListener('click', function(){ inspectIndicator(tr.getAttribute('data-inspect')); });
    });
  }
  el('band-search').addEventListener('input', renderBandTable);
  document.querySelectorAll('#band-filters button').forEach(function(b){
    b.addEventListener('click', function(){
      bandFilter = b.getAttribute('data-bf');
      document.querySelectorAll('#band-filters button').forEach(function(x){ x.classList.toggle('on', x===b); });
      renderBandTable();
    });
  });
  renderBandTable();

  // Moving averages glance cards
  el('ma-glance').innerHTML = ['QQQ','SPY','IWM'].map(function(t){
    var m = DATA.ma[t], ds = Object.keys(m.series).sort(), cl = m.series[ds[ds.length-1]].close;
    var rows = m.status.map(function(s){
      var up = s.vs_price === 'above';
      return '<div class="sig-row"><span class="k">'+esc(s.average)+'</span><span class="v '+(up?'up':'down')+'">'+fmt(s.value,2)+' ('+(s.distance_pct>=0?'+':'')+fmt(s.distance_pct,1)+'%)</span></div>';
    }).join('');
    return '<div class="card"><div class="name">'+t+' — Close '+fmt(cl,2)+'</div><div style="margin-top:6px">'+rows+'</div></div>';
  }).join('');

  // Wire card click-to-inspect
  document.querySelectorAll('#overview .card.click').forEach(function(c){
    c.addEventListener('click', function(){ inspectIndicator(c.getAttribute('data-inspect')); });
  });
}

function renderMccChart(){
  var summH = ((DATA.mcc||{}).summ_history||[]);
  var oscS = seriesFrom(DATA.history||{}, 'mcc_osc');
  var traces = [];
  if(oscS.x.length){
    traces.push({x:oscS.x, y:oscS.y, type:'bar', name:'McC OSC', xaxis:'x', yaxis:'y',
      marker:{color:oscS.y.map(function(v){ return v>=0?'#34A853':'#E05252'; })}});
  }
  if(summH.length){
    traces.push({x:summH.map(function(r){return r.date;}), y:summH.map(function(r){return r.summ;}),
      mode:'lines', name:'McC SUMM', xaxis:'x', yaxis:'y2', line:{color:'#5B8DEF', width:2},
      fill:'tozeroy', fillcolor:'rgba(91,141,239,.10)'});
  }
  var lay = plotLayout('McClellan Oscillator (top) & Summation Index (bottom)', 'McC OSC', 430);
  lay.yaxis = {domain:[0.56, 1], title:'McC OSC', gridcolor:'#1F2533', zeroline:true, zerolinecolor:'#687385'};
  lay.yaxis2 = {domain:[0, 0.48], title:'SUMM', gridcolor:'#1F2533', zeroline:true, zerolinecolor:'#E05252'};
  if(el('mcc-spy-ov').checked && summH.length){
    var minD = summH[0].date;
    var spy = seriesFrom((DATA.ma.SPY||{}).series||{}, 'close');
    var sx=[], sy=[];
    spy.x.forEach(function(d,i){ if(d>=minD){ sx.push(d); sy.push(spy.y[i]); } });
    traces.push({x:sx, y:sy, mode:'lines', name:'SPY (right)', xaxis:'x', yaxis:'y3', line:{color:'rgba(232,234,237,.45)', width:1.3}});
    lay.yaxis3 = {overlaying:'y2', side:'right', showgrid:false, title:'SPY', tickfont:{color:'#687385'}};
  }
  draw('mcc-chart', traces, lay);
}

/* ---------- 2. BREADTH & ESBD TAB ---------- */
function renderBreadthTab(){
  var universes = Object.keys(DATA.breadth);
  var bandByCode = {}; (DATA.band_status||[]).forEach(function(b){ bandByCode[b.code]=b; });
  // Cross-Universe Heatmap
  var hmRows = universes.map(function(u){
    var lat = DATA.breadth[u].latest;
    var cells = [0,1,2,3,4].map(function(idx){
      var r = lat[idx]; if(!r) return '<td class="num" style="color:var(--faint)">—</td>';
      var b = bandByCode[r.code] || {color:'#9AA0A6', band:''};
      var bg = b.color === '#9AA0A6' ? 'transparent' : (b.color + '33');
      var fg = b.color === '#9AA0A6' ? 'var(--text)' : '#fff';
      return '<td class="hcell" style="background:'+bg+';color:'+fg+'" data-inspect="'+esc(r.code)+'" title="'+esc(r.label+': '+b.band)+'">'+fmt(r.value,1)+'%</td>';
    }).join('');
    return '<tr class="row-click" data-univ="'+esc(u)+'"><td><b>'+esc(u)+'</b></td>'+cells+'</tr>';
  }).join('');
  el('breadth-heatmap').innerHTML = tableHTML([{t:'Universe'},{t:'FD (5d)',c:'num'},{t:'TW (20d)',c:'num'},{t:'FI (50d)',c:'num'},{t:'TH (200d)',c:'num'},{t:'Bullish %',c:'num'}], hmRows);

  var usel = el('universe-sel');
  usel.innerHTML = universes.map(function(u){ return '<option>'+esc(u)+'</option>'; }).join('');
  function drawUniv(){
    var u = usel.value, B = DATA.breadth[u];
    var codes = Object.keys(B.series[Object.keys(B.series)[0]]);
    var main = codes.filter(function(c){ return !/bullish|bull_pct/.test(c); });
    var bull = codes.filter(function(c){ return /bullish|bull_pct/.test(c); });
    var traces = main.map(function(c,i){ var s=seriesFrom(B.series,c); return {x:s.x,y:s.y,mode:'lines',name:(IND[c]||{}).label||c,line:{color:PALETTE[i%PALETTE.length],width:1.6}}; });
    var lay = plotLayout(u+' Breadth — FD / TW / FI / TH', '% of stocks', 380);
    lay.shapes = [
      {type:'line',x0:META.first_date,x1:META.as_of,y0:20,y1:20,line:{color:'#34A853',dash:'dash',width:1}},
      {type:'line',x0:META.first_date,x1:META.as_of,y0:80,y1:80,line:{color:'#E05252',dash:'dash',width:1}}
    ];
    if(el('breadth-spy-ov').checked){
      var spy = seriesFrom((DATA.ma.SPY||{}).series||{}, 'close');
      traces.push({x:spy.x, y:spy.y, mode:'lines', name:'SPY (right)', yaxis:'y2', line:{color:'rgba(232,234,237,.35)', width:1.2}});
      lay.yaxis2 = {overlaying:'y', side:'right', showgrid:false, title:'SPY', tickfont:{color:'#687385'}};
    }
    draw('breadth-chart', traces, lay);
    var bnode = el('bullish-chart');
    if(bull.length){
      bnode.style.display='';
      var s = seriesFrom(B.series, bull[0]);
      var bl = plotLayout(u+' — '+((IND[bull[0]]||{}).label||bull[0]), '%', 300);
      bl.shapes = lay.shapes;
      draw('bullish-chart', [{x:s.x,y:s.y,mode:'lines',name:(IND[bull[0]]||{}).label||bull[0],line:{color:'#B07FE8',width:1.8}}], bl);
    } else bnode.style.display='none';
    el('breadth-table').innerHTML = tableHTML([{t:'Indicator'},{t:'Value',c:'num'},{t:'Date'},{t:'1-Wk Ago',c:'num'},{t:'Min',c:'num'},{t:'Max',c:'num'}],
      B.latest.map(function(r){ return '<tr class="row-click" data-inspect="'+esc(r.code)+'"><td><b>'+esc(r.label)+'</b></td><td class="num">'+fmt(r.value,2)+'</td><td class="date">'+esc(r.date)+'</td><td class="num">'+fmt(r.week_ago,2)+'</td><td class="num">'+fmt(r.min,2)+'</td><td class="num">'+fmt(r.max,2)+'</td></tr>'; }).join(''));
    el('breadth-table').querySelectorAll('tr.row-click').forEach(function(tr){ tr.addEventListener('click', function(){ inspectIndicator(tr.getAttribute('data-inspect')); }); });
  }
  usel.addEventListener('change', drawUniv);
  el('breadth-spy-ov').addEventListener('change', drawUniv);
  el('breadth-heatmap').querySelectorAll('tr.row-click').forEach(function(tr){
    tr.addEventListener('click', function(e){
      if(e.target.hasAttribute('data-inspect')){ inspectIndicator(e.target.getAttribute('data-inspect')); return; }
      usel.value = tr.getAttribute('data-univ'); drawUniv();
    });
  });
  drawUniv();

  // Fixed Split-Scale Other Breadth Gauges ($USHL top, 0-100% bottom)
  var ushlS = seriesFrom(DATA.gauges, 'ushl');
  var gTraces = [{x:ushlS.x, y:ushlS.y, type:'bar', name:'$USHL (net highs-lows)', xaxis:'x', yaxis:'y',
    marker:{color:ushlS.y.map(function(v){ return v>=0?'rgba(52,168,83,.7)':'rgba(224,82,82,.7)'; })}}];
  ['t2108','naa200r','mmfi','spxa50r'].forEach(function(c,i){
    var s = seriesFrom(DATA.gauges, c);
    gTraces.push({x:s.x, y:s.y, mode:'lines', name:(IND[c]||{}).label||c, xaxis:'x', yaxis:'y2', line:{color:PALETTE[i%PALETTE.length], width:1.6}});
  });
  var gLay = plotLayout('$USHL (top) vs Percentage Breadth Gauges (bottom)', '$USHL', 460);
  gLay.yaxis = {domain:[0.60, 1], title:'$USHL', gridcolor:'#1F2533', zeroline:true, zerolinecolor:'#687385'};
  gLay.yaxis2 = {domain:[0, 0.52], title:'% (0–100)', range:[0,100], gridcolor:'#1F2533'};
  draw('gauges-chart', gTraces, gLay);

  // ESBD full view
  var ESBD = DATA.esbd||{};
  if(ESBD.latest && isNum(ESBD.latest.value)){
    var L = ESBD.latest, S = ESBD.statistical||{};
    el('esbd-cards').innerHTML =
      '<div class="card"><div class="name">ESBD ('+esc(L.date)+')</div><div class="val">'+fmt(L.value,2)+'%</div></div>' +
      '<div class="card"><div class="name">NYSE New Highs</div><div class="val">'+fmt(L.highs,0)+'</div></div>' +
      '<div class="card"><div class="name">NYSE New Lows</div><div class="val">'+fmt(L.lows,0)+'</div></div>' +
      '<div class="card"><div class="name">Issues Traded</div><div class="val">'+fmt(L.issues,0)+'</div></div>' +
      '<div class="card"><div class="name">Fixed</div><div class="val" style="font-size:18px">'+esc(L.fixed)+'</div></div>' +
      '<div class="card"><div class="name">Statistical</div><div class="val" style="font-size:18px">'+esc(L.statistical)+'</div></div>';
    var esD = Object.keys(ESBD.history||{}).sort(), exs=[], eys=[];
    esD.forEach(function(d){ var v=ESBD.history[d].esbd; if(isNum(v)){ exs.push(d); eys.push(v); } });
    var elay = plotLayout('ESBD History — Fixed Bottom Lines', 'ESBD %', 320);
    elay.yaxis.range = [-40, 10];
    draw('esbd-chart', [
      {x:exs, y:eys, mode:'lines+markers', name:'ESBD %', line:{color:'#5B8DEF', width:2}, marker:{size:6}},
      {x:[esD[0],esD[esD.length-1]], y:[0,0], mode:'lines', name:'0%', line:{color:'#687385', width:1}, hoverinfo:'skip'},
      {x:[esD[0],esD[esD.length-1]], y:[-16.67,-16.67], mode:'lines', name:'Minor −16.67%', line:{color:'#E8B33D', dash:'dash', width:1.2}, hoverinfo:'skip'},
      {x:[esD[0],esD[esD.length-1]], y:[-33.33,-33.33], mode:'lines', name:'Major −33.33%', line:{color:'#E05252', dash:'dash', width:1.2}, hoverinfo:'skip'}
    ], elay);
    function tc(v){ return isNum(v)?'< '+fmt(v,2)+'%':'—'; }
    function stc(v){ return S.building_history?'building ('+S.n+'/30)':tc(v); }
    el('esbd-compare').innerHTML = tableHTML([{t:'Level'},{t:'Fixed',c:'num'},{t:'Statistical',c:'num'}],
      '<tr><td>Minor Bottom</td><td class="num">'+tc(ESBD.fixed_thresholds.minor_below)+'</td><td class="num">'+stc(S.minor_below)+'</td></tr>' +
      '<tr><td>Major Bottom</td><td class="num">'+tc(ESBD.fixed_thresholds.major_below)+'</td><td class="num">'+stc(S.major_below)+'</td></tr>' +
      '<tr><td>Extreme Bottom</td><td class="num">—</td><td class="num">'+stc(S.extreme_below)+'</td></tr>');
    el('esbd-history').innerHTML = tableHTML([{t:'Date'},{t:'Highs',c:'num'},{t:'Lows',c:'num'},{t:'Issues',c:'num'},{t:'ESBD %',c:'num'}],
      esD.slice().reverse().map(function(d){ var r=ESBD.history[d]; return '<tr><td class="date">'+esc(d)+'</td><td class="num">'+fmt(r.highs,0)+'</td><td class="num">'+fmt(r.lows,0)+'</td><td class="num">'+fmt(r.issues,0)+'</td><td class="num">'+fmt(r.esbd,2)+'%</td></tr>'; }).join(''));
    el('esbd-stat-note').textContent = S.building_history ? 'Statistical lines stay hidden until 30 ESBD readings exist ('+S.n+' stored).' : 'Statistical window: mean '+fmt(S.mean,2)+'%, SD '+fmt(S.sd,2)+', n='+S.n+'.';
  }

  // VIX 20y episodes
  var VIX = DATA.vix||{};
  var epDefs = [['vix_close','VIX Close',2],['sma10','10d SMA',2],['pct_vs_sma','% vs 10d SMA',1],['pct_vs_21d_low','% vs 21d Low',1],['vix3m','VIX3M',2],['ratio','VIX / VIX3M',2]];
  el('vix-episodes').innerHTML = epDefs.map(function(def){
    var rows = ((VIX.episodes||{})[def[0]]||[]).map(function(r,i){ return '<tr><td class="num">'+(i+1)+'</td><td class="date">'+esc(r[0])+'</td><td class="num">'+fmt(r[1],def[2])+'</td></tr>'; }).join('');
    return '<div><h4>'+esc(def[1])+'</h4><div class="tblwrap"><table>'+tableHTML([{t:'#',c:'num'},{t:'Date'},{t:'Value',c:'num'}], rows)+'</table></div></div>';
  }).join('');
  el('vix-triggers').innerHTML = tableHTML([{t:'Episode Start'},{t:'Last Trigger'},{t:'Trigger Days',c:'num'},{t:'Max VIX Close',c:'num'}],
    (VIX.triggers||[]).map(function(t){ return '<tr><td class="date">'+esc(t.first)+'</td><td class="date">'+esc(t.last)+'</td><td class="num">'+fmt(t.days,0)+'</td><td class="num">'+fmt(t.max_close,2)+'</td></tr>'; }).join(''));
}

/* ---------- 3. MOVING AVERAGES TAB ---------- */
function renderMATab(){
  var MA_DEFS = [['close','Close','#E8EAED',2.2,'solid'],['sma50','SMA 50','#5B8DEF',1.4,'solid'],['sma20','SMA 20','#5B8DEF',1.4,'dash'],['sma10','SMA 10','#5B8DEF',1.4,'dot'],['ema50','EMA 50','#E8B33D',1.4,'solid'],['ema20','EMA 20','#E8B33D',1.4,'dash'],['ema8','EMA 8','#E8B33D',1.4,'dot']];
  function drawMA(){
    var t = el('ma-ticker').value, days = parseInt(el('ma-range').value,10);
    var series = DATA.ma[t].series, dates = Object.keys(series).sort();
    var maxD = new Date(dates[dates.length-1]+'T12:00:00');
    var cutoff = new Date(maxD.getTime() - days*86400000);
    var view = dates.filter(function(d){ return new Date(d+'T12:00:00') >= cutoff; });
    var traces = MA_DEFS.map(function(def){
      var xs=[], ys=[]; view.forEach(function(d){ var v=series[d][def[0]]; if(isNum(v)){ xs.push(d); ys.push(v); } });
      return {x:xs, y:ys, mode:'lines', name:(def[0]==='close'?t+' close':def[1]), line:{color:def[2], width:def[3], dash:def[4]}};
    });
    draw('ma-chart', traces, plotLayout(t+' — Price, Calendar-Window SMA & Same-Day EMA', 'Price', 440));
    el('ma-table').innerHTML = tableHTML([{t:'Average'},{t:'Value',c:'num'},{t:'Position'},{t:'Distance %',c:'num'}],
      DATA.ma[t].status.map(function(s){
        var ab = s.vs_price==='above';
        return '<tr><td><b>'+esc(s.average)+'</b></td><td class="num">'+fmt(s.value,2)+'</td><td class="'+(ab?'up':'down')+'">'+(ab?'▲ Price above':'▼ Price below')+'</td><td class="num">'+(s.distance_pct>=0?'+':'')+fmt(s.distance_pct,2)+'%</td></tr>';
      }).join(''));
    el('ma-compare').innerHTML = tableHTML([{t:'Average'},{t:'Workbook',c:'num'},{t:'Recomputed',c:'num'},{t:'Diff',c:'num'}],
      DATA.ma[t].workbook_vs_recomputed.map(function(r){
        return '<tr><td>'+esc(r.average)+'</td><td class="num">'+fmt(r.workbook,2)+'</td><td class="num">'+fmt(r.recomputed,2)+'</td><td class="num">'+fmt(r.diff,2)+'</td></tr>';
      }).join(''));
  }
  el('ma-ticker').addEventListener('change', drawMA);
  el('ma-range').addEventListener('change', drawMA);
  drawMA();
}

/* ---------- 4. EXTREME VALUES TAB ---------- */
function renderExtremesTab(){
  var covLast = {}; (DATA.coverage||[]).forEach(function(r){ covLast[r.code]=r.last; });
  var near = (DATA.extremes||[]).filter(function(e){ return isNum(e.position_pct)&&(e.position_pct<=10||e.position_pct>=90)&&!META.discontinued[e.code]; });
  el('extremes-warn').innerHTML = near.length ? '<div class="warn-box"><strong>Near a historical extreme:</strong> '+near.map(function(e){ return esc(e.label)+' ('+fmt(e.position_pct,0)+'%)'; }).join(' · ')+'</div>' : '';
  el('extremes-table').innerHTML = tableHTML(
    [{t:'Indicator',sort:true},{t:'Min',c:'num',sort:true},{t:'Max',c:'num',sort:true},{t:'Latest',c:'num',sort:true},{t:'Date',sort:true},{t:'Position in Range (tick = 1w ago)',sort:true},{t:'Notes'}],
    (DATA.extremes||[]).map(function(e){
      var disc = META.discontinued[e.code] ? ' '+pill('discontinued','#E8B33D') : '';
      var hist = tailHistory(e.code, 6);
      var prevPos = null;
      if(hist.length >= 6 && isNum(e.min) && isNum(e.max) && e.max > e.min){
        prevPos = Math.max(0, Math.min(100, (hist[0] - e.min)/(e.max - e.min)*100));
      }
      var curP = isNum(e.position_pct) ? Math.max(0, Math.min(100, e.position_pct)) : null;
      var bar = isNum(curP) ? '<span class="posbar">'+(isNum(prevPos)?'<i class="prev" style="left:calc('+prevPos+'% - 1px)"></i>':'')+'<i class="cur" style="left:calc('+curP+'% - 2px)"></i></span> <span style="font-family:var(--mono)">'+fmt(e.position_pct,1)+'%</span>' : '—';
      return '<tr class="row-click" data-inspect="'+esc(e.code)+'"><td><b>'+esc(e.label)+'</b>'+disc+'</td><td class="num">'+fmtSmart(e.min)+'</td><td class="num">'+fmtSmart(e.max)+'</td><td class="num">'+fmtSmart(e.current)+'</td><td class="date">'+esc(covLast[e.code]||'—')+'</td><td>'+bar+'</td><td class="desc">'+esc(e.notes||'')+'</td></tr>';
    }).join(''));
  makeSortable(el('extremes-table'));
  el('extremes-table').querySelectorAll('tr.row-click').forEach(function(tr){ tr.addEventListener('click', function(){ inspectIndicator(tr.getAttribute('data-inspect')); }); });
}

/* ---------- 5. HISTORICAL LAB TAB ---------- */
var histDates = Object.keys(DATA.history||{}).sort();
var histCodes = Object.keys((DATA.history||{})[histDates[0]]||{}).filter(function(c){ return ['qqq_pct','spy_pct','iwm_pct','vix_pct'].indexOf(c)===-1; });
var LABEL_FIX = {bull_pct_ibd:'Bulls % (IBD)', bear_pct_ibd:'Bears % (IBD)'};
function labelOf(c){ return LABEL_FIX[c] || (IND[c]||{}).label || c; }

function renderHistoricalTab(){
  var hpick = el('hist-picker');
  function setChecked(arr){
    hpick.innerHTML = histCodes.map(function(c){
      return '<label><input type="checkbox" value="'+esc(c)+'"'+(arr.indexOf(c)!==-1?' checked':'')+'> '+esc(labelOf(c))+'</label>';
    }).join('');
  }
  setChecked(['ndfd','composite_bullish_pct','fear_greed','vix_close']);
  var hFrom = el('hist-from'), hTo = el('hist-to');
  hFrom.min = hTo.min = histDates[0]; hFrom.max = hTo.max = histDates[histDates.length-1];
  hFrom.value = '2025-04-01'; hTo.value = histDates[histDates.length-1];

  function drawHist(){
    var codes = Array.prototype.slice.call(hpick.querySelectorAll('input:checked')).map(function(i){ return i.value; });
    var from = hFrom.value || histDates[0], to = hTo.value || histDates[histDates.length-1];
    var scale = el('hist-scale').value;
    var traces = codes.map(function(c,i){
      var xs=[], ys=[];
      histDates.forEach(function(d){ if(d>=from && d<=to){ var v=DATA.history[d][c]; if(isNum(v)){ xs.push(d); ys.push(v); } } });
      if(scale==='idx' && ys.length){
        var base = ys[0] || 1;
        ys = ys.map(function(v){ return (v / Math.abs(base)) * 100; });
      } else if(scale==='zscore' && ys.length > 1){
        var mean = ys.reduce(function(a,b){return a+b;},0)/ys.length;
        var sd = Math.sqrt(ys.reduce(function(a,b){return a+(b-mean)*(b-mean);},0)/(ys.length-1)) || 1;
        ys = ys.map(function(v){ return (v - mean)/sd; });
      }
      return {x:xs, y:ys, mode:'lines', name:labelOf(c), line:{color:PALETTE[i%PALETTE.length], width:1.6}};
    });
    var evs = (DATA.events||[]).filter(function(e){ return e.date>=from && e.date<=to; });
    var yLbl = scale==='idx'?'Indexed (start = 100)':(scale==='zscore'?'Z-Score (σ)':'Raw value');
    var lay = plotLayout('Historical Comparison — '+yLbl, yLbl, 420);
    if(hasPlotly && evs.length){
      lay.shapes = evs.slice(0,20).map(function(e){ return {type:'line',x0:e.date,x1:e.date,yref:'paper',y0:0,y1:1,line:{color:'#4B5563',width:1,dash:'dot'}}; });
      lay.annotations = evs.slice(0,20).map(function(e){ return {x:e.date,yref:'paper',y:1.01,yanchor:'bottom',text:String(e.text).slice(0,24),showarrow:false,font:{size:8,color:'#9AA4B2'},textangle:-90,xanchor:'left'}; });
      lay.margin.t = 105;
    }
    if(codes.length) draw('hist-chart', traces, lay);
    else el('hist-chart').innerHTML = '<div class="chartfail">Select at least one indicator above.</div>';
    el('hist-events-count').textContent = evs.length+' macro events in range'+(evs.length>20?' (first 20 marked)':'');
    el('hist-events').innerHTML = tableHTML([{t:'Date'},{t:'Event'}],
      evs.map(function(e){ return '<tr><td class="date">'+esc(e.date)+'</td><td>'+esc(e.text)+'</td></tr>'; }).join('') || '<tr><td colspan="2">No events in range.</td></tr>');
  }
  hpick.addEventListener('change', drawHist);
  el('hist-scale').addEventListener('change', drawHist);
  hFrom.addEventListener('change', drawHist);
  hTo.addEventListener('change', drawHist);
  document.querySelectorAll('[data-preset]').forEach(function(b){
    b.addEventListener('click', function(){
      var p = b.getAttribute('data-preset'), last = histDates[histDates.length-1];
      if(p==='tariff'){ hFrom.value='2025-03-31'; hTo.value='2025-04-09'; }
      else if(p==='3m'){ var d=new Date(last+'T12:00:00'); d.setDate(d.getDate()-92); hFrom.value=d.toISOString().slice(0,10); hTo.value=last; }
      else if(p==='ytd26'){ hFrom.value='2026-01-02'; hTo.value=last; }
      else { hFrom.value=histDates[0]; hTo.value=last; }
      drawHist();
    });
  });
  var bundles = {
    default:['ndfd','composite_bullish_pct','fear_greed','vix_close'],
    cap:['vix_close','nctw','ndfd','esbd','nahl'],
    top:['qqq_close','ushl','spxa50r','mcc_summ'],
    sent:['fear_greed','naaim','aaii_spread','t2108']
  };
  document.querySelectorAll('[data-bundle]').forEach(function(b){
    b.addEventListener('click', function(){
      setChecked(bundles[b.getAttribute('data-bundle')] || bundles.default);
      drawHist();
    });
  });
  drawHist();
}

/* ---------- 6. DATA EXPLORER TAB ---------- */
function renderExplorerTab(){
  function groupOf(c){ return (IND[c]||{}).group || 'Common'; }
  var groups = []; (DATA.coverage||[]).forEach(function(r){ var g=groupOf(r.code); if(groups.indexOf(g)===-1) groups.push(g); });
  groups.sort();
  var eg = el('exp-groups'), epick = el('exp-picker');
  eg.innerHTML = groups.map(function(g){ return '<label><input type="checkbox" value="'+esc(g)+'" checked> '+esc(g)+'</label>'; }).join('');
  function codesForGroups(){
    var gs = Array.prototype.slice.call(eg.querySelectorAll('input:checked')).map(function(i){ return i.value; });
    return DATA.coverage.filter(function(r){ return gs.indexOf(groupOf(r.code))!==-1; }).map(function(r){ return r.code; });
  }
  function renderPicker(keep){
    var prev = keep ? Array.prototype.slice.call(epick.querySelectorAll('input:checked')).map(function(i){ return i.value; }) : null;
    epick.innerHTML = codesForGroups().map(function(c,i){
      var chk = prev ? (prev.indexOf(c)!==-1) : (i<8);
      return '<label><input type="checkbox" value="'+esc(c)+'"'+(chk?' checked':'')+'> '+esc(labelOf(c))+'</label>';
    }).join('');
  }
  var eFrom = el('exp-from'), eTo = el('exp-to');
  eFrom.min = eTo.min = histDates[0]; eFrom.max = eTo.max = histDates[histDates.length-1];
  eFrom.value = histDates[0]; eTo.value = histDates[histDates.length-1];
  var expView = {dates:[], codes:[]};
  function drawExp(){
    var codes = Array.prototype.slice.call(epick.querySelectorAll('input:checked')).map(function(i){ return i.value; });
    var from = eFrom.value || histDates[0], to = eTo.value || histDates[histDates.length-1];
    var dates = histDates.filter(function(d){ return d>=from && d<=to; }).slice().reverse();
    expView = {dates:dates, codes:codes};
    el('exp-count').textContent = dates.length+' trading days · '+codes.length+' indicator(s) · newest first';
    if(!codes.length){ el('exp-table').innerHTML = '<tbody><tr><td>Select at least one indicator above.</td></tr></tbody>'; return; }
    var heads = [{t:'Date'}].concat(codes.map(function(c){ return {t:labelOf(c), c:'num'}; }));
    var rows = dates.map(function(d){ return '<tr><td class="date">'+d+'</td>'+codes.map(function(c){ return '<td class="num">'+fmtInd(c,DATA.history[d][c])+'</td>'; }).join('')+'</tr>'; }).join('');
    el('exp-table').innerHTML = tableHTML(heads, rows);
  }
  eg.addEventListener('change', function(){ renderPicker(true); drawExp(); });
  epick.addEventListener('change', drawExp);
  eFrom.addEventListener('change', drawExp);
  eTo.addEventListener('change', drawExp);
  el('exp-csv').addEventListener('click', function(){
    var lines = [['date'].concat(expView.codes).join(',')];
    expView.dates.slice().reverse().forEach(function(d){
      lines.push([d].concat(expView.codes.map(function(c){ var v=DATA.history[d][c]; return isNum(v)?v:''; })).join(','));
    });
    var blob = new Blob([lines.join('\n')], {type:'text/csv'});
    var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'market_monitor.csv';
    document.body.appendChild(a); a.click(); setTimeout(function(){ URL.revokeObjectURL(a.href); a.remove(); }, 400);
  });
  renderPicker(false); drawExp();
  el('coverage-table').innerHTML = tableHTML([{t:'Indicator'},{t:'Group'},{t:'First'},{t:'Last'},{t:'Readings',c:'num'}],
    (DATA.coverage||[]).map(function(r){ return '<tr><td>'+esc(labelOf(r.code))+'</td><td>'+esc(groupOf(r.code))+'</td><td class="date">'+esc(r.first)+'</td><td class="date">'+esc(r.last)+'</td><td class="num">'+r.count+'</td></tr>'; }).join(''));
}

/* ---------- 7. EVENTS & NOTES TAB ---------- */
function renderEventsTab(){
  el('thinking-table').innerHTML = tableHTML([{t:'Date'},{t:'Journal Note'}],
    (DATA.thinking||[]).slice().sort(function(a,b){ return a.date<b.date?1:-1; }).map(function(r){
      return '<tr><td class="date">'+esc(r.date)+'</td><td class="text">'+esc(r.text)+'</td></tr>';
    }).join(''));
  var evDesc = (DATA.events||[]).slice().sort(function(a,b){ return a.date<b.date?1:-1; });
  function drawEv(){
    var q = (el('ev-search').value||'').trim().toLowerCase();
    var rows = q ? evDesc.filter(function(e){ return e.text.toLowerCase().indexOf(q)!==-1; }) : evDesc;
    el('ev-count').textContent = rows.length+' of '+evDesc.length+' events · newest first';
    el('events-table').innerHTML = tableHTML([{t:'Date'},{t:'Event'}],
      rows.map(function(e){ return '<tr><td class="date">'+esc(e.date)+'</td><td>'+esc(e.text)+'</td></tr>'; }).join('') || '<tr><td colspan="2">No matching events.</td></tr>');
  }
  el('ev-search').addEventListener('input', drawEv);
  drawEv();
  var tq = (DATA.tqqq||[]).slice(), hxs=[], hys=[];
  tq.forEach(function(r){ if(isNum(r.holding)){ hxs.push(r.date); hys.push(r.holding); } });
  draw('tqqq-chart', [{x:hxs, y:hys, mode:'lines', name:'TQQQ Holding', line:{color:'#5B8DEF', width:1.8}}], plotLayout('TQQQ Holding Over Time (2025 Sheet)', 'Shares', 290));
  el('tqqq-table').innerHTML = tableHTML([{t:'Date'},{t:'Close',c:'num'},{t:'Action',c:'num'},{t:'Holding',c:'num'},{t:'Comment'}],
    tq.slice().reverse().map(function(r){
      return '<tr><td class="date">'+esc(r.date)+'</td><td class="num">'+fmt(r.close,2)+'</td><td class="num">'+(isNum(r.action)?(r.action>0?'+':'')+fmt(r.action,0):'—')+'</td><td class="num">'+(isNum(r.holding)?fmt(r.holding,0):'—')+'</td><td>'+esc(typeof r.comment==='string'?r.comment:'')+'</td></tr>';
    }).join(''));
}

/* Initial render: Command Center only (lazy-loads other tabs on demand) */
renderTab('overview');
renderedTabs['overview'] = true;
})();
</script>
</body>
</html>
"""


def main() -> int:
    build_html()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

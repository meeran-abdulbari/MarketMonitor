"""Build the Holy Grail Macro & Breadth standalone HTML dashboard from dashboard/static_data.json.

Strict rules (docs/STATIC_BUILD_SPEC.md):
- Never recompute workbook SMAs, EMAs, bands, ratios, spreads, or episodes.
- Embed dashboard/static_data.json verbatim as minified strict JSON
  (`allow_nan=False`, rejecting any bare NaN/Infinity tokens).
- Never invent a composite score or overall market bullish/bearish verdict.
- Missing readings always display as "No reading" / "—", never zero.
- Excludes personal Market Journal, Macro Events, and TQQQ log.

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
    # Belt-and-suspenders: strip any personal journal/events/tqqq keys if present
    for k in ("events", "thinking", "tqqq"):
        data.pop(k, None)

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
<title>Meeran's Market Monitor — Quantitative Macro &amp; Regime Terminal</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600;700&display=swap" rel="stylesheet" />
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js" charset="utf-8"></script>
<style>
  :root{
    --bg:#080B11; --panel:#0E131C; --panel2:#0B0F17; --panel3:#151C28;
    --line:#1C2433; --line2:#283347;
    --text:#F1F5F9; --muted:#94A3B8; --faint:#64748B;
    --green:#10B981; --red:#EF4444; --amber:#F59E0B; --blue:#3B82F6; --purple:#A78BFA;
    --sans:"Inter",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
    --mono:"JetBrains Mono",ui-monospace,"SF Mono","Cascadia Mono",Menlo,Consolas,monospace;
    --radius:8px;
  }
  *{box-sizing:border-box}
  html{scroll-behavior:smooth}
  body{margin:0;background:var(--bg);color:var(--text);
    font-family:var(--sans);
    font-size:13.5px;line-height:1.45;font-variant-numeric:tabular-nums;
    -webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
  a{color:var(--blue);text-decoration:none}
  a:hover{text-decoration:underline}
  .wrap{max-width:1420px;margin:0 auto;padding:0 18px 72px}

  header.topbar{position:sticky;top:0;z-index:60;background:rgba(8,11,17,.92);
    backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}
  .topbar-inner{max-width:1420px;margin:0 auto;padding:8px 18px 0}
  .telemetry{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;padding-bottom:6px}
  .brand{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
  .brand h1{font-size:15.5px;margin:0;letter-spacing:-.02em;font-weight:700;color:#F8FAFC}
  .brand .term-tag{font-family:var(--mono);font-size:10px;font-weight:700;letter-spacing:.08em;
    color:var(--green);background:rgba(16,185,129,.10);border:1px solid rgba(16,185,129,.28);
    padding:2px 6px;border-radius:4px;text-transform:uppercase}
  .badges{display:flex;flex-wrap:wrap;gap:5px;align-items:center}
  .badge{display:inline-flex;align-items:center;gap:5px;padding:2px 8px;border-radius:6px;
    font-size:11.5px;font-family:var(--mono);background:var(--panel);border:1px solid var(--line);color:var(--muted)}
  .badge b{color:var(--text);font-weight:600}
  .badge.warn{border-color:rgba(245,158,11,.35);background:rgba(245,158,11,.08);color:#FCD34D}
  .badge.ok{border-color:rgba(16,185,129,.35);background:rgba(16,185,129,.08);color:#6EE7B7}
  .badge.err{border-color:rgba(239,68,68,.38);background:rgba(239,68,68,.08);color:#FCA5A5}
  .top-actions{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
  .btn{background:var(--panel);color:var(--text);border:1px solid var(--line);
    border-radius:6px;padding:5px 10px;font-size:12px;font-weight:600;cursor:pointer;font-family:var(--sans);
    display:inline-flex;align-items:center;gap:5px;min-height:30px;transition:border-color .15s,background .15s,color .15s}
  .btn:hover{border-color:var(--line2);background:var(--panel3)}
  .btn.on{background:var(--green);border-color:var(--green);color:#04120C}
  .btn.sm{padding:3px 8px;font-size:11.5px;min-height:25px}

  nav.tabs{display:flex;gap:2px;overflow-x:auto;scrollbar-width:none;border-top:1px solid #131926;margin-top:2px}
  nav.tabs::-webkit-scrollbar{display:none}
  nav.tabs button{background:transparent;border:none;border-bottom:2px solid transparent;
    color:var(--muted);font-size:12.5px;font-weight:600;padding:9px 11px;cursor:pointer;font-family:var(--sans);
    white-space:nowrap;min-height:38px;display:inline-flex;align-items:center;gap:6px;border-radius:0;transition:color .12s}
  nav.tabs button:hover{color:var(--text)}
  nav.tabs button.active{color:#F8FAFC;border-bottom-color:var(--green)}
  nav.tabs .kbd{font-family:var(--mono);font-size:10px;color:var(--faint);border:1px solid var(--line);
    padding:0 4px;border-radius:4px;background:var(--panel2)}

  .meth-drawer{background:var(--panel2);border:1px solid var(--line);border-radius:var(--radius);
    padding:12px 16px;margin:12px 0 0;font-size:12.5px;color:var(--muted);display:none}
  .meth-drawer.open{display:block}
  .meth-drawer ul{margin:6px 0 0;padding-left:18px}
  .meth-drawer li{margin:4px 0}

  .alerts-strip{display:flex;flex-wrap:wrap;gap:6px;align-items:center;
    background:var(--panel2);border:1px solid var(--line);border-radius:var(--radius);
    padding:8px 12px;margin:14px 0 10px;font-size:12px}
  .alerts-strip .alabel{font-weight:700;color:var(--faint);margin-right:4px;text-transform:uppercase;
    font-size:10.5px;letter-spacing:.07em}
  .changes-card{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);
    padding:10px 14px;margin:0 0 12px;font-size:12.5px}
  .changes-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;
    margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid var(--line)}
  .changes-head .ctitle{font-weight:700;text-transform:uppercase;font-size:10.5px;letter-spacing:.07em;color:var(--blue)}
  .changes-list{display:flex;flex-direction:column;gap:5px}
  .chg-row{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;line-height:1.4}
  .chg-row .chg-det{color:var(--muted);font-family:var(--mono);font-size:11.5px}
  .chg-row .chg-dt{color:var(--faint);font-family:var(--mono);font-size:10.5px;margin-left:auto}
  .movers-row{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;padding-top:7px;border-top:1px dashed var(--line)}
  .mchip{font-family:var(--mono);font-size:11px;padding:2px 8px;border-radius:5px;
    background:var(--panel2);border:1px solid var(--line);color:var(--muted)}
  .mchip b{color:var(--text)}

  section.tab-sec{padding-top:14px}
  body.tab-mode section.tab-sec{display:none}
  body.tab-mode section.tab-sec.active{display:block}
  .sec-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;
    margin:22px 0 8px;padding-top:10px;border-top:1px solid rgba(28,36,51,.65)}
  section.tab-sec > .sec-head:first-child{margin-top:4px;padding-top:0;border-top:none}
  .sec-head h2{font-size:17px;margin:0;letter-spacing:-.02em;font-weight:700}
  .sec-head h3{font-size:14px;margin:0;letter-spacing:-.01em;font-weight:700;color:#E2E8F0}
  .cap{color:var(--muted);font-size:12px;margin:0 0 10px;max-width:110ch}
  .info-toggle{background:transparent;border:1px solid var(--line);color:var(--faint);
    border-radius:6px;padding:2px 8px;font-size:11px;cursor:pointer;font-weight:600;font-family:var(--sans)}
  .info-toggle:hover{color:var(--text);border-color:var(--line2)}
  .info-box{display:none;background:var(--panel2);border:1px solid var(--line);border-radius:var(--radius);
    padding:10px 14px;margin:0 0 12px;font-size:12px;color:var(--muted);line-height:1.5}
  .info-box.open{display:block}

  .cockpit{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:10px 0 14px}
  @media(max-width:1100px){.cockpit{grid-template-columns:repeat(2,minmax(0,1fr))}}
  @media(max-width:640px){.cockpit{grid-template-columns:1fr}}
  .cockpit-col{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:11px 13px;display:flex;flex-direction:column;gap:6px}
  .cockpit-col .ctitle{font-size:10.5px;text-transform:uppercase;letter-spacing:.07em;color:var(--faint);font-weight:700;
    border-bottom:1px solid var(--line);padding-bottom:6px;display:flex;justify-content:space-between;align-items:center}
  .sig-row{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:12.2px;padding:1.5px 0}
  .sig-row .k{color:var(--muted)}
  .sig-row .v{font-family:var(--mono);font-weight:600;text-align:right;font-size:12px}
  .bit-pills{display:inline-flex;gap:4px}
  .bit{font-family:var(--mono);font-size:10.5px;padding:1px 6px;border-radius:4px;font-weight:700}
  .bit.on{background:rgba(16,185,129,.12);color:#34D399;border:1px solid rgba(16,185,129,.35)}
  .bit.off{background:rgba(239,68,68,.12);color:#F87171;border:1px solid rgba(239,68,68,.35)}

  .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:10px}
  .card{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:11px 13px;position:relative}
  .card.click{cursor:pointer;transition:border-color .15s,background .15s}
  .card.click:hover{border-color:var(--line2);background:#121824}
  .card-top{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}
  .card .name{font-size:11.5px;color:var(--muted);font-weight:600;letter-spacing:.01em}
  .card .val{font-family:var(--mono);font-size:21px;font-weight:700;margin:3px 0 0;letter-spacing:-.025em;color:#F8FAFC}
  .card .delta{font-family:var(--mono);font-size:12px;margin-top:2px;font-weight:500}
  .card .bandline{font-size:12px;margin-top:4px;display:flex;align-items:center;gap:6px}
  .card .lastd{font-size:11px;color:var(--faint);margin-top:3px;font-family:var(--mono)}
  .card .detail{font-size:11.5px;color:var(--muted);margin-top:3px;font-family:var(--mono)}
  .spark{display:block;flex:none;margin-top:2px}
  .up{color:var(--green)} .down{color:var(--red)} .amber{color:var(--amber)}
  .dot{width:8px;height:8px;border-radius:50%;display:inline-block;flex:none}

  .hero{display:flex;align-items:center;gap:18px;flex-wrap:wrap;background:var(--panel);
    border:1px solid var(--line);border-radius:var(--radius);padding:13px 16px;margin-bottom:10px}
  .hero .hstate{font-family:var(--mono);font-size:30px;font-weight:800;line-height:1.05;letter-spacing:-.01em}
  .hero .hinterp{font-size:14.5px;font-weight:600;color:#F1F5F9}
  .hero .hsub{color:var(--muted);font-size:12px;margin-top:2px}
  .hero .hbits{font-family:var(--mono);font-size:12px;color:var(--muted);margin-top:5px}
  .hero .hbits b{color:var(--text)}

  .tblwrap{overflow-x:auto;border:1px solid var(--line);border-radius:var(--radius);background:var(--panel)}
  .tblwrap.tall{max-height:500px;overflow-y:auto}
  table{border-collapse:collapse;width:100%;font-size:12.5px}
  th{text-align:left;color:var(--faint);font-size:10.5px;font-weight:700;text-transform:uppercase;
    letter-spacing:.05em;padding:8px 10px;border-bottom:1px solid var(--line);white-space:nowrap;
    position:sticky;top:0;background:var(--panel2);z-index:2}
  th.sort{cursor:pointer;user-select:none}
  th.sort:hover{color:var(--text)}
  td{padding:6px 10px;border-bottom:1px solid rgba(28,36,51,.65);vertical-align:middle}
  tr:last-child td{border-bottom:none}
  tr.row-click{cursor:pointer}
  tr.row-click:hover td{background:#131A26}
  tr.cur-row td{background:#182131}
  td.num,th.num{font-family:var(--mono);text-align:right;white-space:nowrap}
  td.desc{color:var(--muted);min-width:200px}
  td.date{font-family:var(--mono);white-space:nowrap;color:var(--muted);font-size:12px}
  .pill{display:inline-flex;align-items:center;gap:4px;padding:1px 7px;border-radius:5px;
    font-size:11px;font-weight:600;white-space:nowrap;font-family:var(--mono)}

  .hmap td.hcell{text-align:center;font-family:var(--mono);font-weight:700;border-radius:4px;cursor:pointer}

  .controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 10px}
  .controls label{font-size:12px;color:var(--muted);font-weight:600}
  select,input[type="date"],input[type="search"]{background:var(--panel);color:var(--text);
    border:1px solid var(--line);border-radius:6px;padding:5px 9px;font-size:12.5px;min-height:32px;font-family:var(--sans)}
  .seg{display:flex;gap:4px;flex-wrap:wrap}
  .chart{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:4px 4px 2px;min-height:120px}
  .chart-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
  @media(max-width:980px){.chart-grid{grid-template-columns:1fr}}
  .chartfail{color:var(--muted);font-size:12.5px;padding:18px}

  .picker{background:var(--panel2);border:1px solid var(--line);border-radius:var(--radius);
    padding:9px 12px;max-height:175px;overflow-y:auto;margin-bottom:10px}
  .picker .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:1px 12px}
  .picker label{display:flex;align-items:center;gap:7px;font-size:12px;padding:4px 3px;cursor:pointer}
  .picker input[type="checkbox"]{width:14px;height:14px;accent-color:var(--green);flex:none}
  .picker .ptitle{font-size:10.5px;color:var(--faint);font-weight:700;text-transform:uppercase;letter-spacing:.06em;margin-bottom:4px}

  .posbar{position:relative;height:8px;border-radius:99px;min-width:120px;display:inline-block;vertical-align:middle;
    background:linear-gradient(90deg, rgba(16,185,129,.45) 0%, rgba(16,185,129,.18) 18%, #1E293B 25%, #1E293B 75%, rgba(239,68,68,.18) 82%, rgba(239,68,68,.45) 100%)}
  .posbar i.cur{position:absolute;top:-3px;width:4px;height:14px;background:#F8FAFC;border-radius:2px;box-shadow:0 0 4px rgba(0,0,0,.85)}
  .posbar i.prev{position:absolute;top:-1px;width:2px;height:10px;background:rgba(248,250,252,.35);border-radius:2px}

  details{background:var(--panel2);border:1px solid var(--line);border-radius:var(--radius);padding:8px 13px;margin-top:10px}
  summary{cursor:pointer;font-weight:600;font-size:12.5px;min-height:28px;display:flex;align-items:center;gap:6px;color:var(--text)}
  .warn-box{background:rgba(245,158,11,.08);border:1px solid rgba(245,158,11,.35);color:#FCD34D;border-radius:var(--radius);
    padding:9px 13px;font-size:12.5px;margin:0 0 12px}
  .rowcount{color:var(--faint);font-size:11.5px;margin:4px 0 6px;font-family:var(--mono)}
  .tblgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:12px}
  .tblgrid h4{font-size:12.5px;margin:0 0 6px;color:var(--muted)}

  .drawer-backdrop{position:fixed;inset:0;background:rgba(0,0,0,.62);z-index:90;display:none}
  .drawer-backdrop.open{display:block}
  .drawer{position:fixed;top:0;right:0;bottom:0;width:min(700px,96vw);background:var(--bg);
    border-left:1px solid var(--line2);z-index:100;padding:18px;overflow-y:auto;
    transform:translateX(100%);transition:transform .2s ease}
  .drawer.open{transform:translateX(0)}
  .drawer-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;
    border-bottom:1px solid var(--line);padding-bottom:10px;margin-bottom:12px}

  footer{color:var(--faint);font-size:11.5px;margin-top:42px;border-top:1px solid var(--line);padding-top:12px;font-family:var(--mono)}
</style>
</head>
<body class="tab-mode">

<header class="topbar">
  <div class="topbar-inner">
    <div class="telemetry">
      <div class="brand">
        <h1>Meeran's Market Monitor</h1>
        <span class="term-tag">Quant Terminal</span>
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
      <button type="button" data-tab="macro-regime">Macro &amp; Regime <span class="kbd">2</span></button>
      <button type="button" data-tab="breadth">Breadth &amp; ESBD <span class="kbd">3</span></button>
      <button type="button" data-tab="moving-averages">Moving Averages <span class="kbd">4</span></button>
      <button type="button" data-tab="extremes">Extreme Values <span class="kbd">5</span></button>
      <button type="button" data-tab="historical">Historical Lab <span class="kbd">6</span></button>
      <button type="button" data-tab="explorer">Data Explorer <span class="kbd">7</span></button>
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
    <div class="changes-card" id="daily-changes"></div>

    <div class="cards" id="price-cards"></div>

    <div class="cockpit" id="cockpit-grid"></div>

    <div class="sec-head" style="margin-top:14px">
      <h3>Synchronized Regime Terminal — SPY Price, Regime Sub-Panel &amp; Volatility</h3>
      <div class="seg" style="align-items:center">
        <select id="term-mid-sel" style="min-height:26px;padding:2px 8px;font-size:11.5px">
          <option value="hyg">Sub-Panel: Credit (HYG / IEF)</option>
          <option value="asvr">Sub-Panel: Vol Asymmetry (ASVR)</option>
          <option value="dar">Sub-Panel: Sector Fragility (ΔAR)</option>
          <option value="t2108">Sub-Panel: Breadth (T2108)</option>
        </select>
        <div class="seg" id="term-range-btns">
          <button class="btn sm" type="button" data-tr="92">3M</button>
          <button class="btn sm" type="button" data-tr="183">6M</button>
          <button class="btn sm on" type="button" data-tr="365">1Y</button>
          <button class="btn sm" type="button" data-tr="9999">ALL</button>
        </div>
      </div>
    </div>
    <div class="chart" id="regime-terminal-chart"></div>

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
    <div class="info-box" id="info-mcc">NYSE up/down volume, McClellan Oscillator, and Summation Index from mcoscillator.com (display only — no signal, no band, no score). Stored as published, never recomputed.</div>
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
    <div class="info-box" id="info-vix">^VIX and ^VIX3M ranked against 20-year history (rank 1 = highest). Bullish signal requires all 3: daily low &gt; 10d SMA, close ≥ 10% above 10d SMA, close &lt; open. 21d low = lowest VIX close of last 21 trading days.</div>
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
    <div class="info-box" id="info-top">Primary: QQQ closes at a new 99-day high AND $USHL &lt; 0 on the same day (SPY confirming leg uses same rule; secondary readout uses $SPXA50R &lt; 50). Equal-weight participation (QQQE/QQQ, RSP/SPY) is display-only corroboration with no signal rule.</div>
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
    <div class="info-box" id="info-hb">Fires when all 4 hold same day: (1) NYSE NH and NL each ≥ 2.2% of issues traded; (2) ^NYA 50d MA rising vs 50 trading days ago; (3) McClellan Oscillator &lt; 0; (4) NH ≤ 2× NL. Second fire within 36 calendar days confirms.</div>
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
    <div class="info-box" id="info-yc">Spread = ^IRX (3M) − ^TNX (10Y) in percentage points. Inversion = spread strictly &gt; 0 (1e-9 epsilon). Conditions gauge, not a timing signal.</div>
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
      <h3>Absolute Momentum (SPY) — 252-Day Return vs the T-Bill Rate</h3>
      <button class="info-toggle" type="button" data-info="info-absm">ⓘ Rules</button>
    </div>
    <div class="info-box" id="info-absm">Gary Antonacci's absolute momentum (daily 252-bar SPY unadjusted Yahoo close return vs ^IRX 13-week T-bill yield). Yahoo quotes ^IRX directly in percent (4.24 = 4.24%); bond-market holidays use the published carried close. Strictly above ^IRX = LONG SPY; at or below = CASH (exit to T-bills, not a short). Not a workbook band.</div>
    <div id="absm-hero"></div>
    <div class="chart" id="absm-chart" style="margin-top:10px"></div>
    <details>
      <summary>Absolute Momentum (SPY) Cross History</summary>
      <div class="tblwrap tall" style="margin-top:10px"><table id="absm-crosses"></table></div>
    </details>

    <div class="sec-head">
      <h3>Bottom Signals — NYSE Washout and Nasdaq Trend Exit</h3>
      <button class="info-toggle" type="button" data-info="info-bottom-signals">ⓘ Rules</button>
    </div>
    <div class="info-box" id="info-bottom-signals">Two unrelated Shrewd'm Mechanical Investing gauges shown side by side and never combined into one signal. (1) NYSE New Lows: WSJ Market Diary 52-week new lows ÷ issues traded; strictly &gt; 20% = WASHOUT (bottom warning, not a bottom call). (2) Nasdaq RSMA42 (^IXIC): 42-day average close ÷ 42-day average close ending 210 bars ago; below 0.90 = sell to CASH, at or above 0.90 = stay IN. Neither is a workbook band.</div>
    <div class="chart-grid" style="margin-top:8px">
      <div>
        <div id="bs-nyse-hero"></div>
        <div class="chart" id="bs-nyse-chart" style="margin-top:8px"></div>
      </div>
      <div>
        <div id="bs-rsma-hero"></div>
        <div class="chart" id="bs-rsma-chart" style="margin-top:8px"></div>
      </div>
    </div>

    <div class="sec-head">
      <h3>Gold vs. Equities Rotation (SPY / GLD) — 20-Month SMA</h3>
      <button class="info-toggle" type="button" data-info="info-gld-eq">ⓘ Rules</button>
    </div>
    <div class="info-box" id="info-gld-eq">QuantifiedStrategies monthly rotation: at each calendar month-end close, if SPY ÷ GLD &gt; 20-month SMA, hold <b>LONG SPY</b> for the coming month; if at or below, switch to <b>LONG GLD</b>. Active position locks on completed month-end closes; live mid-month preview shows projected 20M SMA and whether a switch is pending. Not a workbook band.</div>
    <div id="gld-eq-hero"></div>
    <div class="chart-grid" style="margin-top:10px">
      <div class="chart" id="gld-eq-ratio-chart"></div>
      <div class="chart" id="gld-eq-equity-chart"></div>
    </div>
    <details>
      <summary>Gold vs. Equities Month-End Switch History</summary>
      <div class="tblwrap tall" style="margin-top:10px"><table id="gld-eq-switches"></table></div>
    </details>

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

  <!-- 2. MACRO & REGIME COCKPIT -->
  <section id="macro-regime" class="tab-sec">
    <div class="sec-head">
      <h2>Macro &amp; Regime Cockpit</h2>
      <span class="badge" id="macro-asof-badge"></span>
    </div>
    <p class="cap">Six independent institutional regime pillars — 100% automated from Yahoo Finance &amp; public FRED CSVs. No black-box composite score.</p>

    <div class="sec-head"><h3>1. Credit Spreads &amp; Systemic Stress</h3></div>
    <div class="cards" id="macro-credit-cards"></div>
    <div class="chart-grid" style="margin-top:10px">
      <div class="chart" id="macro-oas-chart"></div>
      <div class="chart" id="macro-hyg-chart"></div>
    </div>

    <div class="sec-head"><h3>2. Cross-Asset Risk-On / Risk-Off Leadership Ratios</h3></div>
    <p class="cap">Offensive vs. defensive rotation across cycle (XLY/XLP), semis (SMH/SPY), tech vs. utilities (XLK/XLU), high-beta vs. low-vol (SPHB/SPLV), and small vs. large caps (IWM/SPY).</p>
    <div class="tblwrap" style="margin-bottom:10px"><table id="macro-leadership-table"></table></div>
    <div class="chart" id="macro-leadership-chart"></div>

    <div class="sec-head"><h3>3. Volatility, Chop &amp; Stock–Bond Correlation</h3></div>
    <div class="cards" id="macro-vol-cards"></div>
    <div class="chart-grid" style="margin-top:10px">
      <div class="chart" id="macro-hv-chart"></div>
      <div class="chart" id="macro-corr-chart"></div>
    </div>

    <div class="sec-head"><h3>4. Macro Liquidity, Dollar &amp; Rate Velocity</h3></div>
    <div class="cards" id="macro-liq-cards"></div>
    <p class="cap" id="macro-liq-note" style="margin-top:6px"></p>
    <div class="chart-grid" style="margin-top:10px">
      <div class="chart" id="macro-fed-chart"></div>
      <div class="chart" id="macro-dxy-chart"></div>
    </div>

    <div class="sec-head"><h3>5. Breadth Thrusts &amp; Institutional Distribution Days</h3></div>
    <div class="cards" id="macro-thrust-cards"></div>
    <div class="chart" id="macro-zbt-chart" style="margin-top:10px"></div>
    <div class="chart-grid" style="margin-top:10px">
      <div><strong style="font-size:13px">Active SPY Distribution Days (trailing 25d)</strong><div class="tblwrap" style="margin-top:4px"><table id="macro-dist-spy"></table></div></div>
      <div><strong style="font-size:13px">Active QQQ Distribution Days (trailing 25d)</strong><div class="tblwrap" style="margin-top:4px"><table id="macro-dist-qqq"></table></div></div>
    </div>
    <details>
      <summary>Recent 90% Up / 90% Down Volume Days (Lowry's, from stored DVOL%)</summary>
      <div class="tblwrap tall" style="margin-top:10px"><table id="macro-vol90-table"></table></div>
    </details>

    <div class="sec-head"><h3>6. Structural Trend (200-Day SMA) &amp; 52-Week Drawdown</h3></div>
    <div class="tblwrap"><table id="macro-struct-table"></table></div>

    <div class="sec-head">
      <h3>7. Upstream Quant Fragility — Sector Absorption Ratio &amp; Volatility Asymmetry</h3>
      <button class="info-toggle" type="button" data-info="info-quant-frag">ⓘ Methodology</button>
    </div>
    <div class="info-box" id="info-quant-frag"><b>Sector Absorption Ratio (ΔAR):</b> Rolling 252-day PCA across all 11 S&amp;P SPDR sector ETFs (top 2 eigenvectors ÷ total variance). Standardized 15-day vs 1-year Z-score &gt; +1.0σ signals tight cross-sector coupling / elevated fragility. <b>Asymmetric Semi-Variance Ratio (ASVR):</b> Splits SPY realized variance into upside ("Good Vol") vs downside ("Bad Vol"): (RV+ − RV−) ÷ (RV+ + RV−). Dropping below −0.35 signals Bad Vol dominance (&gt;67.5% downside variance).</div>
    <div class="cards" id="macro-quant-cards"></div>
    <div class="chart-grid" style="margin-top:10px">
      <div class="chart" id="macro-ar-chart"></div>
      <div class="chart" id="macro-asvr-chart"></div>
    </div>
  </section>

  <!-- 3. BREADTH & ESBD -->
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

  <!-- 4. MOVING AVERAGES -->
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

  <!-- 5. EXTREME VALUES -->
  <section id="extremes" class="tab-sec">
    <div class="sec-head"><h2>Extreme Values &amp; Historical Range Gauges</h2></div>
    <p class="cap">Hand-maintained min/max table from the workbook. Bright bar = latest reading; subtle tick = 1 week ago (shows direction). Click any row to inspect its chart.</p>
    <div id="extremes-warn"></div>
    <div class="tblwrap"><table id="extremes-table"></table></div>
  </section>

  <!-- 6. HISTORICAL LAB -->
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
  </section>

  <!-- 7. DATA EXPLORER -->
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
var META = DATA.meta, IND = DATA.indicators, MACRO = DATA.macro || {};
var PALETTE = ['#3B82F6','#10B981','#F59E0B','#EF4444','#A78BFA','#06B6D4','#F97316','#94A3B8','#84CC16','#EC4899'];
var GRID_COLOR = 'rgba(148,163,184,0.08)';
var SPIKE_COLOR = 'rgba(148,163,184,0.35)';
var SLATE_BAR = 'rgba(100,116,139,0.42)';
var hasPlotly = typeof Plotly !== 'undefined';

function isNum(v){ return v !== null && v !== undefined && typeof v === 'number' && isFinite(v); }
function fmt(v, nd){ if(!isNum(v)) return '—'; if(nd===undefined) nd=2; return v.toLocaleString('en-US',{minimumFractionDigits:nd, maximumFractionDigits:nd}); }
function fmtS(v, nd, suf){ if(!isNum(v)) return '—'; return (v>=0?'+':'')+fmt(v, nd)+(suf||''); }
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
    template:'plotly_dark',
    title:{text:title, font:{family:'Inter, -apple-system, sans-serif', size:12.5, color:'#E2E8F0'}, x:0.006, y:0.975, xanchor:'left', yanchor:'top'},
    paper_bgcolor:'rgba(0,0,0,0)',
    plot_bgcolor:'#0E131C',
    font:{family:'Inter, -apple-system, sans-serif', color:'#94A3B8', size:11},
    height:h||360,
    margin:{l:18, r:60, t:54, b:30},
    hovermode:'x unified',
    hoverlabel:{bgcolor:'rgba(8,11,17,0.95)', bordercolor:'#283347', font:{family:'JetBrains Mono, monospace', size:11, color:'#F1F5F9'}},
    legend:{orientation:'h', x:0.995, xanchor:'right', y:1.02, yanchor:'bottom', bgcolor:'rgba(0,0,0,0)', font:{family:'Inter, sans-serif', size:10.5, color:'#94A3B8'}, itemclick:'toggle'},
    xaxis:{
      gridcolor:GRID_COLOR, zeroline:false, showline:false,
      tickfont:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'},
      showspikes:true, spikemode:'across', spikesnap:'cursor', spikecolor:SPIKE_COLOR, spikethickness:1, spikedash:'dot'
    },
    yaxis:{
      side:'right', title:{text:yTitle||'', font:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}, standoff:6},
      gridcolor:GRID_COLOR, zeroline:false, showline:false, automargin:true,
      tickfont:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}
    },
    shapes:[],
    annotations:[{
      text:"Meeran's Market Monitor", xref:'paper', yref:'paper', x:0.005, y:0.015,
      xanchor:'left', yanchor:'bottom', showarrow:false,
      font:{family:'JetBrains Mono, monospace', size:9.5, color:'rgba(148,163,184,0.18)'}
    }]
  };
}
function addThreshold(lay, y, label, color, yref, dash){
  lay.shapes = lay.shapes || [];
  lay.annotations = lay.annotations || [];
  var yr = yref || 'y';
  lay.shapes.push({type:'line', xref:'paper', x0:0, x1:1, yref:yr, y0:y, y1:y, line:{color:color, dash:dash||'dash', width:1.15}});
  if(label){
    lay.annotations.push({
      text:' '+label+' ', xref:'paper', x:0.006, xanchor:'left', yref:yr, y:y, yanchor:'bottom', yshift:2,
      showarrow:false, bgcolor:'rgba(8,11,17,0.86)', bordercolor:color+'55', borderwidth:1, borderpad:2,
      font:{family:'JetBrains Mono, monospace', size:9.5, color:color}
    });
  }
}
function addSecondaryY(lay, title){
  lay.margin.l = Math.max(lay.margin.l || 18, 56);
  lay.yaxis2 = {
    overlaying:'y', side:'left', showgrid:false, zeroline:false, showline:false,
    title:{text:title||'', font:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}, standoff:6},
    tickfont:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}
  };
}
function draw(id, traces, layout){
  var node = el(id); if(!node) return;
  if(!hasPlotly){ node.innerHTML = '<div class="chartfail">Offline mode: Plotly CDN unavailable — all tables and cards carry exact values.</div>'; return; }
  Plotly.newPlot(node, traces, layout, {
    responsive:true, displaylogo:false,
    modeBarButtonsToRemove:['lasso2d','select2d','autoScale2d'],
    toImageButtonOptions:{format:'png', filename:'meerans-market-monitor', scale:2}
  });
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

/* ---------- Header Telemetry ---------- */
(function(){
  var now = new Date();
  var asofD = new Date(META.as_of + 'T12:00:00');
  var liveAge = Math.max(0, Math.floor((now - asofD) / 86400000));
  var diverged = META.as_of !== META.prices_as_of;
  var ageCls = liveAge >= 4 ? 'warn' : 'ok';
  var syncHtml = SYNC ? '<span class="badge '+(SYNC.ok?'ok':'err')+'">Sync: <b>'+(SYNC.ok?'PASS':'FAIL')+'</b></span>' : '';
  el('header-badges').innerHTML =
    '<span class="badge">Breadth: <b>'+esc(META.as_of)+'</b></span>' +
    '<span class="badge '+(diverged?'warn':'')+'">Prices: <b>'+esc(META.prices_as_of)+'</b>'+(diverged?' (diverged)':'')+'</span>' +
    '<span class="badge">Macro: <b>'+esc(MACRO.as_of||'—')+'</b></span>' +
    '<span class="badge '+ageCls+'">Age: <b>'+liveAge+'d</b></span>' +
    syncHtml;
  el('notes').innerHTML = (META.notes||[]).map(function(n){ return '<li>'+esc(n)+'</li>'; }).join('');
  if(SYNC && SYNC.sources){
    var parts = Object.keys(SYNC.sources).map(function(k){
      var s = SYNC.sources[k];
      return k.toUpperCase()+': '+s.status+' ('+s.method+')';
    }).join(' · ');
    el('sync-banner').innerHTML = '<div class="badge '+(SYNC.ok?'ok':'err')+'" style="border-radius:6px;padding:6px 10px">Last Sync ('+esc((SYNC.finished_at||'').slice(0,19))+'): '+esc(parts || 'No browser sources run')+'</div>';
  }
  el('footer').textContent = 'Meeran\'s Market Monitor · Quantitative Macro & Regime Terminal · Content SHA '+CONTENT_SHA+' · Built '+META.generated+' · Data '+META.first_date+' → '+META.as_of+' (Prices '+META.prices_as_of+', Macro '+(MACRO.as_of||'—')+'). Sources: Yahoo Finance, FRED, Barchart, StockCharts, CNN, NAAIM, AAII, WSJ Market Diary, mcoscillator.com. No composite regime score is invented.';
})();

/* ---------- Tab & View Mode Navigation ---------- */
var renderedTabs = {};
var tabOrder = ['overview','macro-regime','breadth','moving-averages','extremes','historical','explorer'];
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
    tabOrder.forEach(function(t){ if(!renderedTabs[t]){ renderTab(t); renderedTabs[t] = true; } });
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
    pctRank = (s.y.filter(function(v){ return v <= lastV; }).length / s.y.length) * 100;
  }
  el('drawer-stats').innerHTML =
    '<div class="card"><div class="name">Latest ('+esc(lastD)+')</div><div class="val">'+fmtInd(code, lastV)+'</div>'+(bandRow?'<div class="bandline"><span class="dot" style="background:'+esc(bandRow.color)+'"></span>'+esc(bandRow.band)+'</div>':'')+'</div>' +
    '<div class="card"><div class="name">Stored Min / Max</div><div class="val" style="font-size:17px">'+fmtInd(code,mn)+' / '+fmtInd(code,mx)+'</div><div class="lastd">'+s.y.length+' observations</div></div>' +
    '<div class="card"><div class="name">Percentile (Stored)</div><div class="val">'+(isNum(pctRank)?fmt(pctRank,0)+'%':'—')+'</div><div class="lastd">within stored history</div></div>';
  el('drawer-link').innerHTML = meta.source ? 'Source: <a href="'+esc(meta.source)+'" target="_blank" rel="noopener">'+esc(meta.source)+'</a>' : '';
  el('drawer').classList.add('open');
  el('drawer-bg').classList.add('open');
  var spy = seriesFrom((DATA.ma.SPY||{}).series||{}, 'close');
  var traces = [{x:s.x, y:s.y, mode:'lines', name:meta.label, line:{color:'#3B82F6', width:1.85}}];
  var lay = plotLayout(meta.label + ' vs SPY', meta.unit||'', 360);
  if(spy.x.length && code !== 'spy_close'){
    traces.push({x:spy.x, y:spy.y, mode:'lines', name:'SPY (left)', yaxis:'y2', line:{color:'rgba(241,245,249,.32)', width:1.3}});
    addSecondaryY(lay, 'SPY');
  }
  setTimeout(function(){ draw('drawer-chart', traces, lay); }, 40);
}

/* ---------- Copy Morning Briefing Markdown ---------- */
el('btn-copy-brief').addEventListener('click', function(){
  var lines = ['# Meeran\'s Market Monitor — Macro Briefing (' + META.as_of + ')',
    'Prices: ' + META.prices_as_of + ' · Macro: ' + (MACRO.as_of||'—') + ' · SHA: ' + CONTENT_SHA, ''];
  lines.push('## Prices');
  ['QQQ','SPY','IWM','VIX'].forEach(function(t){
    var p = DATA.prices[t]; if(p) lines.push('- **'+t+'**: '+fmt(p.value,2)+' ('+fmtS(p.pct,2,'%')+') ['+p.date+']');
  });
  var oas = ((MACRO.credit||{}).hy_oas)||{}, hyg = ((MACRO.credit||{}).hyg_ief)||{};
  var vr = MACRO.vol_regime||{}, lr = MACRO.liquidity_rates||{}, th = MACRO.thrusts||{};
  lines.push('\n## Macro & Regime');
  lines.push('- **Credit**: HY OAS '+fmt(oas.bps,0)+' bps ('+(oas.tier||'—')+') · HYG/IEF '+fmtS(hyg.pct_vs_50d_ma,2,'%')+' vs 50d MA');
  lines.push('- **Vol & Chop**: HV20 '+fmt(vr.hv20,1)+'% · VRP '+fmtS(vr.vrp,1)+' · 1% Days (20d): '+(vr.one_pct_days_20d!=null?vr.one_pct_days_20d:'—')+' · Corr(SPY,TLT): '+fmtS((vr.spy_tlt_corr||{}).value,2));
  lines.push('- **Liquidity & Rates**: Fed Net Liq $'+fmt((lr.fed_liquidity||{}).net_bn,0)+'B · 10Y 20d Vel '+fmtS((lr.tnx_velocity||{}).vel_20d_bps,0,' bps')+' · DXY '+fmt((lr.dxy||{}).value,2));
  lines.push('- **Distribution (25d)**: SPY '+((th.distribution||{}).SPY||{}).active_count+' · QQQ '+((th.distribution||{}).QQQ||{}).active_count);
  var lead = (MACRO.leadership||{}).ratios||[];
  if(lead.length) lines.push('- **Leadership vs 50d MA**: '+lead.map(function(r){ return r.label+' '+fmtS(r.pct_vs_50d_ma,1,'%'); }).join(' · '));
  var qf = MACRO.quant_fragility||{}, ar = qf.absorption_ratio||{}, sv = qf.semivariance||{};
  if(isNum(ar.delta_ar) || isNum(sv.asvr_21d)) lines.push('- **Quant Fragility**: Sector ΔAR '+fmtS(ar.delta_ar,2,'σ')+' (AR '+fmt(ar.ar_pct,1)+'%, '+(ar.status||'—')+') · SPY ASVR 21d '+fmtS(sv.asvr_21d,2)+' / 63d '+fmtS(sv.asvr_63d,2)+' ('+(sv.status||'—')+')');
  var BC = (DATA.bcc||{}).latest;
  if(BC && isNum(BC.bcc)) lines.push('\n## Core Gauges\n- **BCC**: '+BC.bcc+'/7 ('+BC.interpretation+')');
  var TL = (DATA.top||{}).latest;
  if(TL) lines.push('- **Top Gauge**: '+(TL.firing?'FIRING':'SILENT')+' ('+fmt(TL.days_since_last_fire,0)+'d)');
  var YL = (DATA.yield_curve||{}).latest;
  if(YL) lines.push('- **Yield Curve (3M-10Y)**: '+YL.status+' ('+fmt(YL.spread,2)+'pp)');
  var AM = DATA.abs_momentum;
  if(AM && isNum(AM.ret_252d_pct)) lines.push('- **Absolute Momentum (SPY)**: '+AM.signal+' (SPY 252d '+fmtS(AM.ret_252d_pct,2,'%')+' vs ^IRX '+fmt(AM.irx_pct,2)+'%)');
  var BS = DATA.bottom_signals || {};
  if(BS.nyse_new_lows && isNum(BS.nyse_new_lows.pct)) lines.push('- **NYSE New Lows (Washout)**: '+BS.nyse_new_lows.status+' ('+fmt(BS.nyse_new_lows.pct,2)+'% vs 20% line)');
  if(BS.nasdaq_rsma42 && isNum(BS.nasdaq_rsma42.rsma42)) lines.push('- **Nasdaq RSMA42 (^IXIC)**: '+BS.nasdaq_rsma42.status+' ('+fmt(BS.nasdaq_rsma42.rsma42,4)+' vs 0.90 sell line)');
  var GE = DATA.gold_equities;
  if(GE && isNum(GE.ratio)) lines.push('- **Gold vs Equities (SPY/GLD 20M SMA)**: '+GE.signal+' (month-end '+GE.month_end_date+': '+fmt(GE.ratio,4)+' vs '+fmt(GE.sma20,4)+', '+fmtS(GE.pct_vs_sma20,2,'%')+(GE.flip_pending?' · FLIP PENDING → '+GE.live_signal:'')+')');
  var DC = DATA.daily_changes || {};
  if((DC.flips||[]).length || (DC.band_changes||[]).length){
    lines.push('\n## What Changed Today');
    (DC.flips||[]).forEach(function(f){ lines.push('- ['+f.category+'] **'+f.title+'** — '+f.detail+' ('+(f.date||'—')+')'); });
    (DC.band_changes||[]).forEach(function(b){ lines.push('- [Band] **'+b.label+'**: '+b.from_band+' → '+b.to_band+' ('+b.from_val+' → '+b.to_val+', '+b.date+')'); });
  }
  var md = lines.join('\n');
  if(navigator.clipboard){
    navigator.clipboard.writeText(md).then(function(){
      var b = el('btn-copy-brief'); b.textContent = 'Copied!'; setTimeout(function(){ b.textContent='Copy Briefing'; }, 1500);
    });
  }
});

/* ---------- Table Sorter ---------- */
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
   TAB RENDERERS
   ================================================================ */
function renderTab(id){
  if(id==='overview') renderOverview();
  else if(id==='macro-regime') renderMacroTab();
  else if(id==='breadth') renderBreadthTab();
  else if(id==='moving-averages') renderMATab();
  else if(id==='extremes') renderExtremesTab();
  else if(id==='historical') renderHistoricalTab();
  else if(id==='explorer') renderExplorerTab();
}

/* ---------- 1. OVERVIEW / COMMAND CENTER ---------- */
function renderOverview(){
  var alerts = [];
  var BC = (DATA.bcc||{}).latest, TL = (DATA.top||{}).latest, HL = (DATA.hindenburg||{}).latest;
  var VL = (DATA.vix||{}).latest, BL = (DATA.bpnya||{}).latest, EL = (DATA.esbd||{}).latest;
  var YL = (DATA.yield_curve||{}).latest, ML = (DATA.mcc||{}).latest;
  var ABSM = DATA.abs_momentum || null;
  var BSIG = DATA.bottom_signals || {};
  var NLW = BSIG.nyse_new_lows || null, RSMA = BSIG.nasdaq_rsma42 || null;
  var GEQ = DATA.gold_equities || null;
  var mCred = MACRO.credit||{}, mOas = mCred.hy_oas||{}, mHyg = mCred.hyg_ief||{};
  var mVol = MACRO.vol_regime||{}, mLiq = MACRO.liquidity_rates||{}, mThr = MACRO.thrusts||{};
  var mZbt = mThr.zbt||{}, mV90 = mThr.volume_90pct||{}, mDist = mThr.distribution||{};
  var mSpyD = mDist.SPY||{}, mQqqD = mDist.QQQ||{};
  var mStruct = {}; (MACRO.structural||[]).forEach(function(r){ mStruct[r.ticker]=r; });
  var mQf = MACRO.quant_fragility||{}, mAr = mQf.absorption_ratio||{}, mSv = mQf.semivariance||{};

  if(ABSM && ABSM.long_spy === false) alerts.push(pill('ABS MOMENTUM (SPY): CASH ('+fmtS(ABSM.spread_pp,2,'pp')+')', '#E05252'));
  if(GEQ && GEQ.long_spy === false) alerts.push(pill('GOLD VS EQUITIES: LONG GLD ('+fmtS(GEQ.pct_vs_sma20,1,'%')+')', '#E8B33D'));
  else if(GEQ && GEQ.flip_pending) alerts.push(pill('SPY/GLD MONTH-END FLIP PENDING → '+GEQ.live_signal, '#E8B33D'));
  if(NLW && NLW.washout === true) alerts.push(pill('NYSE NEW LOWS WASHOUT ('+fmt(NLW.pct,2)+'%)', '#E8B33D'));
  if(RSMA && RSMA.in_market === false) alerts.push(pill('NASDAQ RSMA42: CASH ('+fmt(RSMA.rsma42,4)+')', '#E05252'));
  if(TL && TL.firing) alerts.push(pill('TOP GAUGE FIRING', '#E05252'));
  if(HL && HL.status !== 'INACTIVE') alerts.push(pill('HINDENBURG: '+HL.status, HL.status==='CONFIRMED'?'#E05252':'#E8B33D'));
  if(VL && VL.signal && VL.signal.triggered) alerts.push(pill('VIX CAPITULATION TRIGGERED', '#34A853'));
  if(BL && BL.state && BL.state !== 'neutral') alerts.push(pill('$BPNYA '+BL.state.toUpperCase(), BL.state==='bullish'?'#34A853':'#E8B33D'));
  if(EL && EL.fixed && EL.fixed !== 'No signal') alerts.push(pill('ESBD: '+EL.fixed, '#E8B33D'));
  if(nahlInfo && nahlInfo.crossedUp) alerts.push(pill('$NAHL CROSSED ABOVE 9d WMA', '#34A853'));
  if(nahlInfo && nahlInfo.crossedDown) alerts.push(pill('$NAHL CROSSED BELOW 9d WMA', '#E05252'));
  if(mZbt.triggered) alerts.push(pill('ZBT TRIGGERED', '#34A853'));
  else if(mZbt.armed) alerts.push(pill('ZBT ARMED (<40%)', '#E8B33D'));
  if(isNum(mSpyD.active_count) && mSpyD.active_count >= 5) alerts.push(pill('SPY HEAVY DIST ('+mSpyD.active_count+'d)', '#E05252'));
  if(isNum(mQqqD.active_count) && mQqqD.active_count >= 5) alerts.push(pill('QQQ HEAVY DIST ('+mQqqD.active_count+'d)', '#E05252'));
  if(isNum(mOas.bps) && mOas.bps >= 450) alerts.push(pill('HY OAS '+fmt(mOas.bps,0)+' bps', mOas.bps>=600?'#E05252':'#E8B33D'));
  if(isNum(mVol.one_pct_days_20d) && mVol.one_pct_days_20d >= 5) alerts.push(pill('CHOPPY VOL: '+mVol.one_pct_days_20d+' × 1% DAYS (20d)', '#E8B33D'));
  var tnxVel = (mLiq.tnx_velocity||{}).vel_20d_bps;
  if(isNum(tnxVel) && Math.abs(tnxVel) >= 40) alerts.push(pill('10Y VELOCITY '+fmtS(tnxVel,0,' bps'), '#E8B33D'));
  if(mAr.triggered) alerts.push(pill('SECTOR FRAGILITY ΔAR '+fmtS(mAr.delta_ar,2,'σ'), '#E05252'));
  if(mSv.triggered) alerts.push(pill('BAD VOL DOMINANT (ASVR '+fmtS(mSv.asvr_21d,2)+')', '#E05252'));

  (DATA.band_status||[]).filter(function(r){ return /extreme/i.test(r.band); }).forEach(function(r){
    alerts.push(pill(r.label+': '+r.band+' ('+fmtInd(r.code,r.value)+')', r.color));
  });
  (DATA.extremes||[]).filter(function(e){ return isNum(e.position_pct)&&(e.position_pct<=10||e.position_pct>=90)&&!META.discontinued[e.code]; }).forEach(function(e){
    alerts.push(pill('Range extreme: '+e.label+' @ '+fmt(e.position_pct,0)+'%', '#E8B33D'));
  });
  el('alerts-strip').innerHTML = '<span class="alabel">Active Highlights</span>' +
    (alerts.length ? alerts.join('') : '<span style="color:var(--muted)">No extreme bands or active regime alerts on '+esc(META.as_of)+'.</span>');

  // What Changed Today? Diff Strip
  var DC = DATA.daily_changes || {};
  var dcFlips = DC.flips || [], dcBands = DC.band_changes || [], dcMovers = DC.movers || [];
  var sevCol = {alert:'#E05252', warn:'#E8B33D', bull:'#34A853', info:'#5B8DEF'};
  var chgHtml = '<div class="changes-head"><span class="ctitle">What Changed Today?</span>' +
    '<span style="font-family:var(--mono);font-size:11.5px;color:var(--muted)">'+dcFlips.length+' regime/threshold · '+dcBands.length+' band transition(s) · as of '+esc(DC.prices_as_of||META.as_of)+'</span></div>';
  var rowItems = [];
  dcFlips.forEach(function(f){
    var col = sevCol[f.severity] || '#5B8DEF';
    rowItems.push('<div class="chg-row">'+pill(f.category, col)+'<b>'+esc(f.title)+'</b><span class="chg-det">'+esc(f.detail)+'</span><span class="chg-dt">'+esc(f.date||'')+'</span></div>');
  });
  dcBands.forEach(function(b){
    rowItems.push('<div class="chg-row" style="cursor:pointer" data-inspect="'+esc(b.code)+'">'+pill('Band', b.color)+'<b>'+esc(b.label)+'</b>: '+esc(b.from_band)+' → '+pill(b.to_band, b.color)+'<span class="chg-det">'+fmtSmart(b.from_val)+' → '+fmtSmart(b.to_val)+'</span><span class="chg-dt">'+esc(b.date||'')+'</span></div>');
  });
  if(rowItems.length){
    chgHtml += '<div class="changes-list">'+rowItems.join('')+'</div>';
  } else {
    chgHtml += '<div style="color:var(--muted);font-size:12.5px">No timing flips, macro threshold crossovers, or workbook band transitions on the latest session.</div>';
  }
  if(dcMovers.length){
    chgHtml += '<div class="movers-row">'+dcMovers.map(function(m){
      var cls = m.direction==='up'?'up':(m.direction==='down'?'down':'');
      return '<span class="mchip"><b>'+esc(m.label)+'</b> <span class="'+cls+'">'+esc(m.delta_txt)+'</span></span>';
    }).join('')+'</div>';
  }
  el('daily-changes').innerHTML = chgHtml;
  el('daily-changes').querySelectorAll('[data-inspect]').forEach(function(node){
    node.addEventListener('click', function(){ inspectIndicator(node.getAttribute('data-inspect')); });
  });

  el('price-cards').innerHTML = ['QQQ','SPY','IWM','VIX'].map(function(t){
    var p = DATA.prices[t]; if(!p) return '';
    var cls = p.pct > 0 ? 'up' : (p.pct < 0 ? 'down' : '');
    var arrow = p.pct > 0 ? '▲' : (p.pct < 0 ? '▼' : '·');
    var sp = (t==='VIX') ? tailHistory('vix_close', 20) : tailMA(t, 20);
    return '<div class="card click" data-inspect="'+(t.toLowerCase()+'_close')+'"><div class="card-top"><div><div class="name">'+t+'</div>' +
      '<div class="val">'+fmt(p.value,2)+'</div></div>'+sparkSVG(sp, null, 82, 26)+'</div>' +
      '<div class="delta '+cls+'">'+arrow+' '+fmtS(p.pct,2,'%')+' on the day</div>' +
      '<div class="lastd">'+esc(p.date)+'</div></div>';
  }).join('');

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
  var oasCol = isNum(mOas.bps) ? (mOas.bps<350?'#34A853':(mOas.bps<600?'#E8B33D':'#E05252')) : '#9AA0A6';
  var spySt = mStruct.SPY || {};
  var leadRatios = (MACRO.leadership||{}).ratios || [];
  var leadAbove = leadRatios.filter(function(r){ return r.above_50d_ma === true; }).length;
  var absmCol = ABSM && ABSM.long_spy === true ? '#34A853' : (ABSM && ABSM.long_spy === false ? '#E05252' : '#9AA0A6');
  var nlwCol = NLW && NLW.washout === true ? '#E8B33D' : (NLW && NLW.washout === false ? '#34A853' : '#9AA0A6');
  var rsmaCol = RSMA && RSMA.in_market === true ? '#34A853' : (RSMA && RSMA.in_market === false ? '#E05252' : '#9AA0A6');
  var geqCol = GEQ && GEQ.long_spy === true ? '#34A853' : (GEQ && GEQ.long_spy === false ? '#E8B33D' : '#9AA0A6');

  el('cockpit-grid').innerHTML =
    '<div class="cockpit-col"><div class="ctitle"><span>Trend &amp; Structure</span><span>BCC · MAs</span></div>' +
      '<div class="sig-row"><span class="k">Bear Catcher (BCC)</span><span class="v" style="color:'+bccCol+'">'+(BC&&isNum(BC.bcc)?BC.bcc+' / 7':'—')+'</span></div>' +
      (BC&&isNum(BC.bcc)?'<div class="sig-row"><span class="k">BCC Bits</span><span class="bit-pills"><span class="bit '+(BC.sma?'on':'off')+'">SMA '+BC.sma+'</span><span class="bit '+(BC.nhnl?'on':'off')+'">NHNL '+BC.nhnl+'</span><span class="bit '+(BC.dbe?'on':'off')+'">DBE '+BC.dbe+'</span></span></div>':'') +
      '<div class="sig-row"><span class="k">Abs. Momentum (SPY)</span><span class="v" style="color:'+absmCol+'">'+(ABSM&&isNum(ABSM.ret_252d_pct)?esc(ABSM.signal)+' ('+fmtS(ABSM.ret_252d_pct,1,'%')+')':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">Gold vs Equities (20M)</span><span class="v" style="color:'+geqCol+'">'+(GEQ&&isNum(GEQ.ratio)?esc(GEQ.signal)+' ('+fmtS(GEQ.pct_vs_sma20,1,'%')+')':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">Price &gt; MAs</span><span>'+maSummary+'</span></div>' +
      '<div class="sig-row"><span class="k">SPY vs 200d / 52w DD</span><span class="v">'+fmtS(spySt.pct_vs_sma200,1,'%')+' · '+fmtS(spySt.dd_52w_pct,1,'%')+'</span></div>' +
      '<div class="sig-row"><span class="k">Leadership &gt; 50d MA</span><span class="v">'+leadAbove+' / '+leadRatios.length+' ratios</span></div>' +
    '</div>' +

    '<div class="cockpit-col"><div class="ctitle"><span>Top &amp; Distribution</span><span>Warnings</span></div>' +
      '<div class="sig-row"><span class="k">Top Gauge (QQQ)</span><span class="v" style="color:'+(TL&&TL.firing?'#E05252':'#34A853')+'">'+(TL?(TL.firing?'FIRING':'SILENT')+' ('+fmt(TL.days_since_last_fire,0)+'d)':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">Hindenburg Omen</span><span class="v" style="color:'+(HL?(HL.status==='CONFIRMED'?'#E05252':(HL.status==='UNCONFIRMED'?'#E8B33D':'#34A853')):'#9AA0A6')+'">'+(HL?esc(HL.status):'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">Dist. Days (SPY / QQQ)</span><span class="v" style="color:'+((mSpyD.active_count>=5||mQqqD.active_count>=5)?'#E05252':'var(--text)')+'">'+fmt(mSpyD.active_count,0)+' · '+fmt(mQqqD.active_count,0)+' (25d)</span></div>' +
      '<div class="sig-row"><span class="k">QQQE · RSP vs 99d Hi</span><span class="v">'+(PL&&PL.qqq?fmt(PL.qqq.pct_below_99d_high,1)+'%':'—')+' · '+(PL&&PL.rsp?fmt(PL.rsp.pct_below_99d_high,1)+'%':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">Extreme High Bands</span><span class="v" style="color:'+(darkRed?'#E05252':'var(--muted)')+'">'+darkRed+' of 30</span></div>' +
    '</div>' +

    '<div class="cockpit-col"><div class="ctitle"><span>Bottom &amp; Thrusts</span><span>Vol · Breadth</span></div>' +
      '<div class="sig-row"><span class="k">VIX Signal</span><span class="v" style="color:'+(VL&&VL.signal.triggered?'#34A853':'var(--muted)')+'">'+(VL?(VL.signal.triggered?'TRIGGERED':'OFF')+' ('+vMet+'/3)':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">$BPNYA · ESBD</span><span class="v">'+(BL?esc(BL.state).toUpperCase():'—')+' · '+(EL?fmt(EL.value,1)+'%':'—')+'</span></div>' +
      '<div class="sig-row"><span class="k">ZBT EMA(10)</span><span class="v">'+fmt(mZbt.ema10_pct,1)+'%'+(mZbt.armed?' (ARMED)':'')+'</span></div>' +
      '<div class="sig-row"><span class="k">90% Up / Dn Vol (20d)</span><span class="v">'+(mV90.up_90_last_20d||0)+' Up · '+(mV90.down_90_last_20d||0)+' Dn</span></div>' +
      '<div class="sig-row"><span class="k">NYSE NL · RSMA42</span><span class="v"><span style="color:'+nlwCol+'">'+(NLW?esc(NLW.status):'—')+'</span> · <span style="color:'+rsmaCol+'">'+(RSMA?esc(RSMA.status):'—')+'</span></span></div>' +
      '<div class="sig-row"><span class="k">Extreme Low Bands</span><span class="v" style="color:'+(darkGrn?'#34A853':'var(--muted)')+'">'+darkGrn+' of 30</span></div>' +
    '</div>' +

    '<div class="cockpit-col"><div class="ctitle"><span>Macro &amp; Credit</span><span><a href="#" onclick="window.__switchTab(\'macro-regime\');return false">Open →</a></span></div>' +
      '<div class="sig-row"><span class="k">HY OAS · HYG/IEF 50d</span><span class="v" style="color:'+oasCol+'">'+fmt(mOas.bps,0)+' bp · '+fmtS(mHyg.pct_vs_50d_ma,1,'%')+'</span></div>' +
      '<div class="sig-row"><span class="k">3M–10Y · 10Y 20d Vel</span><span class="v" style="color:'+ycCol+'">'+(YL?fmt(YL.spread,2)+'pp':'—')+' · '+fmtS(tnxVel,0,'bp')+'</span></div>' +
      '<div class="sig-row"><span class="k">HV20 · 1% Days (20d)</span><span class="v">'+fmt(mVol.hv20,1)+'% · '+fmt(mVol.one_pct_days_20d,0)+'d</span></div>' +
      '<div class="sig-row"><span class="k">Corr(SPY, TLT) 60d</span><span class="v">'+fmtS((mVol.spy_tlt_corr||{}).value,2)+'</span></div>' +
      '<div class="sig-row"><span class="k">Fed Net Liq · DXY</span><span class="v">$'+fmt((mLiq.fed_liquidity||{}).net_bn,0)+'B · '+fmt((mLiq.dxy||{}).value,1)+'</span></div>' +
      '<div class="sig-row"><span class="k">ΔAR (15d/1y) · ASVR 21d</span><span class="v"><span style="color:'+(mAr.triggered?'#E05252':'var(--text)')+'">'+fmtS(mAr.delta_ar,2,'σ')+'</span> · <span style="color:'+(mSv.triggered?'#E05252':(isNum(mSv.asvr_21d)&&mSv.asvr_21d>0.35?'#34A853':'var(--text)'))+'">'+fmtS(mSv.asvr_21d,2)+'</span></span></div>' +
    '</div>';

  // Sentiment cards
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

  // McClellan
  var MCC = DATA.mcc || null;
  if(MCC && MCC.latest && isNum(MCC.latest.dvol_pct)){
    el('mcc-cards').innerHTML =
      '<div class="card"><div class="name">DVOL% (NYSE)</div><div class="val">'+fmt(ML.dvol_pct,2)+'%</div><div class="detail">Up '+fmt(ML.up_volume,0)+' · Down '+fmt(ML.down_volume,0)+' (000s)</div><div class="lastd">'+esc(ML.date)+'</div></div>' +
      '<div class="card"><div class="name">McC OSC</div><div class="val '+(ML.mcc_osc>=0?'up':'down')+'">'+fmt(ML.mcc_osc,2)+'</div><div class="lastd">as published</div></div>' +
      '<div class="card"><div class="name">PRIOR McC OSC</div><div class="val">'+fmt(ML.prior_mcc_osc,2)+'</div><div class="lastd">prior session</div></div>' +
      '<div class="card"><div class="name">McC OSC Change</div><div class="val '+(ML.change>=0?'up':'down')+'">'+fmtS(ML.change,2)+'</div><div class="lastd">today minus prior</div></div>';
    el('mcc-summ-cards').innerHTML =
      '<div class="card"><div class="name">SUMM Index</div><div class="val '+(ML.summ>=0?'up':'down')+'">'+fmt(ML.summ,2)+'</div><div class="lastd">running sum · '+esc(ML.date)+'</div></div>' +
      '<div class="card"><div class="name">PRIOR SUMM</div><div class="val">'+fmt(ML.prior_summ,2)+'</div><div class="lastd">prior session</div></div>' +
      '<div class="card"><div class="name">SUMM Change</div><div class="val '+(ML.summ_change>=0?'up':'down')+'">'+fmtS(ML.summ_change,2)+'</div><div class="lastd">equals today\'s McC OSC</div></div>';
    renderMccChart();
  }
  el('mcc-spy-ov').addEventListener('change', renderMccChart);

  // $NAHL
  if(nahlInfo){
    var nx = nahlDates.slice(), nClose = nx.map(function(d){ return nahlInfo.hist[d]; });
    var nLay = plotLayout('$NAHL Close vs 9-Day WMA', 'NH − NL', 330);
    addThreshold(nLay, 0, 'Zero Line', 'rgba(148,163,184,0.4)', 'y', 'dot');
    (NAHL.extremes||[]).forEach(function(e){
      addThreshold(nLay, e.value, e.label+' '+fmt(e.value,0), '#EF4444', 'y', 'dash');
    });
    draw('nahl-chart', [
      {x:nx, y:nClose, mode:'lines+markers', name:'$NAHL Close', line:{color:'#3B82F6', width:1.9}, marker:{size:5}},
      {x:nx, y:nahlWMA, mode:'lines', name:'9-Day WMA', line:{color:'#F59E0B', width:1.75}}
    ], nLay);
    el('nahl-history').innerHTML = tableHTML([{t:'Date'},{t:'Close',c:'num'},{t:'WMA 9',c:'num'},{t:'Gap',c:'num'},{t:'Signal'}],
      nahlDates.slice().reverse().map(function(d, ri){
        var i = nahlDates.length-1-ri, c = nahlInfo.hist[d], w = nahlWMA[i];
        var sig = !isNum(w)?'building ('+(i+1)+'/9)':(c>w?'BULLISH':'BEARISH');
        var col = !isNum(w)?'#E8B33D':(c>w?'#34A853':'#E05252');
        return '<tr><td class="date">'+esc(d)+'</td><td class="num">'+fmt(c,0)+'</td><td class="num">'+(isNum(w)?fmt(w,2):'—')+'</td>' +
          '<td class="num">'+(isNum(w)?fmtS(c-w,2):'—')+'</td><td>'+pill(sig,col)+'</td></tr>';
      }).join(''));
    el('nahl-extremes').innerHTML = tableHTML([{t:'Saved Bottom'},{t:'Value',c:'num'},{t:'Distance',c:'num'},{t:''}],
      nahlInfo.dists.map(function(d){
        var isN = nahlInfo.nearest && d.label===nahlInfo.nearest.label;
        return '<tr><td>'+esc(d.label)+'</td><td class="num">'+fmt(d.value,0)+'</td><td class="num">'+(d.dist>=0?fmt(d.dist,0)+' above':fmt(-d.dist,0)+' below')+'</td><td>'+(isN?pill('nearest','#E8B33D'):'')+'</td></tr>';
      }).join(''));
  }

  // VIX
  if(VL && isNum(VL.close)){
    var VR = VL.ranks||{}, VT = VL.top_pct||{};
    function vcell(name, val, rk, tp, sub){
      return '<div class="card"><div class="name">'+esc(name)+'</div><div class="val">'+val+'</div>' +
        '<div class="detail">rank '+fmt(rk,0)+' · top '+fmt(tp,1)+'%</div>'+(sub?'<div class="lastd">'+esc(sub)+'</div>':'')+'</div>';
    }
    el('vix-cards').innerHTML =
      vcell('VIX Close', fmt(VL.close,2), VR.vix_close, VT.vix_close, VL.date) +
      vcell('10d SMA', fmt(VL.sma10,2), VR.sma10, VT.sma10, '10d simple mean') +
      vcell('% vs 10d SMA', fmtS(VL.pct_vs_sma,1,'%'), VR.pct_vs_sma, VT.pct_vs_sma, '≥ +10% to arm') +
      vcell('% vs 21d Low', fmtS(VL.pct_vs_21d_low,1,'%'), VR.pct_vs_21d_low, VT.pct_vs_21d_low, 'lowest close / 21d') +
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
    var vs = seriesFrom(DATA.history||{}, 'vix_close');
    var sma10 = vs.y.map(function(_,i){ if(i<9) return null; var s=0; for(var k=0;k<10;k++) s+=vs.y[i-k]; return s/10; });
    var band10 = sma10.map(function(v){ return isNum(v)?v*1.1:null; });
    draw('vix-chart', [
      {x:vs.x, y:vs.y, mode:'lines', name:'^VIX Close', line:{color:'#EF4444', width:1.85}},
      {x:vs.x, y:sma10, mode:'lines', name:'10d SMA', line:{color:'#3B82F6', width:1.6}},
      {x:vs.x, y:band10, mode:'lines', name:'SMA +10% Band', line:{color:'#F59E0B', dash:'dash', width:1.3}}
    ], plotLayout('^VIX Close vs 10-Day SMA & +10% Capitulation Band', 'VIX', 330));
  }

  // $BPNYA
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
      var bpl = plotLayout('$BPNYA Stored Closes (Arming Zone < 31)', '%', 290);
      addThreshold(bpl, 31, 'Arm < 31', '#F59E0B', 'y', 'dash');
      if(isNum(BL.trigger)) addThreshold(bpl, BL.trigger, 'Trigger '+fmt(BL.trigger,2), '#10B981', 'y', 'dot');
      draw('bpnya-chart', [{x:bp.x, y:bp.y, mode:'lines+markers', name:'$BPNYA', line:{color:'#3B82F6', width:1.9}, marker:{size:5}}], bpl);
    } else { el('bpnya-chart').style.display='none'; }
  }

  // BCC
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

  // Top Gauge + Participation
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
        return '<tr><td><b>'+name+'</b></td><td class="num">'+fmt(leg.value,4)+'</td><td class="num">'+b+'</td><td class="num">'+fmtS(leg.pct_vs_50d_ma,2,'%')+'</td></tr>';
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

  // Hindenburg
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
      '<div class="card"><div class="name">Spread (3M − 10Y)</div><div class="val" style="color:'+ycCol+'">'+fmtS(YL.spread,2,'pp')+'</div></div>' +
      '<div class="card"><div class="name">Deepest (24m)</div><div class="val">'+fmtS(YL.max_spread_in_window,3,'pp')+'</div></div>';
    var ycr = DATA.yield_curve.recent||[];
    if(ycr.length){
      var yl = plotLayout('3M–10Y Spread — Trailing 10 Years', 'pp', 320);
      addThreshold(yl, 0, 'Inversion > 0', '#EF4444', 'y', 'dash');
      draw('yc-chart', [{x:ycr.map(function(r){return r.date;}), y:ycr.map(function(r){return r.spread;}), mode:'lines', name:'3M − 10Y (pp)', line:{color:'#3B82F6', width:1.75}, fill:'tozeroy', fillcolor:'rgba(59,130,246,.08)'}], yl);
    }
    el('yc-episodes').innerHTML = tableHTML([{t:'Start'},{t:'End'},{t:'Span (days)',c:'num'},{t:'Inverted Days',c:'num'},{t:'Max Spread',c:'num'},{t:'Peak Date'}],
      (DATA.yield_curve.episodes||[]).slice().reverse().map(function(e){
        return '<tr><td class="date">'+esc(e.start)+'</td><td class="date">'+esc(e.end)+'</td><td class="num">'+fmt(e.span_days,0)+'</td><td class="num">'+fmt(e.inverted_days,0)+'</td><td class="num">+'+fmt(e.max_spread,2)+'pp</td><td class="date">'+esc(e.max_spread_date)+'</td></tr>';
      }).join(''));
  }

  // ESBD
  if(EL && isNum(EL.value)){
    var S = (DATA.esbd||{}).statistical||{};
    el('esbd-overview').innerHTML =
      '<div class="card"><div class="name">ESBD ('+esc(EL.date)+')</div><div class="val">'+fmt(EL.value,2)+'%</div><div class="detail">'+fmt(EL.highs,0)+' highs − '+fmt(EL.lows,0)+' lows ÷ '+fmt(EL.issues,0)+' issues</div></div>' +
      '<div class="card"><div class="name">Fixed Signal</div><div class="val" style="font-size:19px">'+esc(EL.fixed)+'</div><div class="lastd">Minor &lt; −16.67% · Major &lt; −33.33%</div></div>' +
      '<div class="card"><div class="name">Statistical Signal</div><div class="val" style="font-size:19px">'+esc(EL.statistical)+'</div><div class="lastd">'+(S.building_history?S.n+' of 30 days stored':'mean '+fmt(S.mean,2)+'% · SD '+fmt(S.sd,2))+'</div></div>';
  }

  // Absolute Momentum (SPY 252d vs ^IRX)
  if(ABSM && !ABSM.building_history && isNum(ABSM.ret_252d_pct)){
    var alc = ABSM.last_cross ? ('last cross '+esc(ABSM.last_cross.date)+' ('+esc(ABSM.last_cross.from_state)+' → '+esc(ABSM.last_cross.to_state)+')') : 'no cross in the scored window';
    el('absm-hero').innerHTML = '<div class="hero"><div class="hstate" style="color:'+absmCol+';font-size:32px">'+esc(ABSM.signal)+'</div>' +
      '<div><div class="hinterp">'+esc(ABSM.headline)+'</div>' +
      '<div class="hsub">Absolute Momentum (SPY) as of '+esc(ABSM.date)+' · '+alc+'</div>' +
      '<div class="hbits">SPY 252d <b>'+fmtS(ABSM.ret_252d_pct,2,'%')+'</b> · ^IRX <b>'+fmt(ABSM.irx_pct,2)+'%</b> · Spread <b>'+fmtS(ABSM.spread_pp,2,'pp')+'</b> · SPY <b>$'+fmt(ABSM.spy_close,2)+'</b> · Scored days <b>'+fmt(ABSM.scored_days,0)+'</b> (LONG '+fmt(ABSM.long_days,0)+' / CASH '+fmt(ABSM.cash_days,0)+')</div></div></div>';
    var ah = ABSM.history || [];
    if(ah.length){
      var abLay = plotLayout('Absolute Momentum (SPY) — 252-Trading-Day Return vs ^IRX T-Bill Rate', '%', 330);
      addThreshold(abLay, 0, '0%', 'rgba(148,163,184,0.45)', 'y', 'dot');
      draw('absm-chart', [
        {x:ah.map(function(r){return r.date;}), y:ah.map(function(r){return r.ret_252d_pct;}), mode:'lines', name:'SPY 252d Return (%)', line:{color:'#3B82F6', width:2}},
        {x:ah.map(function(r){return r.date;}), y:ah.map(function(r){return r.irx_pct;}), mode:'lines', name:'^IRX T-Bill (%)', line:{color:'#F59E0B', dash:'dash', width:1.75}}
      ], abLay);
    }
    var acx = ABSM.crosses || [];
    el('absm-crosses').innerHTML = tableHTML([{t:'Date'},{t:'From'},{t:'To'},{t:'SPY Close',c:'num'},{t:'SPY 252d %',c:'num'},{t:'^IRX %',c:'num'},{t:'Spread',c:'num'}],
      acx.length ? acx.slice().reverse().map(function(r){
        return '<tr><td class="date">'+esc(r.date)+'</td><td>'+esc(r.from_state)+'</td><td>'+pill(r.to_state, r.to_state==='LONG SPY'?'#34A853':'#E05252')+'</td>' +
          '<td class="num">$'+fmt(r.spy_close,2)+'</td><td class="num">'+fmtS(r.ret_252d_pct,2,'%')+'</td><td class="num">'+fmt(r.irx_pct,2)+'%</td><td class="num">'+fmtS(r.spread_pp,2,'pp')+'</td></tr>';
      }).join('') : '<tr><td colspan="7">No LONG SPY ↔ CASH crosses in the scored window.</td></tr>');
  } else {
    el('absm-hero').innerHTML = '<div class="card">No reading — waiting for 252 prior SPY closes and ^IRX.</div>';
  }

  // Bottom Signals — NYSE New Lows (left) & Nasdaq RSMA42 ^IXIC (right), side by side & NEVER combined
  if(NLW && isNum(NLW.pct)){
    var nlwSub = NLW.last_washout_date ? ('Last washout '+esc(NLW.last_washout_date)+' · Days since '+fmt(NLW.days_since_washout,0)) : 'No washout in stored history';
    el('bs-nyse-hero').innerHTML = '<div class="hero" style="flex-direction:column;align-items:flex-start;gap:6px;min-height:132px">' +
      '<div style="display:flex;align-items:center;gap:12px"><div class="hstate" style="color:'+nlwCol+';font-size:32px">'+esc(NLW.status)+'</div><div class="hinterp">'+esc(NLW.headline)+'</div></div>' +
      '<div class="hsub">NYSE New Lows as of '+esc(NLW.date)+'</div>' +
      '<div class="hbits">New lows <b>'+fmt(NLW.pct,2)+'%</b> of issues · Washout line <b>'+fmt(NLW.threshold_pct,0)+'%</b> · '+nlwSub+'</div></div>';
    var nh = NLW.history || [];
    if(nh.length){
      var nlLay = plotLayout('NYSE 52-Week New Lows (% of WSJ Issues Traded)', '%', 300);
      addThreshold(nlLay, 20, 'Washout 20% (Bottom Warning)', '#EF4444', 'y', 'dash');
      draw('bs-nyse-chart', [{
        x:nh.map(function(r){return r.date;}), y:nh.map(function(r){return r.pct;}), type:'bar', name:'NYSE New Lows %',
        marker:{color:nh.map(function(r){return r.washout?'#EF4444':SLATE_BAR;})}
      }], nlLay);
    }
  } else {
    el('bs-nyse-hero').innerHTML = '<div class="card"><b>NYSE New Lows</b> — No reading — no WSJ Market Diary rows stored yet.</div>';
  }

  if(RSMA && !RSMA.building_history && isNum(RSMA.rsma42)){
    var rlc = RSMA.last_cross ? ('last cross '+esc(RSMA.last_cross.date)+' ('+esc(RSMA.last_cross.from_state)+' → '+esc(RSMA.last_cross.to_state)+')') : 'no cross in the scored window';
    el('bs-rsma-hero').innerHTML = '<div class="hero" style="flex-direction:column;align-items:flex-start;gap:6px;min-height:132px">' +
      '<div style="display:flex;align-items:center;gap:12px"><div class="hstate" style="color:'+rsmaCol+';font-size:32px">'+esc(RSMA.status)+'</div><div class="hinterp">'+esc(RSMA.headline)+'</div></div>' +
      '<div class="hsub">Nasdaq RSMA42 (^IXIC) as of '+esc(RSMA.date)+' · '+rlc+'</div>' +
      '<div class="hbits">RSMA42 <b>'+fmt(RSMA.rsma42,4)+'</b> · Sell line <b>'+fmt(RSMA.sell_line,2)+'</b> · ^IXIC close <b>'+fmt(RSMA.close,2)+'</b> · Scored days <b>'+fmt(RSMA.scored_days,0)+'</b></div></div>';
    var rh = RSMA.history || [];
    if(rh.length){
      var rLay = plotLayout('Nasdaq Composite (^IXIC) RSMA42', 'Ratio', 300);
      addThreshold(rLay, 0.90, 'Risk-Off Sell 0.90', '#EF4444', 'y', 'dash');
      addThreshold(rLay, 1.00, '1.00 Parity', 'rgba(148,163,184,0.45)', 'y', 'dot');
      draw('bs-rsma-chart', [{
        x:rh.map(function(r){return r.date;}), y:rh.map(function(r){return r.rsma42;}), mode:'lines', name:'RSMA42 (^IXIC)',
        line:{color:'#10B981', width:1.9}
      }], rLay);
    }
  } else {
    el('bs-rsma-hero').innerHTML = '<div class="card"><b>Nasdaq RSMA42 (^IXIC)</b> — No reading — waiting for 252 ^IXIC closes.</div>';
  }

  // Gold vs Equities Rotation (SPY / GLD — 20-Month SMA)
  if(GEQ && !GEQ.building_history && isNum(GEQ.ratio)){
    var gsw = GEQ.last_switch ? ('last switch '+esc(GEQ.last_switch.date)+' ('+esc(GEQ.last_switch.from_state)+' → '+esc(GEQ.last_switch.to_state)+')') : 'no switch in scored window';
    var gpf = GEQ.perf || {};
    var glive = 'Live preview ('+esc(GEQ.live_date)+'): SPY/GLD '+fmt(GEQ.live_ratio,4)+' vs proj 20M SMA '+fmt(GEQ.live_proj_sma20,4)+' ('+fmtS(GEQ.live_pct_vs_sma20,2,'%')+') · '+(GEQ.flip_pending?'<b style="color:#E8B33D">FLIP PENDING → '+esc(GEQ.live_signal)+'</b>':'on track to HOLD '+esc(GEQ.signal));
    el('gld-eq-hero').innerHTML = '<div class="hero"><div class="hstate" style="color:'+geqCol+';font-size:32px">'+esc(GEQ.signal)+'</div>' +
      '<div><div class="hinterp">'+esc(GEQ.headline)+'</div>' +
      '<div class="hsub">Active signal locked on month-end '+esc(GEQ.month_end_date)+' · '+gsw+' · '+fmt(GEQ.scored_months,0)+' scored months ('+fmt(GEQ.spy_months,0)+' SPY / '+fmt(GEQ.gld_months,0)+' GLD)</div>' +
      '<div class="hbits">Month-end SPY/GLD <b>'+fmt(GEQ.ratio,4)+'</b> · 20M SMA <b>'+fmt(GEQ.sma20,4)+'</b> ('+fmtS(GEQ.pct_vs_sma20,2,'%')+') · Backtest: Rotation <b>'+fmtS(gpf.strategy_pct,1,'%')+'</b> vs SPY '+fmtS(gpf.spy_pct,1,'%')+' vs GLD '+fmtS(gpf.gld_pct,1,'%')+'</div>' +
      '<div class="hsub" style="margin-top:4px">'+glive+'</div></div></div>';
    var gh = GEQ.history || [];
    if(gh.length){
      draw('gld-eq-ratio-chart', [
        {x:gh.map(function(r){return r.date;}), y:gh.map(function(r){return r.ratio;}), mode:'lines+markers', name:'SPY / GLD', line:{color:'#3B82F6', width:1.9}, marker:{size:3.5}},
        {x:gh.map(function(r){return r.date;}), y:gh.map(function(r){return r.sma20;}), mode:'lines', name:'20-Month SMA', line:{color:'#F59E0B', dash:'dash', width:1.75}}
      ], plotLayout('SPY / GLD Month-End Ratio vs 20-Month SMA', 'SPY ÷ GLD', 330));
      var eqLay = plotLayout('SPY / GLD Rotation Equity Curve vs Buy & Hold', 'Index = 100', 330);
      addThreshold(eqLay, 100, 'Start 100', 'rgba(148,163,184,0.35)', 'y', 'dot');
      draw('gld-eq-equity-chart', [
        {x:gh.map(function(r){return r.date;}), y:gh.map(function(r){return r.strategy_idx;}), mode:'lines', name:'Rotation', line:{color:'#10B981', width:2.1}},
        {x:gh.map(function(r){return r.date;}), y:gh.map(function(r){return r.spy_idx;}), mode:'lines', name:'Buy & Hold SPY', line:{color:'#3B82F6', dash:'dash', width:1.5}},
        {x:gh.map(function(r){return r.date;}), y:gh.map(function(r){return r.gld_idx;}), mode:'lines', name:'Buy & Hold GLD', line:{color:'#F59E0B', dash:'dot', width:1.5}}
      ], eqLay);
    }
    var gsws = GEQ.switches || [];
    el('gld-eq-switches').innerHTML = tableHTML([{t:'Month-End'},{t:'From'},{t:'To'},{t:'SPY/GLD',c:'num'},{t:'20M SMA',c:'num'},{t:'% vs 20M',c:'num'}],
      gsws.length ? gsws.slice().reverse().map(function(r){
        return '<tr><td class="date">'+esc(r.date)+'</td><td>'+esc(r.from_state)+'</td><td>'+pill(r.to_state, r.to_state==='LONG SPY'?'#34A853':'#E8B33D')+'</td>' +
          '<td class="num">'+fmt(r.ratio,4)+'</td><td class="num">'+fmt(r.sma20,4)+'</td><td class="num">'+fmtS(r.pct_vs_sma20,2,'%')+'</td></tr>';
      }).join('') : '<tr><td colspan="6">No switches in scored window.</td></tr>');
  } else {
    el('gld-eq-hero').innerHTML = '<div class="card"><b>Gold vs. Equities Rotation</b> — No reading — waiting for 20 completed months of SPY &amp; GLD.</div>';
  }

  // Signal Bands table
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

  el('ma-glance').innerHTML = ['QQQ','SPY','IWM'].map(function(t){
    var m = DATA.ma[t], ds = Object.keys(m.series).sort(), cl = m.series[ds[ds.length-1]].close;
    var rows = m.status.map(function(s){
      var up = s.vs_price === 'above';
      return '<div class="sig-row"><span class="k">'+esc(s.average)+'</span><span class="v '+(up?'up':'down')+'">'+fmt(s.value,2)+' ('+fmtS(s.distance_pct,1,'%')+')</span></div>';
    }).join('');
    return '<div class="card"><div class="name">'+t+' — Close '+fmt(cl,2)+'</div><div style="margin-top:6px">'+rows+'</div></div>';
  }).join('');

  document.querySelectorAll('#overview .card.click').forEach(function(c){
    c.addEventListener('click', function(){ inspectIndicator(c.getAttribute('data-inspect')); });
  });

  // Synchronized 3-Panel Regime Terminal (48% SPY / 24% Sub-panel / 22% Vol)
  var termDays = 365;
  function renderRegimeTerminal(){
    var spySer = (DATA.ma.SPY||{}).series || {};
    var allDates = Object.keys(spySer).sort();
    if(!allDates.length) return;
    var maxD = new Date(allDates[allDates.length-1]+'T12:00:00');
    var cutStr = termDays >= 9000 ? allDates[0] : new Date(maxD.getTime() - termDays*86400000).toISOString().slice(0,10);
    var vDates = allDates.filter(function(d){ return d >= cutStr; });
    if(!vDates.length) vDates = allDates;

    var spyClose = vDates.map(function(d){ return spySer[d].close; });
    var spySma50 = vDates.map(function(d){ return spySer[d].sma50; });
    var traces = [
      {x:vDates, y:spyClose, mode:'lines', name:'SPY', xaxis:'x', yaxis:'y', line:{color:'#F1F5F9', width:2}},
      {x:vDates, y:spySma50, mode:'lines', name:'SPY 50d SMA', xaxis:'x', yaxis:'y', line:{color:'#3B82F6', dash:'dot', width:1.4}}
    ];

    // Overlay Risk-Off markers (Top Gauge fires + Active SPY Distribution Days)
    var tgFires = ((DATA.top||{}).spy||{}).history || [];
    var tgX=[], tgY=[];
    tgFires.forEach(function(r){ if(r.date >= cutStr && spySer[r.date]){ tgX.push(r.date); tgY.push(spySer[r.date].close); } });
    if(tgX.length){
      traces.push({x:tgX, y:tgY, mode:'markers', name:'Top Gauge (Risk-Off)', xaxis:'x', yaxis:'y',
        marker:{symbol:'triangle-down', size:8, color:'#EF4444', line:{color:'#080B11', width:1}}});
    }
    var distDays = (((MACRO.thrusts||{}).distribution||{}).SPY||{}).active_days || [];
    var dX=[], dY=[];
    distDays.forEach(function(r){ if(r.date >= cutStr && spySer[r.date]){ dX.push(r.date); dY.push(spySer[r.date].close); } });
    if(dX.length){
      traces.push({x:dX, y:dY, mode:'markers', name:'Dist. Day', xaxis:'x', yaxis:'y',
        marker:{symbol:'circle', size:6.5, color:'#F59E0B', line:{color:'#080B11', width:1}}});
    }

    // Middle Panel (24%): user-selected regime gauge
    var midKey = el('term-mid-sel').value;
    var midTitle = 'HYG/IEF';
    var lay = plotLayout('SPY Price & Regime Sub-Panels (Synchronized Crosshair)', 'SPY', 540);
    lay.margin = {l:18, r:64, t:54, b:30};
    lay.grid = {rows:3, columns:1, subplots:[['xy'],['xy2'],['xy3']], roworder:'top to bottom'};
    lay.xaxis = {
      anchor:'y3', gridcolor:GRID_COLOR, zeroline:false, showline:false,
      tickfont:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'},
      showspikes:true, spikemode:'across', spikesnap:'cursor', spikecolor:SPIKE_COLOR, spikethickness:1, spikedash:'dot'
    };
    lay.yaxis = {
      domain:[0.52, 1.00], side:'right', gridcolor:GRID_COLOR, zeroline:false, showline:false,
      title:{text:'SPY $', font:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}, standoff:6},
      tickfont:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}
    };
    lay.yaxis2 = {
      domain:[0.26, 0.47], side:'right', gridcolor:GRID_COLOR, zeroline:false, showline:false,
      title:{text:midTitle, font:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}, standoff:6},
      tickfont:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}
    };
    lay.yaxis3 = {
      domain:[0.00, 0.21], side:'right', gridcolor:GRID_COLOR, zeroline:false, showline:false,
      title:{text:'Vol %', font:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}, standoff:6},
      tickfont:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}
    };

    if(midKey === 'hyg'){
      var hh = (((MACRO.credit||{}).hyg_ief)||{}).history || [];
      var hf = hh.filter(function(r){ return r.date >= cutStr; });
      if(hf.length){
        traces.push({x:hf.map(function(r){return r.date;}), y:hf.map(function(r){return r.value;}), mode:'lines', name:'HYG/IEF', xaxis:'x', yaxis:'y2', line:{color:'#10B981', width:1.75}});
        traces.push({x:hf.map(function(r){return r.date;}), y:hf.map(function(r){return r.ma50;}), mode:'lines', name:'HYG/IEF 50d', xaxis:'x', yaxis:'y2', line:{color:'#F59E0B', dash:'dash', width:1.3}});
      }
      lay.yaxis2.title.text = 'HYG/IEF';
    } else if(midKey === 'asvr'){
      var svh = (((MACRO.quant_fragility||{}).semivariance)||{}).history || [];
      var sf = svh.filter(function(r){ return r.date >= cutStr; });
      if(sf.length){
        traces.push({x:sf.map(function(r){return r.date;}), y:sf.map(function(r){return r.asvr_21d;}), type:'bar', name:'ASVR 21d', xaxis:'x', yaxis:'y2',
          marker:{color:sf.map(function(r){ return r.asvr_21d < -0.35 ? '#EF4444' : (r.asvr_21d > 0.35 ? '#10B981' : SLATE_BAR); })}});
        addThreshold(lay, -0.35, 'Bad Vol −0.35', '#EF4444', 'y2', 'dash');
      }
      lay.yaxis2.title.text = 'ASVR';
    } else if(midKey === 'dar'){
      var arh = (((MACRO.quant_fragility||{}).absorption_ratio)||{}).history || [];
      var af = arh.filter(function(r){ return r.date >= cutStr; });
      if(af.length){
        traces.push({x:af.map(function(r){return r.date;}), y:af.map(function(r){return r.delta_ar;}), mode:'lines', name:'Sector ΔAR (σ)', xaxis:'x', yaxis:'y2', line:{color:'#A78BFA', width:1.8}});
        addThreshold(lay, 1.0, 'Fragile +1.0σ', '#EF4444', 'y2', 'dash');
      }
      lay.yaxis2.title.text = 'ΔAR (σ)';
    } else {
      var tS = seriesFrom(DATA.history||{}, 't2108');
      var tx=[], ty=[];
      tS.x.forEach(function(d,i){ if(d >= cutStr){ tx.push(d); ty.push(tS.y[i]); } });
      traces.push({x:tx, y:ty, mode:'lines', name:'T2108 %', xaxis:'x', yaxis:'y2', line:{color:'#3B82F6', width:1.75}});
      addThreshold(lay, 20, 'Bottom 20%', '#10B981', 'y2', 'dash');
      addThreshold(lay, 80, 'Overbought 80%', '#EF4444', 'y2', 'dash');
      lay.yaxis2.title.text = 'T2108 %';
    }

    // Bottom Panel (22%): ^VIX vs SPY HV20 (ONLY panel with date labels via shared anchor y3)
    var vh = ((MACRO.vol_regime||{}).history || []).filter(function(r){ return r.date >= cutStr; });
    if(vh.length){
      traces.push({x:vh.map(function(r){return r.date;}), y:vh.map(function(r){return r.vix;}), mode:'lines', name:'^VIX', xaxis:'x', yaxis:'y3', line:{color:'#EF4444', width:1.75}});
      traces.push({x:vh.map(function(r){return r.date;}), y:vh.map(function(r){return r.hv20;}), mode:'lines', name:'SPY HV20', xaxis:'x', yaxis:'y3', line:{color:'#3B82F6', width:1.6}});
      addThreshold(lay, 20, 'VIX 20', 'rgba(148,163,184,0.4)', 'y3', 'dot');
    }
    draw('regime-terminal-chart', traces, lay);
  }
  el('term-mid-sel').addEventListener('change', renderRegimeTerminal);
  document.querySelectorAll('#term-range-btns button').forEach(function(b){
    b.addEventListener('click', function(){
      termDays = parseInt(b.getAttribute('data-tr'), 10);
      document.querySelectorAll('#term-range-btns button').forEach(function(x){ x.classList.toggle('on', x===b); });
      renderRegimeTerminal();
    });
  });
  renderRegimeTerminal();
}

function renderMccChart(){
  var summH = ((DATA.mcc||{}).summ_history||[]);
  var oscS = seriesFrom(DATA.history||{}, 'mcc_osc');
  var traces = [];
  if(summH.length){
    traces.push({x:summH.map(function(r){return r.date;}), y:summH.map(function(r){return r.summ;}),
      mode:'lines', name:'McC SUMM', xaxis:'x', yaxis:'y', line:{color:'#3B82F6', width:1.9},
      fill:'tozeroy', fillcolor:'rgba(59,130,246,.08)'});
  }
  if(oscS.x.length){
    traces.push({x:oscS.x, y:oscS.y, type:'bar', name:'McC OSC', xaxis:'x', yaxis:'y2',
      marker:{color:oscS.y.map(function(v){ return v>=40?'#10B981':(v<=-40?'#EF4444':SLATE_BAR); })}});
  }
  var lay = plotLayout('McClellan Summation Index (top) & Oscillator Histogram (bottom)', 'SUMM', 440);
  lay.xaxis.anchor = 'y2';
  lay.yaxis = {domain:[0.44, 1], side:'right', title:{text:'SUMM', font:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}}, gridcolor:GRID_COLOR, zeroline:true, zerolinecolor:'rgba(239,68,68,0.4)', showline:false, tickfont:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}};
  lay.yaxis2 = {domain:[0, 0.38], side:'right', title:{text:'OSC', font:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}}, gridcolor:GRID_COLOR, zeroline:true, zerolinecolor:'rgba(148,163,184,0.3)', showline:false, tickfont:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}};
  if(el('mcc-spy-ov').checked && summH.length){
    var minD = summH[0].date;
    var spy = seriesFrom((DATA.ma.SPY||{}).series||{}, 'close');
    var sx=[], sy=[];
    spy.x.forEach(function(d,i){ if(d>=minD){ sx.push(d); sy.push(spy.y[i]); } });
    traces.push({x:sx, y:sy, mode:'lines', name:'SPY (left)', xaxis:'x', yaxis:'y3', line:{color:'rgba(241,245,249,.35)', width:1.3}});
    lay.margin.l = 56;
    lay.yaxis3 = {overlaying:'y', side:'left', showgrid:false, showline:false, title:{text:'SPY', font:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}}, tickfont:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}};
  }
  draw('mcc-chart', traces, lay);
}

/* ---------- 2. MACRO & REGIME TAB ---------- */
function renderMacroTab(){
  el('macro-asof-badge').innerHTML = 'Macro As-Of: <b>'+esc(MACRO.as_of||'No reading')+'</b>';

  // 1. Credit Stress
  var cred = MACRO.credit||{}, oas = cred.hy_oas||{}, hyg = cred.hyg_ief||{}, lqd = cred.lqd_ief||{};
  var oasCol = isNum(oas.bps)?(oas.bps<350?'#34A853':(oas.bps<600?'#E8B33D':'#E05252')):'#9AA0A6';
  el('macro-credit-cards').innerHTML =
    '<div class="card"><div class="name">US High-Yield OAS (FRED)</div><div class="val" style="color:'+oasCol+'">'+fmt(oas.bps,0)+' bps</div><div class="detail">20d: '+fmtS(oas.change_20d_bps,0,' bps')+' · 5y pct: '+fmt(oas.pct_rank_5y,0)+'%</div><div class="lastd">'+esc(oas.tier||'No reading')+' · '+esc(oas.date||'—')+'</div></div>' +
    '<div class="card"><div class="name">HYG / IEF (High-Yield Credit)</div><div class="val">'+fmt(hyg.value,4)+'</div><div class="delta '+(hyg.above_50d_ma?'up':'down')+'">'+fmtS(hyg.pct_vs_50d_ma,2,'%')+' vs 50d MA</div><div class="lastd">20d '+fmtS(hyg.pct_20d,2,'%')+' · '+esc(hyg.date||'—')+'</div></div>' +
    '<div class="card"><div class="name">LQD / IEF (IG Credit)</div><div class="val">'+fmt(lqd.value,4)+'</div><div class="delta '+(lqd.above_50d_ma?'up':'down')+'">'+fmtS(lqd.pct_vs_50d_ma,2,'%')+' vs 50d MA</div><div class="lastd">20d '+fmtS(lqd.pct_20d,2,'%')+' · '+esc(lqd.date||'—')+'</div></div>';

  if((oas.history||[]).length){
    var oh = oas.history;
    var olay = plotLayout('ICE BofA US High-Yield OAS (FRED BAMLH0A0HYM2)', 'bps', 330);
    addThreshold(olay, 350, 'Benign 350', '#10B981', 'y', 'dot');
    addThreshold(olay, 450, 'Elevated 450', '#F59E0B', 'y', 'dash');
    addThreshold(olay, 600, 'Stress 600', '#EF4444', 'y', 'dash');
    draw('macro-oas-chart', [{x:oh.map(function(r){return r.date;}), y:oh.map(function(r){return r.bps;}), mode:'lines', name:'HY OAS (bps)', line:{color:'#EF4444',width:1.85}, fill:'tozeroy', fillcolor:'rgba(239,68,68,.07)'}], olay);
  }
  if((hyg.history||[]).length){
    var hh = hyg.history;
    draw('macro-hyg-chart', [
      {x:hh.map(function(r){return r.date;}), y:hh.map(function(r){return r.value;}), mode:'lines', name:'HYG / IEF', line:{color:'#3B82F6',width:1.85}},
      {x:hh.map(function(r){return r.date;}), y:hh.map(function(r){return r.ma50;}), mode:'lines', name:'50d MA', line:{color:'#F59E0B',dash:'dash',width:1.5}}
    ], plotLayout('HYG / IEF High-Yield Credit Ratio vs 50-Day MA', 'Ratio', 330));
  }

  // 2. Cross-Asset Leadership Ratios
  var ratios = (MACRO.leadership||{}).ratios || [];
  el('macro-leadership-table').innerHTML = tableHTML(
    [{t:'Ratio',sort:true},{t:'What It Measures'},{t:'Latest',c:'num',sort:true},{t:'20d % Chg',c:'num',sort:true},{t:'% vs 50d MA',c:'num',sort:true},{t:'% vs 99d Hi',c:'num',sort:true},{t:'Trend'}],
    ratios.map(function(r){
      var ab = r.above_50d_ma;
      var tr = ab===true ? pill('▲ Above 50d MA','#34A853') : (ab===false ? pill('▼ Below 50d MA','#E05252') : pill('No reading','#9AA0A6'));
      return '<tr><td><b>'+esc(r.label)+'</b></td><td class="desc">'+esc(r.description)+'</td><td class="num">'+fmt(r.value,4)+'</td>' +
        '<td class="num '+(r.pct_20d>=0?'up':'down')+'">'+fmtS(r.pct_20d,2,'%')+'</td>' +
        '<td class="num '+(r.pct_vs_50d_ma>=0?'up':'down')+'">'+fmtS(r.pct_vs_50d_ma,2,'%')+'</td>' +
        '<td class="num">'+fmtS(r.pct_below_99d_high,2,'%')+'</td><td>'+tr+'</td></tr>';
    }).join('') || '<tr><td colspan="7">No leadership data stored.</td></tr>');
  makeSortable(el('macro-leadership-table'));

  var lTraces = [];
  ratios.forEach(function(r, i){
    var h = r.history || [];
    if(h.length >= 2 && isNum(h[0].value) && h[0].value !== 0){
      var base = h[0].value;
      lTraces.push({x:h.map(function(x){return x.date;}), y:h.map(function(x){return (x.value/base)*100;}),
        mode:'lines', name:r.label, line:{color:PALETTE[i%PALETTE.length], width:1.8}});
    }
  });
  if(lTraces.length){
    var llay = plotLayout('Cross-Asset Leadership Ratios — Trailing 1 Year (Indexed = 100)', 'Index', 370);
    addThreshold(llay, 100, 'Base 100', 'rgba(148,163,184,0.38)', 'y', 'dot');
    draw('macro-leadership-chart', lTraces, llay);
  }

  // 3. Volatility, Chop & Correlation
  var vr = MACRO.vol_regime||{}, corr = vr.spy_tlt_corr||{}, vv = vr.vvix||{}, sk = vr.skew||{};
  var chopCol = isNum(vr.one_pct_days_20d)?(vr.one_pct_days_20d<=2?'#34A853':(vr.one_pct_days_20d<=4?'#5B8DEF':(vr.one_pct_days_20d<=7?'#E8B33D':'#E05252'))):'#9AA0A6';
  el('macro-vol-cards').innerHTML =
    '<div class="card"><div class="name">SPY HV20 (Realized Vol)</div><div class="val">'+fmt(vr.hv20,1)+'%</div><div class="lastd">20d annualized · '+esc(vr.date||'—')+'</div></div>' +
    '<div class="card"><div class="name">VRP (VIX − HV20)</div><div class="val '+(vr.vrp>=0?'up':'down')+'">'+fmtS(vr.vrp,1)+'</div><div class="lastd">implied minus realized</div></div>' +
    '<div class="card"><div class="name">1% Days (20d Chop)</div><div class="val" style="color:'+chopCol+'">'+fmt(vr.one_pct_days_20d,0)+' / 20</div><div class="lastd">'+esc(vr.chop_tier||'—')+'</div></div>' +
    '<div class="card"><div class="name">^VVIX (Vol-of-Vol)</div><div class="val">'+fmt(vv.value,1)+'</div><div class="lastd">20d avg '+fmt(vv.avg_20d,1)+'</div></div>' +
    '<div class="card"><div class="name">^SKEW (Tail Risk)</div><div class="val">'+fmt(sk.value,1)+'</div><div class="lastd">20d avg '+fmt(sk.avg_20d,1)+'</div></div>' +
    '<div class="card"><div class="name">60d Corr(SPY, TLT)</div><div class="val">'+fmtS(corr.value,2)+'</div><div class="lastd">'+esc(corr.regime||'—')+'</div></div>';

  if((vr.history||[]).length){
    var vh = vr.history;
    draw('macro-hv-chart', [
      {x:vh.map(function(r){return r.date;}), y:vh.map(function(r){return r.vix;}), mode:'lines', name:'^VIX (Implied)', line:{color:'#E05252',width:1.7}},
      {x:vh.map(function(r){return r.date;}), y:vh.map(function(r){return r.hv20;}), mode:'lines', name:'SPY HV20 (Realized)', line:{color:'#5B8DEF',width:1.7}}
    ], plotLayout('Implied (^VIX) vs 20-Day Realized Vol (SPY HV20)', 'Annualized Vol %', 320));
  }
  if((corr.history||[]).length){
    var ch = corr.history;
    var clay = plotLayout('60-Day Rolling Stock–Bond Correlation (SPY vs TLT)', 'Corr', 330);
    addThreshold(clay, 0.15, 'Rate-Shock +0.15', '#EF4444', 'y', 'dash');
    addThreshold(clay, -0.15, 'Hedge −0.15', '#10B981', 'y', 'dash');
    addThreshold(clay, 0, null, 'rgba(148,163,184,0.35)', 'y', 'dot');
    draw('macro-corr-chart', [{x:ch.map(function(r){return r.date;}), y:ch.map(function(r){return r.corr;}), mode:'lines', name:'60d Corr', line:{color:'#A78BFA',width:1.85}}], clay);
  }

  // 4. Liquidity, Dollar & Rates
  var lr = MACRO.liquidity_rates||{}, fl = lr.fed_liquidity||{}, tv = lr.tnx_velocity||{}, dxy = lr.dxy||{}, mv = lr.move||{};
  el('macro-liq-cards').innerHTML =
    '<div class="card"><div class="name">Fed Net Liquidity</div><div class="val">$'+fmt(fl.net_bn,0)+'B</div><div class="detail">4w '+fmtS(fl.change_4w_bn,0,'B')+' · 13w '+fmtS(fl.change_13w_bn,0,'B')+'</div><div class="lastd">'+esc(fl.date||'—')+'</div></div>' +
    '<div class="card"><div class="name">10Y Yield 20d Velocity</div><div class="val">'+fmtS(tv.vel_20d_bps,1,' bps')+'</div><div class="detail">^TNX '+fmt(tv.yield_pct,3)+'%</div><div class="lastd">'+esc(tv.flag||'—')+'</div></div>' +
    '<div class="card"><div class="name">US Dollar Index (DXY)</div><div class="val">'+fmt(dxy.value,2)+'</div><div class="detail">20d '+fmtS(dxy.pct_20d,2,'%')+' · vs 50d '+fmtS(dxy.pct_vs_50d_ma,2,'%')+'</div><div class="lastd">'+esc(dxy.date||'—')+'</div></div>' +
    '<div class="card"><div class="name">Bond Vol (^MOVE)</div><div class="val">'+fmt(mv.value,1)+'</div><div class="detail">20d '+fmtS(mv.change_20d,1)+'</div><div class="lastd">'+esc(mv.tier||'—')+'</div></div>';
  if(isNum(fl.walcl_bn)){
    el('macro-liq-note').textContent = 'Fed Net Liquidity = WALCL ($'+fmt(fl.walcl_bn,1)+'B) − TGA ($'+fmt(fl.tga_bn,1)+'B) − ON RRP ($'+fmt(fl.rrp_bn,1)+'B) = $'+fmt(fl.net_bn,1)+'B (FRED weekly Wednesday dates).';
  }
  if((fl.history||[]).length){
    var fh = fl.history;
    draw('macro-fed-chart', [{x:fh.map(function(r){return r.date;}), y:fh.map(function(r){return r.net_bn;}), mode:'lines', name:'Fed Net Liquidity ($B)', line:{color:'#34A853',width:1.8}, fill:'tozeroy', fillcolor:'rgba(52,168,83,.08)'}], plotLayout('Fed Net Liquidity (WALCL − TGA − RRP, $ Billions)', '$ Billions', 320));
  }
  if((dxy.history||[]).length){
    var dh = dxy.history;
    draw('macro-dxy-chart', [
      {x:dh.map(function(r){return r.date;}), y:dh.map(function(r){return r.value;}), mode:'lines', name:'DXY', line:{color:'#5B8DEF',width:1.8}},
      {x:dh.map(function(r){return r.date;}), y:dh.map(function(r){return r.ma50;}), mode:'lines', name:'50d MA', line:{color:'#E8B33D',dash:'dash',width:1.4}}
    ], plotLayout('US Dollar Index (DXY) vs 50-Day MA', 'DXY', 320));
  }

  // 5. Breadth Thrusts & Distribution Days
  var th = MACRO.thrusts||{}, zbt = th.zbt||{}, v90 = th.volume_90pct||{}, dist = th.distribution||{};
  var dSpy = dist.SPY||{}, dQqq = dist.QQQ||{};
  el('macro-thrust-cards').innerHTML =
    '<div class="card"><div class="name">Zweig Breadth Thrust EMA(10)</div><div class="val">'+fmt(zbt.ema10_pct,1)+'%</div><div class="lastd">'+(zbt.triggered?'TRIGGERED!':(zbt.armed?'ARMED since '+esc(zbt.armed_since):'Not armed'))+' · '+esc(zbt.date||'—')+'</div></div>' +
    '<div class="card"><div class="name">90% Volume Days (20d)</div><div class="val" style="font-size:19px">'+(v90.up_90_last_20d||0)+' Up · '+(v90.down_90_last_20d||0)+' Dn</div><div class="lastd">Latest DVOL% '+fmt(v90.latest_dvol_pct,1)+'%</div></div>' +
    '<div class="card"><div class="name">SPY Dist. Days (25d)</div><div class="val" style="color:'+(dSpy.active_count>=5?'#E05252':(dSpy.active_count>=3?'#E8B33D':'#34A853'))+'">'+fmt(dSpy.active_count,0)+'</div><div class="lastd">'+esc(dSpy.status||'—')+'</div></div>' +
    '<div class="card"><div class="name">QQQ Dist. Days (25d)</div><div class="val" style="color:'+(dQqq.active_count>=5?'#E05252':(dQqq.active_count>=3?'#E8B33D':'#34A853'))+'">'+fmt(dQqq.active_count,0)+'</div><div class="lastd">'+esc(dQqq.status||'—')+'</div></div>';

  if((zbt.history||[]).length){
    var zh = zbt.history;
    var zlay = plotLayout('Zweig Breadth Thrust — 10-Day EMA of NYSE Adv / (Adv + Dec)', '%', 310);
    addThreshold(zlay, 61.5, 'Thrust 61.5%', '#10B981', 'y', 'dash');
    addThreshold(zlay, 40.0, 'Arm < 40%', '#F59E0B', 'y', 'dash');
    draw('macro-zbt-chart', [{x:zh.map(function(r){return r.date;}), y:zh.map(function(r){return r.ema10_pct;}), mode:'lines', name:'ZBT 10d EMA %', line:{color:'#3B82F6',width:1.85}}], zlay);
  }
  function distRows(arr){
    if(!arr || !arr.length) return '<tr><td colspan="5">No active distribution days.</td></tr>';
    return arr.map(function(r){
      return '<tr><td class="date">'+esc(r.date)+'</td><td class="num">$'+fmt(r.close,2)+'</td><td class="num down">'+fmtS(r.pct,2,'%')+'</td><td class="num">+'+fmt(r.vol_chg_pct,1)+'%</td><td class="num">'+r.sessions_ago+'d</td></tr>';
    }).join('');
  }
  el('macro-dist-spy').innerHTML = tableHTML([{t:'Date'},{t:'Close',c:'num'},{t:'Drop',c:'num'},{t:'Vol Chg',c:'num'},{t:'Age',c:'num'}], distRows(dSpy.active_days));
  el('macro-dist-qqq').innerHTML = tableHTML([{t:'Date'},{t:'Close',c:'num'},{t:'Drop',c:'num'},{t:'Vol Chg',c:'num'},{t:'Age',c:'num'}], distRows(dQqq.active_days));
  el('macro-vol90-table').innerHTML = tableHTML([{t:'Date'},{t:'Type'},{t:'DVOL%',c:'num'}],
    (v90.events||[]).slice().reverse().map(function(e){
      var col = e.type.indexOf('Up')!==-1 ? '#34A853' : '#E05252';
      return '<tr><td class="date">'+esc(e.date)+'</td><td>'+pill(e.type,col)+'</td><td class="num">'+fmt(e.dvol_pct,2)+'%</td></tr>';
    }).join('') || '<tr><td colspan="3">No 90% volume days in stored history.</td></tr>');

  // 6. Structural Trend & Drawdown
  el('macro-struct-table').innerHTML = tableHTML(
    [{t:'Ticker'},{t:'Date'},{t:'Close',c:'num'},{t:'200d SMA',c:'num'},{t:'% vs 200d SMA',c:'num'},{t:'52w High',c:'num'},{t:'52w Drawdown',c:'num'},{t:'Days Since Hi',c:'num'}],
    (MACRO.structural||[]).map(function(r){
      return '<tr><td><b>'+esc(r.ticker)+'</b></td><td class="date">'+esc(r.date||'—')+'</td><td class="num">$'+fmt(r.close,2)+'</td><td class="num">$'+fmt(r.sma200,2)+'</td>' +
        '<td class="num '+(r.pct_vs_sma200>=0?'up':'down')+'">'+fmtS(r.pct_vs_sma200,2,'%')+'</td><td class="num">$'+fmt(r.high_52w,2)+'</td>' +
        '<td class="num '+(r.dd_52w_pct>-5?'':'down')+'">'+fmtS(r.dd_52w_pct,2,'%')+'</td><td class="num">'+fmt(r.days_since_52w_high,0)+'</td></tr>';
    }).join(''));

  // 7. Upstream Quant Fragility (Sector Absorption Ratio & Asymmetric Semi-Variance Ratio)
  var qf = MACRO.quant_fragility||{}, ar = qf.absorption_ratio||{}, sv = qf.semivariance||{};
  var arCol = ar.triggered ? '#E05252' : (ar.status==='DECOUPLING' ? '#34A853' : 'var(--text)');
  var svCol = sv.triggered ? '#E05252' : (sv.status==='GOOD VOL' ? '#34A853' : 'var(--text)');
  el('macro-quant-cards').innerHTML =
    '<div class="card"><div class="name">Sector Absorption Ratio (AR)</div><div class="val">'+fmt(ar.ar_pct,1)+'%</div><div class="detail">15d avg '+fmt(ar.ar_15d_pct,1)+'% · 1y avg '+fmt(ar.ar_1y_pct,1)+'%</div><div class="lastd">'+(ar.n_sectors||0)+' sectors · PCA top '+(ar.n_eig||2)+' · '+esc(ar.date||'—')+'</div></div>' +
    '<div class="card"><div class="name">ΔAR Shift (15d vs 1y Z)</div><div class="val" style="color:'+arCol+'">'+fmtS(ar.delta_ar,2,'σ')+'</div><div class="detail">Trigger &gt; +1.0σ</div><div class="lastd">'+esc(ar.tier||'No reading')+'</div></div>' +
    '<div class="card"><div class="name">SPY ASVR (21d / 63d)</div><div class="val" style="color:'+svCol+'">'+fmtS(sv.asvr_21d,2)+'</div><div class="detail">63d '+fmtS(sv.asvr_63d,2)+' · Trigger &lt; −0.35</div><div class="lastd">'+esc(sv.tier||'No reading')+' · '+esc(sv.date||'—')+'</div></div>' +
    '<div class="card"><div class="name">Good Vol vs Bad Vol (21d)</div><div class="val" style="font-size:20px"><span class="up">'+fmt(sv.good_vol_21d,1)+'%</span> / <span class="down">'+fmt(sv.bad_vol_21d,1)+'%</span></div><div class="detail">Bad Vol share: '+fmt(sv.bad_vol_share_pct,0)+'% of variance</div><div class="lastd">annualized semi-vol (SPY)</div></div>';

  var arh = ar.history || [];
  if(arh.length){
    var arLay = plotLayout('Sector Absorption Ratio — ΔAR Shift (11 SPDR Sectors, PCA Top 2)', 'ΔAR (σ)', 330);
    addSecondaryY(arLay, 'AR %');
    addThreshold(arLay, 1.0, 'Risk-Off Fragile +1.0σ', '#EF4444', 'y', 'dash');
    addThreshold(arLay, 0, null, 'rgba(148,163,184,0.35)', 'y', 'dot');
    draw('macro-ar-chart', [
      {x:arh.map(function(r){return r.date;}), y:arh.map(function(r){return r.delta_ar;}), mode:'lines', name:'ΔAR (15d vs 1y)', line:{color:'#EF4444',width:1.9}},
      {x:arh.map(function(r){return r.date;}), y:arh.map(function(r){return r.ar_pct;}), mode:'lines', name:'AR % (left)', yaxis:'y2', line:{color:'rgba(59,130,246,.52)',width:1.4}}
    ], arLay);
  }
  var svh = sv.history || [];
  if(svh.length){
    var svLay = plotLayout('SPY Asymmetric Semi-Variance Ratio (Good Vol vs Bad Vol)', 'ASVR', 330);
    addThreshold(svLay, -0.35, 'Risk-Off Bad Vol −0.35', '#EF4444', 'y', 'dash');
    addThreshold(svLay, 0.35, 'Good Vol +0.35', '#10B981', 'y', 'dash');
    addThreshold(svLay, 0, null, 'rgba(148,163,184,0.35)', 'y', 'dot');
    draw('macro-asvr-chart', [
      {x:svh.map(function(r){return r.date;}), y:svh.map(function(r){return r.asvr_21d;}), mode:'lines', name:'ASVR 21d', line:{color:'#3B82F6',width:1.9}},
      {x:svh.map(function(r){return r.date;}), y:svh.map(function(r){return r.asvr_63d;}), mode:'lines', name:'ASVR 63d', line:{color:'#A78BFA',dash:'dash',width:1.5}}
    ], svLay);
  }
}

/* ---------- 3. BREADTH & ESBD TAB ---------- */
function renderBreadthTab(){
  var universes = Object.keys(DATA.breadth);
  var bandByCode = {}; (DATA.band_status||[]).forEach(function(b){ bandByCode[b.code]=b; });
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
    var lay = plotLayout(u+' Breadth — FD / TW / FI / TH', '%', 390);
    addThreshold(lay, 20, 'Bottom 20%', '#10B981', 'y', 'dash');
    addThreshold(lay, 80, 'Overbought 80%', '#EF4444', 'y', 'dash');
    if(el('breadth-spy-ov').checked){
      var spy = seriesFrom((DATA.ma.SPY||{}).series||{}, 'close');
      traces.push({x:spy.x, y:spy.y, mode:'lines', name:'SPY (left)', yaxis:'y2', line:{color:'rgba(241,245,249,.32)', width:1.3}});
      addSecondaryY(lay, 'SPY');
    }
    draw('breadth-chart', traces, lay);
    var bnode = el('bullish-chart');
    if(bull.length){
      bnode.style.display='';
      var s = seriesFrom(B.series, bull[0]);
      var bl = plotLayout(u+' — '+((IND[bull[0]]||{}).label||bull[0]), '%', 310);
      addThreshold(bl, 20, '20%', '#10B981', 'y', 'dash');
      addThreshold(bl, 80, '80%', '#EF4444', 'y', 'dash');
      draw('bullish-chart', [{x:s.x,y:s.y,mode:'lines',name:(IND[bull[0]]||{}).label||bull[0],line:{color:'#A78BFA',width:1.85}}], bl);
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

  var ushlS = seriesFrom(DATA.gauges, 'ushl');
  var gTraces = [{x:ushlS.x, y:ushlS.y, type:'bar', name:'$USHL', xaxis:'x', yaxis:'y',
    marker:{color:ushlS.y.map(function(v){ return v>=200?'#10B981':(v<=-200?'#EF4444':SLATE_BAR); })}}];
  ['t2108','naa200r','mmfi','spxa50r'].forEach(function(c,i){
    var s = seriesFrom(DATA.gauges, c);
    gTraces.push({x:s.x, y:s.y, mode:'lines', name:(IND[c]||{}).label||c, xaxis:'x', yaxis:'y2', line:{color:PALETTE[i%PALETTE.length], width:1.75}});
  });
  var gLay = plotLayout('$USHL Net Highs–Lows (top) & Percentage Breadth Gauges (bottom)', '$USHL', 470);
  gLay.xaxis.anchor = 'y2';
  gLay.yaxis = {domain:[0.58, 1], side:'right', title:{text:'$USHL', font:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}}, gridcolor:GRID_COLOR, zeroline:true, zerolinecolor:'rgba(148,163,184,0.3)', showline:false, tickfont:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}};
  gLay.yaxis2 = {domain:[0, 0.50], side:'right', title:{text:'% (0–100)', font:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}}, range:[0,100], gridcolor:GRID_COLOR, showline:false, tickfont:{family:'JetBrains Mono, monospace', size:10, color:'#64748B'}};
  addThreshold(gLay, 20, '20%', '#10B981', 'y2', 'dash');
  addThreshold(gLay, 80, '80%', '#EF4444', 'y2', 'dash');
  draw('gauges-chart', gTraces, gLay);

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
    var elay = plotLayout('ESBD History — Fixed Bottom Lines', 'ESBD %', 330);
    elay.yaxis.range = [-40, 10];
    addThreshold(elay, 0, '0%', 'rgba(148,163,184,0.4)', 'y', 'dot');
    addThreshold(elay, -16.67, 'Minor Bottom −16.67%', '#F59E0B', 'y', 'dash');
    addThreshold(elay, -33.33, 'Major Bottom −33.33%', '#EF4444', 'y', 'dash');
    draw('esbd-chart', [
      {x:exs, y:eys, mode:'lines+markers', name:'ESBD %', line:{color:'#3B82F6', width:1.9}, marker:{size:5}}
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

  var VIX = DATA.vix||{};
  var epDefs = [['vix_close','VIX Close',2],['sma10','10d SMA',2],['pct_vs_sma','% vs 10d SMA',1],['pct_vs_21d_low','% vs 21d Low',1],['vix3m','VIX3M',2],['ratio','VIX / VIX3M',2]];
  el('vix-episodes').innerHTML = epDefs.map(function(def){
    var rows = ((VIX.episodes||{})[def[0]]||[]).map(function(r,i){ return '<tr><td class="num">'+(i+1)+'</td><td class="date">'+esc(r[0])+'</td><td class="num">'+fmt(r[1],def[2])+'</td></tr>'; }).join('');
    return '<div><h4>'+esc(def[1])+'</h4><div class="tblwrap"><table>'+tableHTML([{t:'#',c:'num'},{t:'Date'},{t:'Value',c:'num'}], rows)+'</table></div></div>';
  }).join('');
  el('vix-triggers').innerHTML = tableHTML([{t:'Episode Start'},{t:'Last Trigger'},{t:'Trigger Days',c:'num'},{t:'Max VIX Close',c:'num'}],
    (VIX.triggers||[]).map(function(t){ return '<tr><td class="date">'+esc(t.first)+'</td><td class="date">'+esc(t.last)+'</td><td class="num">'+fmt(t.days,0)+'</td><td class="num">'+fmt(t.max_close,2)+'</td></tr>'; }).join(''));
}

/* ---------- 4. MOVING AVERAGES TAB ---------- */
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
        return '<tr><td><b>'+esc(s.average)+'</b></td><td class="num">'+fmt(s.value,2)+'</td><td class="'+(ab?'up':'down')+'">'+(ab?'▲ Price above':'▼ Price below')+'</td><td class="num">'+fmtS(s.distance_pct,2,'%')+'</td></tr>';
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

/* ---------- 5. EXTREME VALUES TAB ---------- */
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

/* ---------- 6. HISTORICAL LAB TAB ---------- */
var histDates = Object.keys(DATA.history||{}).sort();
var histCodes = Object.keys((DATA.history||{})[histDates[0]]||{}).filter(function(c){
  return ['qqq_pct','spy_pct','iwm_pct','vix_pct'].indexOf(c)===-1 && c.indexOf('tqqq_')!==0;
});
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
        var base = Math.abs(ys[0]) || 1;
        ys = ys.map(function(v){ return (v / base) * 100; });
      } else if(scale==='zscore' && ys.length > 1){
        var mean = ys.reduce(function(a,b){return a+b;},0)/ys.length;
        var sd = Math.sqrt(ys.reduce(function(a,b){return a+(b-mean)*(b-mean);},0)/(ys.length-1)) || 1;
        ys = ys.map(function(v){ return (v - mean)/sd; });
      }
      return {x:xs, y:ys, mode:'lines', name:labelOf(c), line:{color:PALETTE[i%PALETTE.length], width:1.6}};
    });
    var yLbl = scale==='idx'?'Indexed (start = 100)':(scale==='zscore'?'Z-Score (σ)':'Raw value');
    var lay = plotLayout('Historical Comparison — '+yLbl, yLbl, 440);
    if(codes.length) draw('hist-chart', traces, lay);
    else el('hist-chart').innerHTML = '<div class="chartfail">Select at least one indicator above.</div>';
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

/* ---------- 7. DATA EXPLORER TAB ---------- */
function renderExplorerTab(){
  function groupOf(c){ return (IND[c]||{}).group || 'Common'; }
  var covClean = (DATA.coverage||[]).filter(function(r){ return r.code.indexOf('tqqq_')!==0; });
  var groups = []; covClean.forEach(function(r){ var g=groupOf(r.code); if(groups.indexOf(g)===-1) groups.push(g); });
  groups.sort();
  var eg = el('exp-groups'), epick = el('exp-picker');
  eg.innerHTML = groups.map(function(g){ return '<label><input type="checkbox" value="'+esc(g)+'" checked> '+esc(g)+'</label>'; }).join('');
  function codesForGroups(){
    var gs = Array.prototype.slice.call(eg.querySelectorAll('input:checked')).map(function(i){ return i.value; });
    return covClean.filter(function(r){ return gs.indexOf(groupOf(r.code))!==-1; }).map(function(r){ return r.code; });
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
    covClean.map(function(r){ return '<tr><td>'+esc(labelOf(r.code))+'</td><td>'+esc(groupOf(r.code))+'</td><td class="date">'+esc(r.first)+'</td><td class="date">'+esc(r.last)+'</td><td class="num">'+r.count+'</td></tr>'; }).join(''));
}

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

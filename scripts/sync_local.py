"""Holy-Grail local sync pipeline for Shiny's Market Monitor.

Closes the local gap: fetches the four browser-only daily readings
(WSJ Market Diary ESBD, StockCharts $NAHL, StockCharts $BPNYA, and
mcoscillator.com McClellan OSC/SUMM/DVOL%), stores them through the
existing `store_*.py` CLIs, refreshes workbook/prices/live-sheet/VIX,
runs the full pytest suite, and — ONLY if everything passes — rebuilds
`dashboard/static_data.json` and `dashboard/index.html`.

Rules enforced:
- mcoscillator.com is tried via plain HTTP first, Playwright Chromium
  only if blocked/failed.
- Cloudflare / CAPTCHA challenges are detected explicitly, NEVER bypassed,
  logged with their exact cause, and routed to manual-paste fallback
  (or explicit NO READING under --no-prompt).
- Missing or failed reads are NEVER guessed, zero-filled, or carried
  forward from yesterday.
- Re-runs are idempotent; an atomic SQLite backup is taken before writes;
  a failed refresh or failed test aborts the rebuild.
- Content hash is computed over strict JSON minus `meta.generated`.

Usage:
    venv\\Scripts\\python.exe scripts\\sync_local.py [--no-prompt] [--headed]
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from market_monitor.sync_parsers import (  # noqa: E402
    BotChallengeError,
    ParseError,
    detect_bot_challenge,
    parse_mcoscillator,
    parse_source_date,
    parse_stockcharts_quote,
    parse_wsj_diary,
    today_et,
)

ET = ZoneInfo("America/New_York")
DEFAULT_DB = ROOT / "data" / "market_monitor.db"
LOGS_DIR = ROOT / "logs"
BACKUPS_DIR = ROOT / "data" / "backups"
LAST_REPORT = LOGS_DIR / "last_sync_report.json"

URLS = {
    "wsj": "https://www.wsj.com/market-data/stocks/marketsdiary",
    "nahl": "https://stockcharts.com/sc3/ui/?s=%24NAHL",
    "bpnya": "https://stockcharts.com/sc3/ui/?s=%24BPNYA",
    "mcc": "https://www.mcoscillator.com/market_breadth_data",
}

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


# ----------------------------------------------------------------- logging
def setup_logging(log_path: Path) -> logging.Logger:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("market_monitor.sync")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s",
                            datefmt="%Y-%m-%d %H:%M:%S")
    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


# --------------------------------------------------------- backup / helpers
def backup_database(db_path: Path, backup_dir: Path = BACKUPS_DIR,
                    keep: int = 10) -> Path | None:
    """Create an atomic SQLite snapshot before writing; keep newest `keep`."""
    if not db_path.exists():
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(ET).strftime("%Y%m%d_%H%M%S")
    dest = backup_dir / f"{db_path.stem}_{stamp}.db"
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    old = sorted(backup_dir.glob(f"{db_path.stem}_*.db"), reverse=True)
    for stale in old[keep:]:
        try:
            stale.unlink()
        except OSError:
            pass
    return dest


def content_hash_of_json(json_path: Path) -> str:
    """Strict-JSON content sha256 excluding wall-clock `meta.generated`."""
    raw = json_path.read_text(encoding="utf-8")

    def _reject(const: str):
        raise ValueError(f"non-standard JSON constant found: {const}")

    obj = json.loads(raw, parse_constant=_reject)
    if isinstance(obj, dict) and isinstance(obj.get("meta"), dict):
        obj = dict(obj)
        obj["meta"] = {k: v for k, v in obj["meta"].items() if k != "generated"}
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                           allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _existing_obs(db_path: Path, date: str, indicator: str) -> float | None:
    if not db_path.exists():
        return None
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(
            "SELECT value FROM observations WHERE date=? AND indicator=?",
            (date, indicator),
        ).fetchone()
        return None if row is None else row[0]
    except sqlite3.OperationalError:
        return None
    finally:
        conn.close()


def _latest_stored_before(db_path: Path, date: str,
                          indicator: str) -> tuple[str, float] | None:
    if not db_path.exists():
        return None
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(
            "SELECT date, value FROM observations "
            "WHERE indicator=? AND date < ? ORDER BY date DESC LIMIT 1",
            (indicator, date),
        ).fetchone()
        return None if row is None else (row[0], float(row[1]))
    except sqlite3.OperationalError:
        return None
    finally:
        conn.close()


def _run_subprocess(cmd: list[str], logger: logging.Logger,
                    label: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    logger.info("Running %s: %s", label, " ".join(cmd))
    proc = subprocess.run(
        cmd, cwd=str(ROOT), env=env, capture_output=True, text=True
    )
    if proc.stdout.strip():
        for line in proc.stdout.strip().splitlines():
            logger.info("  [%s] %s", label, line)
    if proc.stderr.strip():
        for line in proc.stderr.strip().splitlines():
            logger.warning("  [%s stderr] %s", label, line)
    return proc


# ----------------------------------------------------------- page fetchers
def fetch_plain_http(url: str, timeout: int = 20) -> tuple[str, str]:
    """Fetch URL with plain HTTP requests. Raises on non-200 or challenge."""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    r = requests.get(url, headers=headers, timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code} from {url}")
    block = detect_bot_challenge(r.text)
    if block:
        raise BotChallengeError(f"plain HTTP blocked ({block})")
    return r.text, ""


class BrowserSession:
    """Lazy Playwright Chromium context shared across browser-only fetches."""

    def __init__(self, headed: bool = False, logger: logging.Logger | None = None):
        self.headed = headed
        self.logger = logger
        self._pw = None
        self._browser = None
        self._context = None

    def _ensure(self):
        if self._context is not None:
            return
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as e:
            raise RuntimeError(
                "playwright is not installed — run `pip install playwright` "
                "and `playwright install chromium`"
            ) from e
        self._pw = sync_playwright().start()
        launch_errors = []
        # Try installed Chromium first, then system Edge/Chrome channels if available.
        for kwargs in (
            {"headless": not self.headed},
            {"headless": not self.headed, "channel": "msedge"},
            {"headless": not self.headed, "channel": "chrome"},
        ):
            try:
                self._browser = self._pw.chromium.launch(**kwargs)
                break
            except Exception as e:
                launch_errors.append(f"{kwargs}: {e}")
        if self._browser is None:
            raise RuntimeError(
                "Could not launch Chromium/Edge/Chrome via Playwright. "
                "Run `venv\\Scripts\\python.exe -m playwright install chromium`. "
                f"Details: {'; '.join(launch_errors)}"
            )
        self._context = self._browser.new_context(
            user_agent=USER_AGENT,
            viewport={"width": 1366, "height": 900},
            locale="en-US",
            timezone_id="America/New_York",
        )

    def fetch(self, url: str, wait_selector: str | None = None,
              timeout_ms: int = 30000) -> tuple[str, str, str]:
        """Return (html, visible_text, title) from Playwright Chromium."""
        self._ensure()
        page = self._context.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            if wait_selector:
                try:
                    page.wait_for_selector(wait_selector, timeout=12000)
                except Exception:
                    pass
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
            page.wait_for_timeout(1500)
            title = page.title() or ""
            html = page.content() or ""
            text = page.inner_text("body") or ""
            return html, text, title
        finally:
            page.close()

    def close(self):
        try:
            if self._context:
                self._context.close()
        finally:
            try:
                if self._browser:
                    self._browser.close()
            finally:
                if self._pw:
                    self._pw.stop()


# ------------------------------------------------------ manual fallbacks
def _ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def prompt_manual_wsj() -> dict | None:
    print("\n--- Manual fallback: WSJ Market Diary (NYSE) ---")
    print(f"Open: {URLS['wsj']}")
    print("Press Enter on Date to skip (will log explicit NO READING).")
    raw_date = _ask("  Diary date (YYYY-MM-DD): ")
    if not raw_date:
        return None
    date_str = parse_source_date(raw_date)
    highs = int(_ask("  NYSE New Highs (integer): ").replace(",", ""))
    lows = int(_ask("  NYSE New Lows (integer): ").replace(",", ""))
    issues = int(_ask("  NYSE Issues Traded (integer): ").replace(",", ""))
    return {"date": date_str, "highs": highs, "lows": lows, "issues": issues}


def prompt_manual_stockcharts(symbol: str) -> dict | None:
    key = symbol.lower().lstrip("$")
    print(f"\n--- Manual fallback: StockCharts ${symbol.upper().lstrip('$')} ---")
    print(f"Open: {URLS[key]}")
    print("Press Enter on Date to skip (will log explicit NO READING).")
    raw_date = _ask("  Quote date (YYYY-MM-DD): ")
    if not raw_date:
        return None
    date_str = parse_source_date(raw_date)
    close = float(_ask(f"  ${symbol.upper().lstrip('$')} Last/Close: ").replace(",", ""))
    return {"symbol": f"${symbol.upper().lstrip('$')}", "date": date_str, "close": close}


def prompt_manual_mcc() -> dict | None:
    print("\n--- Manual fallback: McClellan (mcoscillator.com NYSE) ---")
    print(f"Open: {URLS['mcc']}")
    print("Press Enter on Date to skip (will log explicit NO READING).")
    raw_date = _ask("  Market date (YYYY-MM-DD): ")
    if not raw_date:
        return None
    date_str = parse_source_date(raw_date)
    up_vol = float(_ask("  NYSE Advancing/Up Vol (000s): ").replace(",", ""))
    down_vol = float(_ask("  NYSE Declining/Down Vol (000s): ").replace(",", ""))
    osc = float(_ask("  McC OSC: ").replace(",", ""))
    prior_osc = float(_ask("  PRIOR McC OSC: ").replace(",", ""))
    s_raw = _ask("  SUMM Index (Enter if unavailable): ").replace(",", "")
    ps_raw = _ask("  PRIOR SUMM (Enter if unavailable): ").replace(",", "")
    return {
        "date": date_str,
        "up_volume": up_vol,
        "down_volume": down_vol,
        "osc": osc,
        "prior_osc": prior_osc,
        "summ": float(s_raw) if s_raw else None,
        "prior_summ": float(ps_raw) if ps_raw else None,
        "warnings": [],
    }


# --------------------------------------------------------- store dispatch
def store_via_cli(source_key: str, parsed: dict, db_path: Path,
                  logger: logging.Logger) -> dict:
    """Persist a verified reading through the existing scripts/store_*.py CLI."""
    py = sys.executable
    change_notes: list[str] = []

    if source_key == "wsj":
        prev = _existing_obs(db_path, parsed["date"], "nyse_new_highs")
        cmd = [
            py, str(ROOT / "scripts" / "store_diary.py"),
            "--date", parsed["date"],
            "--highs", str(parsed["highs"]),
            "--lows", str(parsed["lows"]),
            "--issues", str(parsed["issues"]),
            "--db", str(db_path),
        ]
        if prev is not None and abs(prev - parsed["highs"]) > 1e-6:
            change_notes.append(f"REVISED nyse_new_highs {prev} -> {parsed['highs']}")

    elif source_key == "nahl":
        prev = _existing_obs(db_path, parsed["date"], "nahl")
        cmd = [
            py, str(ROOT / "scripts" / "store_nahl.py"),
            "--date", parsed["date"],
            "--close", str(parsed["close"]),
            "--db", str(db_path),
        ]
        if prev is not None and abs(prev - parsed["close"]) > 1e-6:
            msg = f"REVISED $NAHL {parsed['date']}: {prev} -> {parsed['close']}"
            logger.warning(msg)
            change_notes.append(msg)

    elif source_key == "bpnya":
        prev = _existing_obs(db_path, parsed["date"], "bpnya")
        cmd = [
            py, str(ROOT / "scripts" / "store_bpnya.py"),
            "--date", parsed["date"],
            "--close", str(parsed["close"]),
            "--db", str(db_path),
        ]
        if prev is not None and abs(prev - parsed["close"]) > 1e-6:
            msg = f"REVISED $BPNYA {parsed['date']}: {prev} -> {parsed['close']}"
            logger.warning(msg)
            change_notes.append(msg)

    elif source_key == "mcc":
        # Check site's published prior vs our prior stored day (flag, never recompute).
        prior_day_osc = _latest_stored_before(db_path, parsed["date"], "mcc_osc")
        if prior_day_osc and abs(prior_day_osc[1] - parsed["prior_osc"]) > 0.002:
            msg = (f"McC PRIOR OSC discrepancy vs stored {prior_day_osc[0]}: "
                   f"site prior={parsed['prior_osc']} vs stored={prior_day_osc[1]} "
                   "(stored as published)")
            logger.warning(msg)
            change_notes.append(msg)
        if parsed.get("prior_summ") is not None:
            prior_day_summ = _latest_stored_before(db_path, parsed["date"], "mcc_summ")
            if prior_day_summ and abs(prior_day_summ[1] - parsed["prior_summ"]) > 0.002:
                msg = (f"McC PRIOR SUMM discrepancy vs stored {prior_day_summ[0]}: "
                       f"site prior={parsed['prior_summ']} vs stored={prior_day_summ[1]} "
                       "(stored as published)")
                logger.warning(msg)
                change_notes.append(msg)
        cmd = [
            py, str(ROOT / "scripts" / "store_mcc.py"),
            "--date", parsed["date"],
            "--up-volume", str(parsed["up_volume"]),
            "--down-volume", str(parsed["down_volume"]),
            "--osc", str(parsed["osc"]),
            "--prior-osc", str(parsed["prior_osc"]),
            "--db", str(db_path),
        ]
        if parsed.get("summ") is not None:
            cmd += ["--summ", str(parsed["summ"])]
        if parsed.get("prior_summ") is not None:
            cmd += ["--prior-summ", str(parsed["prior_summ"])]
    else:
        raise ValueError(f"unknown source_key: {source_key}")

    proc = _run_subprocess(cmd, logger, f"store_{source_key}")
    if proc.returncode != 0:
        raise RuntimeError(
            f"store_{source_key}.py failed (exit {proc.returncode}): {proc.stderr.strip()}"
        )
    return {
        "stored": True,
        "stdout": proc.stdout.strip(),
        "change_notes": change_notes + parsed.get("warnings", []),
    }


# --------------------------------------------------------- per-source sync
def sync_one_source(
    source_key: str,
    browser: BrowserSession,
    db_path: Path,
    logger: logging.Logger,
    no_prompt: bool = False,
) -> dict:
    """Attempt live fetch -> parse -> store; fallback to manual paste or NO READING."""
    url = URLS[source_key]
    logger.info("Fetching [%s] from %s", source_key, url)
    method = "playwright"
    parsed: dict | None = None
    failure_reason: str | None = None

    try:
        if source_key == "mcc":
            # Rule: plain HTTP first, Playwright Chromium ONLY if blocked/failed.
            try:
                method = "http"
                html, title = fetch_plain_http(url)
                parsed = parse_mcoscillator(html, title=title)
            except Exception as http_err:
                logger.warning(
                    "[mcc] plain HTTP failed (%s) — escalating to Playwright Chromium",
                    http_err,
                )
                method = "playwright"
                html, text, title = browser.fetch(url, wait_selector="table")
                parsed = parse_mcoscillator(text if "NYSE" in text else html, title=title)
        elif source_key == "wsj":
            html, text, title = browser.fetch(url, wait_selector="table")
            parsed = parse_wsj_diary(text if "Issues Traded" in text else html, title=title)
        elif source_key == "nahl":
            html, text, title = browser.fetch(url)
            parsed = parse_stockcharts_quote(text + "\n" + html, "$NAHL", title=title)
        elif source_key == "bpnya":
            html, text, title = browser.fetch(url)
            parsed = parse_stockcharts_quote(text + "\n" + html, "$BPNYA", title=title)
    except BotChallengeError as e:
        failure_reason = f"BLOCKED: {e}"
        logger.warning("[%s] %s", source_key, failure_reason)
    except (ParseError, Exception) as e:
        failure_reason = f"FETCH/PARSE FAILED: {e}"
        logger.warning("[%s] %s", source_key, failure_reason)

    if parsed is None:
        if no_prompt or not sys.stdin.isatty():
            logger.warning(
                "[%s] NO READING stored (automated fetch failed; manual prompt disabled). Cause: %s",
                source_key, failure_reason,
            )
            return {
                "source": source_key,
                "status": "NO READING",
                "method": method,
                "reason": failure_reason,
                "data": None,
            }
        # Interactive manual fallback
        try:
            if source_key == "wsj":
                parsed = prompt_manual_wsj()
            elif source_key == "nahl":
                parsed = prompt_manual_stockcharts("NAHL")
            elif source_key == "bpnya":
                parsed = prompt_manual_stockcharts("BPNYA")
            elif source_key == "mcc":
                parsed = prompt_manual_mcc()
            method = "manual"
        except Exception as man_err:
            failure_reason = f"{failure_reason} | manual entry invalid: {man_err}"
            logger.error("[%s] %s", source_key, failure_reason)
            parsed = None

        if parsed is None:
            logger.warning("[%s] NO READING stored (skipped in manual fallback)", source_key)
            return {
                "source": source_key,
                "status": "NO READING",
                "method": "manual_skipped",
                "reason": failure_reason or "user skipped",
                "data": None,
            }

    res = store_via_cli(source_key, parsed, db_path, logger)
    status = "REVISED" if any("REVISED" in n for n in res["change_notes"]) else (
        "MANUAL" if method == "manual" else "OK"
    )
    logger.info("[%s] %s via %s: %s", source_key, status, method, res["stdout"])
    return {
        "source": source_key,
        "status": status,
        "method": method,
        "reason": failure_reason if method == "manual" else None,
        "data": parsed,
        "notes": res["change_notes"],
    }


# ------------------------------------------------------- cold-start check
def ensure_bootstrap(db_path: Path, logger: logging.Logger) -> None:
    """If DB is absent or missing backfills (cold start), populate from data/source/."""
    needs_vix = True
    needs_mcc = True
    needs_browser_seed = True
    if db_path.exists():
        conn = sqlite3.connect(str(db_path))
        try:
            v_cnt = conn.execute("SELECT COUNT(*) FROM vix_history").fetchone()[0]
            m_cnt = conn.execute(
                "SELECT COUNT(*) FROM observations WHERE indicator='mcc_summ'"
            ).fetchone()[0]
            b_cnt = conn.execute(
                "SELECT COUNT(*) FROM observations WHERE source IN ('wsj-diary','stockcharts')"
            ).fetchone()[0]
            needs_vix = v_cnt == 0
            needs_mcc = m_cnt == 0
            needs_browser_seed = b_cnt == 0
        except sqlite3.OperationalError:
            pass
        finally:
            conn.close()

    py = sys.executable
    if needs_vix and (ROOT / "data" / "source" / "vix_qqq_20year_analysis.csv").exists():
        logger.info("Cold-start bootstrap: importing 20-year VIX backtest...")
        p = _run_subprocess(
            [py, str(ROOT / "scripts" / "import_vix_history.py"), "--db", str(db_path)],
            logger, "import_vix_history",
        )
        if p.returncode != 0:
            raise RuntimeError("import_vix_history.py failed during bootstrap")

    if needs_mcc and (ROOT / "data" / "source" / "OSC-DATA.xls").exists():
        logger.info("Cold-start bootstrap: importing McClellan OSC-DATA.xls backfill...")
        p = _run_subprocess(
            [py, str(ROOT / "scripts" / "import_mcc_history.py"), "--db", str(db_path)],
            logger, "import_mcc_history",
        )
        if p.returncode != 0:
            raise RuntimeError("import_mcc_history.py failed during bootstrap")

    if needs_browser_seed and (ROOT / "data" / "source" / "browser_readings_seed.csv").exists():
        logger.info("Cold-start bootstrap: restoring verified browser-only readings seed...")
        p = _run_subprocess(
            [py, str(ROOT / "scripts" / "browser_seed.py"), "restore", "--db", str(db_path)],
            logger, "browser_seed_restore",
        )
        if p.returncode != 0:
            raise RuntimeError("browser_seed.py restore failed during bootstrap")


# ------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", default=str(DEFAULT_DB), help="SQLite DB path")
    ap.add_argument("--no-prompt", action="store_true",
                    help="Never prompt stdin; failed scrapes log explicit NO READING")
    ap.add_argument("--headed", action="store_true",
                    help="Run Chromium visibly instead of headless")
    ap.add_argument("--only", default="",
                    help="Comma-separated subset of browser sources: wsj,nahl,bpnya,mcc")
    ap.add_argument("--skip-scrape", action="store_true")
    ap.add_argument("--skip-refresh", action="store_true")
    ap.add_argument("--skip-prices", action="store_true")
    ap.add_argument("--skip-sheets", action="store_true")
    ap.add_argument("--skip-tests", action="store_true")
    ap.add_argument("--skip-build", action="store_true")
    args = ap.parse_args(argv)

    db_path = Path(args.db)
    stamp = dt.datetime.now(ET).strftime("%Y%m%d_%H%M%S")
    log_path = LOGS_DIR / f"sync_{stamp}.log"
    logger = setup_logging(log_path)

    def _rel(p: Path) -> str:
        try:
            return str(p.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
        except ValueError:
            return p.name

    report: dict = {
        "started_at": dt.datetime.now(ET).isoformat(),
        "db": _rel(db_path),
        "log": _rel(log_path),
        "backup": None,
        "sources": {},
        "steps": {},
        "content_hash": None,
        "ok": False,
    }

    try:
        logger.info("=== Shiny's Market Monitor — Local Sync (%s ET) ===", today_et().isoformat())

        # 1. Atomic backup before any write
        bk = backup_database(db_path)
        if bk:
            report["backup"] = _rel(bk)
            logger.info("Pre-sync SQLite backup saved: %s", bk)

        # 2. Cold-start bootstrap if needed
        ensure_bootstrap(db_path, logger)

        # 3. Four browser-only daily readings
        if not args.skip_scrape:
            targets = [s.strip().lower() for s in args.only.split(",") if s.strip()] or [
                "wsj", "nahl", "bpnya", "mcc"
            ]
            browser = BrowserSession(headed=args.headed, logger=logger)
            try:
                for key in targets:
                    if key not in URLS:
                        raise ValueError(f"Unknown source {key!r}; expected wsj,nahl,bpnya,mcc")
                    report["sources"][key] = sync_one_source(
                        key, browser, db_path, logger, no_prompt=args.no_prompt
                    )
            finally:
                browser.close()
            # Keep cold-start browser seed in sync with newly verified reads
            if any(r.get("status") in ("OK", "REVISED", "MANUAL")
                   for r in report["sources"].values()):
                _run_subprocess(
                    [sys.executable, str(ROOT / "scripts" / "browser_seed.py"),
                     "export", "--db", str(db_path)],
                    logger, "browser_seed_export",
                )
        else:
            logger.info("Skipping browser-only scrapes (--skip-scrape)")

        py = sys.executable

        # 4. Stage 2 refresh (workbook + yfinance + live Google Sheet)
        if not args.skip_refresh:
            cmd = [py, str(ROOT / "scripts" / "run_stage2.py")]
            if args.skip_prices:
                cmd.append("--skip-prices")
            if args.skip_sheets:
                cmd.append("--skip-sheets")
            p = _run_subprocess(cmd, logger, "run_stage2")
            report["steps"]["run_stage2"] = p.returncode
            if p.returncode != 0:
                raise RuntimeError("run_stage2.py failed — aborting rebuild")

            if not args.skip_prices:
                pv = _run_subprocess(
                    [py, str(ROOT / "scripts" / "update_vix_history.py"), "--db", str(db_path)],
                    logger, "update_vix_history",
                )
                report["steps"]["update_vix_history"] = pv.returncode
                if pv.returncode != 0:
                    raise RuntimeError("update_vix_history.py failed — aborting rebuild")

                pm = _run_subprocess(
                    [py, str(ROOT / "scripts" / "update_macro.py"), "--db", str(db_path)],
                    logger, "update_macro",
                )
                report["steps"]["update_macro"] = pm.returncode
                if pm.returncode != 0:
                    raise RuntimeError("update_macro.py failed — aborting rebuild")

        # 5. Full test suite MUST pass before triggering rebuild
        if not args.skip_tests:
            pt = _run_subprocess([py, "-m", "pytest", "tests/", "-q"], logger, "pytest")
            report["steps"]["pytest"] = pt.returncode
            if pt.returncode != 0:
                raise RuntimeError("pytest failed — aborting rebuild")

        # 6. Build static_data.json + verify strict JSON + build Holy Grail HTML
        if not args.skip_build:
            pb = _run_subprocess([py, str(ROOT / "scripts" / "build_static.py")],
                                 logger, "build_static")
            report["steps"]["build_static"] = pb.returncode
            if pb.returncode != 0:
                raise RuntimeError("build_static.py failed")

            static_json = ROOT / "dashboard" / "static_data.json"
            chash = content_hash_of_json(static_json)
            report["content_hash"] = chash
            logger.info("Strict JSON verified · content sha256=%s", chash)

            html_builder = ROOT / "scripts" / "build_html.py"
            if html_builder.exists():
                ph = _run_subprocess([py, str(html_builder)], logger, "build_html")
                report["steps"]["build_html"] = ph.returncode
                if ph.returncode != 0:
                    raise RuntimeError("build_html.py failed")

        report["ok"] = True
        logger.info("=== Local sync COMPLETE ===")
        return 0

    except Exception as exc:
        logger.error("SYNC ABORTED: %s", exc)
        report["error"] = str(exc)
        return 1

    finally:
        report["finished_at"] = dt.datetime.now(ET).isoformat()
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        LAST_REPORT.write_text(
            json.dumps(report, indent=2, allow_nan=False), encoding="utf-8"
        )
        # Print crisp summary table
        print("\n================ SYNC SUMMARY ================")
        for key, res in report["sources"].items():
            d = (res.get("data") or {}).get("date", "—")
            print(f"  {key.upper():6s} | {res['status']:10s} | via {res['method']:14s} | date={d}"
                  + (f" | {res['reason']}" if res.get("reason") else ""))
        print(f"  STATUS : {'PASS' if report['ok'] else 'FAILED'}")
        if report.get("content_hash"):
            print(f"  SHA256 : {report['content_hash'][:16]}... (content hash)")
        print(f"  LOG    : {log_path}")
        print("==============================================\n")


if __name__ == "__main__":
    raise SystemExit(main())

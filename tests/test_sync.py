"""Tests for Holy Grail local sync parsers, bot-challenge detection, CLI storage,
revision auditing, backup rotation, and strict-JSON content hashing.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from market_monitor import store  # noqa: E402
from market_monitor.sync_parsers import (  # noqa: E402
    BotChallengeError,
    ParseError,
    detect_bot_challenge,
    parse_mcoscillator,
    parse_source_date,
    parse_stockcharts_quote,
    parse_wsj_diary,
)
import sync_local  # noqa: E402


# ---------------------------------------------------- bot-challenge detector
def test_detect_bot_challenge_markers():
    assert detect_bot_challenge("<html><title>Just a moment...</title></html>") is not None
    assert detect_bot_challenge("<html>Attention Required! | Cloudflare</html>") is not None
    assert detect_bot_challenge('<div class="cf-turnstile"></div>') is not None
    assert detect_bot_challenge("Please verify you are a human to continue") is not None
    assert detect_bot_challenge("<title>Access Denied</title>") is not None
    assert detect_bot_challenge("<title>StockCharts.com - Access Denied</title>") is not None
    assert detect_bot_challenge("<html><title>Markets Diary</title><body>NYSE</body></html>") is None


# --------------------------------------------------------------- date parser
def test_parse_source_date_formats_and_bounds():
    cap = dt.date(2026, 12, 7)
    assert parse_source_date("As of 2026-12-07", max_date=cap) == "2026-12-07"
    assert parse_source_date("Monday, December 7, 2026", max_date=cap) == "2026-12-07"
    assert parse_source_date("Updated Dec. 4, 2026 4:00 PM", max_date=cap) == "2026-12-04"
    assert parse_source_date("04-Dec-2026", max_date=cap) == "2026-12-04"
    assert parse_source_date("12/07/2026", max_date=cap) == "2026-12-07"
    assert parse_source_date("12/4/26", max_date=cap) == "2026-12-04"

    # Rejects future date (half-day / template guard) and pre-2024 dates
    with pytest.raises(ParseError):
        parse_source_date("As of 2026-12-09", max_date=cap)
    with pytest.raises(ParseError):
        parse_source_date("As of 2020-03-15", max_date=cap)
    with pytest.raises(ParseError):
        parse_source_date("No date anywhere here", max_date=cap)


# --------------------------------------------------------------- WSJ parser
def test_parse_wsj_diary_nyse_isolation_and_guards():
    sample = """
    Markets Diary — Closing Monday, December 7, 2026
    NYSE
    Issues Traded   2,812   2,805
    Advances        1,540   1,210
    Declines        1,190   1,510
    New Highs       84      41
    New Lows        29      62
    NASDAQ
    Issues Traded   4,410   4,400
    New Highs       112     90
    New Lows        95      130
    """
    res = parse_wsj_diary(sample, max_date=dt.date(2026, 12, 7))
    assert res == {"date": "2026-12-07", "highs": 84, "lows": 29, "issues": 2812}

    # Cloudflare gate raises BotChallengeError
    with pytest.raises(BotChallengeError):
        parse_wsj_diary("<html><title>Just a moment...</title></html>", max_date=dt.date(2026, 12, 7))

    # Implausible issues count (e.g. accidentally reading share volume) fails loudly
    bad_issues = """
    Markets Diary Dec 7, 2026
    NYSE
    Issues Traded 4,500,000
    New Highs 10
    New Lows 20
    """
    with pytest.raises(ParseError):
        parse_wsj_diary(bad_issues, max_date=dt.date(2026, 12, 7))


# ---------------------------------------------------------- StockCharts parser
def test_parse_stockcharts_nahl_and_bpnya():
    cap = dt.date(2026, 12, 7)
    nahl_txt = """
    $NAHL - Nasdaq Net New Highs
    As of Dec 7, 2026
    Last: −124.00
    Prev Close: -98.00
    """
    r1 = parse_stockcharts_quote(nahl_txt, "$NAHL", max_date=cap)
    assert r1 == {"symbol": "$NAHL", "date": "2026-12-07", "close": -124.0}

    bp_txt = """
    $BPNYA - NYSE Bullish Percent Index
    Updated 12/07/2026
    Last: 48.25
    """
    r2 = parse_stockcharts_quote(bp_txt, "$BPNYA", max_date=cap)
    assert r2 == {"symbol": "$BPNYA", "date": "2026-12-07", "close": 48.25}

    # Sentinel '--' rejected (never treated as 0)
    with pytest.raises(ParseError):
        parse_stockcharts_quote("$BPNYA Dec 7, 2026\nLast: --", "$BPNYA", max_date=cap)

    # Out-of-range $BPNYA rejected
    with pytest.raises(ParseError):
        parse_stockcharts_quote("$BPNYA Dec 7, 2026\nLast: 145.00", "$BPNYA", max_date=cap)

    # Wrong symbol page rejected
    with pytest.raises(ParseError):
        parse_stockcharts_quote("$SPY Dec 7, 2026\nLast: 600.00", "$NAHL", max_date=cap)


# ----------------------------------------------------------- McClellan parser
def test_parse_mcoscillator_valid_and_identity_warning():
    cap = dt.date(2026, 12, 7)
    page = """
    Market Breadth Data — December 7, 2026
    NYSE
    Advancing Volume (000s): 2,150,400
    Declining Volume (000s): 1,849,600
    McC A-D Oscillator: 42.150
    Prior McC A-D Oscillator: 18.020
    McC A-D Summation Index: -410.250
    Prior McC A-D Summation Index: -452.400
    NASDAQ
    Advancing Volume (000s): 5,000,000
    Declining Volume (000s): 2,000,000
    McC A-D Oscillator: 99.000
    """
    r = parse_mcoscillator(page, max_date=cap)
    assert r["date"] == "2026-12-07"
    assert r["up_volume"] == pytest.approx(2150400.0)
    assert r["down_volume"] == pytest.approx(1849600.0)
    assert r["osc"] == pytest.approx(42.150)
    assert r["prior_osc"] == pytest.approx(18.020)
    assert r["summ"] == pytest.approx(-410.250)
    assert r["prior_summ"] == pytest.approx(-452.400)
    assert r["warnings"] == []

    # Discrepancy > 0.01 warns explicitly WITHOUT modifying published values
    bad_id = page.replace("-410.250", "-415.000")
    r2 = parse_mcoscillator(bad_id, max_date=cap)
    assert r2["summ"] == pytest.approx(-415.0)
    assert len(r2["warnings"]) == 1
    assert "SUMM identity off" in r2["warnings"][0]


def test_parse_live_captured_wsj_and_mcc_dom_formats():
    """Pin the exact real-world DOM shapes captured live from WSJ & mcoscillator."""
    cap = dt.date(2026, 12, 7)
    wsj_live = (
        "Nikkei\n59357.21\nThe Wall Street JournalMarkets\nSubscribe\n"
        "MarketDataU.S. StocksMarkets Diary\nDiaries\nMonday, December 07, 2026\n"
        "\tLATEST CLOSE\tPREVIOUS CLOSE\tWEEK AGO\n"
        "NYSE\tLatest Close\tPrevious Close\tWeek Ago\n"
        "Issues traded\t2,800\t2,781\t2,792\n"
        "Advances\t754\t1,293\t1,314\n"
        "Declines\t1,967\t1,406\t1,415\n"
        "New highs\t42\t69\t42\n"
        "New lows\t176\t86\t88\n"
        "NASDAQ\tLatest Close\tPrevious Close\tWeek Ago\n"
        "Issues traded\t5,174\t5,123\t5,132\n"
    )
    assert parse_wsj_diary(wsj_live, max_date=cap) == {
        "date": "2026-12-07", "highs": 42, "lows": 176, "issues": 2800
    }

    mcc_live = (
        "NYSE: 12/07/2026\n"
        "\tIssues\t\tVolume(000s)\n"
        "Advances\t754\t\t1501309\n"
        "Declines\t1967\t\t3519807\n"
        "McC OSC\t3\t. 683\t-13785\n"
        "PRIOR McC OSC\t68\t. 261\t87224\n"
        "SUMM Index\t-190\t. 340\t-2526519\n"
        "PRIOR SUMM Index\t-194\t. 23\t-2512734\n"
        "DJIA Close\t50420.61\n"
    )
    m = parse_mcoscillator(mcc_live, max_date=cap)
    assert m["date"] == "2026-12-07"
    assert m["up_volume"] == pytest.approx(1501309.0)
    assert m["down_volume"] == pytest.approx(3519807.0)
    assert m["osc"] == pytest.approx(3.683)
    assert m["prior_osc"] == pytest.approx(68.261)
    assert m["summ"] == pytest.approx(-190.340)
    assert m["prior_summ"] == pytest.approx(-194.23)
    # Note: -190.340 vs (-194.23 + 3.683 = -190.547) differs by +0.207 -> warning flagged!
    assert len(m["warnings"]) == 1


# ---------------------------------------------- CLI store, revisions & backup
def test_store_via_cli_idempotent_and_revision_logged(tmp_path):
    db = tmp_path / "sync_test.db"
    conn = store.connect(db)
    conn.close()
    logger = logging.getLogger("test.sync")

    # 1. Store all 4 sources through existing store_*.py CLIs
    sync_local.store_via_cli(
        "wsj", {"date": "2026-12-07", "highs": 80, "lows": 20, "issues": 2800}, db, logger
    )
    sync_local.store_via_cli(
        "nahl", {"symbol": "$NAHL", "date": "2026-12-07", "close": -100.0}, db, logger
    )
    sync_local.store_via_cli(
        "bpnya", {"symbol": "$BPNYA", "date": "2026-12-07", "close": 45.5}, db, logger
    )
    sync_local.store_via_cli(
        "mcc",
        {"date": "2026-12-07", "up_volume": 2000000.0, "down_volume": 1000000.0,
         "osc": 25.0, "prior_osc": 10.0, "summ": -100.0, "prior_summ": -125.0, "warnings": []},
        db, logger,
    )

    # 2. Re-run with revised $NAHL close -> explicitly logged as REVISED
    rev = sync_local.store_via_cli(
        "nahl", {"symbol": "$NAHL", "date": "2026-12-07", "close": -112.0}, db, logger
    )
    assert any("REVISED $NAHL" in n for n in rev["change_notes"])

    # 3. Verify DB state
    conn = sqlite3.connect(str(db))
    vals = dict(conn.execute(
        "SELECT indicator, value FROM observations WHERE date='2026-12-07'"
    ).fetchall())
    conn.close()
    assert vals["nahl"] == pytest.approx(-112.0)
    assert vals["bpnya"] == pytest.approx(45.5)
    assert vals["nyse_new_highs"] == pytest.approx(80.0)
    assert vals["mcc_osc"] == pytest.approx(25.0)
    assert vals["mcc_summ"] == pytest.approx(-100.0)


def test_sync_no_prompt_explicit_no_reading(tmp_path):
    db = tmp_path / "no_reading.db"
    conn = store.connect(db)
    conn.close()
    logger = logging.getLogger("test.sync.noreading")

    class _BlockedBrowser:
        def fetch(self, url, wait_selector=None, timeout_ms=30000):
            return "<html><title>Just a moment...</title></html>", "Just a moment...", "Just a moment..."

    res = sync_local.sync_one_source("wsj", _BlockedBrowser(), db, logger, no_prompt=True)
    assert res["status"] == "NO READING"
    assert "BLOCKED" in (res["reason"] or "")
    # Zero rows written (never zero-filled or guessed)
    conn = sqlite3.connect(str(db))
    assert conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0] == 0
    conn.close()


def test_backup_database_and_content_hash(tmp_path):
    db = tmp_path / "orig.db"
    conn = store.connect(db)
    store.upsert_observations(conn, [("2026-12-07", "nahl", -50.0, None, "stockcharts", None)])
    conn.commit()
    conn.close()

    bk = sync_local.backup_database(db, backup_dir=tmp_path / "backups", keep=3)
    assert bk is not None and bk.exists()
    bconn = sqlite3.connect(str(bk))
    assert bconn.execute("SELECT value FROM observations WHERE indicator='nahl'").fetchone()[0] == -50.0
    bconn.close()

    # Content hash ignores meta.generated and rejects bare NaN
    p1 = tmp_path / "a.json"
    p2 = tmp_path / "b.json"
    p1.write_text(json.dumps({"meta": {"generated": "2026-12-07T18:00:00", "as_of": "2026-12-07"}, "x": 1}))
    p2.write_text(json.dumps({"meta": {"generated": "2026-12-07T22:00:00", "as_of": "2026-12-07"}, "x": 1}))
    assert sync_local.content_hash_of_json(p1) == sync_local.content_hash_of_json(p2)

    bad = tmp_path / "bad.json"
    bad.write_text('{"meta": {}, "x": NaN}')
    with pytest.raises(ValueError):
        sync_local.content_hash_of_json(bad)

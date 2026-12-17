"""Tests for the Holy Grail HTML builder, strict JSON verification, and
idempotent content hashing.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import build_html  # noqa: E402
import build_static  # noqa: E402
import sync_local  # noqa: E402


def test_build_html_strict_json_and_all_sections(tmp_path):
    static_path = build_static.main()
    out_html = tmp_path / "index.html"
    build_html.build_html(json_path=static_path, out_path=out_html)
    text = out_html.read_text(encoding="utf-8")

    # All 7 sections present (Macro & Regime replaces Events & Notes)
    for sec_id in ("overview", "macro-regime", "breadth", "moving-averages",
                   "extremes", "historical", "explorer"):
        assert f'id="{sec_id}"' in text
    assert 'id="events-notes"' not in text

    # Zero local user path leakage
    assert "C:\\Users\\" not in text
    assert "/Users/" not in text

    # Embedded JSON block must parse strictly with zero NaN/Infinity tokens
    m = re.search(
        r'<script id="data" type="application/json">(.*?)</script>',
        text, re.S,
    )
    assert m is not None, "embedded data script tag missing"
    raw_json = m.group(1)
    assert "NaN" not in raw_json
    assert "Infinity" not in raw_json

    def _reject(c):
        raise ValueError(f"illegal JSON constant: {c}")

    embedded = json.loads(raw_json, parse_constant=_reject)
    source = json.loads(static_path.read_text(encoding="utf-8"), parse_constant=_reject)
    assert embedded["meta"]["as_of"] == source["meta"]["as_of"]
    assert embedded["meta"]["prices_as_of"] == source["meta"]["prices_as_of"]
    assert len(embedded["band_status"]) == 30
    assert embedded["prices"]["QQQ"] == source["prices"]["QQQ"]

    # Journal, Macro Events & TQQQ log removed from published data
    for removed in ("events", "thinking", "tqqq"):
        assert removed not in embedded
        assert removed not in source
    sample_day = next(iter(embedded["history"].values()))
    assert not any(k.startswith("tqqq_") for k in sample_day)
    assert not any(r["code"].startswith("tqqq_") for r in embedded["coverage"])
    assert not any(k.startswith("tqqq_") for k in embedded["indicators"])

    # Macro & Regime payload present with all 5 Leadership Ratios + Quant Fragility
    assert "macro" in embedded
    leaders = [r["label"] for r in embedded["macro"]["leadership"]["ratios"]]
    assert leaders == ["XLY / XLP", "SMH / SPY", "XLK / XLU", "SPHB / SPLV", "IWM / SPY"]
    assert "quant_fragility" in embedded["macro"]
    assert embedded["macro"]["quant_fragility"]["absorption_ratio"]["n_sectors"] == 11
    assert embedded["macro"]["quant_fragility"]["semivariance"]["asvr_21d"] is not None
    for qid in ("macro-ar-chart", "macro-asvr-chart"):
        assert f'id="{qid}"' in text

    # Rebranded to Meeran's Market Monitor (zero legacy Shiny's Market Monitor strings)
    assert "Meeran's Market Monitor" in text
    assert "Shiny's Market Monitor" not in text

    # Timing Indicators (Absolute Momentum + Bottom Signals + Gold vs Equities) present in HTML & JSON,
    # and NEVER in the 30-row workbook band_status table
    for dom_id in ("absm-hero", "absm-chart", "bs-nyse-hero", "bs-rsma-hero",
                   "gld-eq-hero", "gld-eq-ratio-chart", "gld-eq-equity-chart",
                   "daily-changes", "regime-terminal-chart"):
        assert f'id="{dom_id}"' in text
    assert "daily_changes" in embedded
    assert "flips" in embedded["daily_changes"] and "movers" in embedded["daily_changes"]
    assert "abs_momentum" in embedded
    assert embedded["abs_momentum"]["signal"] in ("LONG SPY", "CASH")
    assert "bottom_signals" in embedded
    assert embedded["bottom_signals"]["nyse_new_lows"]["status"] in ("OK", "WASHOUT")
    assert embedded["bottom_signals"]["nasdaq_rsma42"]["status"] in ("IN", "CASH")
    assert "gold_equities" in embedded
    assert embedded["gold_equities"]["signal"] in ("LONG SPY", "LONG GLD")
    assert len(embedded["band_status"]) == 30
    band_codes = {r["code"] for r in embedded["band_status"]}
    for non_band in ("abs_momentum", "nyse_new_lows", "nasdaq_rsma42", "ixic", "gold_equities", "gld"):
        assert non_band not in band_codes


def test_build_html_rejects_non_strict_json(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text('{"meta":{"as_of":"2026-12-07","prices_as_of":"2026-12-07"},"v":NaN}')
    with pytest.raises(ValueError):
        build_html.build_html(json_path=bad, out_path=tmp_path / "out.html")


def test_build_static_idempotent_content_hash():
    p1 = build_static.main()
    h1 = sync_local.content_hash_of_json(p1)
    p2 = build_static.main()
    h2 = sync_local.content_hash_of_json(p2)
    assert h1 == h2

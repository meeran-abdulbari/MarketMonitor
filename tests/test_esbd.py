"""ESBD (Extremely Simple Bottom Detector) tests.

User-specified metric, NOT a workbook calculation:
ESBD = (NYSE new highs - NYSE new lows) / NYSE issues traded, as a %.
Source: WSJ Market Diary (source='wsj-diary').
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from market_monitor import dashboard_data as dd
from market_monitor import store
from market_monitor.calcs import (
    ESBD_FIXED_MAJOR,
    ESBD_FIXED_MINOR,
    classify_esbd_fixed,
    classify_esbd_statistical,
    esbd_stats,
    esbd_value,
)

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "market_monitor.db"
STATIC = ROOT / "dashboard" / "static_data.json"


# ---------------------------------------------------------------- metric
def test_esbd_value_known_days():
    # The two verified diary days (seeded via scripts/store_diary.py).
    assert esbd_value(18, 420, 2796) == pytest.approx(-14.38, abs=0.01)
    assert esbd_value(39, 341, 2798) == pytest.approx(-10.79, abs=0.01)
    assert esbd_value(100, 100, 2000) == pytest.approx(0.0)
    assert esbd_value(0, 1000, 2000) == pytest.approx(-50.0)


def test_esbd_value_validation():
    with pytest.raises(ValueError):
        esbd_value(10, 20, 0)
    with pytest.raises(ValueError):
        esbd_value(10, 20, -5)
    with pytest.raises(ValueError):
        esbd_value(-1, 20, 100)
    with pytest.raises(ValueError):
        esbd_value(10, -1, 100)


# ------------------------------------------------------- fixed thresholds
def test_classify_esbd_fixed_boundaries():
    assert ESBD_FIXED_MINOR == -16.67
    assert ESBD_FIXED_MAJOR == -33.33
    assert classify_esbd_fixed(0.0) == "No signal"
    assert classify_esbd_fixed(-16.66) == "No signal"
    # Exactly on a line is NOT below it (strictly below).
    assert classify_esbd_fixed(-16.67) == "No signal"
    assert classify_esbd_fixed(-16.68) == "Minor Bottom"
    assert classify_esbd_fixed(-33.33) == "Minor Bottom"
    assert classify_esbd_fixed(-33.34) == "Major Bottom"
    assert classify_esbd_fixed(-50.0) == "Major Bottom"
    assert classify_esbd_fixed(None) == "No reading"


# -------------------------------------------------- statistical thresholds
def test_esbd_stats_known_series():
    mean, sd, n = esbd_stats([1, 2, 3, 4, 5])
    assert mean == pytest.approx(3.0)
    assert sd == pytest.approx(2.5 ** 0.5)  # sample SD, ddof=1
    assert n == 5
    # None/NaN entries are dropped, not treated as zero.
    mean, sd, n = esbd_stats([1.0, None, float("nan"), 3.0])
    assert mean == pytest.approx(2.0)
    assert n == 2
    assert esbd_stats([]) == (None, None, 0)
    assert esbd_stats([5.0])[1] is None  # SD undefined for a single value


def test_classify_esbd_statistical_lines():
    # Synthetic 40-value series; thresholds derived from its own stats.
    values = [0.0] * 20 + [-10.0] * 20
    mean, sd, n = esbd_stats(values)
    assert n == 40
    assert mean == pytest.approx(-5.0)
    assert sd is not None and sd > 0
    minor_line = mean - 2 * sd
    major_line = mean - 4 * sd
    extreme_line = mean - 8 * sd
    assert classify_esbd_statistical(0.0, mean, sd, n) == "No signal"
    assert classify_esbd_statistical(minor_line, mean, sd, n) == "No signal"
    assert classify_esbd_statistical(minor_line - 0.01, mean, sd, n) == "Minor Bottom"
    assert classify_esbd_statistical(major_line - 0.01, mean, sd, n) == "Major Bottom"
    assert classify_esbd_statistical(extreme_line, mean, sd, n) == "Major Bottom"
    assert classify_esbd_statistical(extreme_line - 0.01, mean, sd, n) == "Extreme Bottom"
    assert classify_esbd_statistical(None, mean, sd, n) == "No reading"


def test_classify_esbd_statistical_building_history():
    values29 = [0.0] * 29
    mean, sd, n = esbd_stats(values29)
    assert classify_esbd_statistical(-99.0, mean, sd, n) == "building history"
    values30 = [0.0] * 30
    mean, sd, n = esbd_stats(values30)
    assert classify_esbd_statistical(-99.0, mean, sd, n) != "building history"


# ------------------------------------------------------------- data layer
def test_esbd_latest_from_db():
    conn = dd.connect(DB)
    obs = dd.observations(conn)
    conn.close()
    latest = dd.esbd_latest(obs)
    assert latest["date"] == dd.latest_date(obs[["esbd"]].dropna())
    # The latest diary day moves daily — derive its readings from the
    # stored series, never pin them; Nov 16/17 are settled history and
    # stay pinned exactly below.
    series = dd.esbd_series(obs)
    row = series.loc[latest["date"]]
    assert latest["value"] == pytest.approx(row["esbd"], abs=0.01)
    assert latest["highs"] == pytest.approx(row["highs"])
    assert latest["lows"] == pytest.approx(row["lows"])
    assert latest["issues"] == pytest.approx(row["issues"])
    assert latest["fixed"] == classify_esbd_fixed(float(row["esbd"]))
    # Statistical version is still building until 30 ESBD days exist.
    assert latest["statistical"] == "building history"
    assert latest["building_history"] is True
    assert latest["n"] == len(series)
    assert series.loc["2026-11-16", "esbd"] == pytest.approx(-10.79, abs=0.01)
    assert series.loc["2026-11-17", "esbd"] == pytest.approx(-14.38, abs=0.01)


def test_esbd_latest_empty():
    import pandas as pd

    empty = pd.DataFrame(columns=["fear_greed"])
    latest = dd.esbd_latest(empty)
    assert latest["value"] is None
    assert latest["fixed"] == "No reading"
    assert latest["statistical"] == "building history"
    assert latest["building_history"] is True
    assert dd.esbd_series(empty).empty


# ------------------------------------------------------------ store script
def test_store_diary_round_trip(tmp_path):
    db = tmp_path / "test.db"
    sys.path.insert(0, str(ROOT / "scripts"))
    import store_diary

    v = store_diary.store_diary(db, "2026-11-18", 50, 350, 2800)
    assert v == pytest.approx((50 - 350) / 2800 * 100)
    conn = store.connect(db)
    rows = conn.execute(
        "SELECT indicator, value, source FROM observations "
        "WHERE date='2026-11-18' ORDER BY indicator").fetchall()
    assert [r[0] for r in rows] == ["esbd", "nyse_issues_traded",
                                    "nyse_new_highs", "nyse_new_lows"]
    assert all(r[2] == "wsj-diary" for r in rows)
    conn.close()
    # Idempotent re-run: same day, revised numbers — still 4 rows.
    store_diary.store_diary(db, "2026-11-18", 60, 340, 2800)
    conn = store.connect(db)
    n = conn.execute(
        "SELECT COUNT(*) FROM observations WHERE date='2026-11-18'"
    ).fetchone()[0]
    assert n == 4
    assert conn.execute(
        "SELECT value FROM observations WHERE date='2026-11-18' "
        "AND indicator='esbd'").fetchone()[0] == pytest.approx(
            (60 - 340) / 2800 * 100)
    conn.close()
    with pytest.raises(ValueError):
        store_diary.store_diary(db, "2026-11-18", 10, 20, 0)
    with pytest.raises(ValueError):
        store_diary.store_diary(db, "18-11-2026", 10, 20, 100)


def test_store_diary_cli(tmp_path):
    db = tmp_path / "cli.db"
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "store_diary.py"),
         "--db", str(db), "--date", "2026-11-17",
         "--highs", "18", "--lows", "420", "--issues", "2796"],
        capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "ESBD=-14.38%" in r.stdout
    conn = store.connect(db)
    assert conn.execute(
        "SELECT COUNT(*) FROM observations").fetchone()[0] == 4
    conn.close()


# ----------------------------------------------------------- static export
def test_static_export_esbd():
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_static

    out = build_static.main()
    d = json.loads(out.read_text())

    def _reject_const(c):
        raise ValueError(f"non-standard JSON constant in export: {c}")

    json.loads(out.read_text(), parse_constant=_reject_const)
    assert "NaN" not in out.read_text()
    assert "Infinity" not in out.read_text()
    esbd = d["esbd"]
    # The latest ESBD day moves daily — derive it from the DB, never pin.
    # Nov 16/17 are settled history and stay pinned exactly below.
    conn = dd.connect(DB)
    obs = dd.observations(conn)
    conn.close()
    series = dd.esbd_series(obs)
    latest_idx = series.index.max()
    row = series.loc[latest_idx]
    assert esbd["latest"]["date"] == str(latest_idx.date())
    assert esbd["latest"]["value"] == pytest.approx(row["esbd"], abs=0.01)
    assert esbd["latest"]["highs"] == pytest.approx(row["highs"])
    assert esbd["latest"]["lows"] == pytest.approx(row["lows"])
    assert esbd["latest"]["issues"] == pytest.approx(row["issues"])
    assert esbd["latest"]["fixed"] == classify_esbd_fixed(float(row["esbd"]))
    assert esbd["latest"]["statistical"] == "building history"
    assert esbd["fixed_thresholds"] == {"minor_below": -16.67,
                                         "major_below": -33.33,
                                         "extreme_below": None}
    assert esbd["statistical"]["n"] == len(series)
    assert esbd["statistical"]["building_history"] is True
    # While building history (n < 30) no statistical lines are exported:
    # a 2-point SD is noise and the page must not draw signal lines off it.
    assert esbd["statistical"]["mean"] is None
    assert esbd["statistical"]["sd"] is None
    assert esbd["statistical"]["minor_below"] is None
    assert esbd["statistical"]["major_below"] is None
    assert esbd["statistical"]["extreme_below"] is None
    assert esbd["history"]["2026-11-17"]["esbd"] == pytest.approx(-14.38, abs=0.01)
    assert esbd["history"]["2026-11-16"]["esbd"] == pytest.approx(-10.79, abs=0.01)


def test_esbd_indicators_in_nyse_group():
    # NYSE diary data is filed under its own "NYSE" group — never under
    # "NDX" (Nasdaq breadth). A wrong group label puts it in the wrong
    # section of the Data Explorer / coverage tables.
    from market_monitor.indicators import INDICATORS

    for code in ("nyse_new_highs", "nyse_new_lows", "nyse_issues_traded",
                 "esbd"):
        assert INDICATORS[code]["group"] == "NYSE"

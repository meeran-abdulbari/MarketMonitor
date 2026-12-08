"""McClellan card (mcoscillator.com) tests.

NYSE readings from the site's breadth table (plain HTML, no sign-in;
the site blocks this machine's direct requests, so the daily fetch is
a live-browser read). DVOL% = Down / (Up + Down) * 100, computed here
from the published volumes. McC OSC is stored as published by the site,
never recomputed. Seed day: 2026-11-19 — Up 792,229 / Down 4,765,970
(000s), McC OSC -193.396, PRIOR -130.579.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from market_monitor import dashboard_data as dd
from market_monitor.calcs import dvol_pct

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "market_monitor.db"


@pytest.fixture(scope="module")
def obs():
    conn = dd.connect(DB)
    o = dd.observations(conn)
    conn.close()
    return o


def test_dvol_pct_math():
    # Nov 19: 4,765,970 / (792,229 + 4,765,970) * 100.
    assert dvol_pct(792229, 4765970) == pytest.approx(
        85.74666002422727, abs=0.0001)
    assert dvol_pct(100, 100) == pytest.approx(50.0)
    assert dvol_pct(0, 500) == pytest.approx(100.0)
    assert dvol_pct(500, 0) == pytest.approx(0.0)
    with pytest.raises(ValueError):
        dvol_pct(0, 0)


def test_mcc_nov19_seed_from_db(obs):
    # Settled history: the seed day, pinned exactly. Slice the pivot to
    # that date so later days never move this test.
    ml = dd.mcc_latest(obs.loc[: pd.Timestamp("2026-11-19")])
    assert ml["date"] == pd.Timestamp("2026-11-19")
    assert ml["up_volume"] == pytest.approx(792229.0)
    assert ml["down_volume"] == pytest.approx(4765970.0)
    assert ml["dvol_pct"] == pytest.approx(85.74666002422727, abs=0.0001)
    assert ml["mcc_osc"] == pytest.approx(-193.396)
    assert ml["prior_mcc_osc"] == pytest.approx(-130.579)
    assert ml["change"] == pytest.approx(-62.817, abs=0.001)
    # Second card row (Summation Index, backfilled 2026-11-23): the
    # Nov 19 file values, pinned exactly. SUMM change -193.396 equals
    # the day's OSC, as the running-sum identity requires.
    assert ml["mcc_summ"] == pytest.approx(-283.081)
    assert ml["prior_mcc_summ"] == pytest.approx(-89.685)
    assert ml["summ_change"] == pytest.approx(-193.396, abs=0.001)


def test_mcc_latest_from_db(obs):
    # Moving target: the newest stored day moves every evening, so the
    # latest day is checked against the stored values on that date,
    # with DVOL% recomputed from the stored volumes — never pinned.
    s = obs["mcc_osc"].dropna().sort_index()
    last = s.index[-1]
    ml = dd.mcc_latest(obs)
    assert ml["date"] == last
    assert ml["up_volume"] == pytest.approx(
        float(obs["nyse_up_volume"].dropna().loc[last]))
    assert ml["down_volume"] == pytest.approx(
        float(obs["nyse_down_volume"].dropna().loc[last]))
    assert ml["mcc_osc"] == pytest.approx(float(s.loc[last]))
    assert ml["prior_mcc_osc"] == pytest.approx(
        float(obs["mcc_osc_prior"].dropna().loc[last]))
    assert ml["change"] == pytest.approx(
        float(s.loc[last])
        - float(obs["mcc_osc_prior"].dropna().loc[last]), abs=0.001)
    assert ml["dvol_pct"] == pytest.approx(
        dvol_pct(ml["up_volume"], ml["down_volume"]), abs=0.0001)
    # Second card row: SUMM + prior + change, derived from the stored
    # values on the same latest day.
    summ = obs["mcc_summ"].dropna()
    assert ml["mcc_summ"] == pytest.approx(float(summ.loc[last]))
    assert ml["prior_mcc_summ"] == pytest.approx(
        float(obs["mcc_summ_prior"].dropna().loc[last]))
    assert ml["summ_change"] == pytest.approx(
        float(summ.loc[last])
        - float(obs["mcc_summ_prior"].dropna().loc[last]), abs=0.001)


def test_mcc_no_rows():
    ml = dd.mcc_latest(pd.DataFrame(columns=["mcc_osc"]))
    assert ml["mcc_osc"] is None
    assert ml["dvol_pct"] is None
    assert ml["change"] is None
    assert ml["mcc_summ"] is None
    assert ml["prior_mcc_summ"] is None
    assert ml["summ_change"] is None
    # A frame with OSC rows but no SUMM rows (pre-backfill shape)
    # returns the first row filled and the SUMM row None, never zero.
    import numpy as np
    partial = pd.DataFrame(
        {"mcc_osc": [100.0], "mcc_osc_prior": [90.0],
         "nyse_up_volume": [1000.0], "nyse_down_volume": [1000.0],
         "dvol_pct": [50.0]},
        index=pd.DatetimeIndex(["2026-11-20"]))
    ml2 = dd.mcc_latest(partial)
    assert ml2["mcc_osc"] == pytest.approx(100.0)
    assert ml2["change"] == pytest.approx(10.0)
    assert ml2["mcc_summ"] is None
    assert ml2["prior_mcc_summ"] is None
    assert ml2["summ_change"] is None
    assert dd.mcc_summ_history(partial).empty


def test_mcc_backfill_pins(obs):
    # The 164-day backfill (scripts/import_mcc_history.py, bundled
    # data/source/OSC-DATA.xls sheet 'A', 2026-03-31 -> 2026-11-20):
    # Nov 19/20 file values == stored DB values (volumes, OSC, SUMM),
    # and the SUMM identity holds over the whole imported window.
    # The earlier page read's "PRIOR SUMM -283.81" was a parsing
    # artifact — the file proves Nov 19 A-D SUMM -283.081.
    sys.path.insert(0, str(ROOT / "scripts"))
    import import_mcc_history

    file_rows = import_mcc_history.load_file()
    assert len(file_rows) == 164
    assert file_rows[0]["date"] == "2026-03-31"
    assert file_rows[-1]["date"] == "2026-11-20"
    by_date = {r["date"]: r for r in file_rows}
    pins = {"2026-11-19": {"advances": 488.0, "declines": 2232.0,
                           "up_volume": 792229.0,
                           "down_volume": 4765970.0,
                           "osc": -193.396, "summ": -283.081},
            "2026-11-20": {"advances": 541.0, "declines": 2197.0,
                           "up_volume": 1323922.0,
                           "down_volume": 5293372.0,
                           "osc": -241.738, "summ": -524.819}}
    code_for = {"advances": "nyse_advances", "declines": "nyse_declines",
                "up_volume": "nyse_up_volume",
                "down_volume": "nyse_down_volume",
                "osc": "mcc_osc", "summ": "mcc_summ"}
    for date, codes in pins.items():
        for key, expected in codes.items():
            assert by_date[date][key] == pytest.approx(expected, abs=0.0005)
            assert float(obs.loc[date, code_for[key]]) == pytest.approx(
                expected, abs=0.0005)
        # Derived priors: previous stored day's values.
    assert float(obs.loc["2026-11-19", "mcc_osc_prior"]) == pytest.approx(
        -130.579)
    assert float(obs.loc["2026-11-19", "mcc_summ_prior"]) == pytest.approx(
        -89.685)
    assert float(obs.loc["2026-11-20", "mcc_osc_prior"]) == pytest.approx(
        -193.396)
    assert float(obs.loc["2026-11-20", "mcc_summ_prior"]) == pytest.approx(
        -283.081)
    # Identity on the file's full-precision values: 0.000000 to 6dp
    # (2.3e-13 left-to-right; exactly 0.0 in the running-sum form —
    # float reassociation noise, not a real gap).
    identity = max(abs(file_rows[i]["summ"] - file_rows[i - 1]["summ"]
                       - file_rows[i]["osc"])
                   for i in range(1, len(file_rows)))
    assert identity < 1e-9
    assert round(identity, 6) == 0.0
    identity_rs = max(abs(file_rows[i]["summ"]
                          - (file_rows[i - 1]["summ"] + file_rows[i]["osc"]))
                      for i in range(1, len(file_rows)))
    assert identity_rs == 0.0
    # Identity on the stored 3dp values: the rounding artifact only.
    s = obs["mcc_summ"].dropna().sort_index()
    o = obs["mcc_osc"].dropna().sort_index()
    both = pd.DataFrame({"summ": s, "osc": o}).dropna()
    stored_err = (both["summ"] - both["summ"].shift(1)
                  - both["osc"]).abs().max()
    assert stored_err <= 0.001 + 1e-9
    # DVOL% recomputed from the stored volumes matches the stored
    # dvol_pct on every backfilled day.
    dvol_err = max(
        abs(dvol_pct(float(obs.loc[d, "nyse_up_volume"]),
                     float(obs.loc[d, "nyse_down_volume"]))
            - float(obs.loc[d, "dvol_pct"]))
        for d in s.index)
    assert dvol_err < 1e-9


def test_mcc_summ_history(obs):
    hist = dd.mcc_summ_history(obs)
    # Length and last date move with every new McClellan read — derive
    # them from the stored SUMM rows; the values below stay pinned
    # exactly by date (settled history).
    assert len(hist) == len(obs["mcc_summ"].dropna())
    assert str(hist.index[0].date()) == "2026-03-31"
    assert str(hist.index[-1].date()) == str(
        obs["mcc_summ"].dropna().index[-1].date())
    assert hist.loc["2026-03-31", "summ"] == pytest.approx(85.986)
    assert hist.loc["2026-11-19", "summ"] == pytest.approx(-283.081)
    assert hist.loc["2026-11-20", "summ"] == pytest.approx(-524.819)
    # Context pins from the file: crossed below zero Sep 18, -1,128 at
    # the Oct 6 top, file minimum Oct 8.
    assert hist.loc["2026-09-18", "summ"] == pytest.approx(-18.720, abs=0.001)
    assert hist.loc["2026-10-06", "summ"] == pytest.approx(-1128.038, abs=0.001)
    assert hist["summ"].min() == pytest.approx(-1184.267, abs=0.001)
    assert hist.loc["2026-10-08", "summ"] == pytest.approx(-1184.267, abs=0.001)


def test_store_mcc_summ_args(tmp_path, capsys):
    # --summ / --prior-summ upsert mcc_summ / mcc_summ_prior; the
    # identity warning fires on stderr when the running sum is off by
    # more than 0.01; omitting them stores no SUMM rows at all.
    import shutil
    sys.path.insert(0, str(ROOT / "scripts"))
    import store_mcc

    db = tmp_path / "mcc.db"
    shutil.copy(DB, db)
    # Start clean for the synthetic test dates: the live DB now holds
    # a real Nov 23 McClellan row, and the no---summ assertion below
    # needs Nov 23 to start without one (Nov 21/22 are weekend days
    # and can never hold real rows, but clearing all three keeps the
    # test independent of whatever the live DB holds).
    conn = dd.connect(db)
    conn.execute("DELETE FROM observations WHERE date IN "
                 "('2026-11-21', '2026-11-22', '2026-11-23')")
    conn.commit()
    conn.close()
    # A clean day, identity exact: 2026-11-21 SUMM -600.0, prior
    # -524.819, OSC -75.181.
    store_mcc.store_mcc(db, "2026-11-21", 1000000, 4000000, -75.181,
                        -241.738, summ=-600.0, prior_summ=-524.819)
    conn = dd.connect(db)
    o = dd.observations(conn)
    conn.close()
    assert float(o.loc["2026-11-21", "mcc_summ"]) == pytest.approx(-600.0)
    assert float(o.loc["2026-11-21", "mcc_summ_prior"]) == pytest.approx(
        -524.819)
    assert capsys.readouterr().err == ""
    # Identity off by 1.0: warns, still stores.
    store_mcc.store_mcc(db, "2026-11-22", 1000000, 4000000, -10.0,
                        -75.181, summ=-500.0, prior_summ=-600.0)
    assert "warning" in capsys.readouterr().err
    conn = dd.connect(db)
    o = dd.observations(conn)
    conn.close()
    assert float(o.loc["2026-11-22", "mcc_summ"]) == pytest.approx(-500.0)
    # No --summ: the five original observations only, no SUMM rows.
    store_mcc.store_mcc(db, "2026-11-23", 1000000, 4000000, -5.0, -10.0)
    conn = dd.connect(db)
    o = dd.observations(conn)
    conn.close()
    assert "2026-11-23" not in o["mcc_summ"].dropna().index


def test_static_export_mcc(obs):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_static

    out = build_static.main()
    d = json.loads(out.read_text())
    mcc = d["mcc"]["latest"]
    # Latest day derived from the stored values, never pinned.
    # The export rounds dvol_pct to 2dp and change to 3dp.
    s = obs["mcc_osc"].dropna().sort_index()
    last = s.index[-1]
    up = float(obs["nyse_up_volume"].dropna().loc[last])
    down = float(obs["nyse_down_volume"].dropna().loc[last])
    osc = float(s.loc[last])
    prior = float(obs["mcc_osc_prior"].dropna().loc[last])
    assert mcc["date"] == str(last.date())
    assert mcc["dvol_pct"] == pytest.approx(dvol_pct(up, down), abs=0.01)
    assert mcc["mcc_osc"] == pytest.approx(osc)
    assert mcc["prior_mcc_osc"] == pytest.approx(prior)
    assert mcc["change"] == pytest.approx(osc - prior, abs=0.001)
    assert mcc["up_volume"] == pytest.approx(up)
    assert mcc["down_volume"] == pytest.approx(down)
    # Second card row: SUMM + prior + change, same latest day.
    summ = float(obs["mcc_summ"].dropna().loc[last])
    prior_summ = float(obs["mcc_summ_prior"].dropna().loc[last])
    assert mcc["summ"] == pytest.approx(summ)
    assert mcc["prior_summ"] == pytest.approx(prior_summ)
    assert mcc["summ_change"] == pytest.approx(summ - prior_summ, abs=0.001)
    # summ_history: one row per day with a stored SUMM value (164
    # after the backfill, growing with each new McClellan read),
    # Nov 19/20 pinned exactly.
    hist = {r["date"]: r["summ"] for r in d["mcc"]["summ_history"]}
    assert len(hist) == len(obs["mcc_summ"].dropna())
    assert hist["2026-03-31"] == pytest.approx(85.986)
    assert hist["2026-11-19"] == pytest.approx(-283.081)
    assert hist["2026-11-20"] == pytest.approx(-524.819)

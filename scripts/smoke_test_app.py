"""Headless smoke test for the Streamlit app: render every page with
Streamlit's AppTest harness and fail on any exception.

Run: venv\\Scripts\\python.exe scripts\\smoke_test_app.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from streamlit.testing.v1 import AppTest  # noqa: E402

PAGES = [
    "Market Overview",
    "Macro & Regime",
    "Market Breadth",
    "Moving Averages",
    "Extreme Values",
    "Historical Analysis",
    "Data Explorer",
]


def main() -> int:
    at = AppTest.from_file(str(ROOT / "app.py"))
    at.run(timeout=180)
    failed = False
    if at.exception:
        print("Market Overview FAILED:", at.exception)
        failed = True
    else:
        print("Market Overview: OK")
    for page in PAGES[1:]:
        at.sidebar.radio[0].set_value(page).run(timeout=180)
        if at.exception:
            print(f"{page} FAILED:", at.exception)
            failed = True
        else:
            print(f"{page}: OK")
    # Spot-check Macro & Regime page content
    at.sidebar.radio[0].set_value("Macro & Regime").run(timeout=180)
    m_texts = " ".join(
        getattr(m, "value", "") or ""
        for m in list(at.markdown) + list(at.caption) + list(at.subheader)
    )
    for needle in ("Credit Spreads", "Leadership", "Volatility, Chop", "Liquidity",
                   "Breadth Thrusts", "Structural Trend", "Quant Fragility"):
        print(f"  Macro contains {needle!r}: {needle in m_texts}")
        if needle not in m_texts:
            failed = True
    # Spot-check rendered content on Overview page
    at.sidebar.radio[0].set_value("Market Overview").run(timeout=180)
    texts = " ".join(
        getattr(m, "value", "") or ""
        for m in list(at.markdown) + list(at.caption) + list(at.subheader)
    )
    for needle in ("As of", "What Changed Today", "Fear & Greed", "McC OSC", "SUMM Index",
                   "Bear Catcher", "Top Gauge", "Hindenburg Omen",
                   "Yield Curve", "Absolute Momentum", "Bottom Signals",
                   "Gold vs. Equities", "Moving averages vs price"):
        print(f"  Overview contains {needle!r}: {needle in texts}")
        if needle not in texts:
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

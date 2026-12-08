"""Headless smoke test for the Streamlit app: render every page with
Streamlit's AppTest harness and fail on any exception.

Run: ./venv/bin/python scripts/smoke_test_app.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from streamlit.testing.v1 import AppTest  # noqa: E402

PAGES = ["Market Overview", "Market Breadth", "Moving Averages",
         "Extreme Values", "Historical Analysis", "Data Explorer",
         "Events & Notes"]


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
    # Spot-check rendered content on the Overview page.
    at.sidebar.radio[0].set_value("Market Overview").run(timeout=180)
    texts = " ".join(getattr(m, "value", "") or ""
                     for m in list(at.markdown) + list(at.caption)
                     + list(at.subheader))
    for needle in ("As of", "Fear & Greed", "McC OSC", "SUMM Index",
                   "Bear Catcher", "Top Gauge", "Hindenburg Omen",
                   "Yield Curve", "Moving averages vs price"):
        print(f"  contains {needle!r}: {needle in texts}")
        if needle not in texts:
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

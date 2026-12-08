"""Pure parsers, validators, and bot-challenge detectors for local browser sync.

No network or Playwright imports here — every parser takes raw HTML or visible
page text and returns a validated dict or raises ParseError / BotChallengeError.
This keeps every parsing rule 100% unit-testable against real and adversarial
fixtures (holidays, half-days, Cloudflare challenges, missing values, renamed
labels, revised numbers).
"""
from __future__ import annotations

import datetime as dt
import re
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

ET = ZoneInfo("America/New_York")


class SyncError(Exception):
    """Base error for local sync parsing/validation."""


class BotChallengeError(SyncError):
    """Raised when a site presents a Cloudflare/CAPTCHA/bot-check gate."""


class ParseError(SyncError):
    """Raised when expected fields or dates cannot be verified from source."""


# Ordered markers for Cloudflare / Akamai / PerimeterX / CAPTCHA gates.
_CHALLENGE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Cloudflare challenge", re.compile(r"just a moment\.\.\.|attention required!\s*\|\s*cloudflare|cf-browser-verification|challenges\.cloudflare\.com|checking your browser before accessing", re.I)),
    ("CAPTCHA gate", re.compile(r"g-recaptcha|h-captcha|cf-turnstile|please verify you are a human|verify you are human|are you a robot|press\s*&\s*hold", re.I)),
    ("Access denied / WAF block", re.compile(r"<title>[^<]*access denied[^<]*</title>|errors\.edgesuite\.net|incapsula incident id|request unsuccessful\. incapsula", re.I)),
]


def detect_bot_challenge(content: str, title: str = "") -> str | None:
    """Return a human-readable block reason if content is a bot/CAPTCHA gate."""
    haystack = f"<title>{title}</title>\n{content or ''}"
    for label, pat in _CHALLENGE_PATTERNS:
        if pat.search(haystack):
            return label
    return None


def today_et() -> dt.date:
    return dt.datetime.now(ET).date()


_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_DATE_PATTERNS = [
    # ISO: 2026-12-07
    re.compile(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b"),
    # Month DD, YYYY: December 7, 2026 / Dec. 7, 2026 / Dec 07 2026
    re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})\b"),
    # DD-Mon-YYYY or DD Mon YYYY: 07-Dec-2026 / 7 December 2026
    re.compile(r"\b(\d{1,2})[-\s]([A-Za-z]{3,9})\.?[-\s,]+(20\d{2})\b"),
    # US numeric: 12/07/2026 or 12/7/26
    re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d{2}|\d{2})\b"),
]


def parse_source_date(text: str, max_date: dt.date | None = None,
                      min_year: int = 2024) -> str:
    """Extract and validate a YYYY-MM-DD market date from source text.

    Rejects dates in the future (> max_date, default today ET) and dates
    before `min_year`. Never guesses today's date when none is found.
    """
    if not text or not text.strip():
        raise ParseError("empty text; cannot parse date")
    cap = max_date or today_et()
    candidates: list[dt.date] = []

    # 1. ISO
    for m in _DATE_PATTERNS[0].finditer(text):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            candidates.append(dt.date(y, mo, d))
        except ValueError:
            pass

    # 2. Month DD, YYYY
    for m in _DATE_PATTERNS[1].finditer(text):
        mo = _MONTH_MAP.get(m.group(1).lower())
        if mo:
            try:
                candidates.append(dt.date(int(m.group(3)), mo, int(m.group(2))))
            except ValueError:
                pass

    # 3. DD-Mon-YYYY
    for m in _DATE_PATTERNS[2].finditer(text):
        mo = _MONTH_MAP.get(m.group(2).lower())
        if mo:
            try:
                candidates.append(dt.date(int(m.group(3)), mo, int(m.group(1))))
            except ValueError:
                pass

    # 4. MM/DD/YYYY or MM/DD/YY
    for m in _DATE_PATTERNS[3].finditer(text):
        mo, d, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000
        try:
            candidates.append(dt.date(y, mo, d))
        except ValueError:
            pass

    if not candidates:
        raise ParseError(f"no valid date found in snippet: {text[:120]!r}")

    valid = [c for c in candidates if c.year >= min_year and c <= cap]
    if not valid:
        raise ParseError(
            f"parsed date(s) {[c.isoformat() for c in candidates]} outside "
            f"[{min_year}-01-01, {cap.isoformat()}]"
        )
    return valid[0].isoformat()


def _parse_number(raw: str, label: str = "value") -> float:
    """Parse a formatted numeric token (commas, +, unicode minus) strictly."""
    if raw is None:
        raise ParseError(f"{label}: missing value")
    s = str(raw).strip()
    if not s or s.upper() in ("N/A", "NA", "--", "—", "-", "NULL", "NAN"):
        raise ParseError(f"{label}: missing/sentinel token {s!r}")
    s = s.replace(",", "").replace("\u2212", "-").replace("\u2013", "-").replace("%", "").strip()
    try:
        v = float(s)
    except ValueError as e:
        raise ParseError(f"{label}: non-numeric token {raw!r}") from e
    if v != v or v in (float("inf"), float("-inf")):
        raise ParseError(f"{label}: non-finite float {raw!r}")
    return v


def _html_to_text(content: str) -> str:
    if "<" in content and ">" in content:
        soup = BeautifulSoup(content, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        return soup.get_text("\n", strip=True)
    return content


# ------------------------------------------------------------------ WSJ Diary
def parse_wsj_diary(content: str, title: str = "",
                    max_date: dt.date | None = None) -> dict:
    """Parse WSJ Market Diary NYSE table: date, highs, lows, issues.

    Accepts either raw HTML or rendered page text. Targets the NYSE block
    specifically (never Nasdaq or NYSE American) and extracts the LATEST
    column (first numeric value on each row).
    """
    block = detect_bot_challenge(content, title)
    if block:
        raise BotChallengeError(f"WSJ Market Diary blocked: {block}")

    text = _html_to_text(content)
    if not text.strip():
        raise ParseError("WSJ Market Diary: empty page content")

    # Find date near "Diaries" / "Markets Diary" / "LATEST CLOSE" / "NYSE" (skip top nav ticker bar).
    date_ctx = text[:2500]
    m_hdr = re.search(
        r"(?:markets\s+diary|diaries|latest\s+close)[^\n]{0,200}",
        text, re.I
    )
    if m_hdr:
        date_ctx = text[max(0, m_hdr.start() - 120): m_hdr.end() + 400]
    try:
        date_str = parse_source_date(date_ctx, max_date=max_date)
    except ParseError:
        date_str = parse_source_date(text, max_date=max_date)

    # Isolate NYSE section: from "NYSE" (not "NYSE American") up to "NASDAQ" / "NYSE American".
    nyse_section = None
    for m in re.finditer(r"\bNYSE\b(?!\s+American)", text):
        tail = text[m.start(): m.start() + 3500]
        if re.search(r"Issues\s+Traded", tail, re.I) and re.search(r"New\s+Highs", tail, re.I):
            stop = re.search(r"\b(?:NASDAQ|NYSE\s+American|AMEX)\b", tail[10:], re.I)
            nyse_section = tail[: stop.start() + 10] if stop else tail
            break
    if nyse_section is None:
        # Fallback: try HTML table parsing if text layout separated headers.
        if "<table" in content.lower():
            nyse_section = _extract_wsj_nyse_table_text(content)
    if not nyse_section:
        raise ParseError("WSJ Market Diary: could not locate NYSE Issues/Highs/Lows section")

    def _first_int(label_regex: str, field_name: str) -> int:
        pat = re.compile(label_regex + r"[\s:]*([0-9][0-9,]*)\b", re.I)
        m = pat.search(nyse_section)
        if not m:
            raise ParseError(f"WSJ Market Diary: missing {field_name} in NYSE section")
        return int(round(_parse_number(m.group(1), field_name)))

    issues = _first_int(r"Issues\s+Traded", "issues")
    highs = _first_int(r"New\s+Highs", "highs")
    lows = _first_int(r"New\s+Lows", "lows")

    # Sanity guards: NYSE issues traded is ~2,500-3,500 (never share volume in millions).
    if not (500 <= issues <= 10000):
        raise ParseError(f"WSJ Market Diary: implausible NYSE issues traded={issues}")
    if highs < 0 or lows < 0 or highs > issues or lows > issues:
        raise ParseError(
            f"WSJ Market Diary: implausible counts highs={highs}, lows={lows}, issues={issues}"
        )

    return {"date": date_str, "highs": highs, "lows": lows, "issues": issues}


def _extract_wsj_nyse_table_text(html: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for tbl in soup.find_all("table"):
        t = tbl.get_text(" ", strip=True)
        if re.search(r"\bNYSE\b(?!\s+American)", t) and re.search(r"Issues\s+Traded", t, re.I):
            rows = []
            for tr in tbl.find_all("tr"):
                cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
                if cells:
                    rows.append(" ".join(cells))
            return "\n".join(rows)
    return None


# ------------------------------------------------------------------ StockCharts
def parse_stockcharts_quote(content: str, symbol: str, title: str = "",
                            max_date: dt.date | None = None) -> dict:
    """Parse StockCharts quote header (`Last` + date) for $NAHL or $BPNYA.

    Handles both live DOM text and raw HTML. Never accepts '--', 'N/A', or
    missing dates.
    """
    sym = symbol.upper().lstrip("$")
    block = detect_bot_challenge(content, title)
    if block:
        raise BotChallengeError(f"StockCharts ${sym} blocked: {block}")

    text = _html_to_text(content)
    if not text.strip():
        raise ParseError(f"StockCharts ${sym}: empty page content")

    # Verify the page is actually for the requested symbol.
    if f"${sym}" not in text.upper() and f"${sym}" not in (title or "").upper():
        raise ParseError(f"StockCharts ${sym}: symbol ${sym} not found in page")

    # Try structured Last/Close label patterns first.
    close_val: float | None = None
    num_tok = r"([+\-\u2212]?\d[\d,]*(?:\.\d+)?)"
    patterns = [
        # e.g. "Last: -124.00" or "Last\n-124" or "Close: 40.04"
        re.compile(r"\bLast\b[\s:]*?" + num_tok, re.I),
        re.compile(r"\bClose\b[\s:]*?" + num_tok, re.I),
        # JSON / attribute embedded in HTML
        re.compile(r'"last"\s*:\s*' + num_tok, re.I),
        # Symbol header followed shortly by price: "$NAHL ... -124.00"
        re.compile(r"\$" + re.escape(sym) + r"[^\n]{0,80}\n\s*" + num_tok, re.I),
    ]
    for pat in patterns:
        m = pat.search(text) or pat.search(content)
        if m:
            try:
                close_val = _parse_number(m.group(1), f"${sym} close")
                break
            except ParseError:
                continue

    if close_val is None:
        raise ParseError(f"StockCharts ${sym}: could not find Last/Close value")

    # Range sanity checks per symbol.
    if sym == "BPNYA" and not (0.0 <= close_val <= 100.0):
        raise ParseError(f"StockCharts $BPNYA: close {close_val} outside [0, 100]")
    if sym == "NAHL" and not (-5000.0 <= close_val <= 5000.0):
        raise ParseError(f"StockCharts $NAHL: close {close_val} outside [-5000, 5000]")

    # Date extraction: search near "As of" / "Updated" / symbol header, then full text
    # (SC3 places ~14 KB of dropdown options before the quote summary).
    m_date = re.search(
        r"(?:as\s+of|updated|last\s+trade|close|date)[^\n]{0,160}",
        text, re.I
    )
    date_ctx = text[m_date.start(): m_date.end() + 160] if m_date else text
    try:
        date_str = parse_source_date(date_ctx, max_date=max_date)
    except ParseError:
        date_str = parse_source_date(text, max_date=max_date)

    return {"symbol": f"${sym}", "date": date_str, "close": float(close_val)}


# ------------------------------------------------------------------ McClellan
def parse_mcoscillator(content: str, title: str = "",
                       max_date: dt.date | None = None) -> dict:
    """Parse mcoscillator.com/market_breadth_data NYSE table.

    Extracts: date, up_volume (000s), down_volume (000s), osc, prior_osc,
    summ (optional if missing on page), prior_summ (optional).
    Stores OSC and SUMM as published — never recomputes them.
    """
    block = detect_bot_challenge(content, title)
    if block:
        raise BotChallengeError(f"mcoscillator.com blocked: {block}")

    text = _html_to_text(content)
    if not text.strip():
        raise ParseError("mcoscillator.com: empty page content")

    # Isolate NYSE table section (starting at "NYSE: MM/DD/YYYY" or "NYSE").
    nyse_text = text
    m_nyse = re.search(r"\bNYSE\s*:\s*\d{1,2}/\d{1,2}/\d{2,4}", text, re.I) or re.search(r"\bNYSE\b", text, re.I)
    if m_nyse:
        tail = text[m_nyse.start():]
        m_stop = re.search(r"\b(?:NASDAQ|DJIA\s+Close)\b", tail[4:], re.I)
        nyse_text = tail[: m_stop.start() + 4] if m_stop else tail[:4000]

    # Normalize mcoscillator.com's split integer / decimal table cells:
    # e.g. "McC OSC\t3\t. 683" -> "McC OSC 3.683", "SUMM Index\t-190\t. 340" -> "SUMM Index -190.340".
    nyse_norm = re.sub(r"([+\-\u2212]?\d[\d,]*)\s*\.\s+(\d+)", r"\1.\2", nyse_text)
    nyse_norm = re.sub(r"([+\-\u2212]?\d[\d,]*)\s+\.(\d+)", r"\1.\2", nyse_norm)

    # Parse date from NYSE header or top of page.
    date_str = None
    for ctx in (nyse_norm[:1200], text[:2500]):
        try:
            date_str = parse_source_date(ctx, max_date=max_date)
            break
        except ParseError:
            continue
    if not date_str:
        raise ParseError("mcoscillator.com: could not parse market date")

    num_tok = r"([+\-\u2212]?\d[\d,]*(?:\.\d+)?)"

    def _find_num(patterns: list[str], field: str, required: bool = True) -> float | None:
        for pat in patterns:
            m = re.search(pat + r"[\s:=]*?" + num_tok, nyse_norm, re.I)
            if m:
                return _parse_number(m.group(1), field)
        if required:
            raise ParseError(f"mcoscillator.com: missing {field} in NYSE table")
        return None

    # Volume(000s): either labeled "Advancing Volume (000s): X" OR live table
    # row "Advances <issues> <up_vol>" / "Declines <issues> <down_vol>".
    up_vol = _find_num([
        r"Adv(?:ancing)?\.?\s*Vol(?:ume)?(?:\s*\(000s?\))?",
        r"Up\s*Vol(?:ume)?(?:\s*\(000s?\))?",
    ], "up_volume", required=False)
    if up_vol is None:
        m_adv = re.search(r"\bAdvances\b\s+[\d,]+\s+([\d,]+(?:\.\d+)?)", nyse_norm, re.I)
        if m_adv:
            up_vol = _parse_number(m_adv.group(1), "up_volume")
    if up_vol is None:
        raise ParseError("mcoscillator.com: missing up_volume in NYSE table")

    down_vol = _find_num([
        r"Dec(?:lining)?\.?\s*Vol(?:ume)?(?:\s*\(000s?\))?",
        r"Down\s*Vol(?:ume)?(?:\s*\(000s?\))?",
        r"Dn\s*Vol(?:ume)?(?:\s*\(000s?\))?",
    ], "down_volume", required=False)
    if down_vol is None:
        m_dec = re.search(r"\bDeclines\b\s+[\d,]+\s+([\d,]+(?:\.\d+)?)", nyse_norm, re.I)
        if m_dec:
            down_vol = _parse_number(m_dec.group(1), "down_volume")
    if down_vol is None:
        raise ParseError("mcoscillator.com: missing down_volume in NYSE table")

    # Prior OSC / OSC: match "Prior" carefully before generic "McC OSC".
    prior_osc = _find_num([
        r"Prior\s+(?:McC(?:lellan)?\s+)?(?:A-?D\s+)?Osc(?:illator)?",
        r"Prev(?:ious)?\s+(?:McC(?:lellan)?\s+)?(?:A-?D\s+)?Osc(?:illator)?",
    ], "prior_osc", required=False)
    osc = _find_num([
        r"(?<!Prior\s)(?<!Previous\s)McC(?:lellan)?\s+(?:A-?D\s+)?Osc(?:illator)?",
        r"(?<!Prior\s)McC\s+OSC",
    ], "osc", required=True)

    # If the page lists OSC and Prior on the same line: "McC A-D OSC  -193.396  -130.579"
    if prior_osc is None:
        m_pair = re.search(
            r"McC(?:lellan)?\s+(?:A-?D\s+)?Osc(?:illator)?[\s:]*?"
            + num_tok + r"[\s,|]+?" + num_tok,
            nyse_norm, re.I
        )
        if m_pair:
            osc = _parse_number(m_pair.group(1), "osc")
            prior_osc = _parse_number(m_pair.group(2), "prior_osc")
    if prior_osc is None:
        raise ParseError("mcoscillator.com: missing prior_osc in NYSE table")

    prior_summ = _find_num([
        r"Prior\s+(?:McC(?:lellan)?\s+)?(?:A-?D\s+)?Summ(?:ation)?(?:\s+Index)?",
        r"Prev(?:ious)?\s+(?:McC(?:lellan)?\s+)?(?:A-?D\s+)?Summ(?:ation)?(?:\s+Index)?",
    ], "prior_summ", required=False)
    summ = _find_num([
        r"(?<!Prior\s)(?<!Previous\s)(?:McC(?:lellan)?\s+)?(?:A-?D\s+)?Summ(?:ation)?(?:\s+Index)?",
    ], "summ", required=False)
    if summ is not None and prior_summ is None:
        m_spair = re.search(
            r"(?:McC(?:lellan)?\s+)?(?:A-?D\s+)?Summ(?:ation)?(?:\s+Index)?[\s:]*?"
            + num_tok + r"[\s,|]+?" + num_tok,
            nyse_norm, re.I
        )
        if m_spair:
            summ = _parse_number(m_spair.group(1), "summ")
            prior_summ = _parse_number(m_spair.group(2), "prior_summ")

    assert up_vol is not None and down_vol is not None
    if up_vol < 0 or down_vol < 0 or (up_vol + down_vol) <= 0:
        raise ParseError(
            f"mcoscillator.com: invalid volumes up={up_vol}, down={down_vol}"
        )

    warnings: list[str] = []
    if summ is not None and prior_summ is not None and osc is not None:
        gap = summ - (prior_summ + osc)
        if abs(gap) > 0.01:
            warnings.append(
                f"SUMM identity off by {gap:+.3f} "
                f"(summ={summ} vs prior_summ={prior_summ} + osc={osc}); "
                f"stored as published"
            )

    return {
        "date": date_str,
        "up_volume": float(up_vol),
        "down_volume": float(down_vol),
        "osc": float(osc),
        "prior_osc": float(prior_osc),
        "summ": None if summ is None else float(summ),
        "prior_summ": None if prior_summ is None else float(prior_summ),
        "warnings": warnings,
    }

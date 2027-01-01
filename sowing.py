"""Sowing-date choices for a crop: an exact date, 'around this time' (half-month) or 'not decided yet'.

Plain Python (no Streamlit). Rules that keep the numbers honest:
- exact  : the date the farmer has fixed or already sown. Alerts treat it as firm.
- approx : the middle of the chosen half-month. Alerts are marked "~" until the real date is recorded.
- none   : no date at all. The crop plan (DPR) shows days after sowing only; the field team gets one reminder to ask for the date.
"""
from __future__ import annotations

import datetime as dt

MODES = ["exact", "approx", "none"]
PAST_DAYS = 60      # the exact date may be up to this many days in the past
AHEAD_DAYS = 365    # ... and up to this many days ahead

MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    "hi": ["जनवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "bn": ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"],
}
HALF = {"en": ("1st half of", "2nd half of"), "hi": ("पहले पखवाड़े,", "दूसरे पखवाड़े,"), "bn": ("প্রথম পক্ষ,", "দ্বিতীয় পক্ষ,")}


def date_range(today: dt.date) -> tuple[dt.date, dt.date]:
    return today - dt.timedelta(days=PAST_DAYS), today + dt.timedelta(days=AHEAD_DAYS)


def clamp(d: dt.date, today: dt.date) -> dt.date:
    lo, hi = date_range(today)
    return min(max(d, lo), hi)


def half_months(today: dt.date) -> list[tuple[str, dt.date]]:
    """[(key 'YYYY-MM-1' or 'YYYY-MM-2', middle date)] from about a month ago to a year ahead."""
    out = []
    y, m = today.year, today.month
    # start one month back
    m -= 1
    if m == 0:
        y, m = y - 1, 12
    for _ in range(14):
        for h, day in ((1, 8), (2, 23)):
            out.append((f"{y:04d}-{m:02d}-{h}", dt.date(y, m, day)))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    lo, hi = date_range(today)
    return [(k, d) for k, d in out if lo <= d <= hi]


def half_label(key: str, lang: str) -> str:
    y, m, h = key.split("-")
    return f"{HALF[lang][int(h) - 1]} {MONTHS[lang][int(m) - 1]} {y}"


def nearest_half(keys: list[tuple[str, dt.date]], target: dt.date) -> int:
    """Index of the half-month whose middle is closest to `target`."""
    return min(range(len(keys)), key=lambda i: abs((keys[i][1] - target).days)) if keys else 0


def usual_time(mmdd: str, lang: str) -> str:
    """'around 2nd half of June' from a 'MM-DD' text."""
    m, d = (int(x) for x in mmdd.split("-"))
    return f"{HALF[lang][0 if d <= 15 else 1]} {MONTHS[lang][m - 1]}"


def season_year(season: str, d: dt.date) -> int:
    """The year a crop season is counted in. Rabi runs Nov to Mar, so a Jan-May rabi date belongs to the year before."""
    if season == "rabi" and d.month < 6:
        return d.year - 1
    return d.year


def resolve(sow: dict | None, default: dt.date) -> tuple[str, dt.date | None]:
    """(mode, date) from the form value. Unknown or missing = 'none'."""
    if not sow or sow.get("mode") not in MODES:
        return "none", None
    mode, d = sow["mode"], sow.get("date")
    if mode == "none" or d is None:
        return "none", None
    return mode, d

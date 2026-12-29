"""Festival and day wishes for the Monday message.

Rule (so a wish is never repeated): every festival is wished on ONE Monday - the Monday nearest to it.
Before the festival the wish says "this week"; after it, "hope it was joyful". If two festivals want the same
Monday, the one with the higher priority gets it and the other is dropped (never pushed to a second Monday
more than 4 days away, never wished twice). The list is kb/greetings.csv (2027) - edit it any time; it is plain text.
Lunar-calendar dates were taken from the official state holiday lists / panchang sites; Eid and Muharram depend on moon sighting
and can move by a day.
"""
from __future__ import annotations

import csv
import datetime as dt
from functools import lru_cache
from pathlib import Path

import i18n

MAX_DIST = 4
FILE = Path(__file__).parent / "kb" / "greetings.csv"


@lru_cache(maxsize=1)
def load() -> list[dict]:
    if not FILE.exists():
        return []
    out = []
    with open(FILE, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                r["d"] = dt.date.fromisoformat(r["date"].strip())
                r["prio"] = int(r["priority"])
            except (KeyError, ValueError):
                continue
            r["st"] = {s.strip() for s in r["states"].split("|") if s.strip()}
            out.append(r)
    return out


def _mondays(d: dt.date) -> list[dt.date]:
    """Mondays within MAX_DIST days of d, nearest first."""
    prev = d - dt.timedelta(days=d.weekday())
    nxt = prev + dt.timedelta(days=7)
    c = [m for m in (prev, nxt) if abs((d - m).days) <= MAX_DIST]
    return sorted(c, key=lambda m: abs((d - m).days))


@lru_cache(maxsize=64)
def assignment(states: frozenset | None) -> dict:
    """Monday -> festival row, for the states given (None = every state)."""
    rows = [r for r in load() if states is None or (r["st"] & states)]
    taken: dict[dt.date, dict] = {}
    for r in sorted(rows, key=lambda r: (-r["prio"], r["d"])):
        for m in _mondays(r["d"]):
            if m not in taken:
                taken[m] = r
                break
    return taken


def for_monday(monday: dt.date, states, lang: str) -> str:
    """One warm line for this Monday, or ''."""
    st = frozenset(states) if states else None
    r = assignment(st).get(monday)
    if not r:
        return ""
    ui = i18n.UI[lang]
    name = r["name_" + lang] or r["name_en"]
    before = r["d"] >= monday
    key = ("gr_up_" if before else "gr_re_") + (r["kind"] if r["kind"] in ("festival", "solemn", "day") else "festival")
    return ui[key].format(name=name)

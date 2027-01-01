"""Reviewed crop-combination advice, read from CSV files in kb/ (data only - no code change to update).

Files (all optional; a missing or empty file simply shows nothing):
  kb/combos_together.csv  crop_a, crop_b, mode, verdict, reason, season, zone, ratio, note_en, note_hi, note_bn, action_en, action_hi, action_bn, source, checked_by, status
  kb/combos_next.csv      crop_first, crop_after, verdict, reason, gap, zone, note_en, note_hi, note_bn, action_en, action_hi, action_bn, source, checked_by, status
  kb/zone_fit.csv         zone, crop, season, fit, limiting, irrigation, note_en, note_hi, note_bn, source, checked_by, status
  kb/soil_limits.csv      crop, ph_min, ph_max, ec, waterlog, drought, texture, note_en, note_hi, note_bn, source, checked_by, status

Only rows with status = reviewed are ever shown to farmers. Draft rows are ignored.
tools/import_combos.py builds these files from the filled Excel template.
Verdict codes: together -> good | care | avoid ; next -> good | care | avoid.
"""
from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

KB = Path(__file__).parent / "kb"


def _read(name: str) -> list[dict]:
    p = KB / name
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return [r for r in rows if (r.get("status") or "").strip().lower() == "reviewed"]


@lru_cache(maxsize=1)
def _load() -> dict:
    return {"together": _read("combos_together.csv"), "next": _read("combos_next.csv"),
            "zone_fit": _read("zone_fit.csv"), "soil": _read("soil_limits.csv")}


def reload() -> None:
    _load.cache_clear()


def _txt(r: dict, field: str, lang: str) -> str:
    """Text in the user's language; English when that column is empty."""
    return (r.get(f"{field}_{lang}") or r.get(f"{field}_en") or "").strip()


def _match(cell: str, value: str) -> bool:
    cell = (cell or "").strip().lower()
    return cell in ("", "all") or cell == value


def available() -> bool:
    d = _load()
    return any(d.values())


def zone_fit(zone: str, crop: str, season: str) -> dict | None:
    """Reviewed zone-specific rating (good / possible / poor) that replaces the general season fit."""
    for r in _load()["zone_fit"]:
        if r["zone"] == zone and r["crop"] == crop and r["season"] == season and r.get("fit") in ("good", "possible", "poor"):
            return r
    return None


def advise(crops: list[str], season_of: dict[str, str], zone: str, ph: float | None, lang: str) -> dict:
    """For the crops chosen in one plan. Returns lists of short texts:
    also_consider, avoid, soil.  Everything is reviewed data; with no data the lists are empty."""
    d = _load()
    chosen = set(crops)
    also, avoid, soil = [], [], []
    seen = set()

    def add(bucket, key, text):
        if key not in seen and text:
            seen.add(key)
            bucket.append(text)

    for r in d["together"]:
        a, b = r["crop_a"], r["crop_b"]
        if a not in chosen and b not in chosen:
            continue
        season = season_of.get(a) or season_of.get(b) or ""
        if not (_match(r.get("zone"), zone) and _match(r.get("season"), season)):
            continue
        both = a in chosen and b in chosen
        v = (r.get("verdict") or "").strip().lower()
        body = _txt(r, "note", lang)
        act = _txt(r, "action", lang)
        ratio = (r.get("ratio") or "").strip()
        text = {"a": a, "b": b, "note": body, "action": act, "ratio": ratio, "mode": r.get("mode", "")}
        if v == "avoid" and both:
            add(avoid, ("t", a, b), text)
        elif v == "good" and not both:
            other = b if a in chosen else a
            add(also, ("t", a, b), dict(text, other=other))
    for r in d["next"]:
        first, after = r["crop_first"], r["crop_after"]
        if not (_match(r.get("zone"), zone)):
            continue
        v = (r.get("verdict") or "").strip().lower()
        text = {"a": first, "b": after, "note": _txt(r, "note", lang), "action": _txt(r, "action", lang), "gap": r.get("gap", "")}
        if first in chosen and v == "good":
            add(also, ("n", first, after), dict(text, other=after, next=True))
        if first in chosen and v == "avoid":
            add(avoid, ("n", first, after), dict(text, other=after, next=True))
    if ph is not None:
        for r in d["soil"]:
            if r["crop"] not in chosen:
                continue
            try:
                lo = float(r["ph_min"]) if r.get("ph_min") else None
                hi = float(r["ph_max"]) if r.get("ph_max") else None
            except ValueError:
                continue
            if (lo is not None and ph < lo) or (hi is not None and ph > hi):
                add(soil, ("s", r["crop"]), {"a": r["crop"], "note": _txt(r, "note", lang), "ph_min": lo, "ph_max": hi})
    return {"also": also, "avoid": avoid, "soil": soil}

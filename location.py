"""Location master (State > District > Block > Gram Panchayat > Village) built from the government LGD list.

No database is needed: the lists are small compressed files in kb/loc/. This module is plain Python
(no Streamlit), so it can be tested on its own.

Key rules (from the data):
- A village code is NOT unique on its own: 504 villages sit in more than one GP. A village is identified by
  (GP code, village code) -> `village_key`.
- A few GP codes appear in two blocks, so GPs are always looked up inside one block.
- Meghalaya has no Gram Panchayats. LGD lists a Traditional Local Body, which is almost always the village
  itself, so the GP step is hidden there.
"""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd

KB = Path(__file__).parent / "kb"
STATE_ABBR = {"Jharkhand": "JH", "West Bengal": "WB", "Meghalaya": "ML"}


def has_gp(state: str) -> bool:
    """False where the middle level is not a Gram Panchayat (Meghalaya)."""
    return state != "Meghalaya"


@lru_cache(maxsize=None)
def master(state: str) -> pd.DataFrame:
    abbr = STATE_ABBR[state]
    df = pd.read_csv(KB / "loc" / f"{abbr}.csv.gz", dtype=str, keep_default_na=False)
    df["priority"] = df["priority"].astype(int)
    return df


@lru_cache(maxsize=None)
def _codes() -> dict:
    out = {}
    with open(KB / "loc_codes.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[(r["level"], r["state"], r["lgd_code"])] = r["abbr"]
    return out


@lru_cache(maxsize=None)
def _aliases() -> dict:
    out = {}
    p = KB / "loc_alias.csv"
    if p.exists():
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                out[(r["level"], r["state"], r["official"])] = r["alias"]
    return out


@lru_cache(maxsize=None)
def _district_map() -> dict:
    out = {}
    with open(KB / "loc_district_map.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["lgd_code"]:
                out[(r["state"], r["regions_name"])] = (r["lgd_name"], r["lgd_code"])
    return out


def lgd_district(state: str, regions_name: str) -> tuple[str, str] | None:
    """(LGD name, LGD code) for a district of regions.csv, or None (e.g. Kolkata, proposed new districts)."""
    return _district_map().get((state, regions_name))


def label(level: str, state: str, official: str) -> str:
    """Official name, plus the spelling people usually type, so search finds both."""
    alias = _aliases().get((level, STATE_ABBR[state], official))
    return f"{official} ({alias})" if alias else official


def blocks(state: str, district_code: str, priority_only: bool = False) -> list[dict]:
    df = master(state)
    df = df[df.district_code == district_code]
    if priority_only and df.priority.max() == 1:  # only filter when the district has working blocks
        df = df[df.priority == 1]
    g = df.groupby(["block_code", "block_name"], sort=False).priority.max().reset_index()
    g = g.sort_values("block_name")
    out = []
    for r in g.itertuples():
        out.append({"code": r.block_code, "name": r.block_name, "label": label("block", state, r.block_name),
                    "abbr": _codes().get(("block", STATE_ABBR[state], r.block_code), ""), "priority": int(r.priority)})
    return out


def gps(state: str, block_code: str) -> list[dict]:
    df = master(state)
    df = df[df.block_code == block_code]
    g = df.drop_duplicates("gp_code")[["gp_code", "gp_name"]].sort_values("gp_name")
    return [{"code": r.gp_code, "name": r.gp_name} for r in g.itertuples()]


def villages(state: str, block_code: str, gp_code: str | None = None) -> list[dict]:
    """Villages of a block (Meghalaya) or of one GP. Each has a unique `key` = gp_code-village_code."""
    df = master(state)
    df = df[df.block_code == block_code]
    if gp_code:
        df = df[df.gp_code == gp_code]
    df = df.sort_values(["village_name", "village_code"])
    names = df.village_name.value_counts()
    out = []
    for r in df.itertuples():
        lab = r.village_name if names[r.village_name] == 1 else f"{r.village_name} [{r.village_code}]"
        out.append({"key": f"{r.gp_code}-{r.village_code}", "code": r.village_code, "gp_code": r.gp_code,
                    "gp_name": r.gp_name, "name": r.village_name, "label": lab})
    return out


def village_row(state: str, village_key: str) -> dict | None:
    gp, vc = village_key.split("-", 1)
    df = master(state)
    m = df[(df.gp_code == gp) & (df.village_code == vc)]
    if m.empty:
        return None
    r = m.iloc[0]
    return {"state": state, "district_code": r.district_code, "district": r.district_name, "block_code": r.block_code,
            "block": r.block_name, "gp_code": r.gp_code, "gp": r.gp_name, "village_code": r.village_code,
            "village": r.village_name, "key": village_key}


def prefix(state: str, district_code: str, block_code: str) -> str:
    """Start of a farmer ID, e.g. JH-DUM-MAS (the four-digit number is added by the register)."""
    ab = STATE_ABBR[state]
    d = _codes().get(("district", ab, district_code), "XXX")
    b = _codes().get(("block", ab, block_code), "XXX")
    return f"{ab}-{d}-{b}"


def id_ok(farmer_id: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]{2}-[A-Z]{3}-[A-Z0-9]{3,8}-\d{4,6}", (farmer_id or "").strip().upper()))


@lru_cache(maxsize=1)
def base_coords() -> dict:
    """Optional file kb/village_coords.csv: gp_code, village_code, lat, lon, status, source."""
    out = {}
    p = KB / "village_coords.csv"
    if p.exists():
        with open(p, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                try:
                    out[f"{r['gp_code']}-{r['village_code']}"] = (float(r["lat"]), float(r["lon"]), r.get("status") or "unverified")
                except (KeyError, ValueError):
                    continue
    return out


# ---- keys stored in the register (state letters are added so keys never clash between states) ----
_ABBR_STATE = {v: k for k, v in STATE_ABBR.items()}


def full_key(state: str, village_key: str) -> str:
    """Village key as saved in the sheet, e.g. JH:312345-212345."""
    return f"{STATE_ABBR[state]}:{village_key}"


def split_key(full: str) -> tuple[str, str] | None:
    """Back to (state name, village_key); None if the text is not a valid key."""
    try:
        ab, k = str(full).split(":", 1)
        return _ABBR_STATE[ab], k
    except (ValueError, KeyError):
        return None


def similar_names(name: str, candidates: list[str], cutoff: float = 0.8) -> list[str]:
    """Names that look like `name` (spelling variants, extra surname...). Used to warn about double entry."""
    import difflib
    a = re.sub(r"\s+", " ", (name or "").strip().lower())
    if len(a) < 3:
        return []
    out = []
    for c in candidates:
        b = re.sub(r"\s+", " ", (c or "").strip().lower())
        if not b:
            continue
        ta, tb = a.split(), b.split()
        if (a == b or difflib.SequenceMatcher(None, a, b).ratio() >= cutoff
                or (len(ta) > 1 and len(tb) > 1 and ta[0] == tb[0] and difflib.SequenceMatcher(None, ta[-1], tb[-1]).ratio() >= cutoff)):
            out.append(c)
    return out

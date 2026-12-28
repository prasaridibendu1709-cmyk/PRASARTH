"""Adds up the saved crop plans of many farmers into a village / GP / SHG crop plan.

Plain Python (no Streamlit) so it can be tested. Input rows come from the register's "Crops" tab.

Rules that keep the numbers honest:
- Only the LATEST plan of one farmer for one crop in one season and year counts (re-saving a plan does not double it).
- Rows saved by older versions (no farmer ID / no place codes) are counted under "unmapped", never guessed.
- Production and income are sums of each farmer's low / likely / high estimate. They are ESTIMATES from draft numbers.
- The buying list is the quantity the plans RECOMMEND. It is not confirmed demand.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from functools import lru_cache

import engine
import location

UNMAPPED = "__unmapped__"
NUM_FIELDS = ("area_acre", "yield_low_q", "yield_likely_q", "yield_high_q", "income_low", "income_likely",
              "income_high", "cost_dpr", "seed_kg", "lime_kg", "cost", "urea_kg", "dap_kg", "mop_kg", "fym_kg", "oilcake_kg")
OLD_COLS = {"urea": "urea_kg", "dap": "dap_kg", "mop": "mop_kg", "fym": "fym_kg", "oilcake": "oilcake_kg"}
DEC_PER_ACRE = 100.0
ORDER = ["fym", "urea", "dap", "mop", "oilcake", "rockp", "bonem", "ash", "lime", "gjm", "jeev",
         "wsf192", "mkp", "kno3", "cano3", "borax", "znso4", "micro", "dap2", "urea2", "jeevs", "panch", "vwash"]


def num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def has(v) -> bool:
    return v not in ("", None)


def norm(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


@lru_cache(maxsize=20000)
def _vrow(full_key: str):
    sk = location.split_key(full_key)
    return location.village_row(*sk) if sk else None


def enrich(rows: list[dict]) -> list[dict]:
    """Copy of the rows with numbers parsed and place names added (district, block, GP, village)."""
    out = []
    for r in rows:
        o = dict(r)
        for k in NUM_FIELDS:
            o[k + "_has"] = has(r.get(k))
            o[k] = num(r.get(k))
        v = _vrow(str(r.get("village_key") or ""))
        if v:
            o.update(place_ok=True, state_name=v["state"], district=v["district"], district_code=v["district_code"],
                     block=v["block"], block_code=v["block_code"], gp=v["gp"], gp_code=v["gp_code"],
                     village=v["village"], vkey=str(r["village_key"]))
        else:
            o.update(place_ok=False, state_name=str(r.get("state") or ""), district="", district_code="", block="",
                     block_code="", gp="", gp_code="", village="", vkey="")
        o["shg_label"] = str(r.get("shg") or "").strip()
        o["shg_norm"] = norm(r.get("shg"))
        out.append(o)
    return out


def latest_only(rows: list[dict]) -> list[dict]:
    """Keep the newest row for each (farmer, crop, season, year). Rows without a farmer ID are all kept."""
    keep: dict[tuple, dict] = {}
    extra = []
    for i, r in enumerate(rows):
        fid = str(r.get("farmer_id") or "").strip().upper()
        if str(r.get("status") or "").lower() in ("cancelled", "deleted", "void"):
            continue
        if not fid:
            extra.append(r)
            continue
        key = (fid, r.get("crop"), r.get("season"), str(r.get("year") or ""))
        old = keep.get(key)
        if old is None or (str(r.get("saved_at") or ""), i) >= (str(old[1].get("saved_at") or ""), old[0]):
            keep[key] = (i, r)
    return [v[1] for v in keep.values()] + extra


def filter_rows(rows: list[dict], state=None, district_code=None, block_code=None, gp_code=None, village_key=None,
                season=None, year=None, shg_norm=None, unmapped_only=False) -> list[dict]:
    out = []
    for r in rows:
        if unmapped_only:
            if r["place_ok"]:
                continue
        else:
            if state and r["state_name"] != state:
                continue
            if district_code and r["district_code"] != district_code:
                continue
            if block_code and r["block_code"] != block_code:
                continue
            if gp_code and r["gp_code"] != gp_code:
                continue
            if village_key and r["vkey"] != village_key:
                continue
        if season and r.get("season") != season:
            continue
        if year and str(r.get("year")) != str(year):
            continue
        if shg_norm and r["shg_norm"] != shg_norm:
            continue
        out.append(r)
    return out


def farmers_of(rows: list[dict]) -> int:
    """Distinct farmers (rows without an ID count one each, because they cannot be matched)."""
    ids = {str(r.get("farmer_id")).strip().upper() for r in rows if str(r.get("farmer_id") or "").strip()}
    return len(ids) + sum(1 for r in rows if not str(r.get("farmer_id") or "").strip())


def _sum(rows, k):
    return sum(r[k] for r in rows)


def totals(rows: list[dict]) -> dict:
    """Headline numbers for a set of rows."""
    with_yield = [r for r in rows if r["yield_likely_q_has"]]
    return {
        "plans": len(rows), "farmers": farmers_of(rows),
        "area_acre": _sum(rows, "area_acre"),
        "area_with_estimate_acre": _sum(with_yield, "area_acre"),
        "prod": [_sum(rows, "yield_low_q"), _sum(rows, "yield_likely_q"), _sum(rows, "yield_high_q")],
        "income": [_sum(rows, "income_low"), _sum(rows, "income_likely"), _sum(rows, "income_high")],
        "no_estimate": len(rows) - len(with_yield),
    }


def acres(acre: float) -> dict:
    return {"acre": acre, "ha": acre * engine.ACRE_HA, "decimal": acre * DEC_PER_ACRE}


def aggregate(rows: list[dict], by: str = "crop") -> list[dict]:
    """Group totals. by = 'crop' | 'village' | 'gp' | 'shg'. Each result has place, crop, season, farmers, area, prod, income."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    labels: dict[tuple, str] = {}
    for r in rows:
        if by == "village":
            pk = r["vkey"] or UNMAPPED
            lab = f"{r['village']} ({r['gp']})" if r["place_ok"] and location.has_gp(r["state_name"]) else (r["village"] or UNMAPPED)
        elif by == "gp":
            pk = (r["state_name"] + r["block_code"] + r["gp_code"]) if r["place_ok"] else UNMAPPED
            lab = (f"{r['gp']} ({r['block']})" if location.has_gp(r["state_name"]) else r["block"]) if r["place_ok"] else UNMAPPED
        elif by == "shg":
            pk = (r["vkey"] or "x") + "|" + r["shg_norm"] if r["shg_norm"] else UNMAPPED
            lab = (f"{r['shg_label']} - {r['village']}" if r["village"] else r["shg_label"]) if r["shg_norm"] else UNMAPPED
        else:
            pk, lab = "", ""
        key = (pk, r.get("crop"), r.get("season"))
        groups[key].append(r)
        labels.setdefault(key, lab)
    out = []
    for key, rs in groups.items():
        t = totals(rs)
        out.append({"place_key": key[0], "place": labels[key], "crop": key[1], "season": key[2], "farmers": t["farmers"],
                    "plans": t["plans"], "area_acre": t["area_acre"], "prod": t["prod"], "income": t["income"],
                    "no_estimate": t["no_estimate"]})
    out.sort(key=lambda g: (g["place"] == UNMAPPED, g["place"], -g["area_acre"]))
    return out


def buying_list(rows: list[dict]) -> dict:
    """Total recommended inputs: {'products': {key: kg_or_L}, 'seed': {crop: kg}}."""
    prod: dict[str, float] = defaultdict(float)
    seed: dict[str, float] = defaultdict(float)
    for r in rows:
        items = {}
        try:
            items = json.loads(r.get("inputs_json") or "{}")
        except (TypeError, ValueError):
            items = {}
        if not items:  # rows saved before version 4 only have five columns
            items = {k: r[c] for k, c in OLD_COLS.items() if r[c] > 0}
        for k, q in items.items():
            if k in engine.PRODUCTS and num(q) > 0:
                prod[k] += num(q)
        if r["lime_kg"] > 0:
            prod["lime"] += r["lime_kg"]
        if r["seed_kg"] > 0:
            seed[r.get("crop")] += r["seed_kg"]
    return {"products": dict(prod), "seed": dict(seed)}


def buying_rows(rows: list[dict], names: dict, crop_names: dict, ui: dict) -> list[dict]:
    """Display rows (product, quantity, bags, estimated cost) in a fixed order."""
    bl = buying_list(rows)
    out = []
    for key in ORDER:
        q = bl["products"].get(key, 0)
        if q > 0:
            out.append({ui["vp_c_item"]: names[key], ui["vp_c_qty"]: engine.fmt_qty(key, q), ui["vp_c_bags"]: engine.bags_text(key, q)})
    for crop, q in sorted(bl["seed"].items()):
        out.append({ui["vp_c_item"]: f"{ui['vp_seed']} - {crop_names.get(crop, crop)}", ui["vp_c_qty"]: f"{q:,.1f} kg", ui["vp_c_bags"]: "-"})
    return out


def range_text(v: list[float], money: bool = False) -> str:
    lo, mid, hi = v
    if money:
        return f"{lo:,.0f} - {mid:,.0f} - {hi:,.0f}"
    return f"{lo:,.1f} - {mid:,.1f} - {hi:,.1f}"

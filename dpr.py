"""Crop plan (DPR) logic: day-wise calendar, budget, income scenarios and the pest / disease watch.

All farm numbers come from the kb/ folder (crop_dpr.csv, schedule.csv, pests.csv) and are DRAFT until reviewed.
This module has no PDF or screen code, so it can be tested on its own.
"""
from __future__ import annotations

import csv
import datetime as dt
from functools import lru_cache
from pathlib import Path

import combos
import engine
import kbtext

KB = Path(__file__).parent / "kb"
DEFAULT_WAGE = 300  # Rs per person-day (assumption; the user can change it)
SEV_ORDER = {"H": 0, "M": 1, "L": 2}
SEASONS = ("kharif", "rabi", "zaid")
SEASON_SOW = {"kharif": "07-05", "rabi": "11-10", "zaid": "03-01"}  # default sowing day for off-season choices
YIELD_FACTOR = {"good": 1.0, "possible": 0.85, "poor": 0.6}
PROTECT_FACTOR = {"good": 1.0, "possible": 1.3, "poor": 1.5}
BASE_PREF = {"kharif": ("kharif", "zaid", "rabi"), "rabi": ("rabi", "zaid", "kharif"), "zaid": ("zaid", "rabi", "kharif")}
SPRAY_DAS = {"veg": 0.30, "flower": 0.60, "fill": 0.80}  # share of first-harvest day (approximate)
NUM_FIELDS = ["nursery_days", "first_harvest_das", "last_harvest_das", "seed_kg", "seed_price", "yield_low", "yield_likely",
              "yield_high", "price_low", "price_likely", "price_high", "machine", "irrigation", "plant_protection",
              "materials", "misc", "harvest_pd_per_q"]


def _read(name: str) -> list[dict]:
    with open(KB / name, newline="", encoding="utf-8-sig") as f:
        return [{k.strip(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(f)]


@lru_cache(maxsize=1)
def load_kb() -> dict:
    cd, sched, pests, fit = {}, {}, {}, {}
    for r in _read("crop_dpr.csv"):
        for k in NUM_FIELDS:
            r[k] = float(r[k])
        cd[(r["crop"], r["season"])] = r
    for r in _read("schedule.csv"):
        r["das_from"], r["das_to"] = int(r["das_from"]), int(r["das_to"])
        r["labour_pd"], r["every"] = float(r["labour_pd"]), int(float(r["every"] or 0))
        sched.setdefault((r["crop"], r["season"]), []).append(r)
    for r in _read("pests.csv"):
        r["das_from"], r["das_to"] = int(r["das_from"]), int(r["das_to"])
        for s in ([r["season"]] if r["season"] else [k[1] for k in cd if k[0] == r["crop"]]):
            pests.setdefault((r["crop"], s), []).append(r)
    for r in _read("season_fit.csv"):
        fit[(r["crop"], r["season"])] = (r["fit"], [c for c in r["cautions"].split(";") if c])
    return {"crop": cd, "schedule": sched, "pests": pests, "fit": fit}


def base_key(crop: str, season: str) -> tuple[str, str]:
    """The data row to use: the exact crop-season if we have it, else the crop's nearest season."""
    kb = load_kb()["crop"]
    for s in BASE_PREF[season]:
        if (crop, s) in kb:
            return (crop, s)
    raise KeyError((crop, season))


def has_dpr(crop: str, season: str) -> bool:
    return any(k[0] == crop for k in load_kb()["crop"])


def season_fit(crop: str, season: str, zone: str | None = None) -> tuple[str, list[str]]:
    """('good' | 'possible' | 'poor', caution codes). Codes are texts in kbtext.CAUTIONS.
    A reviewed row in kb/zone_fit.csv for this zone replaces the general rating (cautions stay)."""
    fit, cautions = load_kb()["fit"].get((crop, season), ("good", []))
    if zone:
        z = combos.zone_fit(zone, crop, season)
        if z:
            fit = z["fit"]
    return fit, cautions


def default_mmdd(crop: str, season: str) -> str:
    native = (crop, season) in load_kb()["crop"]
    return load_kb()["crop"][(crop, season)]["default_sow_mmdd"] if native else SEASON_SOW[season]


def default_sow_date(crop: str, season: str, today: dt.date) -> dt.date:
    mmdd = default_mmdd(crop, season)
    mm, dd = (int(x) for x in mmdd.split("-"))
    d = dt.date(today.year, mm, dd)
    if d < today - dt.timedelta(days=20):
        d = dt.date(today.year + 1, mm, dd)
    return d


# ------------------------------------------------------------------ pests ----
def pest_list(crop: str, season: str) -> list[dict]:
    try:
        key = base_key(crop, season)
    except KeyError:          # a crop without day-wise (DPR) data, such as wheat or onion: no pest list, not an error
        return []
    rows = load_kb()["pests"].get(key, [])
    return sorted(rows, key=lambda r: (SEV_ORDER[r["severity"]], r["das_from"]))


def wx_risk(trigger: str, rain_past7: float | None, rain_next3: float | None, tmax: float | None) -> bool:
    """Simple indicative rule (not a forecast model). Wet-weather problems: a wet week or rain coming.
    Hot-dry problems: hot and little rain."""
    if rain_past7 is None:
        return False
    if trigger == "wet":
        return rain_past7 >= 30 or (rain_next3 or 0) >= 20
    if trigger == "dry":
        return (tmax or 0) >= 35 and rain_past7 < 10
    return False


def top_pests(crop: str, season: str, n: int = 3, wx: dict | None = None) -> list[dict]:
    """The few problems to watch most (highest severity first). Adds `risk_now` from the weather rule."""
    out = []
    for r in pest_list(crop, season)[:n]:
        d = dict(r)
        d["risk_now"] = bool(wx) and wx_risk(r["trigger"], wx.get("past7"), wx.get("next3"), wx.get("tmax"))
        out.append(d)
    return out


# ------------------------------------------------------------------- plan ----
def _topdress_rows(entry: dict, crop: dict, fh: int) -> list[dict]:
    """Fertiliser and spray rows with the exact products and quantities from the engine plan."""
    plan = entry["plan"]
    rows = []
    for i, st in enumerate(plan["stages"]):
        items = [(k, q) for k, q in st["items"] if q > 0.0005]
        if st["days"] <= 0 or not items:
            continue
        rows.append({"das_from": st["days"], "das_to": st["days"], "op": f"topdress{min(i, 3)}",
                     "labour_pd": 1 + 0.8 * plan["area_acre"], "every": 0, "items": items, "scaled": True})
    by_stage: dict[str, list] = {}
    for sp in plan["sprays"]:
        by_stage.setdefault(sp["stage"], []).append(sp)
    for stage, sps in by_stage.items():
        das = int(round(SPRAY_DAS[stage] * fh))
        rows.append({"das_from": das, "das_to": das + 2, "op": "nutrient_spray", "labour_pd": 0.5 + 0.5 * plan["area_acre"],
                     "every": 0, "items": [(sp["product"], sp["total_qty"]) for sp in sps], "sprays": sps, "scaled": True})
    return rows


def seed_text(kg: float) -> str:
    """Seed or planting material in a form people can buy: grams below 1 kg."""
    if kg <= 0:
        return "-"
    if kg < 1:
        return f"{max(10, round(kg * 100) * 10)} g"
    return f"{kg:.1f} kg" if kg < 100 else f"{round(kg / 5) * 5:.0f} kg"


def build(report: dict, entry: dict, crop: dict, sow_date: dt.date | None, wage: float = DEFAULT_WAGE,
          prices: dict | None = None, wx: dict | None = None, date_mode: str | None = None) -> dict:
    """Everything the DPR needs, language-free (codes only; texts come from kbtext / dpr_report).

    date_mode: 'exact' (a fixed date), 'approx' (middle of a half-month, dates shown with ~) or 'none'
    (no date: only days after sowing are shown). With sow_date None the mode is always 'none'.
    """
    mode = (date_mode or ("exact" if sow_date else "none")) if sow_date else "none"
    shown_date = sow_date
    if sow_date is None:   # day numbers do not depend on the date; any reference date will do
        sow_date = default_sow_date(entry["crop"]["crop"], entry["season"], report["today"])
    kb = load_kb()
    key = base_key(entry["crop"]["crop"], entry["season"])
    meta = dict(kb["crop"][key])
    fit, cautions = season_fit(entry["crop"]["crop"], entry["season"], report.get("zone"))
    if fit != "good":  # off-season: lower yield, more plant-protection and irrigation spend
        for k in ("yield_low", "yield_likely", "yield_high"):
            meta[k] *= YIELD_FACTOR[fit]
        meta["plant_protection"] *= PROTECT_FACTOR[fit]
        if "irrigation" in cautions or "heat" in cautions:
            meta["irrigation"] *= 1.3
    acre = entry["plan"]["area_acre"]
    prices = prices or {}
    price = {k: float(prices.get(k, meta[f"price_{k}"])) for k in ("low", "likely", "high")}
    fh, he = int(meta["first_harvest_das"]), int(meta["last_harvest_das"])

    yields = {k: meta[f"yield_{k}"] * acre for k in ("low", "likely", "high")}
    rows = [dict(r) for r in kb["schedule"][key]]
    rows += _topdress_rows(entry, crop, fh)
    # basal row carries the day-0 fertiliser (and this plot's share of lime)
    base_items = [(k, q) for k, q in entry["plan"]["stages"][0]["items"] if q > 0.0005] if entry["plan"]["stages"] else []
    lime_share = report["lime_kg"] * entry["area_ha"] / report["land_ha"] if report.get("land_ha") and report.get("lime_kg") else 0
    if lime_share > 0.5:
        base_items.append(("lime", lime_share))
    for r in rows:
        r["items"] = r.get("items", [])
        if r["op"] == "basal":
            r["items"] = base_items
        if not r.get("scaled"):
            r["labour_pd"] = r["labour_pd"] * acre  # schedule.csv labour is per acre
        if r["op"] == "harvest":
            r["labour_pd"] = yields["likely"] * meta["harvest_pd_per_q"]
        r["cost"] = r["labour_pd"] * wage
        r["date_from"] = sow_date + dt.timedelta(days=r["das_from"])
        r["date_to"] = sow_date + dt.timedelta(days=r["das_to"])
    rows.sort(key=lambda r: (r["das_from"], r["das_to"]))

    labour_pd = sum(r["labour_pd"] for r in rows)
    fert_cost = entry["plan"]["cost"] + (lime_share * engine.PRODUCTS["lime"]["price"] if lime_share > 0.5 else 0)
    budget = [
        ("seed", meta["seed_kg"] * meta["seed_price"] * acre),
        ("fert", fert_cost),
        ("labour", labour_pd * wage),
        ("machine", meta["machine"] * acre),
        ("irrigation", meta["irrigation"] * acre),
        ("pp", meta["plant_protection"] * acre),
        ("materials", meta["materials"] * acre),
        ("misc", meta["misc"] * acre),
    ]
    cost = sum(v for _, v in budget)

    def scen(y, p):
        inc = y * p
        labour_cost = labour_pd * wage
        return {"yield": y, "price": p, "income": inc, "net": inc - cost, "bcr": inc / cost if cost else 0,
                "net_cash": inc - (cost - labour_cost)}  # net_cash: if the family does the work itself

    scenarios = {"low": scen(yields["low"], price["low"]), "likely": scen(yields["likely"], price["likely"]),
                 "high": scen(yields["high"], price["high"])}
    first_topdress = next((r for r in rows if r["op"].startswith("topdress")), None)
    key_dates = [("land_prep", rows[0]["date_from"])]
    nursery = next((r for r in rows if r["op"] == "nursery_sow"), None)
    if nursery:
        key_dates.append(("nursery_sow", nursery["date_from"]))
    key_dates.append(("transplant" if meta["method"] == "transplant" else "sowing", sow_date))
    if first_topdress:
        key_dates.append(("topdress1", first_topdress["date_from"]))
    key_dates += [("harvest_start", sow_date + dt.timedelta(days=fh)), ("harvest_end", sow_date + dt.timedelta(days=he))]
    key_days = [(k, (d_ - sow_date).days) for k, d_ in key_dates]

    pests = []
    for r in pest_list(entry["crop"]["crop"], entry["season"]):
        d = dict(r)
        d["date_from"] = sow_date + dt.timedelta(days=r["das_from"])
        d["date_to"] = sow_date + dt.timedelta(days=r["das_to"])
        d["risk_now"] = bool(wx) and wx_risk(r["trigger"], wx.get("past7"), wx.get("next3"), wx.get("tmax"))
        pests.append(d)

    return {
        "crop": entry["crop"]["crop"], "season": entry["season"], "meta": meta, "acre": acre, "area_ha": entry["area_ha"],
        "sow_date": shown_date, "date_mode": mode, "key_days": key_days,
        "seed_total_kg": meta["seed_kg"] * acre, "seed_cost": meta["seed_kg"] * meta["seed_price"] * acre,
        "wage": wage, "calendar": rows, "labour_pd": labour_pd, "budget": budget, "cost": cost,
        "cost_per_acre": cost / acre if acre else 0, "scenarios": scenarios, "price": price,
        "breakeven_price": cost / yields["likely"] if yields["likely"] else 0,
        "breakeven_yield": cost / price["likely"] if price["likely"] else 0,
        "key_dates": key_dates, "pests": pests, "status": meta["status"], "fit": fit, "cautions": cautions,
    }

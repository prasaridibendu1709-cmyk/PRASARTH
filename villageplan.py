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
ORDER = ["fym", "urea", "dap", "mop", "oilcake", "rockp", "bonem", "ash", "lime",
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
        o["is_group"] = str(r.get("plot_type") or "").lower() == "group"
        o["members"] = sorted({m.strip().upper() for m in str(r.get("member_ids") or "").split(";") if m.strip()})
        o["n_members"] = max(int(num(r.get("n_members")) or 1), len(o["members"]), 1) if o["is_group"] else 1
        o["group_id"] = str(r.get("group_id") or "").strip().upper()
        o["plot_no"] = str(r.get("plot_no") or "").strip()
        o["date_status"] = str(r.get("date_status") or "").strip().lower()
        o["shg_label"] = str(r.get("shg") or "").strip()
        o["shg_norm"] = norm(r.get("shg"))
        out.append(o)
    return out


def latest_only(rows: list[dict]) -> list[dict]:
    """Which saved rows count.

    New style (rows with a plot number, saved by version 6): for one farmer (or group), season, year and PLOT only the newest
    plan counts, all of its crops. Making the plan again for the same plot therefore replaces the old one, even if the crops
    changed; a different plot number is a different piece of land and is added.
    Old style (no plot number): the newest row for each (farmer, crop, season, year). Rows with neither a farmer nor a group
    are all kept (they show up as 'plans without an ID')."""
    old: dict[tuple, tuple] = {}
    newest: dict[tuple, tuple] = {}
    extra: list[dict] = []
    plotted: list[tuple] = []
    for i, r in enumerate(rows):
        if str(r.get("status") or "").lower() in ("cancelled", "deleted", "void", "replaced"):
            continue
        fid = str(r.get("farmer_id") or "").strip().upper()
        gid = str(r.get("group_id") or "").strip().upper()
        owner = fid or gid
        stamp = (str(r.get("saved_at") or ""), i)
        plot = str(r.get("plot_no") or "").strip()
        if not owner:
            extra.append(r)
        elif plot:
            key = (owner, r.get("season"), str(r.get("year") or ""), plot)
            plotted.append((key, r))
            if key not in newest or stamp >= newest[key][0]:
                newest[key] = (stamp, str(r.get("report_id") or ""))
        else:
            key = (owner, r.get("crop"), r.get("season"), str(r.get("year") or ""))
            if key not in old or stamp >= old[key][0]:
                old[key] = (stamp, r)
    kept = [v[1] for v in old.values()]
    kept += [r for key, r in plotted if str(r.get("report_id") or "") == newest[key][1]]
    return kept + extra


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


def _group_extra(rows: list[dict], member_of: dict | None = None, shg_only: bool = False) -> int:
    """Group members counted only by number.
    * Group plots with a group ID (version 6): the group's head-count minus the members who already have their own ID
      (those are counted as farmers through their own plans).
    * Older group plots led by one registered farmer: head-count minus that farmer minus known member IDs.
    The biggest head-count of a group is used, so a group with two crops is not counted twice."""
    member_of = member_of or {}
    ids_by_group: dict[str, set] = {}
    for r in rows:
        fid = str(r.get("farmer_id") or "").strip().upper()
        if fid and member_of.get(fid):
            ids_by_group.setdefault(member_of[fid], set()).add(fid)
    biggest: dict[str, int] = {}
    for r in rows:
        if not r.get("is_group"):
            continue
        if shg_only and not r.get("shg_norm"):
            continue
        gid = r.get("group_id") or ""
        fid = str(r.get("farmer_id") or "").strip().upper()
        if gid:
            key, n = "G:" + gid, r.get("n_members", 1) - len(ids_by_group.get(gid, ()))
        else:   # older: lead farmer + member IDs
            key = "F:" + (fid or str(r.get("report_id") or id(r)))
            n = r.get("n_members", 1) - (1 if fid else 0) - len([m for m in r.get("members", []) if m != fid])
        biggest[key] = max(biggest.get(key, 0), max(n, 0))
    return sum(biggest.values())


def farmers_of(rows: list[dict], member_of: dict | None = None) -> int:
    """People: distinct farmer IDs (a group member who also has an own plan counts once) plus group members counted only by
    number. Plans WITHOUT a farmer or group ID are not counted as farmers (see no_id_plans)."""
    ids = set()
    for r in rows:
        fid = str(r.get("farmer_id") or "").strip().upper()
        if fid:
            ids.add(fid)
        ids.update(r.get("members", []))
    return len(ids) + _group_extra(rows, member_of)


def no_id_plans(rows: list[dict]) -> int:
    return sum(1 for r in rows if not str(r.get("farmer_id") or "").strip() and not r.get("group_id"))


def shg_counts(rows: list[dict], member_of: dict | None = None) -> dict:
    """From the plans shown: farmers who are in an SHG, and how many different SHGs (village + name).
    A plan that names an SHG means the farmer said 'yes, in an SHG'. Group members counted by number are in the
    same SHG (the form asks about groups only when the answer is yes)."""
    ids = set()
    shgs = set()
    shg_rows = []
    for r in rows:
        if not r.get("shg_norm"):
            continue
        shg_rows.append(r)
        shgs.add((r.get("vkey") or "", r["shg_norm"]))
        fid = str(r.get("farmer_id") or "").strip().upper()
        if fid:
            ids.add(fid)
        ids.update(r.get("members", []))
    return {"in_shg": len(ids) + _group_extra(shg_rows, member_of, shg_only=True), "shgs": len(shgs)}


def plot_counts(rows: list[dict]) -> dict:
    g = sum(1 for r in rows if r.get("is_group"))
    return {"individual": len(rows) - g, "group": g}


def programme_counts(farmers: list[dict], village_keys: set | None = None) -> dict:
    """Reach numbers from the farmer register (the 'Farmers' tab): total, in SHG, not in SHG, unknown, number of SHGs.
    An SHG is identified by village + normalised name, so the same name in two villages counts twice.
    Old rows without shg_status: a named SHG means member, otherwise unknown."""
    seen = set()
    tot = member = none = unk = 0
    shgs = set()
    for f in farmers:
        fid = str(f.get("farmer_id") or "").strip().upper()
        if not fid or fid in seen:
            continue
        if village_keys is not None and str(f.get("village_key") or "") not in village_keys:
            continue
        seen.add(fid)
        tot += 1
        name = norm(f.get("shg"))
        st = str(f.get("shg_status") or "").lower()
        if not st:
            st = "member" if name else "unknown"
        if st == "member" and name:
            member += 1
            shgs.add((str(f.get("village_key") or ""), name))
        elif st == "none":
            none += 1
        else:
            unk += 1
    return {"farmers": tot, "member": member, "none": none, "unknown": unk, "shgs": len(shgs),
            "per_shg": (member / len(shgs)) if shgs else 0.0}


def _sum(rows, k):
    return sum(r[k] for r in rows)


def totals(rows: list[dict], member_of: dict | None = None) -> dict:
    """Headline numbers for a set of rows. member_of = {farmer_id: group_id} from the farmer register."""
    with_yield = [r for r in rows if r["yield_likely_q_has"]]
    sc = shg_counts(rows, member_of)
    return {
        "plans": len(rows), "farmers": farmers_of(rows, member_of), "no_id": no_id_plans(rows), "in_shg": sc["in_shg"], "shgs": sc["shgs"],
        "area_acre": _sum(rows, "area_acre"),
        "area_with_estimate_acre": _sum(with_yield, "area_acre"),
        "prod": [_sum(rows, "yield_low_q"), _sum(rows, "yield_likely_q"), _sum(rows, "yield_high_q")],
        "income": [_sum(rows, "income_low"), _sum(rows, "income_likely"), _sum(rows, "income_high")],
        "no_estimate": len(rows) - len(with_yield), "plots": plot_counts(rows),
    }


def acres(acre: float) -> dict:
    return {"acre": acre, "ha": acre * engine.ACRE_HA, "decimal": acre * DEC_PER_ACRE}


def aggregate(rows: list[dict], by: str = "crop", member_of: dict | None = None) -> list[dict]:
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
        t = totals(rs, member_of)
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


def unmapped_plans(rows: list[dict]) -> list[dict]:
    """Plans that have no valid village (one entry per saved plan): report_id, owner ID, crops, area. For the staff fix box."""
    by: dict[str, dict] = {}
    for r in rows:
        if r.get("place_ok"):
            continue
        rid = str(r.get("report_id") or "")
        e = by.setdefault(rid, {"report_id": rid, "farmer_id": str(r.get("farmer_id") or ""), "group_id": r.get("group_id", ""),
                                "crops": [], "area_acre": 0.0, "saved_at": str(r.get("saved_at") or "")})
        e["crops"].append(f"{r.get('crop')} ({r.get('season')})")
        e["area_acre"] += r.get("area_acre", 0.0)
    return sorted(by.values(), key=lambda e: e["saved_at"])

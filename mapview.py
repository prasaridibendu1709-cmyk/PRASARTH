"""Free interactive map (Leaflet + OpenStreetMap through folium) of the planned crops.

- A village with a saved point shows a marker; tap it to see the crops planned there.
- Villages with no point yet are added up on their DISTRICT CENTRE and labelled as such, so the map is never empty
  and never pretends to know a village location.
- Points come from kb/village_coords.csv (shipped with the app) and the register's "Coords" tab (added by staff).
  A staff point overrides the shipped one.
"""
from __future__ import annotations

import csv
import html
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import engine
import location
import villageplan as vp

KB = Path(__file__).parent / "kb"


@lru_cache(maxsize=1)
def _district_centres() -> dict:
    """{(state, lgd district code): (lat, lon, regions name)} from regions.csv and the LGD map."""
    regs = {(r["state"], r["district"]): r for r in engine.load_regions()}
    out = {}
    with open(KB / "loc_district_map.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            reg = regs.get((r["state"], r["regions_name"]))
            if r["lgd_code"] and reg:
                out[(r["state"], r["lgd_code"])] = (reg["lat"], reg["lon"], r["regions_name"])
    return out


def _crop_lines(rows: list[dict], crop_names: dict, ui: dict) -> list[dict]:
    by = defaultdict(list)
    for r in rows:
        by[(r.get("crop"), r.get("season"))].append(r)
    lines = []
    for (crop, season), rs in by.items():
        t = vp.totals(rs)
        lines.append({"crop": crop_names.get(crop, crop), "season": ui.get("season_" + str(season), str(season)).split(" (")[0],
                      "farmers": t["farmers"], "acre": t["area_acre"], "prod": t["prod"][1], "inc": t["income"]})
    lines.sort(key=lambda x: -x["acre"])
    return lines


def _popup(title: str, sub: str, lines: list[dict], ui: dict) -> str:
    rows = "".join(
        f"<tr><td>{html.escape(l['crop'])} ({html.escape(l['season'])})</td><td style='text-align:right'>{l['acre']:.2f} ac</td>"
        f"<td style='text-align:right'>{l['farmers']}</td></tr>" for l in lines)
    prod = sum(l["prod"] for l in lines)
    inc_lo = sum(l["inc"][0] for l in lines)
    inc_hi = sum(l["inc"][2] for l in lines)
    return (f"<div style='font-family:sans-serif;font-size:13px;min-width:230px'><b>{html.escape(title)}</b><br>"
            f"<span style='color:#666'>{html.escape(sub)}</span>"
            f"<table style='width:100%;margin-top:6px'><tr><th align=left>{html.escape(ui['vp_c_crop'])}</th>"
            f"<th align=right>{html.escape(ui['vp_c_acre'])}</th><th align=right>{html.escape(ui['vp_c_farmers'])}</th></tr>{rows}</table>"
            f"<div style='margin-top:6px'>{html.escape(ui['vp_k_prod'])}: <b>{prod:,.1f}</b><br>"
            f"{html.escape(ui['vp_k_inc'])}: <b>{inc_lo:,.0f} - {inc_hi:,.0f}</b></div></div>")


def build_points(rows: list[dict], coords: dict, crop_names: dict, ui: dict) -> list[dict]:
    """[{lat, lon, title, kind, popup, acre}]. `coords` = {full village_key: (lat, lon, status)} from the sheet."""
    shipped = location.base_coords()  # keys are gp_code-village_code (the state is read from the saved key)
    pts = []
    by_village = defaultdict(list)
    by_district = defaultdict(list)
    for r in rows:
        if not r["place_ok"]:
            continue
        by_village[r["vkey"]].append(r)
    district_rows = []
    for vkey, rs in by_village.items():
        sk = location.split_key(vkey)
        c = coords.get(vkey)
        if not c and sk:
            c = shipped.get(sk[1])
        if c:
            first = rs[0]
            status = c[2]
            kind = "verified" if status in ("field-verified", "verified") else "approx"
            sub = f"{first['gp'] + ', ' if location.has_gp(first['state_name']) else ''}{first['block']}, {first['district']}"
            note = ui["vp_map_verified"] if kind == "verified" else ui["vp_map_unverified"]
            pts.append({"lat": c[0], "lon": c[1], "title": first["village"], "kind": kind, "acre": vp.totals(rs)["area_acre"],
                        "popup": _popup(first["village"], f"{sub} - {note}", _crop_lines(rs, crop_names, ui), ui)})
        else:
            district_rows.extend(rs)
    for r in district_rows:
        by_district[(r["state_name"], r["district_code"])].append(r)
    for (state, dcode), rs in by_district.items():
        cen = _district_centres().get((state, dcode))
        if not cen:
            continue
        name = rs[0]["district"]
        pts.append({"lat": cen[0], "lon": cen[1], "title": f"{name} ({ui['vp_map_centre']})", "kind": "district",
                    "acre": vp.totals(rs)["area_acre"],
                    "popup": _popup(f"{name} ({ui['vp_map_centre']})", ui["vp_map_district"], _crop_lines(rs, crop_names, ui), ui)})
    return pts


def render(points: list[dict]):
    """A folium map, or None when folium is not installed or there is nothing to show."""
    if not points:
        return None
    try:
        import folium
    except Exception:
        return None
    lats = [p["lat"] for p in points]
    lons = [p["lon"] for p in points]
    m = folium.Map(location=[sum(lats) / len(lats), sum(lons) / len(lons)], zoom_start=8, tiles="OpenStreetMap",
                   control_scale=True)
    colour = {"verified": "#1B7F4B", "approx": "#d97706", "district": "#2563eb"}
    for p in points:
        radius = max(7, min(26, 6 + p["acre"] ** 0.5 * 2))
        folium.CircleMarker(
            [p["lat"], p["lon"]], radius=radius, color=colour[p["kind"]], weight=2, fill=True, fill_opacity=0.55,
            tooltip=p["title"], popup=folium.Popup(p["popup"], max_width=320),
        ).add_to(m)
    if len(points) > 1:
        m.fit_bounds([[min(lats), min(lons)], [max(lats), max(lons)]], padding=(30, 30))
    return m

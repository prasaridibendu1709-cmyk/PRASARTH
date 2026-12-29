"""Checks for adding up plans into a village plan, the map points and the village PDF."""
import json

import engine
import i18n
import location as L
import mapview
import villageplan as vp

d = L.lgd_district("Jharkhand", "Dumka")[1]
blk = next(b for b in L.blocks("Jharkhand", d, True) if b["name"] == "Masaliya")["code"]
gps = L.gps("Jharkhand", blk)
v1 = L.villages("Jharkhand", blk, gps[0]["code"])[0]
v2 = L.villages("Jharkhand", blk, gps[1]["code"])[0]
K1, K2 = L.full_key("Jharkhand", v1["key"]), L.full_key("Jharkhand", v2["key"])


def row(fid, vkey, crop, season, acre, q, inc, shg="SHG A", saved="2026-12-01 10:00", **kw):
    r = dict(report_id="R" + fid + crop, crop=crop, season=season, year=2026, farmer_id=fid, state="Jharkhand", village_key=vkey,
             shg=shg, area_acre=acre, yield_low_q=q * 0.7, yield_likely_q=q, yield_high_q=q * 1.3, income_low=inc * 0.7,
             income_likely=inc, income_high=inc * 1.3, seed_kg=acre * 2, lime_kg=0, status="draft", saved_at=saved,
             inputs_json=json.dumps({"urea": 10 * acre, "dap": 5 * acre, "fym": 200 * acre}))
    r.update(kw)
    return r


raw = [
    row("JH-DUM-MAS-0001", K1, "paddy", "kharif", 1.0, 10, 20000),
    row("JH-DUM-MAS-0001", K1, "paddy", "kharif", 2.0, 20, 40000, saved="2026-12-05 10:00"),  # re-saved: replaces the first
    row("JH-DUM-MAS-0002", K1, "paddy", "kharif", 1.0, 10, 20000, shg="shg  a"),
    row("JH-DUM-MAS-0003", K2, "maize", "kharif", 0.5, 4, 8000, shg=""),
    # an old row from before version 4: no ID, no place, no estimate
    dict(report_id="OLD1", crop="paddy", season="kharif", area_acre=1, urea_kg=12, dap_kg=6, mop_kg=0, fym_kg=100, oilcake_kg=0, village_key="", farmer_id=""),
]
rows = vp.enrich(vp.latest_only(raw))
assert len(rows) == 4, len(rows)                    # re-saved plan counted once
t = vp.totals(rows)
assert t["farmers"] == 4 and abs(t["area_acre"] - 4.5) < 1e-9, t   # 2.0 + 1.0 + 0.5 + old 1.0
assert t["no_estimate"] == 1 and t["prod"][1] == 34, t

v = vp.filter_rows(rows, village_key=K1)
assert len(v) == 2 and abs(vp.totals(v)["area_acre"] - 3.0) < 1e-9
assert len(vp.filter_rows(rows, unmapped_only=True)) == 1
assert len(vp.filter_rows(rows, shg_norm="shg a")) == 2        # "SHG A" and "shg  a" are one group
assert len(vp.filter_rows(rows, season="rabi")) == 0

g = vp.aggregate(rows, "village")
names = {x["place"] for x in g}
assert vp.UNMAPPED in names and len(names) == 3, names
assert vp.aggregate(rows, "shg")[-1]["place"] == vp.UNMAPPED   # farmers with no SHG are listed last, never merged into one
assert len(vp.aggregate(rows, "crop")) == 2 and len(vp.aggregate(rows, "gp")) == 3
a = vp.acres(1.0)
assert abs(a["ha"] - 0.404686) < 1e-6 and a["decimal"] == 100

b = vp.buying_list(rows)
assert abs(b["products"]["urea"] - (20 + 10 + 5 + 12)) < 1e-9, b      # old row falls back to its columns
assert abs(b["seed"]["paddy"] - 8.0) < 1e-9 or b["seed"]["paddy"] > 0
ui = i18n.UI["en"]
br = vp.buying_rows(rows, i18n.PRODUCT_NAMES["en"], {"paddy": "Paddy", "maize": "Maize"}, ui)
assert br and ui["vp_c_item"] in br[0]

# map: V1 has a point, V2 has none -> district centre
cn = {"paddy": "Paddy", "maize": "Maize"}
pts = mapview.build_points(rows, {K1: (24.3, 87.2, "field-verified")}, cn, ui)
kinds = sorted(p["kind"] for p in pts)
assert kinds == ["district", "verified"], kinds
vpt = next(p for p in pts if p["kind"] == "verified")
assert "Paddy" in vpt["popup"] and vpt["lat"] == 24.3
assert mapview.build_points(rows, {}, cn, ui)[0]["kind"] == "district"
assert "<script" not in mapview._popup("<script>x</script>", "s", [], ui)

# group plots: one plan, area counted once, members counted as farmers, a member with an own plot is not counted twice
graw = [row("JH-DUM-MAS-0010", K1, "tomato", "rabi", 1.0, 20, 30000, plot_type="group", n_members=5,
            member_ids="JH-DUM-MAS-0010;JH-DUM-MAS-0011;JH-DUM-MAS-0012"),
        row("JH-DUM-MAS-0011", K1, "paddy", "kharif", 0.5, 5, 10000)]          # member 0011 also has his own plot
grows = vp.enrich(vp.latest_only(graw))
gt = vp.totals(grows)
assert abs(gt["area_acre"] - 1.5) < 1e-9, gt                               # group plot area once
assert gt["farmers"] == 3 + 2, gt["farmers"]                               # 0010, 0011, 0012 + 2 members known only by count
assert gt["plots"] == {"individual": 1, "group": 1}, gt["plots"]
assert vp.farmers_of(vp.enrich([row("JH-DUM-MAS-0020", K1, "pea", "rabi", 1, 5, 1000, plot_type="group", n_members=1, member_ids="")])) == 1

# programme counts from the farmer register
reg = [dict(farmer_id="JH-DUM-MAS-0001", village_key=K1, shg="SHG A", shg_status="member"),
       dict(farmer_id="JH-DUM-MAS-0002", village_key=K1, shg="shg  a", shg_status="member"),
       dict(farmer_id="JH-DUM-MAS-0003", village_key=K1, shg="", shg_status="none"),
       dict(farmer_id="JH-DUM-MAS-0004", village_key=K2, shg="SHG A", shg_status="member"),    # same name, other village = other SHG
       dict(farmer_id="JH-DUM-MAS-0005", village_key=K2, shg="", shg_status=""),               # old row, no SHG -> unknown
       dict(farmer_id="JH-DUM-MAS-0001", village_key=K1, shg="SHG A", shg_status="member")]    # duplicate ID is not counted twice
pc = vp.programme_counts(reg)
assert pc == {"farmers": 5, "member": 3, "none": 1, "unknown": 1, "shgs": 2, "per_shg": 1.5}, pc
assert vp.programme_counts(reg, {K1})["farmers"] == 3 and vp.programme_counts(reg, set())["farmers"] == 0

import pdf_common
from pathlib import Path
if not any(pdf_common.FONT_DIR.glob("*.ttf")):  # test run without the font files: the stand-in fpdf does not read them
    pdf_common.find_font = lambda prefix: Path(__file__)

# PDF in the three languages (uses the stub when fpdf2 is not installed)
from village_report import build_village_pdf
for lang in i18n.LANGS:
    uil = i18n.UI[lang]
    pdf = build_village_pdf("Dumka / Masaliya", rows, g, br, cn, lang, uil["vp_g_village"])
    assert isinstance(pdf, bytes) and len(pdf) > 0
print("village plan checks passed")

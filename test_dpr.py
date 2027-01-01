"""Checks for the crop plan (DPR), pest watch and the two PDFs.  Run:  python test_dpr.py
If the real PDF library (fpdf2) is not installed, only the logic checks run."""
import datetime as dt
import sys

import dpr
import engine as E
import i18n
import kbtext

crops = E.load_crops()
kb = dpr.load_kb()

# ---- 1. data is complete and consistent ------------------------------------------------------
pairs = {(c["crop"], c["season"]) for c in crops}
assert all(len(E.crops_for_season(crops, s)) == len({c["crop"] for c in crops}) for s in ("kharif", "rabi", "zaid")), "every crop in every season"
for (cr, se), (ft, codes) in kb["fit"].items():
    assert ft in ("good", "possible", "poor") and all(c in kbtext.CAUTIONS["en"] for c in codes), (cr, se)
    assert (ft == "good") == ((cr, se) in kb["crop"]), (cr, se)
    assert ft == "good" or codes, (cr, se)
for key, meta in kb["crop"].items():
    assert key in pairs, f"{key} missing in crops.csv"
    assert key in kb["schedule"], f"{key} has no schedule"
    assert key in kb["pests"], f"{key} has no pests"
    assert meta["yield_low"] <= meta["yield_likely"] <= meta["yield_high"], key
    assert meta["price_low"] <= meta["price_likely"] <= meta["price_high"], key
    assert meta["first_harvest_das"] <= meta["last_harvest_das"], key
    assert meta["status"] in ("draft", "reviewed"), key
for key, rows in kb["schedule"].items():
    for r in rows:
        assert r["op"] in kbtext.OPS["en"], r
        assert r["das_from"] <= r["das_to"], r
for key, rows in kb["pests"].items():
    for r in rows:
        assert r["pest_id"] in kbtext.PEST_NAME["en"], r
        assert r["severity"] in "HML" and r["trigger"] in ("", "wet", "dry"), r
        for c in (r["prevention"] + ";" + r["bio"]).split(";"):
            assert not c or c in kbtext.MEASURES["en"], c
        assert r["chem_status"] == "draft" and r["chem"] == "", "chemical options must stay hidden until reviewed"
for lang in kbtext.LANGS:  # every text exists in every language and is not empty
    for table in (kbtext.OPS, kbtext.MEASURES, kbtext.PEST_NAME, kbtext.PEST_SIGN):
        assert all(table[lang].values()), lang
print("kb data OK:", len(kb["crop"]), "crop-season combinations")

# the 20 crops the team asked for are all covered
wanted = {"brinjal", "tomato", "potato", "maize", "mustard", "paddy", "cucumber", "beans", "pigeonpea", "chilli", "cowpea",
          "capsicum", "cauliflower", "cabbage", "radish", "coriander", "watermelon", "ridgegourd", "bittergourd", "pointedgourd"}
assert wanted <= {k[0] for k in kb["crop"]}, wanted - {k[0] for k in kb["crop"]}

# ---- 2. weather rule -----------------------------------------------------------------------
assert dpr.wx_risk("wet", 40, 0, 25) and dpr.wx_risk("wet", 0, 25, 25) and not dpr.wx_risk("wet", 5, 5, 30)
assert dpr.wx_risk("dry", 2, 0, 38) and not dpr.wx_risk("dry", 50, 0, 38) and not dpr.wx_risk("", 90, 90, 40)
assert not dpr.wx_risk("wet", None, None, None)

# ---- 3. a full plan for every crop-season and approach ---------------------------------------
ratings = {"n": "low", "p": "medium", "k": "high", "oc": "low"}
soil = {"n": (200, 240), "oc": (0.4, 0.5), "k": (300, 340), "p": (14, 18)}
region = next(r for r in E.load_regions() if r["state"] == "Jharkhand")
today = dt.date(2026, 12, 25)
all_pairs = [(c, s) for s in dpr.SEASONS for c in E.crops_for_season(crops, s) if dpr.has_dpr(c["crop"], s)]
assert len(all_pairs) == 60
for c, season in all_pairs:
    key = (c["crop"], season)
    for ap in E.APPROACHES:
        form = dict(farmer="T", village="V", block="B", mobile="", plot="", prepared_by="P", shg="", state="Jharkhand",
                    district=region["district"], region=region, irrigation="rainfed", test_date=today, scan_id="",
                    soil=soil, ratings=ratings, texture="", ph=5.0, land_ha=0.8 * E.ACRE_HA, land_area=0.8, land_unit="acre",
                    approach=ap, crops=[dict(crop=c, season=season, area_ha=0.5 * E.ACRE_HA, area=0.5, unit="acre")],
                    photo=None, today=today)
        rep = E.assemble_report(form)
        e = rep["entries"][0]
        d = dpr.build(rep, e, c, dpr.default_sow_date(c["crop"], season, today), wage=300)
        assert d["fit"] == dpr.season_fit(c["crop"], season)[0]
        if d["fit"] != "good":
            assert d["scenarios"]["likely"]["yield"] < dpr.load_kb()["crop"][dpr.base_key(c["crop"], season)]["yield_likely"] * d["acre"]
        cal = d["calendar"]
        assert cal == sorted(cal, key=lambda r: (r["das_from"], r["das_to"]))
        assert abs(sum(r["labour_pd"] for r in cal) - d["labour_pd"]) < 1e-6
        assert abs(sum(v for _, v in d["budget"]) - d["cost"]) < 1e-6
        s = d["scenarios"]
        assert s["low"]["income"] <= s["likely"]["income"] <= s["high"]["income"]
        assert abs(s["likely"]["net_cash"] - s["likely"]["net"] - d["labour_pd"] * 300) < 1e-6
        assert d["sow_date"] >= today - dt.timedelta(days=20)
        assert any(r["op"] == "harvest" for r in cal) and any(r["op"] == "basal" for r in cal)
        if ap == "inorganic" and len(c["days"]) > 1 and d["fit"] == "good":
            assert any(r["op"].startswith("topdress") for r in cal), key
print("DPR logic OK for every crop-season and approach")

# ---- 4. PDFs (needs fpdf2; on the server this is installed) -------------------------------------
try:
    import fpdf  # noqa: F401
except ImportError:
    print("fpdf2 not installed: PDF checks skipped")
    sys.exit(0)
import dpr_report
import pdf_common
import pdf_report

if not (pdf_common.FONT_DIR.glob("*.ttf") and any(pdf_common.FONT_DIR.glob("*.ttf"))):  # test run without the font files
    from pathlib import Path
    pdf_common.find_font = lambda prefix: Path(__file__)

wx = {"past7": 45, "next3": 10, "tmax": 30}
for lang in ("en", "hi", "bn"):
    crop_list = [next(c for c in crops if (c["crop"], c["season"]) == k) for k in (("tomato", "rabi"), ("potato", "rabi"), ("mustard", "rabi"))]
    for n in (1, 3):
        form = dict(farmer="T", village="V", block="B", mobile="9", plot="1", prepared_by="P", shg="S", state="Jharkhand",
                    district=region["district"], region=region, irrigation="rainfed", test_date=today, scan_id="X",
                    soil=soil, ratings=ratings, texture="", ph=4.8, land_ha=1 * E.ACRE_HA, land_area=1.0, land_unit="acre",
                    approach="partial", photo=None, today=today,
                    crops=[dict(crop=c, season="rabi", area_ha=E.ACRE_HA / n, area=1.0 / n, unit="acre") for c in crop_list[:n]])
        rep = E.assemble_report(form)
        rep["wx"] = wx
        out = pdf_report.build_pdf(rep, lang)
        assert out.startswith(b"%PDF")
    for e in rep["entries"]:
        d = dpr.build(rep, e, e["crop"], dpr.default_sow_date(e["crop"]["crop"], "rabi", today), wx=wx)
        assert dpr_report.build_dpr_pdf(rep, d, e["crop"], lang).startswith(b"%PDF")
        # V6: approximate date and no date at all
        sd = dpr.default_sow_date(e["crop"]["crop"], "rabi", today)
        d_ap = dpr.build(rep, e, e["crop"], sd, wx=wx, date_mode="approx")
        d_no = dpr.build(rep, e, e["crop"], None, wx=wx)
        assert d_ap["date_mode"] == "approx" and d_no["date_mode"] == "none" and d_no["sow_date"] is None
        assert dpr_report.build_dpr_pdf(rep, d_ap, e["crop"], lang).startswith(b"%PDF")
        assert dpr_report.build_dpr_pdf(rep, d_no, e["crop"], lang).startswith(b"%PDF")
        assert abs(d_no["cost"] - d["cost"]) < 1e-6 and d_no["seed_total_kg"] > 0   # numbers do not depend on the date
        assert [n for _, n in d_no["key_days"]] == [n for _, n in d["key_days"]]
print("PDF builders ran for en / hi / bn")
assert dpr.seed_text(0.15) == "150 g" and dpr.seed_text(2.0) == "2.0 kg" and dpr.seed_text(0) == "-"

# a crop without DPR data must not crash the pest watch (wheat, chickpea, lentil, groundnut, okra, onion)
import engine as _eng
for _c in _eng.load_crops():
    for _s in dpr.BASE_PREF:
        assert isinstance(dpr.top_pests(_c["crop"], _s, 3, {"past7": 40, "next3": 25, "tmax": 30}), list)
assert dpr.top_pests("wheat", "rabi") == [] and dpr.pest_list("onion", "kharif") == []
print("pest watch works for every crop")

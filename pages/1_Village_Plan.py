"""PRASARTH - village crop plan (for PRASARI staff).

Adds up the saved plans: crop area, expected production, income range, buying list, and a tap-able map.
Locked with the STAFF_PIN secret.
"""
from __future__ import annotations

import hmac
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # so that "import engine" works from pages/

import engine  # noqa: E402
import i18n  # noqa: E402
import location  # noqa: E402
import mapview  # noqa: E402
import records  # noqa: E402
import villageplan as vp  # noqa: E402

LOGO = Path(__file__).resolve().parent.parent / "assets" / "logo.png"
try:
    from PIL import Image
    _icon = Image.open(LOGO) if LOGO.exists() else "🗺️"
except Exception:
    _icon = "🗺️"
st.set_page_config(page_title="PRASARTH - Village plan", page_icon=_icon, layout="wide")


def _secret(name: str):
    try:
        return st.secrets[name]
    except Exception:
        return os.environ.get(name)


saved = st.session_state.get("lang_saved", "en")
lang = st.radio("Language / भाषा / ভাষা", i18n.LANGS, index=i18n.LANGS.index(saved), format_func=i18n.LANG_NAMES.get, horizontal=True)
st.session_state["lang_saved"] = lang
ui = i18n.UI[lang]
pn = i18n.PRODUCT_NAMES[lang]
st.title("🗺️ " + ui["vp_title"])
st.caption(ui["vp_help"])
st.page_link("app.py", label="⬅️ " + ui["app_name"])
st.page_link("pages/2_My_Area.py", label=ui["ma_link"])

# ---- lock ----------------------------------------------------------------------------------
PIN = _secret("STAFF_PIN")
if not PIN:
    st.error(ui["pin_off"])
    st.stop()
if not st.session_state.get("staff_ok"):
    typed = st.text_input(ui["pin"], type="password")
    if typed:
        if hmac.compare_digest(str(typed), str(PIN)):
            st.session_state["staff_ok"] = True
            st.rerun()
        else:
            st.error(ui["pin_wrong"])
    st.stop()

URL, TOKEN = _secret("SHEET_WEBHOOK_URL"), _secret("SHEET_TOKEN")
if not (URL and TOKEN):
    st.info(ui["vp_noreg"])
    st.stop()

# ---- data ----------------------------------------------------------------------------------
if st.button(ui["vp_refresh"]) or "vp_rows" not in st.session_state:
    ok, raw = records.fetch_crops(URL, TOKEN)
    if ok:
        st.session_state["vp_rows"] = vp.enrich(vp.latest_only(raw))
        st.session_state["vp_coords"] = records.fetch_coords(URL, TOKEN)
        ok_r, reg = records.fetch_register(URL, TOKEN)
        st.session_state["vp_register"] = reg if ok_r else []
        st.session_state.pop("vp_fail", None)
    else:
        st.session_state["vp_fail"] = True
if st.session_state.get("vp_fail"):
    st.warning(ui["vp_fail"])
rows_all = st.session_state.get("vp_rows", [])
coords = st.session_state.get("vp_coords", {})
if not rows_all:
    st.info(ui["vp_empty"])
    st.stop()

crop_names = {c["crop"]: c["names"][lang] for c in engine.load_crops()}
ALL = ui["vp_all"]

# ---- filters -------------------------------------------------------------------------------
with st.container(border=True):
    c1, c2, c3, c4 = st.columns(4)
    states = sorted({r["state_name"] for r in rows_all if r["place_ok"]})
    st_opts = [ALL] + states + ([vp.UNMAPPED] if any(not r["place_ok"] for r in rows_all) else [])
    f_state = c1.selectbox(ui["state"], st_opts, format_func=lambda s: ui["vp_unmapped"] if s == vp.UNMAPPED else (s if s == ALL else i18n.STATE_NAMES[lang].get(s, s)))
    sub = [r for r in rows_all if r["place_ok"] and f_state in (ALL, r["state_name"])] if f_state != vp.UNMAPPED else []
    d_map = {r["district_code"]: r["district"] for r in sub}
    f_dist = c2.selectbox(ui["district"], [ALL] + sorted(d_map, key=d_map.get), format_func=lambda c: c if c == ALL else d_map[c])
    sub = [r for r in sub if f_dist in (ALL, r["district_code"])]
    b_map = {r["block_code"]: r["block"] for r in sub}
    f_block = c3.selectbox(ui["block_pick"], [ALL] + sorted(b_map, key=b_map.get), format_func=lambda c: c if c == ALL else b_map[c])
    sub = [r for r in sub if f_block in (ALL, r["block_code"])]
    g_map = {r["gp_code"]: r["gp"] for r in sub}
    show_gp = f_state not in (vp.UNMAPPED, "Meghalaya")
    f_gp = c4.selectbox(ui["gp"], [ALL] + sorted(g_map, key=g_map.get), format_func=lambda c: c if c == ALL else g_map[c]) if show_gp else ALL
    sub = [r for r in sub if f_gp in (ALL, r["gp_code"])]
    c5, c6, c7, c8 = st.columns(4)
    v_map = {r["vkey"]: r["village"] for r in sub}
    f_vil = c5.selectbox(ui["village_pick"], [ALL] + sorted(v_map, key=v_map.get), format_func=lambda c: c if c == ALL else v_map[c])
    seasons = sorted({r.get("season") for r in rows_all if r.get("season")})
    f_season = c6.selectbox(ui["vp_season"], [ALL] + seasons, format_func=lambda s: s if s == ALL else ui["season_" + s].split(" (")[0])
    years = sorted({str(r.get("year")) for r in rows_all if r.get("year") not in ("", None)}, reverse=True)
    f_year = c7.selectbox(ui["vp_year"], [ALL] + years)
    shgs = sorted({r["shg_label"] for r in rows_all if r["shg_label"]}, key=str.lower)
    f_shg = c8.selectbox(ui["shg_pick"], [ALL] + shgs)
    by = st.radio(ui["vp_group"], ["crop", "village", "gp", "shg"], format_func=lambda k: ui["vp_g_" + k], horizontal=True)

rows = vp.filter_rows(
    rows_all, state=None if f_state in (ALL, vp.UNMAPPED) else f_state,
    district_code=None if f_dist == ALL else f_dist, block_code=None if f_block == ALL else f_block,
    gp_code=None if f_gp == ALL else f_gp, village_key=None if f_vil == ALL else f_vil,
    season=None if f_season == ALL else f_season, year=None if f_year == ALL else f_year,
    shg_norm=None if f_shg == ALL else vp.norm(f_shg), unmapped_only=(f_state == vp.UNMAPPED),
)
if not rows:
    st.info(ui["vp_empty"])
    st.stop()

# ---- headline numbers ----------------------------------------------------------------------
t = vp.totals(rows)
k1, k2, k3, k4 = st.columns(4)
k1.metric(ui["vp_k_farmers"], f"{t['farmers']}")
k2.metric(ui["vp_k_area"], f"{t['area_acre']:,.1f}", help=f"{vp.acres(t['area_acre'])['ha']:,.1f} ha | {t['area_acre'] * 100:,.0f} decimal")
k3.metric(ui["vp_k_prod"], f"{t['prod'][1]:,.1f}", help=vp.range_text(t["prod"]))
k4.metric(ui["vp_k_inc"], f"{t['income'][1]:,.0f}", help=vp.range_text(t["income"], money=True))
st.caption(ui["vp_basis"].format(p=t["plans"], f=t["farmers"]))
st.warning(ui["vp_est"])

# ---- programme reach (from the farmer register, same place filters) ---------------------------
register = st.session_state.get("vp_register", [])
if register:
    vkeys = {r["vkey"] for r in rows if r["vkey"]}
    pc = vp.programme_counts(register, vkeys if f_state != vp.UNMAPPED else set())
    st.subheader("🤝 " + ui["vp_prog"])
    p1, p2, p3, p4, p5 = st.columns(5)
    p1.metric(ui["vp_reg_farmers"], pc["farmers"])
    p2.metric(ui["vp_in_shg"], pc["member"], help=f"{ui['vp_not_shg']}: {pc['none']} | {ui['vp_unk_shg']}: {pc['unknown']}")
    p3.metric(ui["vp_n_shgs"], pc["shgs"])
    p4.metric(ui["vp_avg_shg"], f"{pc['per_shg']:.1f}")
    p5.metric(ui["vp_plots_grp"], t["plots"]["group"], help=f"{ui['vp_plots_ind']}: {t['plots']['individual']}")
    st.caption(f"{ui['vp_not_shg']}: {pc['none']} | {ui['vp_unk_shg']}: {pc['unknown']}. " + ui["vp_prog_note"])

# ---- totals table --------------------------------------------------------------------------
groups = vp.aggregate(rows, by)
table = []
raw = []
for g in groups:
    place = ui["vp_unmapped"] if g["place"] == vp.UNMAPPED else g["place"]
    a = vp.acres(g["area_acre"])
    row = {ui["vp_c_crop"]: crop_names.get(g["crop"], g["crop"]), ui["vp_c_season"]: ui["season_" + str(g["season"])].split(" (")[0] if g["season"] else "",
           ui["vp_c_farmers"]: g["farmers"], ui["vp_c_acre"]: round(a["acre"], 2), ui["vp_c_ha"]: round(a["ha"], 2),
           ui["vp_c_dec"]: round(a["decimal"]), ui["vp_c_prod"]: vp.range_text(g["prod"]), ui["vp_c_inc"]: vp.range_text(g["income"], money=True)}
    if by != "crop":
        row = {ui["vp_c_place"]: place, **row}
    table.append(row)
    raw.append({"place": place, "crop": g["crop"], "season": g["season"], "farmers": g["farmers"], "area_acre": round(a["acre"], 3),
                "area_ha": round(a["ha"], 3), "area_decimal": round(a["decimal"], 1),
                "prod_low_q": round(g["prod"][0], 2), "prod_likely_q": round(g["prod"][1], 2), "prod_high_q": round(g["prod"][2], 2),
                "income_low": round(g["income"][0]), "income_likely": round(g["income"][1]), "income_high": round(g["income"][2])})
st.dataframe(pd.DataFrame(table), use_container_width=True, hide_index=True)
st.download_button(ui["vp_dl_csv"], pd.DataFrame(raw).to_csv(index=False).encode("utf-8-sig"), file_name="village_crop_plan.csv", mime="text/csv")

# ---- buying list ---------------------------------------------------------------------------
st.subheader("🛒 " + ui["vp_buy_title"])
buy = vp.buying_rows(rows, pn, crop_names, ui)
if buy:
    st.dataframe(pd.DataFrame(buy), use_container_width=True, hide_index=True)
    st.download_button(ui["vp_dl_buy"], pd.DataFrame(buy).to_csv(index=False).encode("utf-8-sig"), file_name="buying_list.csv", mime="text/csv")
st.caption(ui["vp_buy_note"])

# ---- PDF -----------------------------------------------------------------------------------
scope = " / ".join(x for x in [
    None if f_state in (ALL, vp.UNMAPPED) else f_state,
    None if f_dist == ALL else d_map.get(f_dist), None if f_block == ALL else b_map.get(f_block),
    None if f_gp == ALL else g_map.get(f_gp), None if f_vil == ALL else v_map.get(f_vil),
    None if f_shg == ALL else f_shg,
] if x) or ui["vp_all"]
try:
    from village_report import build_village_pdf
    from pdf_common import MissingFontError
    pdf_key = (lang, scope, by, len(rows), round(t["area_acre"], 3), f_season, f_year)
    if st.session_state.get("vp_pdf_key") != pdf_key:
        st.session_state["vp_pdf"] = build_village_pdf(scope, rows, groups, buy, crop_names, lang, ui["vp_g_" + by])
        st.session_state["vp_pdf_key"] = pdf_key
    st.download_button(ui["vp_dl_pdf"], st.session_state["vp_pdf"], file_name="village_crop_plan.pdf", mime="application/pdf", type="primary")
except Exception as e:  # the on-screen tables stay usable even if the PDF fails
    st.error(ui["pdf_failed"] + f"{type(e).__name__}: {e}")

# ---- map -----------------------------------------------------------------------------------
st.subheader("🗺️ " + ui["vp_map_title"])
st.caption(ui["vp_map_help"])
pts = mapview.build_points(rows, coords, crop_names, ui)
if any(p["kind"] == "district" for p in pts):
    st.info(ui["vp_map_district"])
fmap = mapview.render(pts)
if fmap is None:
    if pts:
        st.warning(ui["vp_map_nomap"])
else:
    try:
        from streamlit_folium import st_folium
        st_folium(fmap, height=460, use_container_width=True, returned_objects=[])
    except Exception:
        st.warning(ui["vp_map_nomap"])
        st.map(pd.DataFrame(pts)[["lat", "lon"]])
    st.caption(ui["vp_map_credit"])

# ---- staff: add a village point ------------------------------------------------------------
need = {r["vkey"]: f"{r['village']} - {r['block']}" for r in rows if r["place_ok"] and (coords.get(r["vkey"], (0, 0, ""))[2] not in ("field-verified", "verified"))}
with st.expander(ui["vp_set_title"]):
    st.caption(ui["vp_set_help"])
    if need:
        vk = st.selectbox(ui["village_pick"], sorted(need, key=need.get), format_func=need.get, key="set_vk")
        q1, q2, q3 = st.columns(3)
        lat = q1.number_input(ui["vp_lat"], value=None, format="%.6f", key="set_lat")
        lon = q2.number_input(ui["vp_lon"], value=None, format="%.6f", key="set_lon")
        who = q3.text_input(ui["vp_set_who"], key="set_who")
        if st.button(ui["vp_set_btn"]):
            if lat is None or lon is None or not (20.0 <= lat <= 28.5 and 83.5 <= lon <= 93.0):
                st.error(ui["vp_set_bad"])
            else:
                ok, err = records.save_coord(URL, TOKEN, vk, float(lat), float(lon), who.strip())
                st.success(ui["vp_set_ok"]) if ok else st.error(err)

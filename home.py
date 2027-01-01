"""PRASARTH - soil test to complete crop nutrition plan (English / Hindi / Bengali).

The App screen. Streamlit starts app.py, which shows this file as the page named "App".
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import urllib.request
from pathlib import Path

import streamlit as st

import combos
import dpr
import dpr_report
import engine
import i18n
import kbtext
import location
import records
import sowing
from pdf_report import MissingFontError, build_pdf

BASE = Path(__file__).parent
LOGO = BASE / "assets" / "logo.png"


def _page_icon():
    if LOGO.exists():
        try:
            from PIL import Image
            return Image.open(LOGO)
        except Exception:
            pass
    return "🌱"


st.set_page_config(page_title="PRASARTH", page_icon=_page_icon(), layout="centered")

SOIL_FIELDS = ["n", "oc", "clay", "k", "p", "cec"]
API_NAME = {"n": "nitrogen", "oc": "organic_carbon", "clay": "clay", "k": "potassium", "p": "phosphorus", "cec": "cec"}
EXTRACT_PROMPT = """You are reading a photo or screenshot of the result screen of a ScaNxt BhuParikshak soil testing device.
Return ONLY a JSON object with these keys:
  "scan_date": the Scan Date as YYYY-MM-DD (it is printed like 2026-Mar-18:16:58:39, i.e. year-month-day:time), or null
  "scan_id": the Scan ID text, or null
  "texture": the soil texture label shown next to Clay (for example "Clay Loam"), or null
  "nitrogen", "organic_carbon", "clay", "potassium", "phosphorus", "cec": each an object {"min": number, "max": number}
The Value column shows a range like "233.25 - 242.58". If only one number is shown, use it for both min and max.
Copy numbers exactly as printed. If something cannot be read, use null for it. Do not guess."""

CSS = """
<style>
.block-container{padding-top:1.2rem;max-width:760px}
.hero{background:linear-gradient(135deg,#0f5132 0%,#1B7F4B 58%,#8cc56f 100%);color:#fff;padding:18px 20px;border-radius:20px;display:flex;gap:16px;align-items:center;box-shadow:0 6px 18px rgba(15,81,50,.25)}
.hero .herotext{flex:1;min-width:0}
.hero img{height:60px;max-width:42%;object-fit:contain;margin-left:auto;background:#fff;border-radius:14px;padding:6px}
.hero h1{margin:0;font-size:1.9rem;line-height:1.1;color:#fff;padding:0}
.hero .tag{margin:4px 0 0;opacity:.95;font-size:1rem}
.hero .org{margin:2px 0 0;opacity:.8;font-size:.85rem}
.steps{display:flex;gap:8px;margin:12px 0 4px}
.steps div{flex:1;background:#EEF7F1;border-radius:14px;padding:10px 6px;text-align:center;font-weight:600;color:#0f5132;font-size:.92rem}
.steps span{display:block;font-size:1.4rem}
.sec{display:flex;align-items:center;gap:10px;font-weight:700;font-size:1.2rem;margin:22px 0 6px;color:#0f5132}
.sec .b{background:#1B7F4B;color:#fff;border-radius:50%;width:30px;height:30px;display:inline-flex;align-items:center;justify-content:center;font-size:.95rem}
.chip{display:inline-block;border-radius:999px;padding:3px 12px;font-weight:700;font-size:.9rem}
.chip.low{background:#fee2e2;color:#991b1b}
.chip.medium{background:#fef3c7;color:#92400e}
.chip.high{background:#dcfce7;color:#166534}
.zone{background:#EEF7F1;border-left:6px solid #1B7F4B;border-radius:10px;padding:10px 14px;margin:6px 0 2px;color:#0f5132}
.wx{display:flex;gap:8px;margin:6px 0}
.wx div{flex:1;background:#eaf3fb;border-radius:12px;padding:8px;text-align:center;font-size:.9rem;color:#0b3d62}
.wx b{display:block;font-size:1.25rem}
div.stButton>button[kind="primary"],div.stDownloadButton>button[kind="primary"]{font-size:1.15rem;padding:.7rem;border-radius:14px}
</style>
"""


# ---------------------------------------------------------------- helpers ----
def _secret(name: str):
    try:
        return st.secrets[name]
    except Exception:
        return os.environ.get(name)


def read_with_gemini(image_bytes: bytes, mime: str) -> dict:
    key = _secret("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("no_key")
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=key)
    models = [_secret("GEMINI_MODEL")] if _secret("GEMINI_MODEL") else ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
    last = None
    for model in models:
        try:
            resp = client.models.generate_content(
                model=model,
                contents=[types.Part.from_bytes(data=image_bytes, mime_type=mime), EXTRACT_PROMPT],
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0),
            )
            text = (resp.text or "").strip()
            text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
            return json.loads(text)
        except Exception as e:  # try the next model, keep the error to show
            last = e
    raise last  # type: ignore[misc]


def apply_extraction(data: dict) -> None:
    for f in SOIL_FIELDS:
        v = data.get(API_NAME[f]) or {}
        try:
            lo = float(v["min"]) if v.get("min") is not None else None
            hi = float(v["max"]) if v.get("max") is not None else lo
            if lo is None and hi is not None:
                lo = hi
        except (TypeError, ValueError, KeyError):
            lo = hi = None
        st.session_state[f"{f}_min"] = lo
        st.session_state[f"{f}_max"] = hi
    try:
        st.session_state["scan_date"] = dt.date.fromisoformat(data.get("scan_date") or "")
    except ValueError:
        pass
    if data.get("scan_id"):
        st.session_state["scan_id"] = str(data["scan_id"])
    if data.get("texture"):
        st.session_state["texture"] = str(data["texture"])


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_weather(lat: float, lon: float):
    """Free Open-Meteo forecast: last 7 days + next 3 days. Returns None if offline."""
    url = (
        "https://api.open-meteo.com/v1/forecast?latitude=%.3f&longitude=%.3f"
        "&daily=precipitation_sum,temperature_2m_max&past_days=7&forecast_days=3&timezone=Asia%%2FKolkata"
    ) % (lat, lon)
    try:
        with urllib.request.urlopen(url, timeout=6) as r:
            d = json.load(r)["daily"]
        rain = [x or 0.0 for x in d["precipitation_sum"]]
        tmax = [x or 0.0 for x in d["temperature_2m_max"]]
        return {"past7": sum(rain[:7]), "next3": sum(rain[7:10]), "tmax": max(tmax[7:10])}
    except Exception:
        return None


def clean_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_") or "farmer"


@st.cache_data
def load_data():
    return engine.load_crops(), engine.load_regions()


def apply_save(report: dict, loc: dict, group: dict) -> None:
    """Save the plan and keep the answers (IDs, duplicate warning) in the session."""
    res = records.save_report(REG_URL, REG_TOKEN, report, loc, group)
    st.session_state["save_status"] = "ok" if res.ok else ("dup" if res.error == "duplicate" else "fail")
    st.session_state["save_err"] = res.error
    st.session_state["member_ids"] = res.member_ids
    st.session_state["pending_save"] = (report, dict(loc), dict(group))
    if res.error == "duplicate":
        st.session_state["dup_ids"] = list(res.duplicates)
    if res.ok:
        st.session_state.pop("dup_ids", None)
        if res.group_id:
            report["group_id"] = res.group_id
            st.session_state["saved_group"] = {"village_key": loc["village_key"], "shg": report.get("shg", ""), "id": res.group_id}
            st.session_state[("groups", loc["village_key"])] = records.fetch_groups(REG_URL, REG_TOKEN, loc["village_key"])[1]
        if res.farmer_id:
            report["farmer_id"] = res.farmer_id
            st.session_state["loc"]["farmer_id"] = res.farmer_id
            if not group.get("member_of_group") and group.get("plot_type") != "group":
                st.session_state["saved_farmer"] = {"key": (report["farmer"].lower(), loc["village_key"]), "id": res.farmer_id}
        for k_ in [k for k in st.session_state if isinstance(k, tuple) and k[:1] == ("plans",)]:
            st.session_state.pop(k_, None)        # the plans list of this farmer has changed
        st.session_state["pdf_cache"] = {}   # the PDFs must show the new ID
        st.session_state["dpr_cache"] = {}


def logo_html() -> str:
    if LOGO.exists():
        b64 = base64.b64encode(LOGO.read_bytes()).decode()
        return f'<img src="data:image/png;base64,{b64}" alt="PRASARI"/>'
    return ""


def section(n: int, text: str) -> None:
    st.markdown(f'<div class="sec"><span class="b">{n}</span>{text}</div>', unsafe_allow_html=True)


TODAY = dt.date.today()


def norm_text(t) -> str:
    return re.sub(r"\s+", " ", str(t or "")).strip().lower()


# -------------------------------------------------------------------- page ----
crops, regions = load_data()
st.markdown(CSS, unsafe_allow_html=True)

lang = st.radio("Language / भाषा / ভাষা", i18n.LANGS, index=i18n.LANGS.index(st.session_state.get("lang_saved", "en")), format_func=i18n.LANG_NAMES.get, horizontal=True)
st.session_state["lang_saved"] = lang
ui = i18n.UI[lang]
pn = i18n.PRODUCT_NAMES[lang]

st.markdown(
    f'<div class="hero"><div class="herotext"><h1>{ui["app_name"]}</h1>'
    f'<p class="tag">{ui["app_tag"]}</p><p class="org">{ui["org_line"]}</p></div>{logo_html()}</div>'
    f'<div class="steps"><div><span>🧪</span>{ui["how1"]}</div><div><span>📝</span>{ui["how2"]}</div>'
    f'<div><span>🖨️</span>{ui["how3"]}</div></div>',
    unsafe_allow_html=True,
)

st.page_link("pages/1_Village_Plan.py", label=ui["vp_link"])
st.page_link("pages/2_My_Area.py", label=ui["ma_link"])

# 1. Place -----------------------------------------------------------------
REG_URL, REG_TOKEN = _secret("SHEET_WEBHOOK_URL"), _secret("SHEET_TOKEN")
REG_ON = bool(REG_URL and REG_TOKEN)

section(1, ui["s2"])
loc = {"state_code": "", "district_code": "", "block_code": "", "gp_code": "", "village_code": "", "village_key": "",
       "shg_key": "", "id_prefix": "", "farmer_id": ""}
gp_name = ""
with st.container(border=True):
    p1, p2 = st.columns(2)
    state = p1.selectbox(ui["state"], engine.STATES, format_func=lambda s: i18n.STATE_NAMES[lang][s], key="state")
    dlist = engine.districts_of(regions, state)
    names = {r["district"]: r for r in dlist}
    district = p2.selectbox(
        ui["district"], list(names), key=f"district_{state}",
        format_func=lambda d: d + (" *" if names[d]["new"] else ""),
    )
    region = names[district]
    if region["new"]:
        st.caption("* " + ui["district_new"])
    zinfo = engine.ZONES[region["zone"]]
    st.markdown(
        f'<div class="zone"><b>{ui["zone_label"]}:</b> {i18n.ZONE_NAMES[lang][region["zone"]]}<br>'
        f'{ui["rain_label"]}: {zinfo["rain"]} &nbsp;|&nbsp; {ui["ph_typ"]}: {zinfo["ph"] or ui["ph_unknown"]}</div>',
        unsafe_allow_html=True,
    )
    irrigation = st.radio(
        ui["irrigation"], ["rainfed", "irrigated"], format_func=lambda k: ui["irr_" + k], horizontal=True, key="irrigation"
    )

    block = village = ""
    lgd = location.lgd_district(state, district)
    loc["state_code"] = location.STATE_ABBR[state]
    if lgd is None:  # Kolkata and the proposed new districts are not in the government list
        st.info(ui["loc_fallback"])
        loc["id_prefix"] = f"{loc['state_code']}-{district[:3].upper()}-OTH"   # ID still works outside the government list
        block = st.text_input(ui["block_typed"], key="block_typed").strip()
        village = st.text_input(ui["village_new_name"], key="village_typed").strip()
    else:
        st.caption(ui["loc_help"])
        dcode = lgd[1]
        loc["district_code"] = dcode
        show_all = st.checkbox(ui["block_all"], key=f"showall_{state}_{district}")
        blist = location.blocks(state, dcode, priority_only=not show_all)
        bmap = {b["code"]: b for b in blist}
        bcode = st.selectbox(ui["block_pick"], list(bmap), format_func=lambda c: bmap[c]["label"], key=f"blk_{state}_{district}_{show_all}")
        block = bmap[bcode]["name"]
        loc["block_code"] = bcode
        gp_code = None
        if location.has_gp(state):
            gl = location.gps(state, bcode)
            gmap = {g["code"]: g["name"] for g in gl}
            gp_code = st.selectbox(ui["gp"], list(gmap), format_func=gmap.get, key=f"gp_{state}_{bcode}")
            gp_name = gmap[gp_code]
            loc["gp_code"] = gp_code
        vl = location.villages(state, bcode, gp_code)
        vmap = {v["key"]: v for v in vl}
        new_v = st.checkbox(ui["village_new"], key=f"newv_{bcode}_{gp_code}") if vl else True
        if new_v:
            village = st.text_input(ui["village_new_name"], key="village_typed").strip()
            st.caption(ui["village_new_note"])
        else:
            vkey = st.selectbox(ui["village_pick"], list(vmap), format_func=lambda k: vmap[k]["label"], key=f"vil_{bcode}_{gp_code}")
            village = vmap[vkey]["name"]
            loc["village_code"] = vmap[vkey]["code"]
            loc["gp_code"] = vmap[vkey]["gp_code"] if location.has_gp(state) else loc["gp_code"]
            loc["village_key"] = location.full_key(state, vkey)
            gp_name = vmap[vkey]["gp_name"] if location.has_gp(state) else ""
        loc["id_prefix"] = location.prefix(state, dcode, bcode)

# 2. Farmer ----------------------------------------------------------------
section(2, ui["s1"])
farmer, shg = "", ""
member_group = ""     # group plot this farmer is a member of (the head-count is already in that group)
group_id = ""         # an existing group plot of this village that this plan is for
with st.container(border=True):
    can_reg = bool(REG_ON and loc["village_key"])
    modes = ["new", "old", "member"] if can_reg else ["new"]
    mode = st.radio(ui["fm_mode"], modes, format_func=lambda m: ui["fm_" + m], horizontal=True, key="fm_mode") if len(modes) > 1 else "new"
    known_shgs = []
    village_groups = []
    if can_reg:
        sk = ("shgs", loc["village_key"])
        if sk not in st.session_state:
            st.session_state[sk] = records.shg_names(REG_URL, REG_TOKEN, loc["village_key"])
        known_shgs = st.session_state[sk]
        gk = ("groups", loc["village_key"])
        if gk not in st.session_state:
            ok_g, grs = records.fetch_groups(REG_URL, REG_TOKEN, loc["village_key"])
            st.session_state[gk] = grs if ok_g else []
        village_groups = st.session_state[gk]
    picked_shg = ""
    if mode in ("new", "member"):
        if mode == "member":
            if village_groups:
                gmap_ = {g["group_id"]: g for g in village_groups}
                member_group = st.selectbox(ui["fm_pick_group"], list(gmap_), key="fm_member_group", format_func=lambda i: (
                    f"{gmap_[i]['shg'] or '-'} - {i} ({gmap_[i]['n_members']} {ui['grp_farmers']}, {gmap_[i]['linked']} {ui['grp_have_id']})"))
                picked_shg = str(gmap_[member_group].get("shg") or "")
                st.caption(ui["fm_member_help"])
            else:
                st.info(ui["fm_no_groups"])
        farmer = st.text_input(ui["farmer_name"], key="farmer").strip()
        if REG_ON:
            st.caption(ui["fm_issue"])
            if farmer and loc["village_key"]:
                ck = ("similar", loc["village_key"], farmer.lower())
                if ck not in st.session_state:
                    ok_f, found = records.find_farmers(REG_URL, REG_TOKEN, loc["village_key"], farmer.split()[0][:4])
                    st.session_state[ck] = location.similar_names(farmer, [f["farmer"] for f in found]) if ok_f else []
                if st.session_state[ck]:
                    st.warning(ui["fm_similar"].format(n=", ".join(st.session_state[ck])))
    else:
        qn = st.text_input(ui["fm_search"], key="fm_q")
        if st.button(ui["fm_find"]):
            ok_f, found = records.find_farmers(REG_URL, REG_TOKEN, loc["village_key"], qn.strip())
            st.session_state["fm_found"] = (loc["village_key"], found if ok_f else [])
        got = st.session_state.get("fm_found")
        found = got[1] if got and got[0] == loc["village_key"] else []
        typed_id = st.text_input(ui["fm_or_id"], key="fm_id_typed").strip().upper()
        if typed_id:
            if not location.id_ok(typed_id):
                st.error(ui["fm_bad_id"])
            else:
                ok_h, hrows = records.fetch_history(REG_URL, REG_TOKEN, typed_id)
                if ok_h and hrows:
                    loc["farmer_id"], farmer, picked_shg = typed_id, str(hrows[-1].get("farmer", "")), str(hrows[-1].get("shg", ""))
                else:
                    st.warning(ui["hist_none2"])
        elif found:
            fmap = {f["farmer_id"]: f for f in found}
            fid = st.selectbox(ui["fm_pick"], list(fmap), format_func=lambda i: f"{fmap[i]['farmer']} - {i}", key="fm_pick")
            loc["farmer_id"], farmer, picked_shg = fid, fmap[fid]["farmer"], str(fmap[fid].get("shg", "") or "")
        elif got:
            st.info(ui["fm_none"])
        if loc["farmer_id"]:
            st.success(f"{ui['fm_selected']}: **{loc['farmer_id']}** - {farmer}")
            if st.button(ui["hist_btn2"]):
                ok_h, rows_h = records.fetch_history(REG_URL, REG_TOKEN, loc["farmer_id"])
                st.session_state["hist"] = ("ok" if ok_h else "fail", rows_h)
            hist = st.session_state.get("hist")
            if hist:
                status, rows_h = hist
                if status == "ok" and rows_h:
                    st.markdown(f"**{ui['hist_title']}**")
                    st.table([{
                        ui["hist_date"]: r["test_date"], ui["p_n"]: r.get("n_mid", ""), ui["p_p"]: r.get("p_mid", ""),
                        ui["p_k"]: r.get("k_mid", ""), ui["p_oc"]: r.get("oc_mid", ""), ui["crop"]: r.get("crops_summary", ""),
                    } for r in rows_h])
                elif status == "ok":
                    st.info(ui["hist_none2"])
                else:
                    st.warning(ui["hist_fail"])
    # a farmer who was just registered in this session keeps the same ID when the plan is made again
    sf = st.session_state.get("saved_farmer")
    if REG_ON and not loc["farmer_id"] and mode != "old" and sf and farmer and sf["key"] == (farmer.lower(), loc["village_key"]):
        loc["farmer_id"] = sf["id"]
        st.info(ui["fm_reuse"].format(i=sf["id"]))

    # self-help group: two clear answers, no pre-selected default
    shg_status = "unknown"
    shg = ""
    if REG_ON and member_group:
        shg_status, shg = "member", picked_shg
        st.caption(ui["fm_member_shg"].format(s=shg or "-"))
    elif REG_ON:
        stat_opts = ["member", "none"]
        shg_status = st.radio(ui["shg_status"], stat_opts, index=(0 if picked_shg else None), horizontal=True,
                              format_func=lambda o: ui["shgs_" + o], key=f"shg_status_{loc['farmer_id'] if mode == 'old' else 'new'}")
    if (shg_status == "member" and not member_group) or not REG_ON:
        if known_shgs or (REG_ON and loc["village_key"]):
            NEW = "__new__"
            opts = known_shgs + [NEW]
            idx = opts.index(picked_shg) if picked_shg in opts else 0
            choice = st.selectbox(ui["shg_pick"], opts, index=idx, key=f"shg_pick_{loc['farmer_id'] if mode == 'old' else 'new'}",
                                  format_func=lambda o: ui["shg_new"] if o == NEW else o)
            if choice == NEW:
                shg = st.text_input(ui["shg_new_name"], key="shg_new_name").strip()
                sim = location.similar_names(shg, known_shgs)
                if sim:
                    st.warning(ui["shg_similar"].format(n=", ".join(sim)))
            else:
                shg = choice
        else:
            shg = st.text_input(ui["shg_pick"], key="shg_free").strip()
    # one farmer, or a group plot of equal members (asked only when the farmer is in an SHG)
    plot_type = "individual"
    group_total = 1
    if REG_ON and shg_status == "member" and not member_group:
        plot_type = st.radio(ui["plot_type"], ["individual", "group"], horizontal=True,
                             format_func=lambda o: ui["pt_" + o], key="plot_type")
    if plot_type == "group":
        st.info(ui["grp_lead3"])
        same_shg = [g for g in village_groups if shg and norm_text(g.get("shg")) == norm_text(shg)]
        gopts = ["__new__"] + [g["group_id"] for g in same_shg]
        gm_ = {g["group_id"]: g for g in same_shg}
        sg_ = st.session_state.get("saved_group") or {}
        pre_ = sg_["id"] if (sg_.get("village_key") == loc["village_key"] and norm_text(sg_.get("shg")) == norm_text(shg)
                             and sg_.get("id") in gm_) else "__new__"
        gsel = st.selectbox(ui["grp_which"], gopts, index=gopts.index(pre_), key=f"grp_which_{pre_}", format_func=lambda i: ui["grp_new_plot"] if i == "__new__" else (
            f"{i} ({gm_[i]['n_members']} {ui['grp_farmers']})"))
        group_id = "" if gsel == "__new__" else gsel
        dflt = max(2, int(float(gm_[gsel]["n_members"] or 2))) if gsel in gm_ else 2
        group_total = int(st.number_input(ui["grp_total2"], min_value=2, value=dflt, step=1, key=f"grp_total2_{gsel}"))
        st.caption(ui["grp_note2"])
        loc["farmer_id"] = ""
        farmer = (shg + " - " + ui["grp_plot_word"]) if shg else ui["grp_plot_word"]
    with st.expander(ui["more"]):
        plot = st.text_input(ui["plot"], key="plot")
        prepared_by = st.text_input(ui["prepared_by"], key="prepared_by")
    st.caption(ui["no_phone"])
    if not REG_ON:
        st.caption(ui["no_reg_note"])
    if loc["farmer_id"]:
        st.caption(ui["id_note"])

# 3. Soil report -----------------------------------------------------------
section(3, ui["s3"])
no_test = st.checkbox(ui["no_test"], key="no_test")
soil, ratings = {}, {n: "medium" for n in ("n", "p", "k", "oc")}
ph, photo_bytes, attach_photo = None, None, False
if no_test:
    st.info(ui["no_test_info"])
else:
    st.caption("🔒 " + ui["photo_privacy"])
    upload = st.file_uploader(ui["upload"], type=["jpg", "jpeg", "png"], key="report_photo")
    photo_bytes = None
    attach_photo = False
    if upload is not None:
        photo_bytes = upload.getvalue()
        st.image(photo_bytes, use_container_width=True)
        attach_photo = st.checkbox(ui["attach_photo"], value=False, key="attach_photo")
        if st.button("🔍 " + ui["read_btn"]):
            with st.spinner(ui["reading"]):
                try:
                    apply_extraction(read_with_gemini(photo_bytes, upload.type or "image/jpeg"))
                    st.session_state["read_msg"] = "read_ok"
                    st.session_state.pop("read_err", None)
                except RuntimeError:
                    st.session_state["read_msg"] = "no_key"
                except Exception as e:
                    st.session_state["read_msg"] = "read_fail"
                    st.session_state["read_err"] = f"{type(e).__name__}: {str(e)[:600]}"
    msg = st.session_state.get("read_msg")
    if msg == "read_ok":
        st.success(ui["read_ok"])
    elif msg in ("read_fail", "no_key"):
        st.warning(ui[msg])
        if st.session_state.get("read_err"):
            with st.expander(ui["tech"]):
                st.code(st.session_state["read_err"])

    with st.container(border=True):
        d1, d2 = st.columns(2)
        d1.date_input(ui["scan_date"], value=None, key="scan_date", format="DD/MM/YYYY")
        d2.text_input(ui["scan_id"], key="scan_id")
        st.caption(ui["values_hint"])
        soil, ratings = {}, {}
        for f in SOIL_FIELDS:
            st.markdown(f"**{ui['p_' + f]}**")
            c1, c2, c3 = st.columns([1, 1, 1])
            lo = c1.number_input(ui["min"], min_value=0.0, value=None, step=0.01, format="%.2f", key=f"{f}_min")
            hi = c2.number_input(ui["max"], min_value=0.0, value=None, step=0.01, format="%.2f", key=f"{f}_max")
            if lo is None and hi is not None:
                lo = hi
            if hi is None and lo is not None:
                hi = lo
            if lo is not None and hi is not None:
                soil[f] = (min(lo, hi), max(lo, hi))
                if f in engine.THRESHOLDS:
                    ratings[f] = engine.classify(f, (lo + hi) / 2)
                    c3.markdown(f'<br><span class="chip {ratings[f]}">{ui["r_" + ratings[f]]}</span>', unsafe_allow_html=True)
        st.text_input(ui["texture"], key="texture")
        ph = st.number_input(ui["ph_label"], min_value=3.0, max_value=10.0, value=None, step=0.1, format="%.1f", key="ph")

# 4. Crops and land --------------------------------------------------------
SHARES = {"whole": 1.0, "half": 0.5, "third": 1 / 3, "quarter": 0.25}
section(4, ui["s4"])
with st.container(border=True):
    l1, l2 = st.columns(2)
    land_area = l1.number_input(ui["land_tested"], min_value=0.0, value=None, step=0.1, key="land_area")
    land_unit = l2.selectbox(ui["unit"], list(engine.HA_PER_UNIT), format_func=lambda u: ui["unit_" + u], key="land_unit", index=1)
    land_ha = (land_area or 0.0) * engine.HA_PER_UNIT[land_unit]
    n_crops = st.radio(ui["n_crops"], [1, 2, 3, 4], horizontal=True, key="n_crops")

crop_inputs = []
for i in range(n_crops):
    with st.container(border=True):
        st.markdown(f"**🌾 {ui['crop_n'].format(n=i + 1)}**")
        s1c, s2c = st.columns(2)
        season_i = s1c.selectbox(ui["season"], engine.seasons_available(crops), format_func=lambda s: ui["season_" + s], key=f"season_{i}")
        season_crops = engine.crops_for_season(crops, season_i)
        crop_names = {c["crop"]: c["names"][lang] for c in season_crops}
        crop_key = s2c.selectbox(ui["crop"], list(crop_names), format_func=crop_names.get, key=f"crop_{i}_{season_i}")
        crop_i = next(c for c in season_crops if c["crop"] == crop_key)
        fit_i, fit_codes = dpr.season_fit(crop_key, season_i, region["zone"])
        if fit_i != "good":
            box = st.warning if fit_i == "poor" else st.info
            box("**" + ui["fit_" + fit_i] + "**\n\n" + "\n".join("- " + kbtext.CAUTIONS[lang][c] for c in fit_codes)
                + "\n\n" + ui["fit_yield_note"])
        share = st.selectbox(ui["share_label"], list(SHARES) + ["custom"], format_func=lambda s: ui["share_" + s], key=f"share_{i}")
        if share == "custom":
            q1, q2 = st.columns(2)
            ca = q1.number_input(ui["area"], min_value=0.0, value=None, step=0.1, key=f"carea_{i}")
            cu = q2.selectbox(ui["unit"], list(engine.HA_PER_UNIT), format_func=lambda u: ui["unit_" + u], key=f"cunit_{i}", index=1)
            area_i, unit_i = ca or 0.0, cu
            area_ha_i = area_i * engine.HA_PER_UNIT[cu]
        else:
            area_ha_i = land_ha * SHARES[share]
            unit_i = land_unit
            area_i = (land_area or 0.0) * SHARES[share]
        # sowing date: asked here so that the crop plan and the field team's reminders use the same date
        sow_i = {"mode": "none", "date": None, "set": True}
        if dpr.has_dpr(crop_key, season_i):
            sow_i["set"] = False
            sow_choice = st.radio(ui["sow_mode"], sowing.MODES, index=None, horizontal=True, key=f"sowmode_{i}",
                                  format_func=lambda m: ui["sowm_" + m], help=ui["sow_help"])
            d_lo, d_hi = sowing.date_range(TODAY)
            d_def = dpr.default_sow_date(crop_key, season_i, TODAY)
            if sow_choice == "exact":
                sd = st.date_input(ui["dpr_sow"], value=sowing.clamp(d_def, TODAY), min_value=d_lo, max_value=d_hi,
                                   format="DD/MM/YYYY", key=f"sowdate_{i}_{crop_key}_{season_i}", help=ui["dpr_sow_help"])
                sow_i.update(mode="exact", date=sd, set=True)
                if sd < TODAY:
                    st.warning(ui["dpr_sow_past"])
            elif sow_choice == "approx":
                hm = sowing.half_months(TODAY)
                sel = st.selectbox(ui["sow_around"], list(range(len(hm))), index=sowing.nearest_half(hm, d_def),
                                   key=f"sowhalf_{i}_{crop_key}_{season_i}", format_func=lambda k: sowing.half_label(hm[k][0], lang))
                sow_i.update(mode="approx", date=hm[sel][1], set=True)
            elif sow_choice == "none":
                sow_i["set"] = True
                st.caption(ui["sow_none_note"].format(t=sowing.usual_time(dpr.default_mmdd(crop_key, season_i), lang)))
        crop_inputs.append({"crop": crop_i, "season": season_i, "area_ha": area_ha_i, "area": area_i, "unit": unit_i, "sow": sow_i})

over = engine.overbooked_seasons([(c["season"], c["area_ha"]) for c in crop_inputs], land_ha) if land_ha > 0 else []
for s in over:
    st.warning(ui["overlap_warn"].format(season=ui["season_" + s]))

# 5. Approach --------------------------------------------------------------
section(5, ui["s5"])
approach = st.radio(
    ui["s5"], engine.APPROACHES, format_func=lambda a: ui["ap_" + a],
    captions=[ui["apc_" + a] for a in engine.APPROACHES], key="approach", label_visibility="collapsed",
)

# Which plot? Only when this farmer (or group) already has plans in the register ----------------------
plot_no = 1
owner_id = group_id if plot_type == "group" else loc["farmer_id"]
if REG_ON and owner_id:
    pk_ = ("plans", owner_id)
    if pk_ not in st.session_state:
        ok_p, rows_p = records.fetch_plans(REG_URL, REG_TOKEN, farmer_id="" if plot_type == "group" else owner_id,
                                           group_id=owner_id if plot_type == "group" else "")
        if ok_p:
            st.session_state[pk_] = rows_p
        else:
            st.warning(ui["plots_fail"])     # not cached: it is tried again on the next screen refresh
    old_plans = [p_ for p_ in st.session_state.get(pk_, []) if str(p_.get("status") or "").lower() not in ("cancelled", "deleted", "void", "replaced")]
    if old_plans:
        by_plot: dict[int, list] = {}
        for p_ in old_plans:
            try:
                pn_ = int(float(p_.get("plot_no") or 1))
            except ValueError:
                pn_ = 1
            by_plot.setdefault(pn_, []).append(p_)
        new_sy = {(c["season"], sowing.season_year(c["season"], c["sow"]["date"] or TODAY)) for c in crop_inputs}

        def _desc(pn_):
            last = max(by_plot[pn_], key=lambda x: str(x.get("saved_at") or ""))["report_id"]
            return ", ".join(f"{crop_label.get(x['crop'], x['crop'])} ({ui['season_' + str(x['season'])].split(' (')[0]} {x.get('year', '')})"
                             for x in by_plot[pn_] if x["report_id"] == last)
        crop_label = {c["crop"]: c["names"][lang] for c in crops}
        conflict = [pn_ for pn_ in by_plot if any((str(x["season"]), str(x.get("year"))) in {(a_, str(b_)) for a_, b_ in new_sy} for x in by_plot[pn_])]
        popts = sorted(by_plot) + [0]
        pdef = popts.index(conflict[0]) if conflict else 0
        with st.container(border=True):
            picked_plot = st.selectbox(ui["plot_which"], popts, index=pdef, key=f"plot_which_{owner_id}",
                                       format_func=lambda n_: ui["plot_another"] if n_ == 0 else ui["plot_item"].format(n=n_, d=_desc(n_)))
            if picked_plot == 0:
                plot_no = max(by_plot) + 1
                st.info(ui["plot_add_info"].format(n=plot_no))
            else:
                plot_no = picked_plot
                if picked_plot in conflict:
                    st.warning(ui["plot_replace_warn"].format(n=plot_no, d=_desc(plot_no)))
                else:
                    st.info(ui["plot_new_season"].format(n=plot_no))

def _plan_sig() -> str:
    """What makes a plan 'the same plan': who, which plot, and every answer that changes the plan."""
    ss_ = st.session_state.get("saved_sig") or {}
    grp_ = "__new__" if group_id in ("", ss_.get("group_id")) else group_id
    crops_ = [(c["crop"]["crop"], c["season"], round(float(c["area_ha"]), 4), c["sow"]["mode"], str(c["sow"]["date"]))
              for c in crop_inputs]
    return json.dumps([farmer.strip().lower(), loc.get("village_key"), plot_type, (shg or "").strip().lower(), grp_,
                       group_total, plot_no, round(float(land_area), 4), land_unit, approach, no_test,
                       sorted((k_, list(v_)) for k_, v_ in soil.items()), ph, crops_], default=str)


cur_sig = _plan_sig()
already = bool(st.session_state.get("saved_sig")) and st.session_state["saved_sig"]["sig"] == cur_sig

save_now = False
if REG_ON:
    save_now = st.radio(ui["save_mode"], ["try", "save"], horizontal=True, key="save_mode",
                        format_func=lambda m: ui["sv_" + m]) == "save"
    if save_now and already:
        st.success(ui["already_saved_hint"])
    elif save_now:
        st.caption(ui["consent2"])

# Generate -----------------------------------------------------------------
if st.button("✅ " + ui["generate"], type="primary", use_container_width=True):
    needed = no_test or all(k in soil for k in ("n", "oc", "k", "p"))
    if plot_type == "group" and group_total < 2:
        needed = False
    if REG_ON and (shg_status not in ("member", "none") or (shg_status == "member" and not shg.strip())):
        needed = False
    sow_ok = all(c["sow"]["set"] for c in crop_inputs)
    if not (farmer.strip() and needed and land_ha > 0 and all(c["area_ha"] > 0 for c in crop_inputs) and sow_ok
            and (no_test or st.session_state.get("scan_date"))):
        st.session_state.pop("report", None)
        st.error(ui["fill_required"])
        if not sow_ok:
            st.error(ui["fill_sow"])
        if REG_ON and shg_status not in ("member", "none"):
            st.error(ui["fill_shg"])
        elif REG_ON and shg_status == "member" and not shg.strip():
            st.error(ui["fill_shg_name"])
    else:
        report = engine.assemble_report({
            "farmer": farmer.strip(), "village": village.strip(), "block": block.strip(),
            "plot": plot.strip(), "prepared_by": prepared_by.strip(), "shg": shg.strip(),
            "state": state, "district": district, "region": region, "irrigation": irrigation,
            "test_date": dt.date.today() if no_test else st.session_state["scan_date"],
            "scan_id": "" if no_test else (st.session_state.get("scan_id") or "").strip(),
            "soil": soil, "ratings": ratings, "texture": "" if no_test else (st.session_state.get("texture") or "").strip(), "ph": ph,
            "land_ha": land_ha, "land_area": float(land_area), "land_unit": land_unit, "approach": approach,
            "crops": crop_inputs, "photo": photo_bytes if attach_photo else None, "today": dt.date.today(),
        })
        report["no_test"] = no_test
        report["gp"] = gp_name
        report["farmer_id"] = loc["farmer_id"]
        group = {"plot_type": plot_type, "member_ids": [], "new_members": [], "group_id": group_id, "plot_no": plot_no,
                 "member_of_group": member_group, "n_members_typed": group_total if plot_type == "group" else 1,
                 "shg_status": shg_status}
        report["group"] = group
        st.session_state["report"] = report
        st.session_state["loc"] = dict(loc)
        st.session_state["save_status"] = None
        st.session_state["change"] = None
        st.session_state.pop("dup_ids", None)
        st.session_state["already_saved"] = False
        if REG_ON and save_now and already:
            sv_ = st.session_state["saved_sig"]           # same plan as already saved: keep its IDs, do not save again
            report["report_id"] = sv_["report_id"]
            report["farmer_id"] = sv_["farmer_id"]
            if sv_["group_id"]:
                report["group_id"] = sv_["group_id"]
            st.session_state["save_status"] = "ok"
            st.session_state["already_saved"] = True
        elif REG_ON and save_now:
            if not no_test and loc["farmer_id"] and plot_type != "group":
                mids = {k: sum(v) / 2 for k, v in soil.items()}
                ok_h, prev = records.fetch_history(REG_URL, REG_TOKEN, loc["farmer_id"])
                prev = [p for p in prev if str(p.get("n_mid", "")) != ""]
                if ok_h and prev:
                    st.session_state["change"] = (prev[-1]["test_date"], records.change_since_last(mids, prev))
            apply_save(report, loc, group)
            if st.session_state.get("save_status") == "ok":
                st.session_state["saved_sig"] = {"sig": cur_sig, "report_id": report["report_id"],
                                                 "farmer_id": report.get("farmer_id", ""), "group_id": report.get("group_id", "")}

# Results ------------------------------------------------------------------
report = st.session_state.get("report")
if report:
    st.divider()
    st.subheader("🌾 " + ui["result_title"])
    entries = report["entries"]
    st.caption(" | ".join(f"{e['crop']['names'][lang]} ({e['area']:g} {ui['unit_' + e['unit']]})" for e in entries))

    k1, k2, k3 = st.columns(3)
    k1.metric("🌾 " + ui["crop"], str(len(entries)))
    k2.metric(ui["land_tested"], f"{report['land_area']:g} {ui['unit_' + report['land_unit']]}")
    k3.metric(ui["total_cost"], f"₹ {report['cost']:,.0f}")
    st.caption(f"{ui['report_id']}: {report['report_id']}")
    if report.get("farmer_id"):
        st.success(f"🆔 {ui['farmer_id']}: **{report['farmer_id']}**")
        st.caption(ui["id_note"])
    if report.get("group_id"):
        st.success(f"👥 {ui['group_id']}: **{report['group_id']}**")
        st.caption(ui["group_id_note"])

    if report.get("no_test"):
        st.info(ui["no_test_info"])

    ss = st.session_state.get("save_status")
    if ss == "ok" and st.session_state.get("already_saved"):
        st.info(ui["already_saved"])
    elif ss == "ok":
        st.success(ui["save_ok"])
        if report.get("group", {}).get("plot_no", 1) and st.session_state.get("pending_save"):
            st.caption(ui["plot_saved_as"].format(n=report.get("group", {}).get("plot_no", 1)))
    elif ss == "dup":
        st.warning(ui["dup_warn"].format(i=", ".join(st.session_state.get("dup_ids", []))))
        if st.button(ui["dup_other"]):
            rep_, loc_, grp_ = st.session_state["pending_save"]
            grp_["allow_duplicate"] = True
            apply_save(rep_, loc_, grp_)
            st.rerun()
    elif ss == "fail":
        st.warning(ui["save_fail"])
        if st.session_state.get("save_err"):
            with st.expander(ui["tech"]):
                st.code(st.session_state["save_err"])
        if st.button(ui["save_retry"]):
            apply_save(report, st.session_state.get("loc") or {}, report.get("group") or {})
            st.rerun()
    elif REG_ON and ss is None:
        st.caption(ui["not_saved_note"])

    ch = st.session_state.get("change")
    if ch and ch[1]:
        st.markdown(f"**{ui['hist_change']}** ({ch[0]})")
        cols = st.columns(len(ch[1]))
        for col, (nut, delta) in zip(cols, ch[1].items()):
            col.metric(ui["p_" + nut], f"{delta:+g}")

    for s in report["overbooked"]:
        st.warning(ui["overlap_warn"].format(season=ui["season_" + s]))

    wx = fetch_weather(report["lat"], report["lon"])
    wx_items = []
    if wx:
        st.markdown(
            f'<b>{ui["wx_title"]}</b> ({report["district"]})<div class="wx">'
            f'<div><b>{wx["past7"]:.0f} mm</b>{ui["wx_past"]}</div>'
            f'<div><b>{wx["next3"]:.0f} mm</b>{ui["wx_next"]}</div>'
            f'<div><b>{wx["tmax"]:.0f} °C</b>{ui["wx_temp"]}</div></div>',
            unsafe_allow_html=True,
        )
        wx_items = engine.weather_keys(wx["past7"], wx["next3"], wx["tmax"])
        report["wx"] = wx
    else:
        st.caption(ui["wx_fail"])
    st.caption(ui["wx_credit"])

    ORDER = ["fym", "urea", "dap", "mop", "oilcake", "rockp", "bonem", "ash", "lime",
             "wsf192", "mkp", "kno3", "cano3", "borax", "znso4", "micro", "dap2", "urea2", "jeevs", "panch", "vwash"]

    def buy_rows(totals):
        rows = []
        for key in ORDER:
            q = totals.get(key, 0)
            if q > 0:
                rows.append({ui["col_product"]: pn[key], ui["col_qty"]: engine.fmt_qty(key, q),
                             ui["col_bags"]: engine.bags_text(key, q), ui["col_cost"]: f"{engine.PRODUCTS[key]['price'] * q:,.0f}"})
        return rows

    labels = [f"{e['crop']['names'][lang]} - {ui['season_' + e['season']].split(' (')[0]}" for e in entries]
    if len(entries) > 1:
        labels.append(ui["tab_all"])
    labels.append(ui["tab_soil"])
    tabs = st.tabs(labels)

    for idx, e in enumerate(entries):
        with tabs[idx]:
            plan = e["plan"]
            st.caption(f"{ui['season_' + e['season']]}  |  {e['area']:g} {ui['unit_' + e['unit']]}")
            if plan.get("coverage") and plan["approach"] == "organic":
                st.markdown(f"**{ui['cov_title']}**")
                for nut in ("n", "p", "k"):
                    pct = min(100, round(plan["coverage"][nut]))
                    st.progress(pct / 100, text=f"{ui['cov_' + nut]}: {pct}%")
            t_buy, t_when, t_spray, t_adv = st.tabs([ui["tab_buy"], ui["tab_when"], ui["tab_spray"], ui["tab_advice"]])
            with t_buy:
                st.table(buy_rows(plan["all_totals"]))
                st.markdown(f"**{ui['total_cost']}: ₹ {plan['cost']:,.0f}**")
                st.caption(ui["cost_note"])
            with t_when:
                rows = []
                for stg in plan["stages"]:
                    if not stg["items"]:
                        continue
                    when = ui["when_basal"] if stg["days"] == 0 else ui["when_days"].format(d=stg["days"])
                    for j, (key, q) in enumerate(stg["items"]):
                        rows.append({ui["col_when"]: when if j == 0 else "", ui["col_product"]: pn[key], ui["col_qty"]: engine.fmt_qty(key, q)})
                st.table(rows)
            with t_spray:
                if plan["sprays"]:
                    rows = []
                    for sp in plan["sprays"]:
                        name = pn[sp["product"]] + (f" {ui[sp['extra']]}" if sp["extra"] else "")
                        rows.append({
                            ui["sp_stage"]: ui["stg_" + sp["stage"]], ui["sp_product"]: name,
                            ui["sp_pump"]: f"{sp['per_pump']:g} {sp['unit']}",
                            ui["sp_total"]: f"{engine.fmt_qty(sp['product'], sp['total_qty'])} ({sp['pumps']} {ui['sp_pumps']})",
                        })
                    st.table(rows)
                else:
                    st.info(ui["sp_none"])
            with t_adv:
                for line in i18n.render_advice(lang, wx_items + e["advice_items"], e["crop"]):
                    st.markdown("- " + line)
                watch = dpr.top_pests(e["crop"]["crop"], e["season"], 3, wx)
                if watch:
                    st.markdown(f"**{ui['watch_title']}**")
                    for r in watch:
                        flag = f" ⚠️ {ui['q_risk_now']}" if r["risk_now"] else ""
                        st.markdown(f"- **{kbtext.PEST_NAME[lang][r['pest_id']]}** ({ui['sev_' + r['severity']]}){flag}: "
                                    f"{kbtext.PEST_SIGN[lang][r['pest_id']]}")
                    st.caption(ui["q_ask"])

    pos = len(entries)
    if len(entries) > 1:
        with tabs[pos]:
            st.markdown(f"**{ui['all_title']}**")
            st.table(buy_rows(report["totals"]))
            st.markdown(f"**{ui['total_cost']}: ₹ {report['cost']:,.0f}**")
            if report["lime_kg"] > 0:
                st.caption(ui["lime_once_note"])
            st.caption(ui["cost_note"])
        pos += 1
    with tabs[pos]:
        soil_items = [it for it in report["soil_advice"] if not report.get("no_test") or it[0].startswith("zone_")]
        for line in i18n.render_advice(lang, soil_items, entries[0]["crop"]):
            st.markdown("- " + line)
        if len(entries) > 1:
            st.info(ui["rot_note"])
        # reviewed crop-combination advice (data files in kb/; shows nothing while the files are empty)
        cname = {c["crop"]: c["names"][lang] for c in crops}
        adv = combos.advise([e["crop"]["crop"] for e in entries], {e["crop"]["crop"]: e["season"] for e in entries},
                            report["zone"], report.get("ph"), lang)
        def _cb_line(x, tail=""):
            other = cname.get(x.get("other", ""), "")
            head = (ui["cb_next_word"].format(a=cname.get(x["a"], x["a"]), b=cname.get(x["b"], x["b"])) if x.get("next")
                    else f"{cname.get(x['a'], x['a'])} + {cname.get(x['b'], x['b'])}")
            bits = [x.get("note", ""), x.get("action", ""), (ui["cb_ratio"] + ": " + x["ratio"]) if x.get("ratio") else "",
                    (ui["cb_gap"] + ": " + x["gap"]) if x.get("gap") else ""]
            return f"**{head}**  " + " ".join(b for b in bits if b) + tail
        if adv["also"]:
            st.markdown("**" + ui["cb_also"] + "**")
            for x in adv["also"]:
                st.markdown("- " + _cb_line(x))
        if adv["avoid"]:
            st.markdown("**" + ui["cb_avoid"] + "**")
            for x in adv["avoid"]:
                st.markdown("- " + _cb_line(x))
        for x in adv["soil"]:
            st.warning(ui["cb_soil"].format(c=cname.get(x["a"], x["a"]), ph=report.get("ph")) + " " + x.get("note", ""))
        if adv["also"] or adv["avoid"] or adv["soil"]:
            st.caption(ui["cb_note"])

    cache = st.session_state.setdefault("pdf_cache", {})
    ck = (report["report_id"], lang)
    try:
        if ck not in cache:
            cache.clear()
            cache[ck] = build_pdf(report, lang)
        st.download_button(
            "📄 " + ui["download"], data=cache[ck],
            file_name=f"plan_{clean_filename(report['farmer'])}_{report['today']:%Y%m%d}.pdf",
            mime="application/pdf", type="primary", use_container_width=True,
        )
    except MissingFontError as e:
        st.error(ui["pdf_failed"] + str(e))
    except Exception as e:  # keep the on-screen plan visible even if the PDF fails
        st.error(ui["pdf_failed"] + f"{type(e).__name__}: {e}")

    # ---- crop plan (DPR) ------------------------------------------------------------------
    st.divider()
    st.subheader("🗓️ " + ui["dpr_section"])
    st.caption(ui["dpr_help"])
    wage = st.number_input(ui["dpr_wage"], min_value=100, max_value=1500, value=dpr.DEFAULT_WAGE, step=10, key="dpr_wage")
    missing = [e["crop"]["names"][lang] for e in entries if not dpr.has_dpr(e["crop"]["crop"], e["season"])]
    if missing:
        st.info(ui["dpr_none"].format(c=", ".join(missing)))
    dcache = st.session_state.setdefault("dpr_cache", {})
    for idx, e in enumerate(entries):
        ckey, sk = e["crop"]["crop"], e["season"]
        if not dpr.has_dpr(ckey, sk):
            continue
        meta = dpr.load_kb()["crop"][dpr.base_key(ckey, sk)]
        with st.container(border=True):
            st.markdown(f"**{e['crop']['names'][lang]} - {ui['season_' + sk].split(' (')[0]}**")
            sw = e.get("sow") or {"mode": "none", "date": None}
            sow, mode_ = sw.get("date"), sw.get("mode", "none")
            if mode_ == "exact":
                st.caption(f"{ui['d_sow']}: {sow:%d/%m/%Y}")
            elif mode_ == "approx":
                st.caption(f"{ui['d_sow']}: ~{sow:%d/%m/%Y} ({ui['d_approx']})")
            else:
                st.caption(f"{ui['d_sow']}: {ui['d_not_fixed']}")
            with st.expander(ui["dpr_prices"]):
                p1, p2, p3 = st.columns(3)
                prices = {
                    "low": p1.number_input(ui["dpr_price_low"], min_value=1, value=int(meta["price_low"]), step=50, key=f"dpr_pl_{idx}_{ckey}_{sk}"),
                    "likely": p2.number_input(ui["dpr_price_likely"], min_value=1, value=int(meta["price_likely"]), step=50, key=f"dpr_pm_{idx}_{ckey}_{sk}"),
                    "high": p3.number_input(ui["dpr_price_high"], min_value=1, value=int(meta["price_high"]), step=50, key=f"dpr_ph_{idx}_{ckey}_{sk}"),
                }
            plan_d = dpr.build(report, e, e["crop"], sow, wage=float(wage), prices=prices, wx=wx, date_mode=mode_)
            sc = plan_d["scenarios"]["likely"]
            m1, m2, m3, m4 = st.columns(4)
            m4.metric(ui["d_seed_need"], dpr.seed_text(plan_d["seed_total_kg"]),
                      help=ui["d_seed_val"].format(q=dpr.seed_text(plan_d["seed_total_kg"]), r=dpr.seed_text(plan_d["meta"]["seed_kg"])))
            m1.metric(ui["d_total_cost"], f"₹ {plan_d['cost']:,.0f}")
            m2.metric(ui["d_exp_income"], f"₹ {sc['income']:,.0f}")
            m3.metric(ui["d_exp_profit_cash"], f"₹ {sc['net_cash']:,.0f}")
            st.caption(ui["d_draft"])
            dk = (report["report_id"], idx, lang, str(sow), mode_, wage, tuple(prices.values()))
            try:
                if dk not in dcache:
                    if len(dcache) > 12:
                        dcache.clear()
                    dcache[dk] = dpr_report.build_dpr_pdf(report, plan_d, e["crop"], lang)
                st.download_button(
                    "📄 " + ui["dpr_download"].format(c=e["crop"]["names"][lang]), data=dcache[dk],
                    file_name=f"DPR_{ckey}_{clean_filename(report['farmer'])}_{report['today']:%Y%m%d}.pdf",
                    mime="application/pdf", key=f"dpr_dl_{idx}_{ckey}_{sk}", use_container_width=True,
                )
            except MissingFontError as err:
                st.error(ui["pdf_failed"] + str(err))
            except Exception as err:
                st.error(ui["pdf_failed"] + f"{type(err).__name__}: {err}")

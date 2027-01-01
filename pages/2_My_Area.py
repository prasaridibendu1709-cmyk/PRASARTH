"""PRASARTH - My area (for PRASARI cadres).

Sign in with an e-mail code. See what needs a look this week in your Gram panchayats (batched by village and crop),
tick jobs done, record the real sowing date, preview the Monday message. Staff with the PIN see the whole programme
and can add or change cadres.
"""
from __future__ import annotations

import datetime as dt
import hmac
import json
import os
import re
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import alerts  # noqa: E402
import engine  # noqa: E402
import i18n  # noqa: E402
import location  # noqa: E402
import records  # noqa: E402
import villageplan as vp  # noqa: E402
import weather  # noqa: E402

LOGO = Path(__file__).resolve().parent.parent / "assets" / "logo.png"
try:
    from PIL import Image
    _icon = Image.open(LOGO) if LOGO.exists() else "🌾"
except Exception:
    _icon = "🌾"
st.set_page_config(page_title="PRASARTH - My area", page_icon=_icon, layout="wide")


def _secret(name: str):
    try:
        return st.secrets[name]
    except Exception:
        return os.environ.get(name)


saved = st.session_state.get("lang_saved", "en")
lang = st.radio("Language / भाषा / ভাষা", i18n.LANGS, index=i18n.LANGS.index(saved), format_func=i18n.LANG_NAMES.get, horizontal=True)
st.session_state["lang_saved"] = lang
ui = i18n.UI[lang]
st.title("🌾 " + ui["ma_title"])
st.page_link("home.py", label="⬅️ " + ui["app_name"])

URL, TOKEN = _secret("SHEET_WEBHOOK_URL"), _secret("SHEET_TOKEN")
if not (URL and TOKEN):
    st.info(ui["ma_off"])
    st.stop()

# ---- sign in ---------------------------------------------------------------------------------
cadre = st.session_state.get("cadre")
if not cadre:
    st.caption(ui["ma_intro"])
    email = st.text_input(ui["ma_email"], key="ma_email").strip().lower()
    c1, c2 = st.columns(2)
    if c1.button(ui["ma_send"]) and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email or ""):
        st.session_state["ma_sent"] = email if records.otp_send(URL, TOKEN, email) else None
        st.session_state["ma_send_failed"] = not st.session_state["ma_sent"]
    if st.session_state.get("ma_send_failed") and not st.session_state.get("ma_sent"):
        st.error(ui["ma_send_fail"])
    if st.session_state.get("ma_sent") == email and email:
        st.success(ui["ma_sent"])
        code = st.text_input(ui["ma_code"], max_chars=6, key="ma_code").strip()
        if st.button(ui["ma_verify"]) and code:
            ok, res = records.otp_verify(URL, TOKEN, email, code)
            if ok:
                st.session_state["cadre"] = dict(res, staff=False)
                st.rerun()
            else:
                st.error(ui["ma_wrong"])
    PIN = _secret("STAFF_PIN")
    if PIN:
        with st.expander("🔒 " + ui["pin"]):
            typed = st.text_input(ui["pin"], type="password", key="ma_pin")
            if typed and hmac.compare_digest(str(typed), str(PIN)):
                st.session_state["cadre"] = {"email": "", "name": "PRASARI", "role": "staff", "lang": lang, "area_json": "", "staff": True}
                st.session_state["staff_ok"] = True
                st.rerun()
            elif typed:
                st.error(ui["pin_wrong"])
    st.stop()

staff = bool(cadre.get("staff"))
area = None if staff else alerts.parse_area(cadre.get("area_json"))
h1, h2 = st.columns([4, 1])
h1.subheader(ui["ma_hello"].format(name=cadre.get("name") or ""))
if h2.button(ui["ma_signout"]):
    st.session_state.pop("cadre", None)
    st.session_state.pop("ma_sent", None)
    st.rerun()
st.caption(f"{ui['ma_area']}: " + (ui["ma_area_all"] if area is None else (alerts.area_label(area) or "-")))

# ---- data ------------------------------------------------------------------------------------
if st.button(ui["vp_refresh"]) or "ma_rows" not in st.session_state:
    ok1, raw = records.fetch_crops(URL, TOKEN)
    ok2, ev = records.fetch_events(URL, TOKEN)
    ok3, reg = records.fetch_register(URL, TOKEN)
    if ok1 and ok2:
        st.session_state["ma_rows"] = vp.enrich(vp.latest_only(raw))
        st.session_state["ma_events"] = ev
        st.session_state["ma_names"] = {str(f.get("farmer_id")): str(f.get("farmer", "")) for f in (reg if ok3 else [])}
        st.session_state.pop("ma_rain", None)
        st.session_state.pop("ma_fail", None)
    else:
        st.session_state["ma_fail"] = True
if st.session_state.get("ma_fail"):
    st.warning(ui["vp_fail"])
rows_all = st.session_state.get("ma_rows", [])
events = st.session_state.get("ma_events", [])
names = st.session_state.get("ma_names", {})
crop_names = {c["crop"]: c["names"][lang] for c in engine.load_crops()}
today = alerts.ist_today()
mine = [r for r in rows_all if r["place_ok"] and alerts.area_match(r, area)]
if "ma_rain" not in st.session_state:
    st.session_state["ma_rain"] = weather.for_rows(mine)
rain = st.session_state["ma_rain"]

tabs = st.tabs([ui["ma_tab_alerts"], ui["ma_tab_plans"], ui["ma_tab_digest"]] + ([ui["ma_tab_admin"]] if staff else []))
EVENT_OF = {"topdress": "topdress_done", "pest": "pest_checked", "harvest": "harvested", "record": "record_done",
            "sow_soon": "sowed", "need_sow": "sowed"}


def record(plans: list[dict], event: str, detail: str, when: dt.date) -> bool:
    ok_all = True
    for p in plans:
        ok, _ = records.post_event(URL, TOKEN, p["plan_key"], event, detail, when, by=cadre.get("name") or cadre.get("email", ""), row=p["row"])
        ok_all &= ok
    return ok_all


# ---- this week -------------------------------------------------------------------------------
with tabs[0]:
    al = alerts.compute(mine, events, today, area, rain)
    bl = alerts.batches(al)
    if not bl:
        st.success(ui["ma_quiet"])
    for i, b in enumerate(bl):
        label = f"**{ui['ak_' + b['kind']]}** - " + alerts.batch_line(b, lang, crop_names)
        if b["kind"] == "rain_delay":
            st.info("🌧️ " + label)
            continue
        with st.expander(label):
            picks = []
            for j, p in enumerate(b["plans"]):
                nm = names.get(p["farmer_id"], "")
                txt = f"{nm} ({p['farmer_id']})" if nm else p["farmer_id"]
                if st.checkbox(txt + (" ~" if p["planned"] and b["kind"] != "need_sow" else ""), value=True, key=f"c{i}_{j}"):
                    picks.append(p)
            when = st.date_input(ui["ma_when"], value=today, key=f"d{i}")
            if st.button(ui["ma_done"] + f" ({len(picks)})", key=f"b{i}", disabled=not picks):
                detail = b["detail"] if b["kind"] in ("topdress", "pest") else ""
                if record(picks, EVENT_OF[b["kind"]], detail, when):
                    st.success(ui["ma_saved"])
                    st.session_state["ma_events"] = events + [{"plan_key": p["plan_key"], "event": EVENT_OF[b["kind"]], "detail": detail,
                                                               "event_date": when.isoformat(), "saved_at": today.isoformat()} for p in picks]
                    st.rerun()
                else:
                    st.error(ui["ma_save_fail"])
    st.caption(ui["ma_plan_tilde"])
    st.caption(ui["ma_weather_off"])

# ---- plans in my area --------------------------------------------------------------------------
with tabs[1]:
    idx = alerts.index_events(events)
    plan_rows = []
    for r in mine:
        k = r.get("plan_key") or ""
        if not k:
            continue
        real = idx[k]["sowed"] if k in idx else None
        plan_rows.append({ui["farmer_name"]: names.get(r.get("farmer_id", ""), ""), ui["farmer_id"]: r.get("farmer_id", ""),
                          ui["village_pick"]: r["village"], ui["crop"]: crop_names.get(r["crop"], r["crop"]),
                          ui["ma_sow_rec"]: str(real or ""), "planned": str(r.get("sow_date", ""))[:10], "key": k})
    if not plan_rows:
        st.info(ui["ma_no_plans"])
    else:
        df = pd.DataFrame(plan_rows)
        st.dataframe(df.drop(columns=["key"]), use_container_width=True, hide_index=True)
        pick = st.selectbox(ui["ma_sow_rec"], [p["key"] for p in plan_rows],
                            format_func=lambda k: next(f"{p[ui['farmer_name']] or p[ui['farmer_id']]} - {p[ui['village_pick']]} - {p[ui['crop']]}" for p in plan_rows if p["key"] == k))
        d_real = st.date_input(ui["ma_when"], value=today, key="sow_when")
        c_a, c_b, c_c = st.columns(3)
        row = next(r for r in mine if r.get("plan_key") == pick)
        for col, (label, ev) in zip((c_a, c_b, c_c), ((ui["ma_save_ev"] + " - " + ui["ma_sow_rec"], "sowed"), (ui["ma_harvested"], "harvested"), (ui["ma_record"], "record_done"))):
            if col.button(label, key="pl_" + ev):
                if record([{"plan_key": pick, "row": row}], ev, "", d_real):
                    st.session_state["ma_events"] = events + [{"plan_key": pick, "event": ev, "detail": "", "event_date": d_real.isoformat(), "saved_at": today.isoformat()}]
                    st.rerun()
                else:
                    st.error(ui["ma_save_fail"])

# ---- Monday message preview ----------------------------------------------------------------------
with tabs[2]:
    monday = today - dt.timedelta(days=today.weekday())
    al21 = alerts.compute(mine, events, today, area, rain, horizon=21)
    soon = [a for a in al21 if a["kind"] == "need_sow" or (a["due"] - today).days <= 7]
    later = len({a["plan_key"] for a in al21 if a["kind"] in ("topdress", "harvest") and (a["due"] - today).days > 7})
    wins = alerts.wins_last_week(events, mine, today, area)
    subject, body = alerts.digest(cadre.get("name") or "", alerts.area_label(area) if area is not None else "", soon, wins, lang,
                                  crop_names, monday=monday, states=alerts.area_states(area), later=later)
    st.markdown(f"**{subject}**")
    st.caption(ui["ma_copy"])
    st.code(body, language=None)
    if cadre.get("email"):
        if st.button(ui["ma_send_test"]):
            ok_m, err_m = records.send_mail(URL, TOKEN, cadre["email"], subject, body)
            if ok_m:
                st.success(ui["ma_test_sent"])
            else:
                st.error(ui["ma_save_fail"] + f" {err_m}")

# ---- cadre list (staff) --------------------------------------------------------------------------
if staff:
    with tabs[3]:
        st.caption(ui["ad_help"])
        ok_c, cad = records.fetch_cadres(URL, TOKEN)
        if ok_c and cad:
            st.markdown(f"**{ui['ad_list']}**")
            show = pd.DataFrame([{ui["ma_email"]: c.get("email"), ui["ad_name"]: c.get("name"), ui["ad_role"]: c.get("role"),
                                  ui["ad_lang"]: c.get("lang"), ui["ad_mail"]: c.get("send_email"), ui["ad_active"]: c.get("active"),
                                  ui["ma_area"]: alerts.area_label(alerts.parse_area(c.get("area_json")))} for c in cad])
            st.dataframe(show, use_container_width=True, hide_index=True)
        st.subheader(ui["ad_title"])
        cur = {c.get("email"): c for c in cad} if ok_c else {}
        edit = st.selectbox(ui["ma_email"], [""] + sorted(cur), key="ad_edit")
        base = cur.get(edit, {})
        if st.session_state.get("ad_loaded") != edit:
            st.session_state["ad_loaded"] = edit
            st.session_state["ad_area"] = alerts.parse_area(base.get("area_json"))
        e_mail = st.text_input(ui["ma_email"] + " ", value=edit, key=f"ad_mail_{edit}").strip().lower()
        e_name = st.text_input(ui["ad_name"], value=base.get("name", ""), key=f"ad_name_{edit}")
        r1, r2, r3, r4 = st.columns(4)
        role = r1.selectbox(ui["ad_role"], ["professional", "community"], index=0 if base.get("role", "professional") != "community" else 1,
                            format_func=lambda x: ui["ad_role_pro"] if x == "professional" else ui["ad_role_comm"], key=f"ad_role_{edit}")
        c_lang = r2.selectbox(ui["ad_lang"], i18n.LANGS, index=i18n.LANGS.index(base.get("lang")) if base.get("lang") in i18n.LANGS else 0,
                              format_func=i18n.LANG_NAMES.get, key=f"ad_lang_{edit}")
        send = r3.checkbox(ui["ad_mail"], value=(str(base.get("send_email", "yes" if role == "professional" else "no")).lower() != "no"), key=f"ad_send_{edit}")
        active = r4.checkbox(ui["ad_active"], value=(str(base.get("active", "yes")).lower() != "no"), key=f"ad_act_{edit}")
        # area builder: state -> district -> block -> GPs
        a1, a2, a3 = st.columns(3)
        s_name = a1.selectbox(ui["state"], list(location.STATE_ABBR), format_func=lambda s: i18n.STATE_NAMES[lang].get(s, s), key="ad_state")
        dm = location.master(s_name).drop_duplicates("district_code")[["district_code", "district_name"]].sort_values("district_name")
        d_code = a2.selectbox(ui["district"], list(dm.district_code), format_func=lambda c: dm.set_index("district_code").district_name[c], key="ad_dist")
        bl_ = location.blocks(s_name, d_code)
        b_code = a3.selectbox(ui["block_pick"], [b["code"] for b in bl_], format_func=lambda c: next(b["label"] for b in bl_ if b["code"] == c), key="ad_block")
        gp_codes = []
        if location.has_gp(s_name):
            gl = location.gps(s_name, b_code)
            gp_codes = st.multiselect(ui["ad_gps"], [g["code"] for g in gl], format_func=lambda c: next(g["name"] for g in gl if g["code"] == c), key="ad_gps")
        if st.button(ui["ad_add_area"]):
            ab = location.STATE_ABBR[s_name]
            new = [{"state": ab, "block": b_code, "gp": g} for g in gp_codes] or [{"state": ab, "block": b_code, "gp": ""}]
            have = {json.dumps(a, sort_keys=True) for a in st.session_state["ad_area"]}
            st.session_state["ad_area"] += [a for a in new if json.dumps(a, sort_keys=True) not in have]
        st.caption(f"{ui['ad_area_now']}: " + (alerts.area_label(st.session_state["ad_area"]) or "-"))
        z1, z2 = st.columns(2)
        if z1.button(ui["ad_clear"]):
            st.session_state["ad_area"] = []
            st.rerun()
        if z2.button(ui["ad_save"], type="primary"):
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e_mail or "") or not e_name.strip():
                st.error(ui["ad_need"])
            else:
                ok, err = records.save_cadre(URL, TOKEN, {"email": e_mail, "name": e_name.strip(), "role": role, "lang": c_lang,
                                                           "send_email": "yes" if send else "no", "active": "yes" if active else "no",
                                                           "area_json": json.dumps(st.session_state["ad_area"], separators=(",", ":"))})
                if ok:
                    st.success(ui["ma_saved"])
                else:
                    st.error(ui["ma_save_fail"] + f" {err}")

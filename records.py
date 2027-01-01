"""Optional register of reports in a free Google Sheet (via a Google Apps Script web app).

Nothing here is needed for the app to work. If the two secrets below are not set, the app simply
skips saving. See README ("Save reports to a Google Sheet") for the 10-minute set-up.

Secrets (Streamlit -> Settings -> Secrets):
    SHEET_WEBHOOK_URL = "https://script.google.com/macros/s/.../exec"
    SHEET_TOKEN = "a-long-random-password-you-also-put-in-the-script"
"""
from __future__ import annotations

import datetime as dt
import json
from typing import NamedTuple
import re
import urllib.parse
import urllib.request

import engine
import sowing


def digits10(mobile: str) -> str:
    """Last 10 digits of a phone number. Only kept so that very old rows can still be read; V4 never asks for one."""
    return re.sub(r"\D", "", mobile or "")[-10:]


class SaveResult(NamedTuple):
    ok: bool
    error: str
    farmer_id: str
    member_ids: list
    group_id: str = ""
    duplicates: tuple = ()      # farmer IDs already in the village with the same name (error == "duplicate")


def key_das_of(d: dict) -> dict:
    """Timing of the jobs that matter, in days after Day 0, so alerts can be dated from the real sowing date."""
    td = sorted({r["das_from"] for r in d["calendar"] if str(r["op"]).startswith("topdress")})
    pests = [[p["pest_id"], p["das_from"], p["das_to"]] for p in d["pests"] if p["severity"] == "H"][:3]
    return {"td": td, "hs": int(d["meta"]["first_harvest_das"]), "he": int(d["meta"]["last_harvest_das"]), "pests": pests}


def _crop_rows(report: dict, loc: dict, wage: float | None = None, sow_dates: dict | None = None, group: dict | None = None) -> list[dict]:
    """One row per crop with fertiliser need, estimated yield and income range (draft numbers)."""
    import dpr  # local import: dpr loads the knowledge-base files
    wage = dpr.DEFAULT_WAGE if wage is None else wage
    acre_per_ha = 1 / engine.ACRE_HA
    today = report["today"]
    rows = []
    for idx, e in enumerate(report["entries"]):
        t = e["plan"]["all_totals"]
        ckey, season = e["crop"]["crop"], e["season"]
        sow_mode, sow_d = sowing.resolve(e.get("sow"), None)
        if sow_dates and sow_dates.get(idx):     # older callers
            sow_mode, sow_d = "exact", sow_dates[idx]
        row = {
            "crop": ckey, "season": season,
            "area_acre": round(e["area_ha"] * acre_per_ha, 3), "approach": report["approach"],
            "cost": round(e["plan"]["cost"]),
            "urea_kg": round(t.get("urea", 0), 1), "dap_kg": round(t.get("dap", 0), 1),
            "mop_kg": round(t.get("mop", 0), 1), "fym_kg": round(t.get("fym", 0)),
            "oilcake_kg": round(t.get("oilcake", 0), 1),
            "year": sowing.season_year(season, sow_d or today),
            "status": "draft",
            "plot_no": (group or {}).get("plot_no", 1), "group_id": (group or {}).get("group_id", ""),
            "date_status": sow_mode, "sow_date": sow_d.isoformat() if sow_d else "",
            "plan_key": f"{report['report_id']}|{ckey}|{season}",
            "plot_type": (group or {}).get("plot_type", "individual"), "n_members": (group or {}).get("n_members", 1),
            "inputs_json": json.dumps({k: round(v, 2) for k, v in t.items() if v and v > 0}, separators=(",", ":")),
        }
        # lime is applied once for the whole land; share it out by area
        if report.get("lime_kg") and report.get("land_ha"):
            row["lime_kg"] = round(report["lime_kg"] * e["area_ha"] / report["land_ha"], 1)
        if dpr.has_dpr(ckey, season):
            try:
                d = dpr.build(report, e, e["crop"], sow_d, wage=float(wage), date_mode=sow_mode)
                sc = d["scenarios"]
                row.update({
                    "yield_low_q": round(sc["low"]["yield"], 2), "yield_likely_q": round(sc["likely"]["yield"], 2),
                    "yield_high_q": round(sc["high"]["yield"], 2),
                    "income_low": round(sc["low"]["income"]), "income_likely": round(sc["likely"]["income"]),
                    "income_high": round(sc["high"]["income"]),
                    "cost_dpr": round(d["cost"]), "seed_kg": round(d["meta"].get("seed_kg", 0) * d["acre"], 2),
                    "key_das": json.dumps(key_das_of(d), separators=(",", ":")),
                })
            except Exception:  # a missing DPR number must never stop the plan from being saved
                pass
        rows.append(row)
    return rows


def build_payload(report: dict, token: str, loc: dict | None = None, wage: float | None = None,
                  group: dict | None = None) -> dict:
    """Plain-JSON version of a report: one row for the soil test + one row per crop.

    `loc` holds the location codes chosen in the form (see location.py): state_code, district_code, block_code,
    gp_code, village_code, village_key, shg_key, id_prefix and (for an earlier farmer) farmer_id.
    No phone number is ever sent.
    """
    loc = loc or {}
    mid = {k: round(sum(v) / 2, 2) for k, v in report["soil"].items()}
    r = report["ratings"]
    acre_per_ha = 1 / engine.ACRE_HA
    group = dict(group or {})
    members = [m for m in group.get("member_ids", []) if m]
    new_members = [m.strip() for m in group.get("new_members", []) if m and m.strip()]
    is_group = group.get("plot_type") == "group"
    group["plot_type"] = "group" if is_group else "individual"
    group["n_members"] = (1 + len(members) + len(new_members)) if is_group else 1
    if is_group:
        group["n_members"] = max(group["n_members"], int(group.get("n_members_typed") or 0))
    group["plot_no"] = int(group.get("plot_no") or 1)
    crops = _crop_rows(report, loc, wage, group=group)
    row = {
        "report_id": report["report_id"], "saved_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "test_date": report["test_date"].isoformat(), "farmer": report["farmer"],
        "plot": report["plot"], "village": report["village"],
        "block": report["block"], "state": report["state"], "district": report["district"],
        "zone": report["zone"], "prepared_by": report["prepared_by"], "shg": report["shg"],
        "scan_id": report["scan_id"],
        "n_mid": mid.get("n", ""), "oc_mid": mid.get("oc", ""), "clay_mid": mid.get("clay", ""),
        "k_mid": mid.get("k", ""), "p_mid": mid.get("p", ""), "cec_mid": mid.get("cec", ""),
        "n_rating": r.get("n", ""), "oc_rating": r.get("oc", ""), "k_rating": r.get("k", ""),
        "p_rating": r.get("p", ""), "cec_rating": r.get("cec", ""),
        "ph": report["ph"] if report["ph"] is not None else "",
        "land_acre": round(report["land_ha"] * acre_per_ha, 3), "approach": report["approach"],
        "crops_summary": ", ".join(f"{c['crop']} ({c['season']}, {c['area_acre']} ac)" for c in crops),
        "total_cost": round(report["cost"]),
        "no_test": 1 if report.get("no_test") else 0,
        "plot_type": group["plot_type"], "n_members": group["n_members"],
        "member_ids": members if is_group else [], "new_members": new_members if is_group else [],
        "shg_status": group.get("shg_status", ""),
        "plot_no": group["plot_no"], "group_id": group.get("group_id", ""),
        "member_of_group": group.get("member_of_group", ""), "allow_duplicate": bool(group.get("allow_duplicate")),
        "crops": crops,  # one row per crop for the "Crops" tab
    }
    for k in ("state_code", "district_code", "block_code", "gp_code", "village_code", "village_key", "shg_key",
              "id_prefix", "farmer_id"):
        row[k] = loc.get(k, "")
    return {"token": token, "action": "save", "report": row}


def _open(req_or_url, timeout: int = 20):
    return urllib.request.urlopen(req_or_url, timeout=timeout)


def _post(url: str, data: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(data).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with _open(req) as resp:  # Apps Script answers with a redirect; urllib follows it
        return json.loads(resp.read().decode("utf-8"))


def _get(url: str, token: str, timeout: int = 15, **params) -> dict:
    q = urllib.parse.urlencode({"token": token, **params})
    with _open(url + ("&" if "?" in url else "?") + q, timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def save_report(url: str, token: str, report: dict, loc: dict | None = None, group: dict | None = None) -> SaveResult:
    """POST the report to the Apps Script. Returns SaveResult(ok, error, farmer_id, member_ids)."""
    try:
        out = _post(url, build_payload(report, token, loc, group=group))
        return SaveResult(bool(out.get("ok")), str(out.get("error", "")), str(out.get("farmer_id", "")), list(out.get("member_ids", [])),
                          str(out.get("group_id", "")), tuple(out.get("duplicates", []) or ()))
    except Exception as e:  # offline, wrong URL, wrong token...
        return SaveResult(False, f"{type(e).__name__}: {str(e)[:200]}", "", [])


def fetch_history(url: str, token: str, farmer_id: str, timeout: int = 10) -> tuple[bool, list[dict]]:
    """Earlier saved tests of one farmer ID (newest last). Returns (ok, rows)."""
    fid = (farmer_id or "").strip().upper()
    if not fid:
        return False, []
    try:
        out = _get(url, token, timeout, action="history", farmer_id=fid)
        if not out.get("ok"):
            return False, []
        rows = out.get("rows", [])
        for r in rows:
            r["test_date"] = str(r.get("test_date", ""))[:10]
        rows.sort(key=lambda r: r["test_date"])
        return True, rows
    except Exception:
        return False, []


def find_farmers(url: str, token: str, village_key: str, q: str = "") -> tuple[bool, list[dict]]:
    """Farmers already registered in a village whose name contains `q`: [{farmer_id, farmer, shg}]."""
    try:
        out = _get(url, token, 10, action="find", village_key=village_key, q=q)
        return bool(out.get("ok")), out.get("rows", [])
    except Exception:
        return False, []


def shg_names(url: str, token: str, village_key: str) -> list[str]:
    try:
        out = _get(url, token, 10, action="shgs", village_key=village_key)
        return [str(x) for x in out.get("rows", [])] if out.get("ok") else []
    except Exception:
        return []


def fetch_crops(url: str, token: str) -> tuple[bool, list[dict]]:
    """Every saved crop row (used by the village plan page)."""
    try:
        out = _get(url, token, 30, action="crops")
        return bool(out.get("ok")), out.get("rows", [])
    except Exception:
        return False, []


def fetch_plans(url: str, token: str, farmer_id: str = "", group_id: str = "") -> tuple[bool, list[dict]]:
    """Crop plans already saved for one farmer ID or one group ID (to decide replace / another plot)."""
    try:
        out = _get(url, token, 12, action="plans", farmer_id=(farmer_id or "").strip().upper(), group_id=(group_id or "").strip().upper())
        return bool(out.get("ok")), out.get("rows", []) if out.get("ok") else []
    except Exception:
        return False, []


def fetch_groups(url: str, token: str, village_key: str) -> tuple[bool, list[dict]]:
    """Group plots in a village: [{group_id, shg, n_members, linked}] (linked = members who have their own ID)."""
    try:
        out = _get(url, token, 12, action="groups", village_key=village_key)
        return bool(out.get("ok")), out.get("rows", []) if out.get("ok") else []
    except Exception:
        return False, []


def fix_place(url: str, token: str, report_id: str, farmer_id: str, loc: dict) -> tuple[bool, str]:
    """Staff fix for a plan saved without a place: sets the place on that plan (and on the farmer if it was empty)."""
    keys = ("state_code", "district_code", "block_code", "gp_code", "village_code", "village_key", "village", "block", "district", "state")
    try:
        out = _post(url, {"token": token, "action": "fixplace", "report_id": report_id, "farmer_id": farmer_id,
                          "place": {k: loc.get(k, "") for k in keys}})
        return bool(out.get("ok")), str(out.get("error", ""))
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:200]}"


def fetch_coords(url: str, token: str) -> dict:
    """Village points added by staff: {village_key: (lat, lon, status)}; the newest entry of a village wins."""
    try:
        out = _get(url, token, 15, action="coords")
        res = {}
        for r in out.get("rows", []) if out.get("ok") else []:
            try:
                res[str(r["village_key"])] = (float(r["lat"]), float(r["lon"]), str(r.get("status") or "field-verified"))
            except (KeyError, ValueError, TypeError):
                continue
        return res
    except Exception:
        return {}


def save_coord(url: str, token: str, village_key: str, lat: float, lon: float, set_by: str = "") -> tuple[bool, str]:
    try:
        out = _post(url, {"token": token, "action": "coord",
                          "coord": {"village_key": village_key, "lat": lat, "lon": lon, "status": "field-verified", "set_by": set_by}})
        return bool(out.get("ok")), str(out.get("error", ""))
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:200]}"


def _rows(url, token, action, timeout=30):
    try:
        out = _get(url, token, timeout, action=action)
        return bool(out.get("ok")), out.get("rows", [])
    except Exception:
        return False, []


def fetch_events(url: str, token: str) -> tuple[bool, list[dict]]:
    return _rows(url, token, "events")


def fetch_register(url: str, token: str) -> tuple[bool, list[dict]]:
    """The farmer register (IDs, names, village, SHG). Names are for staff pages only."""
    return _rows(url, token, "farmers")


def fetch_cadres(url: str, token: str) -> tuple[bool, list[dict]]:
    return _rows(url, token, "cadres")


def post_event(url: str, token: str, plan_key: str, event: str, detail: str = "", event_date=None, by: str = "",
               row: dict | None = None) -> tuple[bool, str]:
    """Record something that happened: sowed / topdress_done / pest_checked / harvested / record_done."""
    row = row or {}
    ev = {"plan_key": plan_key, "report_id": row.get("report_id") or plan_key.split("|")[0], "crop": row.get("crop", ""), "season": row.get("season", ""),
          "farmer_id": row.get("farmer_id", ""), "event": event, "detail": detail, "by": by,
          "event_date": (event_date or dt.date.today()).isoformat()}
    try:
        out = _post(url, {"token": token, "action": "event", "event": ev})
        return bool(out.get("ok")), str(out.get("error", ""))
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:200]}"


def save_cadre(url: str, token: str, cadre: dict) -> tuple[bool, str]:
    try:
        out = _post(url, {"token": token, "action": "cadre_save", "cadre": cadre})
        return bool(out.get("ok")), str(out.get("error", ""))
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:200]}"


def otp_send(url: str, token: str, email: str) -> bool:
    try:
        return bool(_post(url, {"token": token, "action": "otp_send", "email": email}).get("ok"))
    except Exception:
        return False


def otp_verify(url: str, token: str, email: str, code: str) -> tuple[bool, dict | str]:
    """(True, cadre profile) or (False, reason)."""
    try:
        out = _post(url, {"token": token, "action": "otp_verify", "email": email, "code": code})
        return (True, out["cadre"]) if out.get("ok") else (False, str(out.get("error", "wrong code")))
    except Exception as e:
        return False, f"{type(e).__name__}"


def send_mail(url: str, token: str, to: str, subject: str, body: str) -> tuple[bool, str]:
    try:
        out = _post(url, {"token": token, "action": "mail", "to": to, "subject": subject, "body": body})
        return bool(out.get("ok")), str(out.get("error", ""))
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:200]}"


def change_since_last(current_mid: dict, rows: list[dict]) -> dict | None:
    """Difference between this test and the latest saved one: {'n': +12.3, ...} or None."""
    if not rows:
        return None
    last = rows[-1]
    out = {}
    for k in ("n", "p", "k", "oc"):
        try:
            out[k] = round(float(current_mid[k]) - float(last[f"{k}_mid"]), 2)
        except (KeyError, TypeError, ValueError):
            pass
    return out or None

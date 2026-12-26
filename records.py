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
import re
import urllib.parse
import urllib.request

import engine


def digits10(mobile: str) -> str:
    """Last 10 digits of a phone number (so +91 and spaces do not matter)."""
    return re.sub(r"\D", "", mobile or "")[-10:]


def build_payload(report: dict, token: str) -> dict:
    """Plain-JSON version of a report: one row for the soil test + one row per crop."""
    mid = {k: round(sum(v) / 2, 2) for k, v in report["soil"].items()}
    r = report["ratings"]
    acre_per_ha = 1 / engine.ACRE_HA
    crops = []
    for e in report["entries"]:
        t = e["plan"]["all_totals"]
        crops.append({
            "crop": e["crop"]["crop"], "season": e["season"],
            "area_acre": round(e["area_ha"] * acre_per_ha, 3), "approach": report["approach"],
            "cost": round(e["plan"]["cost"]),
            "urea_kg": round(t.get("urea", 0), 1), "dap_kg": round(t.get("dap", 0), 1),
            "mop_kg": round(t.get("mop", 0), 1), "fym_kg": round(t.get("fym", 0)),
            "oilcake_kg": round(t.get("oilcake", 0), 1),
        })
    row = {
        "report_id": report["report_id"], "saved_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "test_date": report["test_date"].isoformat(), "farmer": report["farmer"],
        "mobile": digits10(report["mobile"]), "plot": report["plot"], "village": report["village"],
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
        "crops": crops,  # one row per crop for the "Crops" tab
    }
    return {"token": token, "action": "save", "report": row}


def _open(req_or_url, timeout: int = 20):
    return urllib.request.urlopen(req_or_url, timeout=timeout)


def save_report(url: str, token: str, report: dict) -> tuple[bool, str]:
    """POST the report to the Apps Script. Returns (ok, message)."""
    try:
        data = json.dumps(build_payload(report, token)).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
        with _open(req) as resp:  # Apps Script answers with a redirect; urllib follows it
            out = json.loads(resp.read().decode("utf-8"))
        return bool(out.get("ok")), str(out.get("error", ""))
    except Exception as e:  # offline, wrong URL, wrong token...
        return False, f"{type(e).__name__}: {str(e)[:200]}"


def fetch_history(url: str, token: str, mobile: str, plot: str = "", timeout: int = 10) -> tuple[bool, list[dict]]:
    """Earlier saved tests for a mobile number (newest last). Returns (ok, rows)."""
    m = digits10(mobile)
    if not m:
        return False, []
    try:
        q = urllib.parse.urlencode({"action": "history", "token": token, "mobile": m, "plot": plot})
        with _open(url + ("&" if "?" in url else "?") + q, timeout) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        if not out.get("ok"):
            return False, []
        rows = out.get("rows", [])
        for r in rows:
            r["test_date"] = str(r.get("test_date", ""))[:10]
        rows.sort(key=lambda r: r["test_date"])
        return True, rows
    except Exception:
        return False, []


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

"""What needs attention this week, per plan, and the friendly Monday message.

Plain Python (no Streamlit). Input: the register's Crops rows (see villageplan.enrich), the Events rows
(what really happened), today's date, and optionally a district weather summary.

Honest dating: every date is Day 0 + days. Day 0 is the REAL sowing date once a cadre has recorded it
(event "sowed"); until then the planned date is used and the alert is marked `planned`.
"""
from __future__ import annotations

import datetime as dt
import json
from collections import defaultdict

import greetings
import i18n
import location

HORIZON = 7           # look this many days ahead
GRACE = 3             # still show a job this many days after its date
STALE_SOW = 75        # stop nagging for a sowing date after this many days
KIND_ORDER = {"rain_delay": 0, "topdress": 1, "pest": 2, "sow_soon": 3, "harvest": 4, "need_sow": 5, "record": 6}


def ist_today() -> dt.date:
    from zoneinfo import ZoneInfo
    return dt.datetime.now(ZoneInfo("Asia/Kolkata")).date()


def area_label(area: list[dict] | None, max_gp: int = 4) -> str:
    """'Masaliya: Bhalki, Kadma' style text for a cadre's area (names from the government list)."""
    if area is None:
        return ""
    by: dict[tuple, list] = defaultdict(list)
    for a in area:
        ab = a.get("state", "")
        state = next((k for k, v in location.STATE_ABBR.items() if v == ab), None)
        if not state or not a.get("block"):
            continue
        df = location.master(state)
        b = df[df.block_code == a["block"]]
        if b.empty:
            continue
        key = (state, b.iloc[0].block_name)
        if a.get("gp"):
            g = b[b.gp_code == a["gp"]]
            if not g.empty:
                by[key].append(g.iloc[0].gp_name)
        elif a.get("village_key"):
            v = location.village_row(state, a["village_key"].split(":", 1)[-1])
            if v:
                by[key].append(v["village"])
        else:
            by[key]
    parts = []
    for (state, block), names in by.items():
        names = sorted(set(names))
        if names:
            parts.append(f"{block}: " + ", ".join(names[:max_gp]) + (f" +{len(names) - max_gp}" if len(names) > max_gp else ""))
        else:
            parts.append(block)
    return "; ".join(parts)


def area_states(area: list[dict] | None):
    """Set of state letters of an area (None = every state)."""
    if area is None:
        return None
    return {a["state"] for a in area if a.get("state")} or None


def pdate(s) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def index_events(events: list[dict]) -> dict:
    """plan_key -> {'sowed': date|None, 'td': {idx}, 'pests': {id}, 'harvested': date|None, 'record': date|None}."""
    out: dict[str, dict] = defaultdict(lambda: {"sowed": None, "td": set(), "pests": set(), "harvested": None, "record": None})
    for e in sorted(events, key=lambda e: (str(e.get("saved_at") or ""),)):
        k = str(e.get("plan_key") or "")
        if not k:
            continue
        st, kind, d = out[k], str(e.get("event") or ""), pdate(e.get("event_date"))
        if kind == "sowed" and d:
            st["sowed"] = d
        elif kind == "topdress_done":
            try:
                st["td"].add(int(float(e.get("detail"))))
            except (TypeError, ValueError):
                pass
        elif kind == "pest_checked":
            st["pests"].add(str(e.get("detail")))
        elif kind == "harvested":
            st["harvested"] = d or dt.date.today()
        elif kind == "record_done":
            st["record"] = d or dt.date.today()
    return out


def area_match(row: dict, area: list[dict] | None) -> bool:
    """area: list of {'state': 'JH', 'block': code, 'gp': code or '', 'village_key': full key or ''}; None = everything."""
    if area is None:
        return True
    ab = location.STATE_ABBR.get(row.get("state_name"), "")
    for a in area:
        if a.get("state") and a["state"] != ab:
            continue
        if a.get("block") and a["block"] != row.get("block_code"):
            continue
        if a.get("gp") and a["gp"] != row.get("gp_code"):
            continue
        v = a.get("village_key") or a.get("village")
        if v and v != row.get("vkey"):
            continue
        return True
    return False


def parse_area(area_json) -> list[dict]:
    try:
        v = json.loads(area_json) if isinstance(area_json, str) else area_json
        return [a for a in v if isinstance(a, dict) and a.get("state") and a.get("block")]
    except (TypeError, ValueError):
        return []


def compute(rows: list[dict], events: list[dict], today: dt.date, area: list[dict] | None = None,
            weather: dict | None = None, horizon: int = HORIZON) -> list[dict]:
    """The list of things to look at. `weather` = {district_code: {'name': str, 'next3': mm}}."""
    ev = index_events(events)
    out: list[dict] = []
    topdress_districts: dict[str, str] = {}
    for r in rows:
        if not r.get("place_ok") or not area_match(r, area):
            continue
        key = str(r.get("plan_key") or "")
        try:
            kd = json.loads(r.get("key_das") or "")
        except (TypeError, ValueError):
            kd = None
        planned = pdate(r.get("sow_date"))
        status = str(r.get("date_status") or "").lower()      # exact | approx | none | '' (saved by an older version)
        if not key or not kd:
            continue  # saved before version 5: no timing stored
        st = ev[key]
        if not planned and st["sowed"] is None and status != "none":
            continue
        if st["record"]:
            continue
        common = {"plan_key": key, "farmer_id": r.get("farmer_id", "") or r.get("group_id", ""), "village": r.get("village", ""), "gp": r.get("gp", ""),
                  "crop": r.get("crop", ""), "season": r.get("season", ""), "district_code": r.get("district_code", ""),
                  "district": r.get("district", ""), "row": r}
        if not planned and st["sowed"] is None:
            # 'not decided yet': no dated jobs, only a gentle reminder to ask for the sowing date
            saved = pdate(str(r.get("saved_at") or "")[:10]) or today
            if (today - saved).days <= STALE_SOW:
                out.append({**common, "planned": False, "kind": "need_sow", "due": saved, "detail": ""})
            continue
        base = st["sowed"] or planned
        is_plan = st["sowed"] is None
        firm = status == "exact"                     # a date the farmer fixed counts as firm; approx and old plans keep the "~"
        common["planned"] = is_plan and not firm
        end = base + dt.timedelta(days=int(kd.get("he", 0)))
        def add(kind, due, detail=""):
            out.append({**common, "kind": kind, "due": due, "detail": detail})
        if is_plan:
            if today <= planned <= today + dt.timedelta(days=horizon):
                add("sow_soon", planned)
            elif planned < today - dt.timedelta(days=7) and (today - planned).days <= STALE_SOW:
                add("need_sow", planned)          # a gentle count line; the dated jobs below still show, marked "~"
        for i, das in enumerate(kd.get("td", [])):
            d = base + dt.timedelta(days=int(das))
            if i not in st["td"] and today - dt.timedelta(days=GRACE) <= d <= today + dt.timedelta(days=horizon):
                add("topdress", d, str(i))
                if d <= today + dt.timedelta(days=3):      # rain matters only for jobs in the next 3 days
                    topdress_districts[r.get("district_code", "")] = r.get("district", "")
        for pid, a, b in kd.get("pests", []):
            d = base + dt.timedelta(days=int(a))
            if pid not in st["pests"] and today <= d <= today + dt.timedelta(days=horizon):
                add("pest", d, str(pid))
        hs = base + dt.timedelta(days=int(kd.get("hs", 0)))
        if not st["harvested"] and today - dt.timedelta(days=GRACE) <= hs <= today + dt.timedelta(days=horizon):
            add("harvest", hs)
        if not is_plan and not st["record"] and (st["harvested"] or end + dt.timedelta(days=7) <= today) and today <= end + dt.timedelta(days=90):
            add("record", (st["harvested"] or end) + dt.timedelta(days=7))
    if weather:
        for dcode, dname in topdress_districts.items():
            w = weather.get(dcode)
            if w and w.get("next3", 0) >= 30:
                out.append({"kind": "rain_delay", "plan_key": "", "farmer_id": "", "village": "", "gp": "", "crop": "", "season": "",
                            "planned": False, "district_code": dcode, "district": dname, "due": today, "detail": f"{w['next3']:.0f}", "row": {}})
    out.sort(key=lambda a: (KIND_ORDER[a["kind"]], a["due"], a["village"], a["farmer_id"]))
    return out


def wins_last_week(events: list[dict], rows: list[dict], today: dt.date, area: list[dict] | None = None) -> int:
    """How many real steps were recorded in the area in the last 7 days (for a positive Monday message)."""
    keys = {r.get("plan_key") for r in rows if r.get("place_ok") and area_match(r, area)}
    n = 0
    for e in events:
        d = pdate(e.get("saved_at") or e.get("event_date"))
        if e.get("plan_key") in keys and d and 0 <= (today - d).days <= 7:
            n += 1
    return n


# ------------------------------------------------------------------------- batches ----
WINDOW = 2          # jobs whose dates are within 3 days of each other are one batch


def batches(alerts: list[dict]) -> list[dict]:
    """Group plan-level alerts into work batches: same kind, same village, same crop (and same top-dressing number /
    pest), dates within 3 days. One batch = one line in the message and one 'mark all done' in the app."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    out: list[dict] = []
    for a in alerts:
        if a["kind"] == "rain_delay":
            out.append({**a, "n": 0, "plans": [], "start": a["due"], "end": a["due"], "crop": "", "place": a["district"]})
        elif a["kind"] == "need_sow":
            groups[("need_sow", a["village"], a["crop"], "")].append(a)
        else:
            groups[(a["kind"], a["village"], a["crop"], a["detail"])].append(a)
    for key, lst in groups.items():
        lst.sort(key=lambda a: a["due"])
        cur: list[dict] = []
        for a in lst + [None]:
            if a is not None and cur and (a["due"] - cur[0]["due"]).days <= WINDOW:
                cur.append(a)
                continue
            if cur:
                farmers = sorted({p["farmer_id"] for p in cur})
                out.append({"kind": key[0], "village": key[1], "gp": cur[0]["gp"], "crop": key[2], "detail": key[3], "place": key[1],
                            "n": len(farmers), "plans": cur, "start": cur[0]["due"], "end": cur[-1]["due"],
                            "planned": any(p["planned"] for p in cur), "district": cur[0]["district"]})
            cur = [a] if a is not None else []
    out.sort(key=lambda b: (KIND_ORDER[b["kind"]], b["start"], b["place"], b["crop"]))
    return out


# ----------------------------------------------------------------------------- texts ----
def _day(d: dt.date, ui: dict) -> str:
    return ui["wd_" + str(d.weekday())] + d.strftime(" %d %b")


def _when(b: dict, ui: dict) -> str:
    s = ui["wd_" + str(b["start"].weekday())]
    t = s if b["start"] == b["end"] else s + "-" + ui["wd_" + str(b["end"].weekday())]
    return t + (" ~" if b.get("planned") else "")


def alert_line(a: dict, lang: str, crop_names: dict, names: dict | None = None) -> str:
    """One line for a single plan's alert (My Area page)."""
    ui = i18n.UI[lang]
    if a["kind"] == "rain_delay":
        return ui["al_rain"].format(d=a["district"], mm=a["detail"])
    nm = (names or {}).get(a["farmer_id"], "")
    who = f"{nm} ({a['farmer_id'][-4:]})" if nm else a["farmer_id"]
    extra = ""
    if a["kind"] == "topdress":
        extra = f" #{int(a['detail']) + 1}"
    elif a["kind"] == "pest":
        import kbtext
        extra = " - " + kbtext.PEST_NAME[lang].get(a["detail"], a["detail"])
    mark = " ~" if a.get("planned") and a["kind"] != "need_sow" else ""
    return f"{who}, {a['village']}: {crop_names.get(a['crop'], a['crop'])}{extra}, {_day(a['due'], ui)}{mark}"


def batch_line(b: dict, lang: str, crop_names: dict) -> str:
    ui = i18n.UI[lang]
    if b["kind"] == "rain_delay":
        return ui["al_rain"].format(d=b["district"], mm=b["detail"])
    crop = crop_names.get(b["crop"], b["crop"])
    if b["kind"] == "topdress":
        crop += f" #{int(b['detail']) + 1}"
    elif b["kind"] == "pest":
        import kbtext
        crop += " (" + kbtext.PEST_NAME[lang].get(b["detail"], b["detail"]) + ")"
    t = ui["dg_batch1"] if b["n"] == 1 else ui["dg_batch"]
    return t.format(crop=crop, place=b["place"], n=b["n"], when=_when(b, ui))


KIND_KEY = {"topdress": "dg_topdress", "sow_soon": "dg_sow", "pest": "dg_pest", "harvest": "dg_harvest", "record": "dg_record"}


def digest(cadre_name: str, area_label: str, alerts: list[dict], wins: int, lang: str, crop_names: dict,
           monday: dt.date | None = None, states=None, later: int = 0, max_batches: int = 6) -> tuple[str, str]:
    """(subject, body) of the Monday message. Warm, short, never shaming. `alerts` are plan-level (they are batched here)."""
    ui = i18n.UI[lang]
    lines = [ui["dg_hello"].format(name=cadre_name or "")]
    wish = greetings.for_monday(monday, states, lang) if monday else ""
    if wish:
        lines.append(wish)
    if area_label:
        lines.append(ui["dg_intro"].format(area=area_label))
    lines.append(ui["dg_wins"].format(n=wins) if wins > 0 else ui["dg_fresh"])
    lines.append("")
    bl = batches([a for a in alerts if a["kind"] != "need_sow"])
    need = sum(1 for a in alerts if a["kind"] == "need_sow")
    shown, last_kind = 0, None
    for b in bl:
        if shown >= max_batches:
            break
        if b["kind"] != "rain_delay" and b["kind"] != last_kind:
            cnt = sum(x["n"] for x in bl if x["kind"] == b["kind"])
            lines.append(ui[KIND_KEY[b["kind"]]].format(n=cnt))
            last_kind = b["kind"]
        lines.append(("* " if b["kind"] == "rain_delay" else "   - ") + batch_line(b, lang, crop_names))
        shown += 1
    if len(bl) > shown:
        lines.append("   " + ui["dg_more_batches"].format(n=len(bl) - shown))
    if not bl:
        lines.append(ui["dg_quiet"])
    if later:
        lines += ["", ui["dg_later"].format(n=later)]
    if need:
        lines += ["", ui["dg_nudge"].format(n=need)]
    if any(a.get("planned") for a in alerts):
        lines += ["", ui["dg_tilde"]]
    lines += ["", ui["dg_bye"]]
    body = "\n".join(lines)
    n_batches = len(bl)
    subject = ui["dg_subject"].format(n=n_batches) if n_batches else ui["dg_subject_quiet"]
    return subject, body.strip() + "\n"

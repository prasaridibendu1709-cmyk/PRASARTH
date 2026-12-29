"""Checks for alerts (dates from real sowing), batching, area matching, greetings and the Monday message."""
import datetime as dt
import json

import alerts
import digest
import greetings
import i18n
import location as L
import villageplan as vp

D = dt.date
d = L.lgd_district("Jharkhand", "Dumka")[1]
blk = next(b for b in L.blocks("Jharkhand", d, True) if b["name"] == "Masaliya")["code"]
gps = L.gps("Jharkhand", blk)
vA = L.villages("Jharkhand", blk, gps[0]["code"])[0]
vB = L.villages("Jharkhand", blk, gps[1]["code"])[0]
KA, KB = L.full_key("Jharkhand", vA["key"]), L.full_key("Jharkhand", vB["key"])
KD = {"td": [25, 50], "hs": 80, "he": 110, "pests": [["late_blight", 30, 45]]}


def plan(fid, vkey, crop, sow, **kw):
    r = dict(report_id="R" + fid, crop=crop, season="kharif", year=2027, farmer_id=fid, state="Jharkhand", village_key=vkey, shg="",
             sow_date=sow.isoformat(), area_acre=1, status="draft", saved_at="2027-01-01 10:00",
             plan_key=f"R{fid}|{crop}|kharif", key_das=json.dumps(KD), plot_type="individual", n_members=1, member_ids="")
    r.update(kw)
    return r


today = D(2027, 8, 2)                                  # a Monday
# 6 farmers sowed ~25 days ago in village A (top-dressing 1 due about now), 1 farmer in B with a later date
raw = [plan(f"JH-DUM-MAS-{i:04d}", KA, "tomato", today - dt.timedelta(days=24 + (i % 2))) for i in range(1, 7)]
raw.append(plan("JH-DUM-MAS-0009", KB, "tomato", today + dt.timedelta(days=3)))          # sowing soon
raw.append(plan("JH-DUM-MAS-0010", KB, "brinjal", today - dt.timedelta(days=30)))        # planned passed, no real date
raw.append(dict(report_id="OLD", crop="paddy", season="kharif", year=2026, farmer_id="", village_key="", area_acre=1))  # old row: ignored
rows = vp.enrich(vp.latest_only(raw))

al = alerts.compute(rows, [], today, None)
kinds = sorted({a["kind"] for a in al})
assert "topdress" in kinds and "sow_soon" in kinds and "need_sow" in kinds, kinds
bl = alerts.batches(al)
td = [b for b in bl if b["kind"] == "topdress"]
assert len(td) == 1 and td[0]["n"] == 6 and td[0]["place"] == vA["name"], td            # 6 farmers, ONE line

# real sowing date moves everything: farmer 1 really sowed 10 days ago -> his top-dressing is not due now
ev = [{"plan_key": raw[0]["plan_key"], "event": "sowed", "event_date": (today - dt.timedelta(days=10)).isoformat(), "saved_at": "2027-07-20"}]
al2 = alerts.compute(rows, ev, today, None)
assert not [a for a in al2 if a["kind"] == "topdress" and a["farmer_id"] == "JH-DUM-MAS-0001"]
# top-dressing done -> gone
ev2 = [{"plan_key": r["plan_key"], "event": "topdress_done", "detail": "0", "event_date": today.isoformat(), "saved_at": "2027-08-01"} for r in raw[:6]]
assert not [a for a in alerts.compute(rows, ev2, today, None) if a["kind"] == "topdress"]
# the planned-only date is marked
assert all(a["planned"] for a in al if a["kind"] == "topdress")

# area: GP of village A only
areaA = [{"state": "JH", "block": blk, "gp": gps[0]["code"]}]
only = alerts.compute(rows, [], today, areaA)
assert only and all(a["village"] == vA["name"] for a in only)
areaV = [{"state": "JH", "block": blk, "gp": "", "village_key": KB}]
assert all(a["village"] == vB["name"] for a in alerts.compute(rows, [], today, areaV))
assert alerts.compute(rows, [], today, [{"state": "WB", "block": blk}]) == []
assert alerts.parse_area("not json") == [] and alerts.parse_area('[{"state":"JH"}]') == []     # an empty/odd area matches nothing
assert "Masaliya" in alerts.area_label(areaA)

# rain: heavy rain forecast and a top-dressing in 3 days -> one rain line
rain = {rows[0]["district_code"]: {"name": "Dumka", "next3": 42.0}}
r_al = alerts.compute(rows, [], today, None, rain)
assert any(a["kind"] == "rain_delay" for a in r_al)

# Monday message in the three languages
crop_names = {"tomato": "Tomato", "brinjal": "Brinjal"}
for lang in i18n.LANGS:
    subj, body = alerts.digest("Rina", "Masaliya", al, 9, lang, crop_names, monday=today, states={"JH"}, later=12)
    assert subj and "Rina" in body and "6" in body and "~" in body, body
en_subj, en_body = alerts.digest("Rina", "Masaliya", al, 9, "en", crop_names, monday=today, states={"JH"})
assert "Tomato" in en_body and "6 farmers" in en_body and en_body.count("\n") < 30, en_body
assert "overdue" not in en_body.lower() and "late" not in en_body.lower().replace("late blight", "")      # no shaming words
# a big area stays short: 30 farmers, 4 crops, 10 sowing dates
big = []
for i in range(120):
    big.append(plan(f"JH-DUM-MAS-{i + 100:04d}", KA if i % 2 else KB, ["tomato", "brinjal", "chilli", "pea"][i % 4], today - dt.timedelta(days=22 + (i * 7) % 10)))
brows = vp.enrich(vp.latest_only(big))
bal = alerts.compute(brows, [], today, None)
_, bbody = alerts.digest("Rina", "x", bal, 0, "en", {"tomato": "Tomato", "brinjal": "Brinjal", "chilli": "Chilli", "pea": "Pea"}, monday=today)
assert len(bbody.splitlines()) < 30, len(bbody.splitlines())

# greetings: every festival is wished on exactly one Monday per state, never twice
for st in ({"JH"}, {"WB"}, {"ML"}, {"JH", "WB", "ML"}):
    seen = {}
    for m, r in greetings.assignment(frozenset(st)).items():
        assert m.weekday() == 0 and abs((r["d"] - m).days) <= greetings.MAX_DIST
        assert r["id"] not in seen, (st, r["id"])
        seen[r["id"]] = m
assert "Karam" in greetings.for_monday(D(2027, 9, 13), ["JH"], "en")
assert greetings.for_monday(D(2027, 9, 13), ["ML"], "en") == ""           # Karam is not wished in Meghalaya
assert "Wangala" in greetings.for_monday(D(2027, 11, 15), ["ML"], "en")
assert "Sarhul" in greetings.for_monday(D(2027, 4, 12), ["JH"], "hi") or "सरहुल" in greetings.for_monday(D(2027, 4, 12), ["JH"], "hi")
assert not any(greetings.for_monday(D(2027, 7, 12), ["JH"], "en"))         # Behdienkhlam is Meghalaya only

# the script: who gets mail
cadres = [
    {"email": "rina@x.org", "name": "Rina", "lang": "en", "send_email": "yes", "active": "yes", "area_json": json.dumps(areaA)},
    {"email": "comm@x.org", "name": "Comm", "lang": "bn", "send_email": "no", "active": "yes", "area_json": json.dumps(areaA)},
    {"email": "off@x.org", "name": "Off", "lang": "hi", "send_email": "yes", "active": "no", "area_json": json.dumps(areaA)},
    {"email": "noarea@x.org", "name": "N", "lang": "en", "send_email": "yes", "active": "yes", "area_json": ""},
]
mails, left = digest.build(raw, [], cadres, today, False)
assert [m[0]["email"] for m in mails] == ["rina@x.org"] and left == 0
um, _ = digest.build(raw, [], cadres, today, True, {rows[0]["district_code"]: {"name": "Dumka", "next3": 50.0}})
assert len(um) == 1 and "Dumka" in um[0][2]
assert digest.build(raw, [], cadres, today, True, {})[0] == []              # no rain, no serious pest -> no heads-up mail
capped, left = digest.build(raw, [], cadres * 1, today, False, None, mail_cap=0)
assert capped == [] and left == 1
print("alerts checks passed")

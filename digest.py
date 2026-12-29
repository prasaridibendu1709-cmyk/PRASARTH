"""PRASARTH Monday message - run by GitHub Actions (see .github/workflows/weekly_digest.yml) or by hand.

  python digest.py            -> send the Monday message to every active cadre who gets e-mail
  python digest.py urgent     -> only heavy-rain / serious-pest heads-ups for the next 3 days (sent only if there is one)
  python digest.py --dry      -> print the messages, send nothing

Settings (environment variables / GitHub secrets):
  SHEET_WEBHOOK_URL, SHEET_TOKEN   the same two values as in Streamlit secrets
  MAIL_CAP   most mails in one run (default 90; the free Gmail limit is about 100 a day - see README)
  START      skip this many cadres first (to send the rest on the next day)
  DIGEST_DATE  pretend today is this date (YYYY-MM-DD), for testing
Mails are sent only to e-mails that are in the Cadres tab (the Apps Script refuses anyone else).
"""
from __future__ import annotations

import datetime as dt
import os
import sys

import alerts
import engine
import i18n
import records
import villageplan as vp
import weather


def build(raw_crops, events, cadres, today: dt.date, urgent: bool, rain: dict | None = None, mail_cap: int = 90, start: int = 0):
    """Yield (cadre, subject, body) for each mail to send. Pure function (no network) apart from `rain`, which the caller gives."""
    rows = vp.enrich(vp.latest_only(raw_crops))
    crop_names = {lang: {c["crop"]: c["names"][lang] for c in engine.load_crops()} for lang in i18n.LANGS}
    monday = today - dt.timedelta(days=today.weekday())
    out = []
    for c in sorted(cadres, key=lambda c: str(c.get("email", ""))):
        if str(c.get("active", "")).lower() == "no" or str(c.get("send_email", "")).lower() == "no" or not c.get("email"):
            continue
        area = alerts.parse_area(c.get("area_json"))
        if not area:
            continue                      # a professional with no area yet gets nothing
        lang = c.get("lang") if c.get("lang") in i18n.LANGS else "en"
        ui = i18n.UI[lang]
        label = alerts.area_label(area)
        horizon = 3 if urgent else 21
        al = alerts.compute(rows, events, today, area, rain, horizon=horizon)
        if urgent:
            al = [a for a in al if a["kind"] in ("rain_delay", "pest") and (a["due"] - today).days <= 3]
            if not al:
                continue
            bl = alerts.batches(al)
            lines = [ui["dg_hello"].format(name=c.get("name", "")), ui["dg_urgent_intro"].format(area=label), ""]
            lines += [("* " if b["kind"] == "rain_delay" else "   - ") + alerts.batch_line(b, lang, crop_names[lang]) for b in bl[:6]]
            lines += ["", ui["dg_bye"]]
            out.append((c, ui["dg_urgent_subject"], "\n".join(lines) + "\n"))
            continue
        soon = [a for a in al if a["kind"] == "need_sow" or (a["due"] - today).days <= 7]
        later = len({a["plan_key"] for a in al if a["kind"] in ("topdress", "harvest") and (a["due"] - today).days > 7})
        wins = alerts.wins_last_week(events, rows, today, area)
        subject, body = alerts.digest(c.get("name", ""), label, soon, wins, lang, crop_names[lang], monday=monday,
                                      states=alerts.area_states(area), later=later)
        has_wish = bool(alerts.greetings.for_monday(monday, alerts.area_states(area), lang))
        if soon or has_wish:               # a completely empty week with no wish sends nothing
            out.append((c, subject, body))
    return out[start:start + mail_cap], max(len(out) - start - mail_cap, 0)


def main(argv: list[str]) -> int:
    url, token = os.environ.get("SHEET_WEBHOOK_URL", ""), os.environ.get("SHEET_TOKEN", "")
    if not (url and token):
        print("SHEET_WEBHOOK_URL and SHEET_TOKEN are not set.")
        return 1
    dry, urgent = "--dry" in argv, "urgent" in argv
    today = dt.date.fromisoformat(os.environ["DIGEST_DATE"]) if os.environ.get("DIGEST_DATE") else alerts.ist_today()
    ok1, crops = records.fetch_crops(url, token)
    ok2, events = records.fetch_events(url, token)
    ok3, cadres = records.fetch_cadres(url, token)
    if not (ok1 and ok2 and ok3):
        print("Could not read the register (crops/events/cadres). Check the two secrets and that the Apps Script has version 5.")
        return 1
    rows = vp.enrich(vp.latest_only(crops))
    rain = weather.for_rows(rows)
    cap, start = int(os.environ.get("MAIL_CAP", "90") or 90), int(os.environ.get("START", "0") or 0)
    mails, left = build(crops, events, cadres, today, urgent, rain, cap, start)
    sent = failed = 0
    for c, subject, body in mails:
        if dry:
            print("=" * 70, "\nTO:", c["email"], "\nSUBJECT:", subject, "\n\n" + body)
            continue
        ok, err = records.send_mail(url, token, c["email"], subject, body)
        sent += ok
        failed += (not ok)
        if not ok:
            print("not sent to", c["email"], err)
    print(f"{'urgent' if urgent else 'monday'} run for {today}: {len(mails)} messages, sent {sent}, failed {failed}, not yet sent (cap) {left}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

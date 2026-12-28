"""Village / GP / SHG crop plan as a printable PDF (English / Hindi / Bengali)."""
from __future__ import annotations

import datetime as dt

import i18n
import villageplan as vp
from pdf_common import header_band, new_pdf, note, section, table


def build_village_pdf(scope_text: str, rows: list[dict], groups: list[dict], buy_rows: list[dict], crop_names: dict,
                      lang: str, group_title: str, today: dt.date | None = None) -> bytes:
    ui = i18n.UI[lang]
    today = today or dt.date.today()
    t = vp.totals(rows)
    pdf = new_pdf(lang, f"{ui['app_name']} - {i18n.ORG_NAME}  |  {ui['vp_title']}")
    pdf.add_page()
    header_band(pdf, ui["vp_title"], f"{ui['app_name']}  |  {ui['org_line']}")
    table(pdf, (38, 150), [(ui["vp_pdf_scope"], scope_text or "-"), (ui["vp_pdf_date"], today.strftime("%d-%m-%Y"))],
          size=9, line_height=5.6)
    pdf.ln(1)
    note(pdf, ui["vp_basis"].format(p=t["plans"], f=t["farmers"]), 8.5)
    note(pdf, ui["vp_est"], 8.5)

    section(pdf, ui["vp_title"])
    table(pdf, (62, 62, 62), [(f"{t['farmers']}", f"{t['area_acre']:,.2f} ({t['area_acre'] * 100:,.0f})", vp.range_text(t["prod"]))],
          header=(ui["vp_k_farmers"], ui["vp_k_area"] + " / dec", ui["vp_k_prod"]), size=9.5, line_height=5.8)
    pdf.ln(1)
    table(pdf, (186,), [(vp.range_text(t["income"], money=True),)], header=(ui["vp_k_inc"],), size=9.5, line_height=5.8)

    section(pdf, group_title)
    body = []
    for g in groups:
        place = ui["vp_unmapped"] if g["place"] == vp.UNMAPPED else g["place"]
        body.append((place, crop_names.get(g["crop"], g["crop"]), ui.get("season_" + str(g["season"]), str(g["season"])).split(" (")[0],
                     str(g["farmers"]), f"{g['area_acre']:,.2f}", vp.range_text(g["prod"]), vp.range_text(g["income"], money=True)))
    if body:
        table(pdf, (34, 24, 20, 14, 18, 38, 38), body,
              header=(ui["vp_c_place"], ui["vp_c_crop"], ui["vp_c_season"], ui["vp_c_farmers"], ui["vp_c_acre"], ui["vp_c_prod"], ui["vp_c_inc"]),
              size=7.5, line_height=5)

    section(pdf, ui["vp_buy_title"])
    if buy_rows:
        table(pdf, (100, 50, 36), [tuple(r.values()) for r in buy_rows],
              header=(ui["vp_c_item"], ui["vp_c_qty"], ui["vp_c_bags"]), size=9, line_height=5.6)
    note(pdf, ui["vp_buy_note"], 8.5)
    note(pdf, ui["q_draft"], 8.5)
    return bytes(pdf.output())

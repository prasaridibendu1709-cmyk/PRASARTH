"""Builds the short printable plan (one soil test, one or more crops) in English, Hindi or Bengali.

Short on purpose: one page for one crop; half a page per crop when there are several, plus one shopping list.
The longer crop plan (DPR) is in dpr_report.py.
"""
from __future__ import annotations

from fpdf.enums import XPos, YPos
from fpdf.fonts import FontFace

import dpr
import engine
import i18n
import kbtext
from pdf_common import (DARK, LIGHT_GREEN, ORDER, RATING_FILL, MissingFontError, bullets, compress_photo,  # noqa: F401
                        g, header_band, new_pdf, note, range_text, rupees, section, signature_lines, table)

__all__ = ["MissingFontError", "build_pdf"]

CHIP_KEYS = ("n", "p", "k", "oc")


def _soil_chips(pdf, ui: dict, report: dict) -> None:
    """Coloured boxes: nutrient, value, rating. Colour = rating (red low, amber medium, green high)."""
    items = []
    for key in CHIP_KEYS:
        if key in report["soil"] and report["ratings"].get(key):
            lo, hi = report["soil"][key]
            items.append((ui["p_" + key].split(" (")[0], range_text(lo, hi), ui["r_" + report["ratings"][key]], RATING_FILL[report["ratings"][key]]))
    if report.get("ph") is not None:
        items.append(("pH", g(report["ph"]), "", (240, 240, 240)))
    if not items:
        return
    w = (186 - 3 * (len(items) - 1)) / len(items)
    x0, y0 = 12, pdf.get_y()
    for i, (name, val, rating, fill) in enumerate(items):
        x = x0 + i * (w + 3)
        pdf.set_fill_color(*fill)
        pdf.rect(x, y0, w, 17, style="F")
        pdf.set_xy(x, y0 + 1)
        pdf.set_font("main", size=8.5)
        pdf.cell(w, 4.5, name, align="C")
        pdf.set_xy(x, y0 + 5.5)
        pdf.set_font("main", size=12)
        pdf.cell(w, 6, val, align="C")
        pdf.set_xy(x, y0 + 11.5)
        pdf.set_font("main", size=8.5)
        pdf.cell(w, 4.5, rating, align="C")
    pdf.set_y(y0 + 19)


def _buy_table(pdf, ui, pn, totals, cost) -> None:
    rows = []
    for key in ORDER:
        q = totals.get(key, 0)
        if q > 0:
            rows.append((pn[key], engine.fmt_qty(key, q), engine.bags_text(key, q), rupees(engine.PRODUCTS[key]["price"] * q)))
    rows.append((ui["total_cost"], "", "", rupees(cost)))
    last = len(rows) - 1
    fills = {(last, j): FontFace(fill_color=LIGHT_GREEN) for j in range(4)}
    table(pdf, (86, 40, 24, 36), rows, header=(ui["col_product"], ui["col_qty"], ui["col_bags"], ui["col_cost"]), fills=fills, size=9.5, line_height=5.6)


def _schedule(pdf, ui, pn, plan) -> None:
    rows = []
    for st in plan["stages"]:
        if not st["items"]:
            continue
        when = ui["when_basal"] if st["days"] == 0 else ui["when_days"].format(d=st["days"])
        rows.append((when, ",  ".join(f"{pn[k]} {engine.fmt_qty(k, q)}" for k, q in st["items"])))
    table(pdf, (46, 140), rows, header=(ui["col_when"], ui["col_product"]), size=9.5, line_height=5.6)


def _sprays(pdf, ui, pn, plan) -> None:
    if not plan["sprays"]:
        return
    rows = []
    for sp in plan["sprays"]:
        name = pn[sp["product"]] + (("  " + ui[sp["extra"]]) if sp["extra"] else "")
        rows.append((ui["stg_" + sp["stage"]], name, f"{g(sp['per_pump'])} {sp['unit']}"))
    table(pdf, (50, 96, 40), rows, header=(ui["sp_stage"], ui["sp_product"], ui["sp_pump"]), size=9, line_height=5.2)


def _watch(pdf, ui, lang, e, wx) -> None:
    pests = dpr.top_pests(e["crop"]["crop"], e["season"], 3, wx)
    if not pests:
        return
    pdf.set_font("main", size=9)
    for r in pests:
        name = kbtext.PEST_NAME[lang][r["pest_id"]]
        sign = kbtext.PEST_SIGN[lang][r["pest_id"]]
        when = ui["q_nursery"] if r["das_to"] < 0 else ui["q_days_after"].format(a=max(r["das_from"], 0), b=r["das_to"])
        tag = f"  [{ui['q_risk_now']}]" if r["risk_now"] else ""
        measures = [kbtext.MEASURES[lang][c] for c in (r["prevention"].split(";")[:2] + r["bio"].split(";")[:1]) if c]
        if pdf.get_y() > 262:
            pdf.add_page()
        pdf.set_x(14)
        pdf.set_font("main", size=9.5)
        pdf.multi_cell(0, 5, f"•  {name} ({ui['sev_' + r['severity']]}, {when}){tag}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_x(18)
        pdf.set_font("main", size=8.5)
        pdf.multi_cell(0, 4.4, sign + ". " + "; ".join(measures) + ".", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(0.8)
    note(pdf, ui["q_ask"], 8)


def _crop_block(pdf, ui, pn, lang, report, idx, e, multi) -> None:
    crop, plan = e["crop"], e["plan"]
    head = f"{crop['names'][lang]}  -  {ui['season_' + e['season']].split(' (')[0]}  -  {g(e['area'])} {ui['unit_' + e['unit']]}"
    if multi:
        if pdf.get_y() > 175:
            pdf.add_page()
        section(pdf, f"{idx}. {head}", dark=True)
    else:
        section(pdf, head, dark=True)
    fit, codes = dpr.season_fit(crop["crop"], e["season"], report.get("zone"))
    if fit != "good":
        pdf.set_font("main", size=9)
        pdf.set_text_color(160, 60, 20)
        pdf.multi_cell(0, 4.8, ui["fit_" + fit] + "  " + "  ".join(kbtext.CAUTIONS[lang][c] for c in codes),
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_text_color(30, 30, 30)
        pdf.ln(1)
    if not multi:
        section(pdf, ui["pdf_buy"])
        _buy_table(pdf, ui, pn, plan["all_totals"], plan["cost"])
    section(pdf, ui["pdf_when"])
    _schedule(pdf, ui, pn, plan)
    if plan["sprays"]:
        section(pdf, ui["pdf_spray"])
        _sprays(pdf, ui, pn, plan)
    section(pdf, ui["q_watch"])
    _watch(pdf, ui, lang, e, report.get("wx"))
    tips = i18n.render_advice(lang, e["advice_items"], crop)[:3]
    if tips:
        section(pdf, ui["q_tips"])
        bullets(pdf, tips)


def build_pdf(report: dict, lang: str) -> bytes:
    ui = i18n.UI[lang]
    pn = i18n.PRODUCT_NAMES[lang]
    entries = report["entries"]
    multi = len(entries) > 1

    pdf = new_pdf(lang, f"{ui['app_name']} - {i18n.ORG_NAME}  |  {report['report_id']}")
    pdf.add_page()
    header_band(pdf, ui["pdf_title"], f"{ui['app_name']}  |  {ui['org_line']}")

    place = f"{i18n.STATE_NAMES[lang][report['state']]} / {report['district']}"
    where = " / ".join(x for x in (report["village"], report["block"]) if x) or "-"
    rows = [(ui["farmer_name"], report["farmer"], ui["report_id"], report["report_id"]),
            (ui["village"] + " / " + ui["block"], where, ui["scan_date"], "-" if report.get("no_test") else report["test_date"].strftime("%d-%m-%Y")),
            (ui["state"] + " / " + ui["district"], place, ui["pdf_advice_date"], report["today"].strftime("%d-%m-%Y"))]
    if report.get("farmer_id"):
        rows.append((ui["farmer_id"], report["farmer_id"], ui["gp_label"], report.get("gp") or "-"))
    table(pdf, (38, 62, 38, 48), rows, size=9, line_height=5.6)

    section(pdf, ui["q_soil"])
    if report.get("no_test"):
        pdf.set_font("main", size=9.5)
        pdf.multi_cell(0, 5.2, ui["no_test_pdf"], new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        _soil_chips(pdf, ui, report)
    if report["lime_kg"] > 0:
        pdf.set_font("main", size=9.5)
        pdf.multi_cell(0, 5.2, "•  " + ui["q_lime"].format(kg=engine.fmt_qty("lime", report["lime_kg"]).replace(" kg", "")),
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    if multi:
        section(pdf, ui["pdf_all_buy"])
        _buy_table(pdf, ui, pn, report["totals"], report["cost"])
        note(pdf, ui["cost_note"], 8)
    for i, e in enumerate(entries, start=1):
        _crop_block(pdf, ui, pn, lang, report, i, e, multi)

    signature_lines(pdf, f"{ui['sign_prepared']}: {report.get('prepared_by') or ''}", ui["sign_farmer"], report.get("shg") or "")
    note(pdf, ui["q_notice"], 8)
    note(pdf, ui["q_draft"], 8)

    if report.get("photo"):
        pdf.add_page()
        section(pdf, ui["pdf_photo"])
        pdf.image(compress_photo(report["photo"]), x=30, w=150)
    return bytes(pdf.output())

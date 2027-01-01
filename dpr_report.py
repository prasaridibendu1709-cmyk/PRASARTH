"""Builds the crop plan (DPR) PDF for one crop: summary, day-by-day calendar, budget, income cases, pest watch, record sheet."""
from __future__ import annotations

from fpdf.enums import XPos, YPos
from fpdf.fonts import FontFace

import engine
import i18n
import kbtext
from dpr import seed_text
from pdf_common import (LIGHT_GREEN, MissingFontError, bullets, g, header_band, new_pdf, note, rupees,  # noqa: F401
                        section, signature_lines, table)

__all__ = ["MissingFontError", "build_dpr_pdf"]
SEV_FILL = {"H": (254, 226, 226), "M": (254, 243, 199), "L": (220, 252, 231)}


def _dm(d) -> str:
    return d.strftime("%d-%m")


def _day(ui, r) -> str:
    a, b = r["das_from"], r["das_to"]
    return str(a) if a == b else f"{a} {ui['w_to']} {b}"


def _dates(ui, r, approx: bool = False) -> str:
    a, b = r["date_from"], r["date_to"]
    t = _dm(a) if a == b else f"{_dm(a)} {ui['w_to']} {_dm(b)}"
    return ("~" + t) if approx else t


def _sow_text(ui, d) -> str:
    if d["date_mode"] == "exact":
        return d["sow_date"].strftime("%d-%m-%Y")
    if d["date_mode"] == "approx":
        return "~" + d["sow_date"].strftime("%d-%m-%Y") + " (" + ui["d_approx"] + ")"
    return ui["d_not_fixed"]


def _work_text(ui, pn, lang, r) -> str:
    text = kbtext.OPS[lang][r["op"]]
    if r.get("every"):
        text += f" ({ui['every_n'].format(n=r['every'])})"
    if r.get("items"):
        text += ":  " + ",  ".join(f"{pn[k]} {engine.fmt_qty(k, q)}" for k, q in r["items"])
    return text


def _money_box(pdf, ui, d) -> None:
    sc = d["scenarios"]["likely"]
    boxes = [(ui["d_total_cost"], d["cost"]), (ui["d_exp_income"], sc["income"]),
             (ui["d_exp_profit"], sc["net"]), (ui["d_exp_profit_cash"], sc["net_cash"])]
    w = (186 - 3 * 3) / 4
    y0 = pdf.get_y()
    for i, (label, val) in enumerate(boxes):
        x = 12 + i * (w + 3)
        pdf.set_fill_color(*(LIGHT_GREEN if val >= 0 else (254, 226, 226)))
        pdf.rect(x, y0, w, 22, style="F")
        pdf.set_xy(x + 1, y0 + 1)
        pdf.set_font("main", size=8)
        pdf.multi_cell(w - 2, 3.8, label, align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_xy(x, y0 + 14)
        pdf.set_font("main", size=12)
        pdf.cell(w, 6, ("- " if val < 0 else "") + "Rs " + f"{abs(round(val)):,}", align="C")
    pdf.set_y(y0 + 25)


def _pest_rows(ui, lang, d):
    rows, fills = [], {}
    for i, r in enumerate(d["pests"]):
        pid = r["pest_id"]
        name = kbtext.PEST_NAME[lang][pid] + f" ({ui['sev_' + r['severity']]})"
        if r["risk_now"]:
            name += f"\n[{ui['q_risk_now']}]"
        when = f"{r['das_from']} {ui['w_to']} {r['das_to']}"
        if d["date_mode"] != "none":
            when += f"\n{'~' if d['date_mode'] == 'approx' else ''}{_dm(r['date_from'])} {ui['w_to']} {_dm(r['date_to'])}"
        prev = [kbtext.MEASURES[lang][c] for c in r["prevention"].split(";") if c]
        bio = [kbtext.MEASURES[lang][c] for c in r["bio"].split(";") if c]
        parts = ["- " + t for t in prev[:4] + bio[:3]]
        if r["chem_status"] == "reviewed" and r["chem"]:
            parts.append(f"{ui['d_chem_label']}: {r['chem']}")
        rows.append((name, when, kbtext.PEST_SIGN[lang][pid], "\n".join(parts)))
        fills[(i, 0)] = FontFace(fill_color=SEV_FILL[r["severity"]])
    return rows, fills


def build_dpr_pdf(report: dict, d: dict, crop: dict, lang: str) -> bytes:
    ui = i18n.UI[lang]
    pn = i18n.PRODUCT_NAMES[lang]
    meta = d["meta"]
    crop_name = f"{crop['names'][lang]} - {ui['season_' + d['season']].split(' (')[0]}"

    pdf = new_pdf(lang, f"{ui['app_name']} - {i18n.ORG_NAME}  |  {ui['d_title']}  |  {report['report_id']}")
    pdf.add_page()
    header_band(pdf, f"{ui['d_title']}: {crop['names'][lang]}", f"{ui['app_name']}  |  {ui['org_line']}")

    # ---- page 1: summary ------------------------------------------------------------
    where = " / ".join(x for x in (report["village"], report["block"], report["district"]) if x) or "-"
    seed_line = ui["d_seed_val"].format(q=seed_text(d["seed_total_kg"]), r=seed_text(meta["seed_kg"]))
    method = ui["d_method_transplant"] if meta["method"] == "transplant" else ui["d_method_direct"]
    area_txt = f"{g(round(d['acre'], 2))} {ui['unit_acre']}"
    head_rows = [
        (ui["d_farmer"], report["farmer"], ui["report_id"], report["report_id"]),
        (ui["village"] + " / " + ui["block"], where, ui["d_crop"], crop_name),
        (ui["d_area"], area_txt, ui["d_method"], method),
        (ui["d_sow"], _sow_text(ui, d), ui["d_seed_need"], seed_line),
    ]
    if report.get("farmer_id"):
        head_rows.insert(1, (ui["farmer_id"], report["farmer_id"], ui["gp_label"], report.get("gp") or "-"))
    table(pdf, (38, 62, 38, 48), head_rows, size=9, line_height=5.6)
    pdf.ln(1)
    note(pdf, ui["d_draft"], 8)
    if d["date_mode"] != "exact":
        note(pdf, ui["d_note_" + d["date_mode"]], 8)
    if d["fit"] != "good":
        pdf.ln(1)
        pdf.set_font("main", size=9)
        pdf.set_text_color(160, 60, 20)
        pdf.multi_cell(0, 4.8, ui["fit_" + d["fit"]] + "  " + "  ".join(kbtext.CAUTIONS[lang][c] for c in d["cautions"])
                       + "  " + ui["fit_yield_note"], new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_text_color(30, 30, 30)

    section(pdf, ui["d_money"])
    _money_box(pdf, ui, d)

    section(pdf, ui["d_dates"])
    pre = "~" if d["date_mode"] == "approx" else ""
    if d["date_mode"] == "none":
        table(pdf, (110, 76), [(ui["d_kd_" + k], f"{ui['c_day']} {n}") for k, n in d["key_days"]],
              header=(ui["c_item"], ui["c_day"]), size=9.5, line_height=5.6)
    else:
        table(pdf, (86, 30, 70), [(ui["d_kd_" + k], f"{ui['c_day']} {n}", pre + d_.strftime("%d-%m-%Y"))
                                  for (k, d_), (_, n) in zip(d["key_dates"], d["key_days"])],
              header=(ui["c_item"], ui["c_day"], ui["c_dates"]), size=9.5, line_height=5.6)

    section(pdf, ui["d_top_risks"])
    top = d["pests"][:3]
    bullets(pdf, [f"{kbtext.PEST_NAME[lang][r['pest_id']]} - {kbtext.PEST_SIGN[lang][r['pest_id']]}" for r in top])

    # ---- calendar -------------------------------------------------------------------------
    pdf.add_page()
    section(pdf, ui["d_calendar"])
    note(pdf, ui["d_cal_note"], 8)
    pdf.ln(1)
    dated = d["date_mode"] != "none"
    ap = d["date_mode"] == "approx"
    if dated:
        rows = [(_day(ui, r), _dates(ui, r, ap), _work_text(ui, pn, lang, r), f"{r['labour_pd']:.1f}" if r["labour_pd"] else "-", rupees(r["cost"]))
                for r in d["calendar"]]
        rows.append(("", "", ui["b_total"], f"{d['labour_pd']:.0f}", rupees(d["labour_pd"] * d["wage"])))
        last = len(rows) - 1
        fills = {(last, j): FontFace(fill_color=LIGHT_GREEN) for j in range(5)}
        table(pdf, (20, 28, 96, 20, 22), rows, header=(ui["c_day"], ui["c_dates"], ui["c_work"], ui["c_labour"], ui["c_cost"]),
              fills=fills, size=8.5, line_height=4.8)
    else:
        rows = [(_day(ui, r), _work_text(ui, pn, lang, r), f"{r['labour_pd']:.1f}" if r["labour_pd"] else "-", rupees(r["cost"]))
                for r in d["calendar"]]
        rows.append(("", ui["b_total"], f"{d['labour_pd']:.0f}", rupees(d["labour_pd"] * d["wage"])))
        last = len(rows) - 1
        fills = {(last, j): FontFace(fill_color=LIGHT_GREEN) for j in range(4)}
        table(pdf, (24, 120, 20, 22), rows, header=(ui["c_day"], ui["c_work"], ui["c_labour"], ui["c_cost"]),
              fills=fills, size=8.5, line_height=4.8)

    # ---- budget -----------------------------------------------------------------------------
    section(pdf, ui["d_budget"])
    acre = d["acre"] or 1
    brows = [((ui["b_" + k] + f" ({seed_text(d['seed_total_kg'])})") if k == "seed" else ui["b_" + k], rupees(v / acre), rupees(v))
             for k, v in d["budget"]]
    brows.append((ui["b_total"], rupees(d["cost"] / acre), rupees(d["cost"])))
    last = len(brows) - 1
    table(pdf, (96, 45, 45), brows, header=(ui["c_item"], ui["c_per_acre"], ui["c_total"]), size=9.5, line_height=5.6,
          fills={(last, j): FontFace(fill_color=LIGHT_GREEN) for j in range(3)})

    # ---- scenarios ----------------------------------------------------------------------------
    section(pdf, ui["d_scen"])
    srows = []
    for k in ("low", "likely", "high"):
        s = d["scenarios"][k]
        srows.append((ui["sc_" + k], f"{s['yield']:.1f}", rupees(s["price"]), rupees(s["income"]),
                      ("-" if s["net"] < 0 else "") + rupees(abs(s["net"])) if s["net"] else "0",
                      ("-" if s["net_cash"] < 0 else "") + rupees(abs(s["net_cash"])) if s["net_cash"] else "0",
                      f"{s['bcr']:.1f}"))
    table(pdf, (24, 24, 24, 26, 32, 32, 24), srows,
          header=(ui["c_scen"], ui["c_yield"], ui["c_price"], ui["c_income"], ui["c_net"], ui["c_net_cash"], ui["c_bcr"]),
          size=8.5, line_height=5.2)
    pdf.ln(1.5)
    pdf.set_font("main", size=9.5)
    pdf.multi_cell(0, 5.2, ui["d_breakeven"].format(p=f"{d['breakeven_price']:,.0f}", y=f"{d['breakeven_yield']:.1f}"),
                   new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    note(pdf, ui["d_assume"].format(w=g(d["wage"]), a=g(round(d["acre"], 2)), d=(_sow_text(ui, d) if d["date_mode"] != "none" else ui["d_day0_none"]),
                                    s=meta["spacing_cm"], sr=seed_text(meta["seed_kg"])) + ((" " + ui["d_note"] + ": " + meta["note"]) if meta["note"] else ""), 8)

    # ---- pest watch ---------------------------------------------------------------------------------
    pdf.add_page()
    section(pdf, ui["d_pests"])
    note(pdf, ui["d_pest_how"], 8.5)
    if any(r["risk_now"] for r in d["pests"]):
        note(pdf, ui["d_wx_note"], 8)
    pdf.ln(1)
    prow, pfill = _pest_rows(ui, lang, d)
    table(pdf, (34, 24, 52, 76), prow, header=(ui["c_problem"], ui["c_when"], ui["c_look"], ui["c_prevent"]),
          fills=pfill, size=8, line_height=4.3)

    section(pdf, ui["d_risks"])
    bullets(pdf, [ui["d_r_price"], ui["d_r_weather"], ui["d_r_labour"]])

    # ---- record sheet ----------------------------------------------------------------------------------
    pdf.add_page()
    section(pdf, ui["d_record"])
    pdf.set_font("main", size=10)
    pdf.cell(0, 6, ui["d_rec_work"], new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    table(pdf, (28, 88, 30, 40), [("", "", "", "")] * 11, header=(ui["c_date"], ui["c_work_done"], ui["c_labour"], ui["c_cost"]),
          size=9, line_height=7.2)
    pdf.ln(3)
    pdf.set_font("main", size=10)
    pdf.cell(0, 6, ui["d_rec_sales"], new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    table(pdf, (28, 40, 34, 50, 34), [("", "", "", "", "")] * 8,
          header=(ui["c_date"], ui["c_qty_q"], ui["c_price"], ui["c_buyer"], ui["c_amount"]), size=9, line_height=7.2)
    pdf.ln(3)
    note(pdf, ui["d_rec_total"], 9)
    signature_lines(pdf, f"{ui['d_sign_prepared']}: {report.get('prepared_by') or ''}", ui["d_sign_reviewed"])
    return bytes(pdf.output())

/**
 * Mati Sathi register - paste this whole file into Google Apps Script (see README).
 * It stores every saved report in this Google Sheet (tabs "Reports" and "Crops")
 * and returns a farmer's earlier tests when the app asks for them.
 */
const TOKEN = 'CHANGE-THIS-TO-A-LONG-RANDOM-PASSWORD';   // must match SHEET_TOKEN in Streamlit Secrets

const REPORT_HEADERS = ['report_id', 'saved_at', 'test_date', 'farmer', 'mobile', 'plot', 'village', 'block',
  'state', 'district', 'zone', 'prepared_by', 'shg', 'scan_id', 'n_mid', 'oc_mid', 'clay_mid', 'k_mid', 'p_mid',
  'cec_mid', 'n_rating', 'oc_rating', 'k_rating', 'p_rating', 'cec_rating', 'ph', 'land_acre', 'approach',
  'crops_summary', 'total_cost'];
const CROP_HEADERS = ['report_id', 'crop', 'season', 'area_acre', 'approach', 'cost', 'urea_kg', 'dap_kg',
  'mop_kg', 'fym_kg', 'oilcake_kg'];

function sheet_(name, headers) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    sh.appendRow(headers);
    sh.setFrozenRows(1);
  }
  return sh;
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    const body = JSON.parse(e.postData.contents);
    if (body.token !== TOKEN) return json_({ ok: false, error: 'bad token' });
    const r = body.report;
    lock.waitLock(15000);
    sheet_('Reports', REPORT_HEADERS).appendRow(REPORT_HEADERS.map(h => (r[h] === undefined ? '' : r[h])));
    const cs = sheet_('Crops', CROP_HEADERS);
    (r.crops || []).forEach(c => {
      cs.appendRow(CROP_HEADERS.map(h => (h === 'report_id' ? r.report_id : (c[h] === undefined ? '' : c[h]))));
    });
    return json_({ ok: true, report_id: r.report_id });
  } catch (err) {
    return json_({ ok: false, error: String(err) });
  } finally {
    try { lock.releaseLock(); } catch (x) {}
  }
}

function last10_(v) {
  return String(v === undefined || v === null ? '' : v).replace(/\D/g, '').slice(-10);
}

function doGet(e) {
  const p = (e && e.parameter) || {};
  if (p.token !== TOKEN) return json_({ ok: false, error: 'bad token' });
  if (p.action === 'history') {
    const mobile = last10_(p.mobile);
    if (!mobile) return json_({ ok: true, rows: [] });
    const values = sheet_('Reports', REPORT_HEADERS).getDataRange().getValues();
    const head = values[0];
    const rows = [];
    for (let i = 1; i < values.length; i++) {
      const o = {};
      head.forEach((h, j) => { o[h] = values[i][j]; });
      if (last10_(o.mobile) === mobile && (!p.plot || String(o.plot) === String(p.plot))) rows.push(o);
    }
    return json_({ ok: true, rows: rows.slice(-20) });
  }
  return json_({ ok: true, status: 'alive' });
}

/**
 * PRASARTH register (version 4) - paste this whole file into Google Apps Script (see README).
 * Tabs it keeps in your Google Sheet (it creates them for you):
 *   Reports  - one row per saved soil test / plan
 *   Crops    - one row per crop of each plan (used for the village plan page)
 *   Farmers  - one row per farmer with a farmer ID such as JH-DUM-MAS-0001 (no phone numbers)
 *   Coords   - village map points added by staff
 * Your older rows are kept. New columns are added to the right of the old ones automatically.
 */
const TOKEN = 'CHANGE-THIS-TO-A-LONG-RANDOM-PASSWORD';   // must match SHEET_TOKEN in Streamlit Secrets
const TZ = 'Asia/Kolkata';

const REPORT_HEADERS = ['report_id', 'saved_at', 'test_date', 'farmer', 'mobile', 'plot', 'village', 'block',
  'state', 'district', 'zone', 'prepared_by', 'shg', 'scan_id', 'n_mid', 'oc_mid', 'clay_mid', 'k_mid', 'p_mid',
  'cec_mid', 'n_rating', 'oc_rating', 'k_rating', 'p_rating', 'cec_rating', 'ph', 'land_acre', 'approach',
  'crops_summary', 'total_cost',
  // added in version 4
  'farmer_id', 'district_code', 'block_code', 'gp_code', 'village_code', 'village_key', 'shg_key', 'no_test'];
const CROP_HEADERS = ['report_id', 'crop', 'season', 'area_acre', 'approach', 'cost', 'urea_kg', 'dap_kg',
  'mop_kg', 'fym_kg', 'oilcake_kg',
  // added in version 4
  'saved_at', 'year', 'farmer_id', 'state', 'district_code', 'block_code', 'gp_code', 'village_code', 'village_key',
  'shg_key', 'shg', 'sow_date', 'yield_low_q', 'yield_likely_q', 'yield_high_q', 'income_low', 'income_likely',
  'income_high', 'cost_dpr', 'seed_kg', 'lime_kg', 'inputs_json', 'status'];
const FARMER_HEADERS = ['farmer_id', 'farmer', 'state', 'district_code', 'block_code', 'gp_code', 'village_code',
  'village_key', 'village', 'shg', 'created_at'];
const COORD_HEADERS = ['village_key', 'lat', 'lon', 'status', 'set_by', 'set_at'];

// ---------------------------------------------------------------- helpers ----
function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

/** Open (or create) a tab and make sure every header exists; returns [sheet, actual header list]. */
function sheet_(name, headers) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    sh.appendRow(headers);
    sh.setFrozenRows(1);
    return [sh, headers.slice()];
  }
  const lastCol = Math.max(sh.getLastColumn(), 1);
  const have = sh.getRange(1, 1, 1, lastCol).getValues()[0].map(String).filter(h => h !== '');
  let head = have.slice();
  headers.forEach(h => { if (head.indexOf(h) < 0) head.push(h); });
  if (head.length > have.length) sh.getRange(1, 1, 1, head.length).setValues([head]);
  return [sh, head];
}

function plain_(v) {
  if (v instanceof Date) return Utilities.formatDate(v, TZ, 'yyyy-MM-dd');
  return v === undefined || v === null ? '' : v;
}

function rows_(sh, head) {
  const values = sh.getDataRange().getValues();
  const out = [];
  for (let i = 1; i < values.length; i++) {
    const o = {};
    for (let j = 0; j < head.length; j++) o[head[j]] = plain_(values[i][j]);
    out.push(o);
  }
  return out;
}

function appendObj_(sh, head, obj) {
  sh.appendRow(head.map(h => (obj[h] === undefined ? '' : obj[h])));
}

/** Next farmer ID for a prefix such as JH-DUM-MAS (caller must hold the lock). */
function nextFarmerId_(prefix) {
  const fs = sheet_('Farmers', FARMER_HEADERS);
  const sh = fs[0], head = fs[1];
  const col = head.indexOf('farmer_id') + 1;
  const last = sh.getLastRow();
  let max = 0;
  if (last > 1) {
    sh.getRange(2, col, last - 1, 1).getValues().forEach(r => {
      const id = String(r[0]);
      if (id.indexOf(prefix + '-') === 0) {
        const n = parseInt(id.slice(prefix.length + 1), 10);
        if (!isNaN(n) && n > max) max = n;
      }
    });
  }
  return prefix + '-' + ('0000' + (max + 1)).slice(-4);
}

// ------------------------------------------------------------------ writes ----
function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    const body = JSON.parse(e.postData.contents);
    if (body.token !== TOKEN) return json_({ ok: false, error: 'bad token' });
    lock.waitLock(20000);
    const now = Utilities.formatDate(new Date(), TZ, 'yyyy-MM-dd HH:mm');

    if (body.action === 'coord') {
      const c = body.coord;
      const cs = sheet_('Coords', COORD_HEADERS);
      appendObj_(cs[0], cs[1], { village_key: c.village_key, lat: c.lat, lon: c.lon, status: c.status || 'field-verified',
        set_by: c.set_by || '', set_at: now });
      return json_({ ok: true });
    }

    const r = body.report;
    // 1. farmer ID: keep the one the app sends (an earlier farmer) or issue the next number
    let farmerId = String(r.farmer_id || '').trim();
    if (!farmerId && r.id_prefix) {
      farmerId = nextFarmerId_(r.id_prefix);
      const fs = sheet_('Farmers', FARMER_HEADERS);
      appendObj_(fs[0], fs[1], { farmer_id: farmerId, farmer: r.farmer, state: r.state_code || r.state,
        district_code: r.district_code, block_code: r.block_code, gp_code: r.gp_code, village_code: r.village_code,
        village_key: r.village_key, village: r.village, shg: r.shg, created_at: now });
    }
    r.farmer_id = farmerId;
    // 2. the plan
    const rs = sheet_('Reports', REPORT_HEADERS);
    appendObj_(rs[0], rs[1], r);
    const cs = sheet_('Crops', CROP_HEADERS);
    (r.crops || []).forEach(c => {
      const row = {};
      Object.keys(c).forEach(k => { row[k] = c[k]; });
      row.report_id = r.report_id;
      row.saved_at = now;
      row.farmer_id = farmerId;
      ['state', 'district_code', 'block_code', 'gp_code', 'village_code', 'village_key', 'shg_key', 'shg'].forEach(k => {
        if (row[k] === undefined) row[k] = r[k] === undefined ? '' : r[k];
      });
      appendObj_(cs[0], cs[1], row);
    });
    return json_({ ok: true, report_id: r.report_id, farmer_id: farmerId });
  } catch (err) {
    return json_({ ok: false, error: String(err) });
  } finally {
    try { lock.releaseLock(); } catch (x) {}
  }
}

// ------------------------------------------------------------------- reads ----
function doGet(e) {
  const p = (e && e.parameter) || {};
  if (p.token !== TOKEN) return json_({ ok: false, error: 'bad token' });
  try {
    if (p.action === 'history') {            // earlier tests of one farmer, by farmer ID
      const id = String(p.farmer_id || '').trim().toUpperCase();
      if (!id) return json_({ ok: true, rows: [] });
      const rs = sheet_('Reports', REPORT_HEADERS);
      const rows = rows_(rs[0], rs[1]).filter(o => String(o.farmer_id).toUpperCase() === id);
      return json_({ ok: true, rows: rows.slice(-20) });
    }
    if (p.action === 'find') {               // farmers of one village whose name contains the typed text
      const q = String(p.q || '').trim().toLowerCase();
      const fs = sheet_('Farmers', FARMER_HEADERS);
      let rows = rows_(fs[0], fs[1]).filter(o => String(o.village_key) === String(p.village_key));
      if (q) rows = rows.filter(o => String(o.farmer).toLowerCase().indexOf(q) >= 0);
      rows = rows.slice(0, 30).map(o => ({ farmer_id: o.farmer_id, farmer: o.farmer, shg: o.shg }));
      return json_({ ok: true, rows: rows });
    }
    if (p.action === 'shgs') {               // SHG names already used in a village
      const fs = sheet_('Farmers', FARMER_HEADERS);
      const seen = {};
      rows_(fs[0], fs[1]).forEach(o => {
        if (String(o.village_key) === String(p.village_key) && String(o.shg).trim()) seen[String(o.shg).trim()] = 1;
      });
      return json_({ ok: true, rows: Object.keys(seen).sort() });
    }
    if (p.action === 'crops') {              // all crop rows (no names, no phone numbers) for the village plan page
      const cs = sheet_('Crops', CROP_HEADERS);
      return json_({ ok: true, rows: rows_(cs[0], cs[1]) });
    }
    if (p.action === 'coords') {
      const cs = sheet_('Coords', COORD_HEADERS);
      return json_({ ok: true, rows: rows_(cs[0], cs[1]) });
    }
    return json_({ ok: true, status: 'alive', version: 4 });
  } catch (err) {
    return json_({ ok: false, error: String(err) });
  }
}

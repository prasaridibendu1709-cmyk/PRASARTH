# PRASARTH - version 6

## Version 6 - what is new

- Sowing date is asked before the plan is made: exact date, "around this time" (half-month), or "not decided yet". The DPR and the field team's reminders follow that choice (exact = firm dates, around = dates with ~, not decided = days only and one reminder).
- Seed quantity to buy is shown in the DPR header, the budget and the village buying list.
- One plan per plot: a new plan for the same plot replaces the earlier one (default). Different season or plot number adds.
- Group plots have no lead farmer. The group gets its own ID; members keep their own IDs, so head-counts stay right.
- "Just trying - do not save" is the default; choose "Save in the register" to keep a plan.
- Plans without a place are excluded from village totals and can be fixed by staff in Village Plan.
- Sentence-case wording ("Gram panchayat and crop", "App").

### Updating data later (no code change - upload CSV files only)

| What | File in `kb/` | How |
|---|---|---|
| Village lat/long | `village_coords.csv` | `python tools/import_coords.py villages.xlsx` - columns state, district, block, gp, village, lat, lon (decimal or 22°27'37"N style); or send the file to the helper |
| Crops that go together / better avoid | `combos_together.csv`, `combos_next.csv` | from the filled Excel template: `python tools/import_combos.py filled.xlsx` |
| Zone-specific crop suitability | `zone_fit.csv` | same importer (sheet 3) |
| Soil limits (pH) | `soil_limits.csv` | same importer (sheet 4) |

Only rows with `status = reviewed` are shown. Empty files show nothing. Hindi/Bengali text columns (`note_hi`, `note_bn`, `action_hi`, `action_bn`) can be filled by hand; when empty the English text is shown.

### Apps Script (register) - redeploy once for version 6
Paste the new `apps_script/Code.gs`, keep your own `const TOKEN = '...'` line, then Deploy > Manage deployments > pencil > Version: New version > Deploy.

---

# Earlier notes (version 4)
Soil test -> complete crop nutrition plan, in English / हिन्दी / বাংলা. A PRASARI initiative.
(The app name is only a suggestion. Change it in `i18n.py`, the `app_name` line.)

## What is new in version 4
* **Place from the government list.** State -> District -> Block -> Gram Panchayat -> Village are chosen from lists (LGD data in `kb/loc/`). Meghalaya has no Gram Panchayat step. Names show the official spelling plus the everyday one, e.g. "Masaliya (Masalia)". Your 37 working blocks are shown first; tick "Show all blocks" for the rest. If a village is missing, tick "My village is not in the list" and type it. Kolkata and the proposed new districts are not in the government list, so there you type block and village.
* **Farmer ID, no phone numbers.** Every farmer gets an ID like `JH-DUM-MAS-0001` (state - district - block - number) when the plan is saved. Next time, search the farmer by name in the village, or type the ID. A warning appears if a similar name already exists in the village. No phone number is asked or saved.
* **SHG is optional.** The list shows the groups already used in that village; or add a new one.
* **Village crop plan page (staff only).** Open "Village crop plan and map" from the main page. It adds up the saved plans by village, Gram Panchayat, SHG or crop: area (acre / hectare / decimal), expected production, income range, and a buying list. Download as CSV or PDF. It is locked with a `STAFF_PIN` secret.
* **Map.** Free OpenStreetMap map. Tap a village point to see the crops planned. Villages without a saved point are shown on their district centre and labelled so. Add real points by filling `kb/village_coords.csv` (template: `village_coords_TEMPLATE.csv`) or by typing latitude and longitude in the page.
* Draft note on the short report, Open-Meteo credit, and a privacy note before uploading a soil report photo.

### Set-up for version 4 (the register must be updated once)
1. Google Sheet -> **Extensions -> Apps Script**. Replace everything with the new `apps_script/Code.gs`. Put the **same password** in the first line as in your `SHEET_TOKEN` secret. Save.
2. **Deploy -> Manage deployments -> pencil (Edit) -> Version: New version -> Deploy.** The web app URL stays the same.
3. Streamlit -> Settings -> Secrets: keep `SHEET_WEBHOOK_URL`, `SHEET_TOKEN`; add `STAFF_PIN = "choose-a-pin"`.
4. Old rows in the sheet stay. New columns are added by themselves; new tabs `Farmers` and `Coords` appear on first use. Old rows have no place codes, so the village page lists them as "unmapped".
Numbers on the village page are estimates from draft values (see the note on draft numbers below). Income is shown as a low - likely - high range, never as a promise.


## What is new in version 3
* **Every crop in every season.** Pick any crop for any season. If the season is unusual for that crop, the app shows a caution (rain, cold, heat, irrigation, variety, or "not a usual season") and lowers the expected yield in the crop plan. The cautions are in `kb/season_fit.csv` and `kbtext.py`; edit them as your team learns.
* **No soil test? No problem.** Tick "I do not have a soil test report" in section 3. The plan then uses standard doses for the crop and region, and says so on the PDF.
* **Short report.** The farmer's PDF now holds only what is needed: soil in 4 coloured boxes, what to buy, when to apply, sprays, the 3 main pest/disease alerts for each crop, and at most 3 tips. The place table, per-nutrient soil notes, long disclaimers and repeated tables are gone. With several crops there is one shopping list for the whole farm. The photo of the soil report is added only if you tick the box.
* **Crop plan (DPR) as a second PDF, per crop.** Choose the sowing / transplanting date and the labour wage; the app builds a day-by-day work plan with real dates, labour (person-days) and cost, a cost budget, income in a bad / likely / good year (with and without paid family labour), break-even price and yield, a pest and disease watch, risks, and a blank record sheet to fill in during the season. Expected prices can be changed on screen.
* **Pest and disease watch** for every crop (symptoms in plain words, when to look, prevention and safe bio-control first). A simple rain / heat rule marks "weather risk now". It is a rule of thumb, not a forecast.
* **20 crops covered** (28 crop-season combinations): paddy, maize, mustard, potato, tomato, brinjal, cucumber, beans, pigeon pea, chilli, cowpea, capsicum, cauliflower, cabbage, radish, coriander, watermelon, ridge gourd, bitter gourd, pointed gourd. Other crops in `crops.csv` (wheat, chickpea, lentil, groundnut, okra, onion) get the short report but not yet a crop plan.

### IMPORTANT: draft numbers
Everything in the `kb/` folder (yields, prices, labour days, costs, sowing dates, work schedule, pest lists) and the new doses in `crops.csv` are **draft values written without access to local research data**. Every row says `status = draft`. Please have them checked by your agronomy team / BAU Ranchi / KVK, and edit the CSV files in Excel. The PDF says "DRAFT numbers" on it until you decide otherwise.
**Chemical pesticide names are deliberately not shown.** The app tells the farmer to ask the KVK or agriculture officer for a product registered for that crop and pest. After an expert has checked a row in `kb/pests.csv`, write the product text in the `chem` column and change `chem_status` to `reviewed`; it then appears in the crop plan.

## What was new in version 2.1
* **Several crops from ONE soil test.** Tell the app how much land the test covers (for example 1 acre), choose 1 to 4 crops, and for each crop its season and share of the land (whole / half / one third / one quarter / type an area). You get a separate plan for every crop, an **"All crops together"** shopping list (lime is counted once), and **one PDF** with a page per crop. If crops in the same season add up to more than the tested land, the app warns (fine for mixed cropping).
* **Saved reports (optional).** With the consent tick-box, each report is saved in a free Google Sheet (a PRASARI register: tab "Reports" = one row per soil test, tab "Crops" = one row per crop). Every report has an ID (e.g. MS-261115-4821) printed on the PDF. The sheet can feed Power BI.
* **Earlier tests and change over time.** (Version 4: choose "Already registered" and search by name or farmer ID;) the app lists her saved tests, and when you make a new plan it shows the change in N, P, K and organic carbon since the last saved test.

## What was new in version 2
* New look: header with the PRASARI logo and app name, 3-step strip, numbered cards, colour chips for Low / Medium / High.
* **Three ways to feed the soil:** Chemical, Partial organic (about 25% less chemical + compost + bio-fertiliser) and Complete organic (compost, oil-cake, rock phosphate / bone meal, ash). (The Natural farming option was removed in version 5.)
* **Special sprays:** water-soluble 19:19:19, 0:52:34, 13:0:45, calcium nitrate, borax, zinc sulphate, multi-micronutrients, DAP/urea 2% for pulses; for the complete organic approach: Jeevamrit, Panchagavya, Vermiwash. Sprays for a nutrient the soil already has in plenty are left out. Mix quantity is given per 15-litre pump.
* **Shopping list** with bags and an approximate cost, plus **When to apply** schedule.
* **State and district:** West Bengal (23 districts + 4 announced new ones), Jharkhand (24), Meghalaya (12). Each district maps to a farming zone with typical rainfall and soil problems (acidity, drought, salinity, heavy rain...), which drives the advice (liming, split doses, mulching, boron/zinc etc.).
* **Live weather** for the district (free Open-Meteo): last 7 days and next 3 days of rain. Heavy rain coming -> "do not top-dress or spray now".
* Optional soil pH, rain-fed / irrigated choice, plot number, "prepared by" (Didi / CRP) and SHG name, with signature lines in the PDF.

## Files
| File | Purpose |
|---|---|
| `app.py` | Start file (only sets the side-menu names: App, Village plan, My area) |
| `home.py` | The App screen |
| `engine.py` | All calculations. Settings you may tune are at the top (marked ASSUMPTION) |
| `crops.csv` | 35 crop rows (doses, split schedule, names and crop advice in 3 languages). Edit in Excel/Sheets |
| `regions.csv` | All districts: state, district, latitude, longitude, farming zone |
| `i18n.py` | All text in 3 languages |
| `records.py` | Optional: saves reports to / reads earlier tests from the Google Sheet register |
| `apps_script/Code.gs` | Optional: the small Google Apps Script that powers the register |
| `pdf_report.py` | Makes the short report PDF |
| `pdf_common.py` | Shared PDF helpers |
| `dpr.py` | Crop plan logic: calendar, budget, income cases, pest watch |
| `dpr_report.py` | Makes the crop plan PDF |
| `kb/crop_dpr.csv` | Per crop and season: duration, seed, spacing, yield and price cases, costs, default sowing date |
| `kb/schedule.csv` | The work calendar in days after sowing (day 0), with labour days per acre |
| `kb/season_fit.csv` | For every crop and season: good / possible / poor, and which cautions to show |
| `kb/pests.csv` | Pest and disease list per crop with days, severity, weather trigger, prevention and bio-control codes |
| `kbtext.py` | Words for the work steps, measures and pests in 3 languages |
| `i18n_dpr.py` | Text for the short report and crop plan screens and PDFs |
| `assets/logo.png` | **You add this:** the PRASARI logo (see below) |
| `fonts/` | Three Noto font files (already uploaded in version 1) |
| `test_engine.py`, `test_dpr.py` | Self-checks (`python test_engine.py`, `python test_dpr.py`) |

## How to upgrade your live app (no coding)
1. Unzip `soil_advisor_v2.zip`. Put the PRASARI logo in the `assets` folder and name it exactly `logo.png` (PNG, preferably square-ish, under 500 KB).
2. Open your GitHub repository -> **Add file** -> **Upload files**. Drag in everything from the v2 folder **except the `fonts` folder** (your fonts are already there) - include `assets`. Files with the same name are replaced.
3. Click **Commit changes**. Wait one minute; your Streamlit app updates by itself. If it does not, open the app and choose **Reboot** from the menu.
4. Version 3 adds the `kb` folder and several new files; upload everything again (step 2). `crops.csv` is replaced too.

## Save reports to a Google Sheet (optional, free, about 10 minutes)
Without this the app works exactly as before; reports are just not saved. To switch it on:
1. Make a new Google Sheet (sheets.new) with your PRASARI Google account. Name it e.g. "Mati Sathi Register".
2. In the sheet: **Extensions -> Apps Script**. Delete everything in the editor and paste the whole of `apps_script/Code.gs`.
3. In the first lines, replace `CHANGE-THIS-TO-A-LONG-RANDOM-PASSWORD` with your own long random password (letters and numbers, 20+ characters). Click the save icon.
4. Click **Deploy -> New deployment**. Type: **Web app**. *Execute as:* **Me**. *Who has access:* **Anyone**. Click Deploy, and **Authorize** when Google asks (choose your account -> Advanced -> Go to project -> Allow).
5. Copy the **Web app URL** (it ends with `/exec`).
6. In Streamlit: your app -> **Settings -> Secrets**, and add these two lines (keep the `GEMINI_API_KEY` line if you have it):
   `SHEET_WEBHOOK_URL = "paste the /exec URL"`
   `SHEET_TOKEN = "the same password you put in the script"`
7. Save. A tick-box "The farmer agrees that PRASARI may save her details..." now appears above the **Make my plan** button. Only when it is ticked is anything saved.
Notes: the sheet holds farmers' names, villages and plan details (no phone numbers from version 4), so share it only with the people who need it and follow PRASARI's data-protection rules. Anyone who knows both the URL and the password can read or add rows, so keep them private. If you ever change the script, use **Deploy -> Manage deployments -> Edit -> New version**.

## Version 5 - what is new (group plots, SHG counts, My Area, Monday message)
* **Natural farming option removed.** Three approaches remain: Chemical, Partial organic, Complete organic.
* **Group plots.** Choose "A group farming together": the farmer named is the lead; tick members already registered in the village and type new names (one per line) - each new member gets a farmer ID when you save, no phone number. The plot is counted **once** (area, production, income); income per member = total / members. A farmer can be in a group plot and also have his or her own plot, and is counted once as a farmer.
* **SHG status.** Three answers: in an SHG (pick or add the group) / not in any group / not asked. "Not asked" is never counted as "not in a group".
* **Village page: programme reach.** Farmers registered, how many are in SHGs, how many SHGs, farmers per SHG, group plots. An SHG is counted once per village (same name in two villages = two SHGs).
* **My area page** (sidebar). Cadres sign in with a 6-digit code sent to their own e-mail (any mailbox, Gmail not needed). They see jobs of the week **batched** by village and crop ("Tomato, Bhalki: 6 farmers, Wed-Fri"), tick farmers done, record the real sowing date, harvest and the season-end record. Dates are counted from the real sowing date once recorded; until then from the planned date and marked "~".
* **Monday message.** Warm, short, in the cadre's language (English / Hindi / Bengali), with a wish for a festival or special day of their state (`kb/greetings.csv`, 2027). Each festival is wished on one Monday only. Staff can add cadres and choose their Gram Panchayats on the My area page (PIN). Community cadres get no e-mail.
* **Files:** `alerts.py`, `greetings.py`, `weather.py`, `digest.py`, `pages/2_My_Area.py`, `i18n_v5.py`, `kb/greetings.csv`, `.github/workflows/weekly_digest.yml`, new `apps_script/Code.gs` (version 5), tests `test_alerts.py`.
### Setting up version 5 (once)
1. **Apps Script:** open the register Sheet -> Extensions -> Apps Script -> replace all code with the new `Code.gs`, put YOUR password in `const TOKEN = '...'` (same as `SHEET_TOKEN`), Save. Run any function once if asked and **Allow** the new permissions (sending e-mail). Then **Deploy -> Manage deployments -> pencil -> Version: New version -> Deploy**. The /exec link stays the same.
2. **Streamlit secrets:** nothing new (`SHEET_WEBHOOK_URL`, `SHEET_TOKEN`, `STAFF_PIN`).
3. **Cadres:** My area -> staff PIN -> "Cadre list (staff)" -> add e-mail, name, language, Gram Panchayats.
4. **Monday e-mails:** GitHub -> Settings -> Secrets and variables -> Actions -> add `SHEET_WEBHOOK_URL` and `SHEET_TOKEN`; the file `.github/workflows/weekly_digest.yml` does the rest. Test first: Actions -> "PRASARTH weekly message" -> Run workflow -> mode `dry` (prints the messages, sends nothing).
### Honest limits of version 5
* The e-mail comes from the Google account that owns the Apps Script. Free Gmail allows about 100 recipients a day, Google Workspace about 1,500 - check Google's current limits. `MAIL_CAP` and `START` split a large list over two days.
* Alerts exist only for plans saved with version 5 or later (older plans have no timing stored).
* Festival dates for 2027 come from official state holiday lists and panchang sites; Eid and Muharram depend on moon sighting. Edit `kb/greetings.csv` any time.
* Rain is checked for the district centre only (free Open-Meteo, non-commercial terms).
* Hindi and Bengali text must be read once by a native speaker. All crop numbers are still draft values for expert review.

## Installing the app on a phone
It is a web app, so there is nothing to download from the Play Store. Add it to the home screen:
* **Android (Chrome):** open the app link -> tap the **three dots** (top right) -> **Add to Home screen** (or **Install app**) -> Add. An icon appears on the home screen.
* **iPhone (Safari):** open the link in Safari -> tap **Share** -> **Add to Home Screen** -> Add.
It opens like an app from the icon, but it **needs an internet connection**. A true offline version needs a different build (see "Offline use" below).

## Offline use (not in this version)
Streamlit apps always need internet, because the calculations run on the server. An offline version means a second, separate app built as an installable web app (PWA) that does the calculations on the phone itself, stores reports on the phone and syncs to the register when the signal returns. It is a significant build and a decision for PRASARI; the engine, crop table, district table and text here would be reused.

## Before wide use - please validate (important)
* All doses in `crops.csv` and the rules in `engine.py` are **starting values**, not official recommendations. Have your agronomy team check each crop against BAU Ranchi / ICAR / State Agriculture Department / KVK recommendations.
* Organic nutrient contents are from standard tables; first-year availability factors, the 25% rule for low/high soil, spray concentrations (e.g. 0.5% = 5 g/L) and all prices are working assumptions (marked ASSUMPTION in `engine.py`). **Prices must be updated from your local market.**
* The device does not measure pH. The app therefore uses the district's typical soil condition and asks for pH only if someone measured it.
* District zones are one zone per district for simplicity. Some districts mix zones (for example parts of Murshidabad and Dakshin Dinajpur). Refine `regions.csv` with your field knowledge.
* West Bengal's four new districts (Basirhat, Sundarbans, Jangipur, Arambagh) were announced in the June 2026 state budget; check whether they have been formally notified. They are marked with * and use the parent area's zone.
* Hindi and Bengali text should be read once by a native speaker from your team.
* Open-Meteo is free for non-commercial use; check its current terms before large-scale use.

## Run on your own computer (optional)
```
pip install -r requirements.txt
streamlit run app.py
```

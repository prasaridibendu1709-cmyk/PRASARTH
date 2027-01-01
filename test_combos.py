"""Crop-combination data hooks: only reviewed rows show; empty files show nothing; zone_fit overrides the fit."""
import csv, tempfile
from pathlib import Path
import combos, dpr

def w(d, name, rows):
    cols = list(rows[0])
    with open(d / name, "w", newline="", encoding="utf-8") as f:
        x = csv.DictWriter(f, fieldnames=cols); x.writeheader(); x.writerows(rows)

# 1. shipped files are empty -> no advice, no change in fit
assert not combos.available()
assert combos.advise(["maize"], {"maize": "kharif"}, "jh_central_ne", 5.0, "en") == {"also": [], "avoid": [], "soil": []}
base_fit = dpr.season_fit("tomato", "kharif", "jh_central_ne")

# 2. with data
d = Path(tempfile.mkdtemp())
w(d, "combos_together.csv", [
    dict(crop_a="maize", crop_b="cowpea", verdict="good", season="kharif", zone="", note_en="Cowpea fixes N", note_hi="", action_en="", ratio="2:1", mode="", status="reviewed"),
    dict(crop_a="maize", crop_b="beans", verdict="avoid", season="", zone="jh_western", note_en="x", note_hi="", action_en="", ratio="", mode="", status="reviewed"),
    dict(crop_a="maize", crop_b="okra", verdict="good", season="", zone="", note_en="draft row", note_hi="", action_en="", ratio="", mode="", status="draft"),
    dict(crop_a="tomato", crop_b="brinjal", verdict="avoid", season="", zone="", note_en="same family", note_hi="", action_en="", ratio="", mode="", status="reviewed")])
w(d, "combos_next.csv", [dict(crop_first="tomato", crop_after="brinjal", verdict="avoid", gap="2 seasons", zone="", note_en="n", note_hi="", action_en="", status="reviewed")])
w(d, "zone_fit.csv", [dict(zone="jh_central_ne", crop="tomato", season="kharif", fit="poor", note_en="", status="reviewed"),
                      dict(zone="jh_western", crop="tomato", season="kharif", fit="good", note_en="", status="draft")])
w(d, "soil_limits.csv", [dict(crop="tomato", ph_min="5.5", ph_max="7.5", note_en="Needs drained soil", note_hi="", status="reviewed")])
combos.KB = d; combos.reload()
a = combos.advise(["maize"], {"maize": "kharif"}, "jh_central_ne", None, "en")
assert [x["other"] for x in a["also"]] == ["cowpea"], a          # draft okra row ignored
assert a["avoid"] == [] and a["soil"] == []                       # beans-avoid only in jh_western and only if both chosen
a = combos.advise(["maize", "beans"], {"maize": "kharif", "beans": "kharif"}, "jh_western", None, "en")
assert len(a["avoid"]) == 1
a = combos.advise(["tomato", "brinjal"], {"tomato": "rabi", "brinjal": "rabi"}, "jh_central_ne", 4.8, "hi")
assert len(a["avoid"]) == 2 and a["soil"] and a["soil"][0]["ph_min"] == 5.5   # together + next-crop; acidic soil for tomato
assert a["avoid"][0]["note"]                                                     # Hindi empty -> English fallback
assert dpr.season_fit("tomato", "kharif", "jh_central_ne")[0] == "poor"
assert dpr.season_fit("tomato", "kharif", "jh_western")[0] == base_fit[0]       # draft row ignored
assert dpr.season_fit("tomato", "kharif")[0] == base_fit[0]                     # no zone -> general rating
print("combos checks passed")

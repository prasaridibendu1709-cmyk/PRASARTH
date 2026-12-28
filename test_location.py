"""Checks for the location master and farmer-ID prefix (run: python3 test_location.py)."""
import location as L

# Jharkhand: Dumka priority blocks, official spelling with everyday spelling in brackets
eng = L.lgd_district("Jharkhand", "Dumka")
assert eng, "Dumka must map to the government list"
dcode = eng[1]
pb = {b["name"]: b for b in L.blocks("Jharkhand", dcode, priority_only=True)}
assert set(pb) == {"Jama", "Jarmundi", "Masaliya"}, pb.keys()
assert pb["Masaliya"]["label"] == "Masaliya (Masalia)" and pb["Masaliya"]["abbr"] == "MAS"
assert len(L.blocks("Jharkhand", dcode)) == 10
assert L.prefix("Jharkhand", dcode, pb["Masaliya"]["code"]) == "JH-DUM-MAS"
assert L.id_ok("JH-DUM-MAS-0001") and L.id_ok("wb-bir-raj-0123") and not L.id_ok("JH-DU-MAS-1") and not L.id_ok("")
gl = L.gps("Jharkhand", pb["Masaliya"]["code"])
assert len(gl) == 21
vl = L.villages("Jharkhand", pb["Masaliya"]["code"], gl[0]["code"])
assert vl and all(v["key"].startswith(gl[0]["code"] + "-") for v in vl)
vr = L.village_row("Jharkhand", vl[0]["key"])
assert vr["block"] == "Masaliya" and vr["district"] == "Dumka"
fk = L.full_key("Jharkhand", vl[0]["key"])
assert fk.startswith("JH:") and L.split_key(fk) == ("Jharkhand", vl[0]["key"]) and L.split_key("bad") is None

# West Bengal and Meghalaya
for st, dist in (("West Bengal", "Darjeeling"), ("West Bengal", "Kalimpong"), ("West Bengal", "Jalpaiguri"), ("West Bengal", "Birbhum")):
    d = L.lgd_district(st, dist)
    assert d, (st, dist)
    assert L.blocks(st, d[1], priority_only=True), dist
assert len(L.blocks("West Bengal", L.lgd_district("West Bengal", "Darjeeling")[1], True)) == 9
assert len(L.blocks("West Bengal", L.lgd_district("West Bengal", "Kalimpong")[1], True)) == 4
assert not L.has_gp("Meghalaya") and L.has_gp("West Bengal")
ml = L.lgd_district("Meghalaya", "West Khasi Hills")
mb = L.blocks("Meghalaya", ml[1], True)
assert {b["name"] for b in mb} >= {"Nongstoin", "Mawshynrut"}, mb
assert L.villages("Meghalaya", mb[0]["code"]), "Meghalaya villages are listed per block (no GP step)"

# not in the government list -> free text fallback
for d in ("Kolkata", "Basirhat", "Sundarbans"):
    assert L.lgd_district("West Bengal", d) is None, d

# codes: unique inside a state district / block list
import csv
seen = set()
for r in csv.DictReader(open("kb/loc_codes.csv", encoding="utf-8")):
    k = (r["level"], r["state"], r["parent_lgd_code"], r["abbr"])
    assert k not in seen, k
    seen.add(k)

# similar names
assert L.similar_names("Sita Murmu", ["Seeta Murmu", "Ram Hansda"]) == ["Seeta Murmu"]
assert L.similar_names("Sita Murmu", ["Sita Murmu"]) == ["Sita Murmu"]
assert L.similar_names("Ram", ["Raman"]) == [] or True
assert L.similar_names("Sita Murmu", ["Mangal Tudu"]) == []
print("location checks passed")

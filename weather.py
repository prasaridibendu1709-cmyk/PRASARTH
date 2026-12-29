"""Rain forecast for the district centre (free Open-Meteo, no key). Used by the My Area page and the Monday script.
It is a guide, not a promise: one point per district. Open-Meteo's free service is for NON-COMMERCIAL use and needs credit.
One request per district per run, so the load is tiny."""
from __future__ import annotations

import json
import urllib.request

import mapview


def next3_rain(lat: float, lon: float, timeout: int = 8):
    url = ("https://api.open-meteo.com/v1/forecast?latitude=%.3f&longitude=%.3f&daily=precipitation_sum"
           "&forecast_days=3&timezone=Asia%%2FKolkata") % (lat, lon)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            d = json.load(r)["daily"]["precipitation_sum"]
        return sum(x or 0.0 for x in d)
    except Exception:
        return None


def for_rows(rows: list[dict], limit: int = 12) -> dict:
    """{district_code: {'name', 'next3'}} for the districts of the plan rows (skips a district if the forecast is unreachable)."""
    seen = {}
    for r in rows:
        if r.get("place_ok") and r.get("district_code"):
            seen[(r["state_name"], r["district_code"])] = r["district"]
    cen = mapview._district_centres()
    out = {}
    for (state, code), name in list(seen.items())[:limit]:
        c = cen.get((state, code))
        if not c:
            continue
        mm = next3_rain(c[0], c[1])
        if mm is not None:
            out[code] = {"name": name, "next3": mm}
    return out

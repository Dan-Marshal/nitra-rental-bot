"""Generate <city>_streets.json from OpenStreetMap Overpass API.

Usage:
    python scripts/build_city_streets.py bratislava
"""

import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

CITY_SPECS = {
    "bratislava": {
        "bbox": (48.015, 16.955, 48.265, 17.265),
        "boroughs": {
            "Staré Mesto": {"lat": 48.1486, "lon": 17.1077},
            "Ružinov": {"lat": 48.1518, "lon": 17.1636},
            "Nové Mesto": {"lat": 48.1744, "lon": 17.1292},
            "Petržalka": {"lat": 48.1167, "lon": 17.1067},
            "Karlova Ves": {"lat": 48.1583, "lon": 17.0558},
            "Dúbravka": {"lat": 48.1872, "lon": 17.0372},
            "Rača": {"lat": 48.2108, "lon": 17.1528},
            "Vrakuňa": {"lat": 48.1422, "lon": 17.2094},
            "Podunajské Biskupice": {"lat": 48.1292, "lon": 17.2117},
            "Lamač": {"lat": 48.1917, "lon": 17.0550},
            "Devínska Nová Ves": {"lat": 48.2097, "lon": 16.9789},
            "Vajnory": {"lat": 48.2067, "lon": 17.2067},
            "Záhorská Bystrica": {"lat": 48.2392, "lon": 17.0403},
            "Devín": {"lat": 48.1736, "lon": 16.9822},
            "Jarovce": {"lat": 48.0669, "lon": 17.1103},
            "Rusovce": {"lat": 48.0536, "lon": 17.1478},
            "Čunovo": {"lat": 48.0306, "lon": 17.1967},
        },
    }
}


def norm_key(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = s.lower().strip()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def short_key(s: str) -> str:
    k = norm_key(s)
    k = re.sub(r"\b(ulica|ul|namestie|nam|trieda|tr|nabrezie|cesta|sad|park)\b", " ", k)
    return re.sub(r"\s+", " ", k).strip()


def nearest_borough(lat: float, lon: float, boroughs: dict) -> str:
    best_name, best_d = next(iter(boroughs.keys())), 1e9
    for bname, bc in boroughs.items():
        d = (lat - bc["lat"]) ** 2 + ((lon - bc["lon"]) * 0.67) ** 2
        if d < best_d:
            best_d = d
            best_name = bname
    return best_name


def main():
    city = (sys.argv[1] if len(sys.argv) > 1 else "bratislava").strip().lower()
    if city not in CITY_SPECS:
        raise SystemExit(f"Unsupported city: {city}. Available: {', '.join(CITY_SPECS)}")

    spec = CITY_SPECS[city]
    s, w, n, e = spec["bbox"]
    boroughs = spec["boroughs"]

    query = f"""
[out:json][timeout:45];
way["highway"]["name"]({s},{w},{n},{e});
out center tags;
"""
    endpoints = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
    ]
    data = None
    for ep in endpoints:
        try:
            req = urllib.request.Request(
                ep,
                data=urllib.parse.urlencode({"data": query}).encode("utf-8"),
                headers={"User-Agent": "dommap-geocoder/1.0"},
            )
            with urllib.request.urlopen(req, timeout=50) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            print(f"Fetched {len(data.get('elements', []))} ways from {ep}")
            break
        except Exception as exc:
            print(f"Failed {ep}: {exc}")

    if not data:
        raise SystemExit("Overpass API failed on all endpoints")

    buckets: dict[str, tuple[str, list[float], list[float]]] = {}
    for el in data.get("elements", []):
        name = (el.get("tags") or {}).get("name", "").strip()
        center = el.get("center") or {}
        lat, lon = center.get("lat"), center.get("lon")
        if not name or lat is None or lon is None:
            continue
        k = norm_key(name)
        if len(k) < 3:
            continue
        if k not in buckets:
            buckets[k] = (name, [], [])
        buckets[k][1].append(float(lat))
        buckets[k][2].append(float(lon))

    streets = {}
    for k in sorted(buckets.keys()):
        name, lats, lons = buckets[k]
        mlat = round(sorted(lats)[len(lats) // 2], 6)
        mlon = round(sorted(lons)[len(lons) // 2], 6)
        streets[k] = {
            "name": name,
            "short_key": short_key(name),
            "neighborhood": nearest_borough(mlat, mlon, boroughs),
            "lat": mlat,
            "lon": mlon,
        }

    out_path = Path(__file__).resolve().parent.parent / "bot" / "utils" / f"{city}_streets.json"
    out_path.write_text(
        json.dumps({"boroughs": boroughs, "streets": streets}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Wrote {len(streets)} {city} streets + {len(boroughs)} boroughs to {out_path}")


if __name__ == "__main__":
    main()

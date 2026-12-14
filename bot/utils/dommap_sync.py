"""Builds and pushes the live Dommap listings.json snapshot to Cloudflare KV."""

import json
import logging
import math
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx

from bot import config
from bot.db import queries

logger = logging.getLogger(__name__)

STREETS_JSON_PATH = Path(__file__).resolve().parent / "nitra_streets.json"
NITRA_CENTER = (48.3095, 18.0865)


def _normalize_text(s: str) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = s.lower().strip()
    s = re.sub(r"\b(ulica|ul\.?|namestie|nam\.?|trieda|tr\.?|sidlisko|nitra)\b", " ", s)
    s = re.sub(r"\b\d+[a-z]?(?:/\d+)?\b", " ", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _normalize_strict(s: str) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = s.lower().strip()
    s = re.sub(r"\b\d+[a-z]?(?:/\d+)?\b", " ", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _coord_precision_score(lat: float, lon: float) -> int:
    def dec_len(v):
        s = f"{v:.6f}".rstrip("0")
        return len(s.split(".")[1]) if "." in s else 0
    return dec_len(lat) + dec_len(lon)


def _build_geo_lookup(streets_data: dict):
    boroughs = streets_data.get("boroughs", {})
    borough_norm = {_normalize_text(k): (k, v["lat"], v["lon"]) for k, v in boroughs.items()}
    street_strict, street_exact, street_short = {}, {}, {}

    def put_best(d: dict, k: str, rec):
        if not k:
            return
        if k not in d or _coord_precision_score(rec[2], rec[3]) > _coord_precision_score(d[k][2], d[k][3]):
            d[k] = rec

    for key, info in streets_data.get("streets", {}).items():
        lat, lon = info.get("lat"), info.get("lon")
        if lat is None or lon is None:
            continue
        rec = (info.get("name", key), info.get("neighborhood"), float(lat), float(lon))
        put_best(street_strict, _normalize_strict(key), rec)
        if info.get("name"):
            put_best(street_strict, _normalize_strict(info["name"]), rec)
        put_best(street_exact, _normalize_text(key), rec)
        if info.get("name"):
            put_best(street_exact, _normalize_text(info["name"]), rec)
        if info.get("short_key"):
            put_best(street_short, _normalize_text(info["short_key"]), rec)

    return borough_norm, street_strict, street_exact, street_short


SUBURB_COORDS: list[tuple[tuple[str, ...], str, float, float]] = [
    (("luzianky", "luziankach"), "Lužianky", 48.3389, 18.0211),
    (("ivanka pri nitre", "ivanke pri nitre"), "Ivanka pri Nitre", 48.2428, 18.1119),
    (("velky lapas", "maly lapas", "lapas"), "Lapáš", 48.2889, 18.1806),
    (("cabaj capor", "cabaj-capor", "cabaj"), "Cabaj-Čápor", 48.2489, 18.0278),
    (("zbehy", "zbehoch"), "Zbehy", 48.3667, 18.0267),
    (("stitare", "stitaroch"), "Štitáre", 48.3522, 18.1586),
    (("nitrianske hrnciarovce", "hrnciarovce", "hrnciarovciach"), "Nitrianske Hrnčiarovce", 48.3303, 18.1464),
    (("jelsovce", "jelsovciach"), "Jelšovce", 48.3964, 18.0558),
    (("mojmirovce", "mojmirovciach"), "Mojmírovce", 48.2089, 18.0589),
    (("pohranice", "pohraniciach"), "Pohranice", 48.3311, 18.1753),
    (("cakajovce",), "Čakajovce", 48.3728, 18.0378),
    (("lehota", "lehote"), "Lehota", 48.3089, 17.9917),
    (("golianovo", "golianove"), "Golianovo", 48.2683, 18.1897),
    (("velke zaluzie", "zaluzie"), "Veľké Zálužie", 48.2994, 17.9439),
    (("branc", "branci"), "Branč", 48.2189, 18.1333),
    (("jarok", "jarku"), "Jarok", 48.2739, 17.9689),
    (("cechynce", "cechynciach"), "Čechynce", 48.2572, 18.1656),
    (("vrable", "vrabloch"), "Vráble", 48.2439, 18.3086),
    (("zlate moravce",), "Zlaté Moravce", 48.3856, 18.4006),
    (("sala", "sali"), "Šaľa", 48.1514, 17.8758),
]

LANDMARK_TO_BOROUGH: list[tuple[tuple[str, ...], str]] = [
    (("chrenova", "chrenovej", "chrenovu", "oc centro", "centro nitra", "n-centro", "n centro", "oc max", "max nitra", "agrokomplex", "vystavisk", "polnohospodarsk", "spu"), "chrenova"),
    (("klokocina", "klokocine", "klokocinu", "poliklinika klokocina", "kaufland klokocina"), "klokocina"),
    (("pod zoborom", "na zobore", "zoborska", "zobor"), "zobor"),
    (("stare mesto", "starom meste", "v centre", "absolutnom centre", "centrum nitry", "priamym centrom", "oc mlyny", "pri mlynoch", "galerii mlyny", "mlyny", "pesia zona", "pesej zone", "taban", "parovce", "ukf"), "stare mesto"),
    (("cerman", "cermani"), "cerman"),
    (("na dieloch", "sidlisko diely", "diely"), "diely"),
    (("mlynarce", "mlynarciach"), "mlynarce"),
    (("parovske haje", "parovskych hajoch"), "parovske haje"),
    (("na kynku", "kynek"), "kynek"),
    (("dolne krskany", "horne krskany", "krskany", "krskanoch"), "krskany"),
    (("drazovce", "drazovciach"), "drazovce"),
    (("janikovce", "janikovciach"), "janikovce"),
]


def _geocode(street, neighborhood, location, borough_norm, street_strict, street_exact, street_short, title="", description=""):
    for cand in (street, location):
        sn = _normalize_strict(cand or "")
        if sn and sn in street_strict:
            name, nb, lat, lon = street_strict[sn]
            return lat, lon, "street", name, nb
    for cand in (street, location):
        n = _normalize_text(cand or "")
        if not n:
            continue
        if n in street_exact:
            name, nb, lat, lon = street_exact[n]
            return lat, lon, "street", name, nb
        if n in street_short:
            name, nb, lat, lon = street_short[n]
            return lat, lon, "street", name, nb
        for sk, rec in street_exact.items():
            if len(sk) >= 5 and sk in n:
                name, nb, lat, lon = rec
                return lat, lon, "street", name, nb
    # Suburb check in location / neighborhood / title
    loc_text = _normalize_text(f"{location or ''} {neighborhood or ''} {title or ''}")
    for keys, sname, slat, slon in SUBURB_COORDS:
        for k in keys:
            if re.search(rf"\b{re.escape(k)}\b", loc_text):
                return slat, slon, "district", None, sname
    for cand in (neighborhood, location):
        n = _normalize_text(cand or "")
        if not n:
            continue
        if n in borough_norm:
            bname, lat, lon = borough_norm[n]
            return float(lat), float(lon), "district", None, bname
        for bk, rec in borough_norm.items():
            if len(bk) >= 4 and bk in n:
                bname, lat, lon = rec
                return float(lat), float(lon), "district", None, bname
    # Landmark & district inference from title + description
    full_text = _normalize_text(f"{title or ''} {(description or '')[:700]}")
    if full_text:
        for keys, sname, slat, slon in SUBURB_COORDS:
            for k in keys:
                if len(k) >= 5 and re.search(rf"\b{re.escape(k)}\b", full_text):
                    return slat, slon, "district", None, sname
        for keys, bkey in LANDMARK_TO_BOROUGH:
            if bkey not in borough_norm:
                continue
            for k in keys:
                if re.search(rf"\b{re.escape(k)}\b", full_text):
                    bname, lat, lon = borough_norm[bkey]
                    return float(lat), float(lon), "district", None, bname
    return NITRA_CENTER[0], NITRA_CENTER[1], "city", None, neighborhood or "Nitra"


def _infer_subtype(row) -> str:
    st = (row["subtype"] or "").strip().lower()
    if st in {"bed_in_room", "room", "garsonka", "1_izb", "2_izb", "3_izb", "4_plus_izb", "house"}:
        return st
    ht = (row["housing_type"] or "").strip().lower()
    rooms = row["rooms_total"]
    if ht == "shared":
        return "bed_in_room"
    if ht == "room":
        return "room"
    if ht == "studio":
        return "garsonka"
    if rooms == 1:
        return "1_izb"
    if rooms == 2:
        return "2_izb"
    if rooms == 3:
        return "3_izb"
    if rooms and rooms >= 4:
        return "4_plus_izb"
    return "apartment"


def _extract_url_key(url: str) -> str | None:
    if not url:
        return None
    m = re.search(r"nehnutelnosti\.sk/detail/(?:galeria/foto/)?([A-Za-z0-9_-]+)", url, re.IGNORECASE)
    if m:
        return f"n:{m.group(1)}"
    m = re.search(r"bazos\.sk/inzerat/(\d+)", url, re.IGNORECASE)
    if m:
        return f"b:{m.group(1)}"
    m = re.search(r"spolubyvanie\.sk/[^?#]*?-(\d+)(?:[/?#]|$)", url, re.IGNORECASE)
    if m:
        return f"s:{m.group(1)}"
    return None


async def sync_dommap_snapshot(db_path: str) -> bool:
    """Exports verified public listings and pushes them to Dommap's Cloudflare KV sync endpoint."""
    sync_url = (config.DOMMAP_SYNC_URL or "").strip()
    sync_secret = (config.DOMMAP_SYNC_SECRET or "").strip()
    if not sync_url or not sync_secret:
        logger.debug("DOMMAP_SYNC_URL or DOMMAP_SYNC_SECRET not configured; skipping Dommap sync.")
        return False

    streets_data = json.loads(STREETS_JSON_PATH.read_text(encoding="utf-8"))
    borough_norm, street_strict, street_exact, street_short = _build_geo_lookup(streets_data)

    async with queries.db_connection(db_path) as conn:
        rows = await conn.fetch(
            """
            SELECT
                l.id, l.url, l.source, l.title, l.description,
                l.title_uk, l.description_uk,
                l.price, l.utilities_fee, l.total_monthly_price, l.utilities_status,
                l.deposit_amount, l.deposit_status,
                l.location, l.neighborhood, l.street, l.image_url, l.images_json,
                COALESCE(l.is_active, TRUE) AS is_active,
                l.active_url,
                l.housing_type, l.subtype, l.building_type,
                l.rooms_total, l.area_m2, l.floor,
                l.furnished_status, l.property_condition,
                l.pets_policy, l.is_pets_allowed, l.is_balcony,
                l.gender_requirement, l.repost_count,
                l.first_seen, l.published_at, l.last_seen,
                GREATEST(
                    l.first_seen::timestamptz,
                    COALESCE(l.last_seen, l.first_seen::timestamptz),
                    COALESCE((SELECT MAX(d.first_seen::timestamptz) FROM listings d WHERE d.duplicate_of = l.id), l.first_seen::timestamptz)
                ) AS activity_at,
                (
                    SELECT MIN(COALESCE(d.total_monthly_price, d.price))
                    FROM listings d
                    WHERE d.duplicate_of = l.id
                      AND COALESCE(d.total_monthly_price, d.price, 0) > 0
                ) AS min_dup_price,
                (
                    SELECT MAX(COALESCE(d.total_monthly_price, d.price))
                    FROM listings d
                    WHERE d.duplicate_of = l.id
                      AND COALESCE(d.total_monthly_price, d.price, 0) > 0
                ) AS max_dup_price,
                l.tags_json
            FROM listings l
            WHERE COALESCE(l.is_duplicate, 0) = 0
              AND COALESCE(l.is_demanded, 0) = 0
              AND COALESCE(l.published_channel, 0) = 1
            ORDER BY activity_at DESC, l.id DESC
            """
        )
        dup_rows = await conn.fetch(
            """
            SELECT url, duplicate_of
            FROM listings
            WHERE COALESCE(is_duplicate, 0) = 1
              AND duplicate_of IS NOT NULL
            """
        )

    coord_counts: Counter = Counter()
    stats: Counter = Counter()
    listings = []

    for r in rows:
        tags = {}
        if r["tags_json"]:
            if isinstance(r["tags_json"], str):
                try:
                    tags = json.loads(r["tags_json"])
                except Exception:
                    tags = {}
            elif isinstance(r["tags_json"], dict):
                tags = r["tags_json"]

        if tags.get("short_term") is True or tags.get("is_commercial") is True:
            continue

        base_price = int(r["price"] or 0)
        total_price = int(r["total_monthly_price"] or base_price or 0)
        if total_price <= 0 or total_price > 4000:
            continue

        util_fee = int(r["utilities_fee"]) if r["utilities_fee"] is not None else None
        if util_fee is not None and util_fee <= 0:
            util_fee = None

        lat, lon, precision, matched_street, matched_nb = _geocode(
            r["street"], r["neighborhood"], r["location"],
            borough_norm, street_strict, street_exact, street_short,
            title=r["title"] or "", description=r["description"] or "",
        )

        coord_key = (round(lat, 5), round(lon, 5))
        idx = coord_counts[coord_key]
        coord_counts[coord_key] += 1
        if idx > 0:
            angle = idx * 2.399963229728653
            step = 0.00016 if precision == "street" else 0.00065
            radius = min(step * math.sqrt(idx), 0.00065 if precision == "street" else 0.0025)
            lat = round(lat + radius * math.cos(angle), 6)
            lon = round(lon + (radius * 1.45) * math.sin(angle), 6)

        subtype = _infer_subtype(r)
        raw_nb = (r["neighborhood"] or "").strip()
        neighborhood = matched_nb if (matched_nb and (not raw_nb or raw_nb.lower() == "nitra")) else (raw_nb or matched_nb or "Nitra")
        street_display = r["street"] or matched_street or ""
        area = int(r["area_m2"]) if r["area_m2"] and 6 <= int(r["area_m2"]) <= 400 else None
        price_per_m2 = round(total_price / area, 1) if area else None

        amenities = []
        if isinstance(tags.get("amenities"), list):
            amenities = [str(a) for a in tags["amenities"][:10]]
        if r["is_balcony"] and "balcony" not in [a.lower() for a in amenities]:
            amenities.append("balcony")

        raw_images = []
        if r["images_json"]:
            if isinstance(r["images_json"], str):
                try:
                    raw_images = json.loads(r["images_json"])
                except Exception:
                    raw_images = []
            elif isinstance(r["images_json"], list):
                raw_images = r["images_json"]
        img_main = (r["image_url"] or "").strip()
        images = [str(u).strip() for u in raw_images if u and str(u).strip()]
        if images:
            img_main = images[0]
        elif img_main:
            images = [img_main]

        price_cut = 0
        min_dp, max_dp = r["min_dup_price"], r["max_dup_price"]
        if min_dp and min_dp < total_price and 20 <= (total_price - int(min_dp)) <= total_price * 0.4:
            price_cut = total_price - int(min_dp)
            total_price = int(min_dp)
            if base_price > total_price:
                base_price = total_price
        elif max_dp and int(max_dp) > total_price and 20 <= (int(max_dp) - total_price) <= int(max_dp) * 0.4:
            price_cut = int(max_dp) - total_price
        price_per_m2 = round(total_price / area, 1) if area else None

        full_desc_low = (r["description"] or "").lower()
        no_commission = any(k in full_desc_low for k in (
            "bez provízie", "bez provizie", "neplatia províziu", "neplatí províziu",
            "neplati proviziu", "bez rk", "súkromná osoba", "sukromna osoba"
        ))

        first_seen_str = str(r["first_seen"] or "")
        activity_str = r["activity_at"].isoformat() if r["activity_at"] else first_seen_str
        live_url = (r["active_url"] or r["url"] or "").strip()

        stats[precision] += 1
        stats[f"src:{r['source']}"] += 1

        listings.append({
            "id": r["id"],
            "url": live_url,
            "orig_url": r["url"],
            "active": bool(r["is_active"]),
            "source": r["source"],
            "title": (r["title"] or "").strip(),
            "title_uk": (r["title_uk"] or "").strip(),
            "desc": (r["description"] or "").strip()[:1200],
            "desc_uk": (r["description_uk"] or "").strip()[:1200],
            "price": total_price,
            "price_cut": price_cut,
            "no_commission": no_commission,
            "base_price": base_price,
            "utilities_fee": util_fee,
            "utilities_status": r["utilities_status"] or "unknown",
            "deposit": int(r["deposit_amount"]) if r["deposit_amount"] else None,
            "neighborhood": neighborhood,
            "street": street_display,
            "location": (r["location"] or "").strip(),
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "geo": precision,
            "image": img_main,
            "images": images[:12],
            "subtype": subtype,
            "rooms": int(r["rooms_total"]) if r["rooms_total"] else None,
            "area": area,
            "ppm2": price_per_m2,
            "floor": int(r["floor"]) if r["floor"] is not None else None,
            "furnished": r["furnished_status"] or "unknown",
            "condition": r["property_condition"] or "unknown",
            "pets": r["pets_policy"] or ("allowed" if r["is_pets_allowed"] else "unknown"),
            "balcony": bool(r["is_balcony"]),
            "gender": r["gender_requirement"] or "any",
            "amenities": amenities,
            "available_from": tags.get("available_from") or "",
            "reposts": int(r["repost_count"] or 0),
            "first_seen": first_seen_str[:19],
            "activity_at": activity_str[:19],
        })

    prices_sorted = sorted(x["price"] for x in listings)
    median_price = prices_sorted[len(prices_sorted) // 2] if prices_sorted else 0

    exported_ids = {x["id"] for x in listings}
    url_index: dict[str, list] = {}
    for x in listings:
        for u in (x.get("url"), x.get("orig_url")):
            k = _extract_url_key(u)
            if k and k not in url_index:
                url_index[k] = [x["id"], 0]
        x.pop("orig_url", None)

    for d in dup_rows:
        root_id = d["duplicate_of"]
        if root_id in exported_ids:
            k = _extract_url_key(d["url"])
            if k and k not in url_index:
                url_index[k] = [root_id, 1]

    payload = {
        "meta": {
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "total": len(listings),
            "indexed_urls": len(url_index),
            "median_price": median_price,
            "geocoded_street": stats["street"],
            "geocoded_district": stats["district"],
            "geocoded_city": stats["city"],
            "sources": {
                "nehnutelnosti": stats["src:nehnutelnosti"],
                "bazos": stats["src:bazos"],
                "spolubyvanie": stats["src:spolubyvanie"],
            },
        },
        "url_index": url_index,
        "listings": listings,
    }

    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                sync_url,
                content=body,
                headers={
                    "Authorization": f"Bearer {sync_secret}",
                    "Content-Type": "application/json; charset=utf-8",
                },
            )
        if resp.status_code == 200:
            logger.info("Dommap sync OK: %d listings (%d KB) -> %s", len(listings), len(body) // 1024, resp.text[:120])
            return True
        logger.warning("Dommap sync failed: HTTP %s %s", resp.status_code, resp.text[:200])
        return False
    except Exception as e:
        logger.warning("Dommap sync error: %s", e)
        return False

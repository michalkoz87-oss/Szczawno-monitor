"""Geokodowanie adresów bez współrzędnych (Nominatim / OpenStreetMap, z pamięcią podręczną)."""
from __future__ import annotations

import logging
import time

import requests

from .sources.base import valid_coords

log = logging.getLogger(__name__)
NOMINATIM = "https://nominatim.openstreetmap.org/search"


def geocode_missing(db, cfg) -> int:
    gcfg = cfg["geokodowanie"]
    if not gcfg.get("wlaczone", True):
        return 0
    city = cfg["ogolne"]["miejscowosc"]
    ua = f"szczawno-monitor/1.0 ({gcfg.get('kontakt') or 'prywatny monitoring ofert'})"
    done = 0
    for row in db.all("active"):
        if row["lat"] is not None:
            continue
        street = row["street"]
        if not street:
            if row["geo_precision"] != "miasto":
                db.set_geo(row["key"], None, None, "miasto")
            continue
        q = f"{street}, {city}, Polska"
        cached = db.geo_cached(q)
        if cached is None:
            try:
                time.sleep(1.1)  # zasady Nominatim: max 1 zapytanie/s
                r = requests.get(NOMINATIM, params={"q": q, "format": "json", "limit": 1, "countrycodes": "pl"},
                                 headers={"User-Agent": ua}, timeout=20)
                res = r.json() if r.ok else []
            except Exception as e:
                log.warning("Geokodowanie nie powiodło się (%s): %s", q, e)
                continue
            cached = (float(res[0]["lat"]), float(res[0]["lon"])) if res else (None, None)
            db.geo_store(q, *cached)
        lat, lon = cached
        if valid_coords(lat, lon):
            db.set_geo(row["key"], lat, lon, "ulica")
            done += 1
        else:
            db.set_geo(row["key"], None, None, "miasto")
    db.commit()
    return done

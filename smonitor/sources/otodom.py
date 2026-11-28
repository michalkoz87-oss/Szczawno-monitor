"""Otodom.pl – dane z JSON-a Next.js (<script id="__NEXT_DATA__">)."""
from __future__ import annotations

import json
import logging
import re
from typing import Optional

from ..models import Offer
from .base import Source, parse_number, strip_html, valid_coords, walk

log = logging.getLogger(__name__)

ROOMS = {"ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4, "FIVE": 5, "SIX": 6, "SEVEN": 7,
         "EIGHT": 8, "NINE": 9, "TEN": 10, "MORE": 11}
ESTATE = {"dzialka": "dzialka", "dom": "dom"}


def next_data(html: str) -> Optional[dict]:
    m = re.search(r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def _street(addr: dict) -> Optional[str]:
    st = (addr or {}).get("street") or {}
    if isinstance(st, dict) and st.get("name"):
        name = re.sub(r"^(ul\.|ulica)\s*", "", str(st.get("name")), flags=re.I)
        return " ".join(x for x in (name, st.get("number")) if x)
    return None


def _city(addr: dict) -> Optional[str]:
    c = (addr or {}).get("city") or {}
    return c.get("name") if isinstance(c, dict) else None


class Otodom(Source):
    name = "otodom"
    label = "Otodom"
    needs_details = True

    def __init__(self, fetcher, cfg):
        super().__init__(fetcher, cfg)
        self.urls = cfg["adresy"]["otodom"]

    # ---------- lista wyników ----------
    def search(self, kind: str) -> list[Offer]:
        base = self.urls.get(kind)
        if not base:
            return []
        out: list[Offer] = []
        page_no, total = 1, 1
        while page_no <= min(total, self.max_pages):
            sep = "&" if "?" in base else "?"
            page = self.http.get(f"{base}{sep}limit=72&page={page_no}")
            data = next_data(page.text)
            if not data:
                self.http.save_debug(f"otodom_{kind}_{page_no}.html", page.text)
                raise RuntimeError(f"Otodom: brak __NEXT_DATA__ (HTTP {page.status})")
            items = [d for d in walk(data) if "slug" in d and "totalPrice" in d and "id" in d]
            for d in walk(data):
                if "totalPages" in d and isinstance(d.get("totalPages"), int):
                    total = max(total, d["totalPages"])
                    break
            for it in items:
                o = self._from_item(it, kind)
                if o:
                    out.append(o)
            if not items:
                break
            page_no += 1
        return self.unique(out)

    def _from_item(self, it: dict, kind: str) -> Optional[Offer]:
        slug = it.get("slug")
        if not slug:
            return None
        loc = it.get("location") or {}
        addr = loc.get("address") or {}
        price = (it.get("totalPrice") or {}).get("value") if isinstance(it.get("totalPrice"), dict) else it.get("totalPrice")
        area = parse_number(it.get("areaInSquareMeters"))
        plot = parse_number(it.get("terrainAreaInSquareMeters"))
        if kind == "dzialka":
            plot = plot or area
        params = {}
        if it.get("isPrivateOwner") is True:
            params["ogloszeniodawca"] = "prywatny"
        elif it.get("agency"):
            params["ogloszeniodawca"] = "biuro"
        return Offer(
            source=self.name, source_id=str(it["id"]), url=f"https://www.otodom.pl/pl/oferta/{slug}",
            kind=kind, title=it.get("title") or "", price=parse_number(price),
            area_m2=area, plot_m2=plot, rooms=ROOMS.get(str(it.get("roomsNumber") or "")),
            street=_street(addr), city=_city(addr), params=params,
            portal_created=it.get("createdAtFirst") or it.get("dateCreatedFirst") or it.get("dateCreated"),
        )

    # ---------- szczegóły ----------
    def details(self, offer: Offer) -> Optional[Offer]:
        page = self.http.get(offer.url)
        if page.status in (404, 410):
            return None
        data = next_data(page.text)
        ad = None
        if data:
            ad = (data.get("props", {}).get("pageProps", {}) or {}).get("ad")
        # strona inwestycji deweloperskiej (zbiór kilku ofert) albo inne ogłoszenie niż szukane – pomijamy
        if ad and str(ad.get("id")) != offer.source_id:
            ad = None
        if not ad:
            self.http.save_debug(f"otodom_ad_{offer.source_id}.html", page.text)
            return None
        loc = ad.get("location") or {}
        coords = loc.get("coordinates") or {}
        lat, lon = coords.get("latitude"), coords.get("longitude")
        prec = None
        if valid_coords(lat, lon):
            prec = "dokładna" if not coords.get("radius") else "przybliżona"
        else:
            lat = lon = None
        ch = {c.get("key"): c for c in ad.get("characteristics") or [] if isinstance(c, dict)}

        def cv(*keys):
            for k in keys:
                if k in ch and ch[k].get("value") not in (None, ""):
                    return ch[k].get("value")
            return None

        params = dict(offer.params)
        for k, c in ch.items():
            label = c.get("label") or k
            val = c.get("localizedValue") or c.get("value")
            if label and val:
                params[str(label)] = str(val)
        for grp in ad.get("featuresByCategory") or []:
            if isinstance(grp, dict) and grp.get("label") and grp.get("values"):
                params[grp["label"]] = ", ".join(map(str, grp["values"]))
        for k in ("features", "featuresWithoutCategory"):
            if isinstance(ad.get(k), list) and ad[k]:
                params.setdefault("Cechy", ", ".join(map(str, ad[k])))
        adv = ad.get("advertiserType") or (ad.get("owner") or {}).get("type")
        if adv:
            params["ogloszeniodawca"] = "prywatny" if str(adv).lower() == "private" else "biuro"

        area = parse_number(cv("area"))
        plot = parse_number(cv("terrain_area", "plot_area"))
        if offer.kind == "dzialka":
            plot = plot or area
        year = parse_number(cv("build_year"))
        rooms = parse_number(cv("rooms_num"))
        return Offer(
            source=self.name, source_id=offer.source_id, url=offer.url, kind=offer.kind,
            title=ad.get("title") or offer.title, price=parse_number(cv("price")) or offer.price,
            area_m2=area, plot_m2=plot, rooms=int(rooms) if rooms else None,
            year_built=int(year) if year and 1700 < year < 2100 else None,
            street=_street(loc.get("address") or {}), city=_city(loc.get("address") or {}),
            lat=lat, lon=lon, geo_precision=prec,
            description=strip_html(ad.get("description") or "")[:6000],
            params=params, portal_created=ad.get("createdAt"), complete=True,
        )

    def alive_from_page(self, url, page):
        base = super().alive_from_page(url, page)
        if base is not True:
            return base
        data = next_data(page.text)
        if data is None:
            return None
        ad = (data.get("props", {}).get("pageProps", {}) or {}).get("ad")
        if not ad:
            return False
        status = str(ad.get("status") or "active").lower()
        return status in ("active", "")

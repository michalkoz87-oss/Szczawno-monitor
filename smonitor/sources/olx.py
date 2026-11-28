"""OLX.pl – dane z window.__PRERENDERED_STATE__."""
from __future__ import annotations

import json
import logging
import re
from typing import Optional

from ..models import Offer
from .base import Source, norm, parse_area, parse_number, strip_html, valid_coords, walk

log = logging.getLogger(__name__)


def prerendered_state(html: str) -> Optional[dict]:
    m = re.search(r'window\.__PRERENDERED_STATE__\s*=\s*("(?:[^"\\]|\\.)*")', html, re.S)
    if not m:
        return None
    try:
        inner = json.loads(m.group(1))
        return json.loads(inner) if isinstance(inner, str) else inner
    except json.JSONDecodeError:
        return None


def _params(ad: dict) -> dict:
    out = {}
    for p in ad.get("params") or []:
        if not isinstance(p, dict):
            continue
        name = p.get("name") or p.get("key")
        val = p.get("value")
        if isinstance(val, dict):
            val = val.get("label") or val.get("value") or val.get("key")
        val = val if val not in (None, "") else p.get("normalizedValue")
        if name and val not in (None, ""):
            out[str(name)] = str(val)
    return out


def _find_area(params: dict, *labels, exclude: str = "\0") -> Optional[float]:
    for k, v in params.items():
        nk = norm(k)
        if any(lbl in nk for lbl in labels) and exclude not in nk:
            return parse_area(v)
    return None


class Olx(Source):
    name = "olx"
    label = "OLX"
    needs_details = False   # lista zawiera opis, parametry i lokalizację

    def __init__(self, fetcher, cfg):
        super().__init__(fetcher, cfg)
        self.urls = cfg["adresy"]["olx"]

    def search(self, kind: str) -> list[Offer]:
        base = self.urls.get(kind)
        if not base:
            return []
        out: list[Offer] = []
        page_no, total = 1, 1
        while page_no <= min(total, self.max_pages):
            sep = "&" if "?" in base else "?"
            url = base if page_no == 1 else f"{base}{sep}page={page_no}"
            page = self.http.get(url)
            state = prerendered_state(page.text)
            if not state:
                self.http.save_debug(f"olx_{kind}_{page_no}.html", page.text)
                raise RuntimeError(f"OLX: brak __PRERENDERED_STATE__ (HTTP {page.status})")
            listing = (state.get("listing") or {}).get("listing") or {}
            ads = listing.get("ads")
            if ads is None:
                ads = [d for d in walk(state) if "url" in d and "title" in d and "id" in d and "price" in d]
            total = int(listing.get("totalPages") or total)
            for ad in ads:
                o = self._from_ad(ad, kind)
                if o:
                    out.append(o)
            if not ads:
                break
            page_no += 1
        return self.unique(out)

    def _from_ad(self, ad: dict, kind: str) -> Optional[Offer]:
        url = ad.get("url") or ""
        if not url or "otodom.pl" in url:   # ogłoszenia z Otodom pobieramy bezpośrednio z Otodom
            return None
        params = _params(ad)
        loc = ad.get("location") or {}
        city = loc.get("cityName") or (loc.get("city") or {}).get("name") if isinstance(loc, dict) else None
        mp = ad.get("map") or {}
        lat, lon = mp.get("lat"), mp.get("lon")
        prec = None
        if valid_coords(lat, lon):
            prec = "dokładna" if mp.get("show_detailed") else "przybliżona"
        else:
            lat = lon = None
        price = None
        pr = ad.get("price") or {}
        if isinstance(pr, dict):
            rp = pr.get("regularPrice") or {}
            price = rp.get("value") if isinstance(rp, dict) else None
            if price is None:
                price = parse_number(pr.get("displayValue"))
        if kind == "dzialka":
            area = _find_area(params, "powierzchnia")
            plot = area
        else:
            area = (_find_area(params, "powierzchnia uzytkowa", "powierzchnia domu")
                    or _find_area(params, "powierzchnia", exclude="dzialk"))
            plot = _find_area(params, "dzialk")
        rooms = None
        for k, v in params.items():
            if "pokoi" in norm(k) or "pokoje" in norm(k):
                n = parse_number(v)
                rooms = int(n) if n else None
        if ad.get("isBusiness") is True:
            params["ogloszeniodawca"] = "biuro"
        elif ad.get("isBusiness") is False:
            params["ogloszeniodawca"] = "prywatny"
        return Offer(
            source=self.name, source_id=str(ad.get("id")), url=url, kind=kind,
            title=ad.get("title") or "", price=parse_number(price), area_m2=area, plot_m2=plot,
            rooms=rooms, city=city, lat=lat, lon=lon, geo_precision=prec,
            description=strip_html(ad.get("description") or "")[:6000], params=params,
            portal_created=ad.get("createdTime"), complete=True,
        )

    def alive_from_page(self, url, page):
        base = super().alive_from_page(url, page)
        if base is not True:
            return base
        low = page.text.lower()
        if "to ogłoszenie nie jest już dostępne" in low or "ogłoszenie nieaktywne" in low:
            return False
        return True

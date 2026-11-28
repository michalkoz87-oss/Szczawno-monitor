"""Syntetyczne strony portali (struktura jak w prawdziwych serwisach) do testów offline."""
import json

from smonitor.http import Page


def otodom_search(kind: str, items: list) -> str:
    data = {"props": {"pageProps": {"data": {"searchAds": {"items": items, "pagination": {"totalPages": 1}}}}}}
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></html>'


def otodom_item(id_, slug, price, area, kind="dzialka", street=None, terrain=None, private=False):
    it = {"id": id_, "slug": slug, "title": f"{'Działka' if kind == 'dzialka' else 'Dom'}, {area} m², Szczawno-Zdrój",
          "estate": "TERRAIN" if kind == "dzialka" else "HOUSE", "totalPrice": {"value": price, "currency": "PLN"},
          "areaInSquareMeters": area, "terrainAreaInSquareMeters": terrain, "isPrivateOwner": private,
          "roomsNumber": "FOUR" if kind == "dom" else None, "createdAtFirst": "2026-11-20T10:00:00+01:00",
          "location": {"address": {"city": {"name": "Szczawno-Zdrój"},
                                   "street": {"name": street, "number": ""} if street else None}}}
    return it


def otodom_ad(id_, price, area, lat, lon, desc, kind="dzialka", terrain=None, year=None, status="active"):
    ch = [{"key": "price", "value": str(price), "label": "Cena"},
          {"key": "area", "value": str(area), "label": "Powierzchnia"}]
    if terrain:
        ch.append({"key": "terrain_area", "value": str(terrain), "label": "Powierzchnia działki"})
    if year:
        ch.append({"key": "build_year", "value": str(year), "label": "Rok budowy"})
    ad = {"id": id_, "title": "Ogłoszenie Otodom", "description": desc, "status": status, "advertiserType": "agency",
          "characteristics": ch, "location": {"coordinates": {"latitude": lat, "longitude": lon, "radius": 0},
                                              "address": {"city": {"name": "Szczawno-Zdrój"}, "street": {"name": "Kolonijna"}}}}
    data = {"props": {"pageProps": {"ad": ad}}}
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></html>'


def olx_search(ads: list) -> str:
    state = {"listing": {"listing": {"ads": ads, "totalPages": 1}}}
    s = json.dumps(json.dumps(state))
    return f"<html><script>window.__PRERENDERED_STATE__= {s};</script></html>"


def olx_ad(id_, title, price, area, city, lat=50.80, lon=16.25, desc="", url=None, area_label="Powierzchnia"):
    return {"id": id_, "title": title, "url": url or f"https://www.olx.pl/d/oferta/{id_}.html",
            "description": desc, "createdTime": "2026-11-25T09:00:00+01:00", "isBusiness": False,
            "price": {"regularPrice": {"value": price, "currencyCode": "PLN"}, "displayValue": f"{price} zł"},
            "params": [{"key": "m", "name": area_label, "value": f"{area} m²", "normalizedValue": str(area)},
                       {"key": "type", "name": "Rodzaj działki", "value": "budowlana"}],
            "location": {"cityName": city}, "map": {"lat": lat, "lon": lon, "radius": 2, "show_detailed": False}}


def gratka_list(links):
    return "<html>" + "".join(f'<a href="{l}">oferta</a>' for l in links) + "</html>"


def gratka_detail(title, price, area, lat, lon):
    ld = {"@context": "https://schema.org", "@type": "Product", "name": title,
          "offers": {"@type": "Offer", "price": price, "priceCurrency": "PLN"},
          "geo": {"latitude": lat, "longitude": lon}}
    return (f'<html><head><meta property="og:title" content="{title}">'
            f'<script type="application/ld+json">{json.dumps(ld)}</script></head>'
            f'<body><h1>{title}</h1><div class="description">Działka budowlana w Szczawnie-Zdroju, ul. Kolonijna. '
            f'Media: prąd i woda w drodze. Dojazd drogą asfaltową.</div>'
            f'<ul><li>Powierzchnia działki: {area} m²</li><li>Cena: {price} zł</li></ul></body></html>')


class FakeFetcher:
    engine = "fake"

    def __init__(self, pages: dict):
        self.pages = pages
        self.calls = []

    def get(self, url, allow_redirects=True):
        self.calls.append(url)
        for prefix, html in sorted(self.pages.items(), key=lambda kv: -len(kv[0])):
            if url.startswith(prefix):
                if isinstance(html, tuple):
                    return Page(html[0], url, html[1], False)
                return Page(200, url, html, False)
        return Page(404, url, "<html>Nie znaleziono</html>", False)

    def save_debug(self, name, text):
        pass

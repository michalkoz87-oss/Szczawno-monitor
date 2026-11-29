"""Portale bez stabilnego API: Gratka, Morizon, Nieruchomosci-online, Domiporta.

Lista wyników -> linki do ogłoszeń (wzorce poniżej), a dane ze strony ogłoszenia:
JSON-LD, meta OpenGraph i tekst strony. Jeśli portal zmieni wygląd, zwykle wystarczy
poprawić LINK_PATTERNS albo adresy wyszukiwania w config.toml.
"""
from __future__ import annotations

import hashlib
import os
import logging
import re
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..models import Offer
from .base import (Source, json_ld, norm, parse_area, parse_number, strip_html,
                   valid_coords, walk)

log = logging.getLogger(__name__)

PORTALS = {
    "gratka": {
        "label": "Gratka",
        "base": "https://gratka.pl",
        "links": [r"(?:https?://gratka\.pl)?/nieruchomosci/[a-z0-9\-]+/ob/\d+"],
        "page_param": "page",
    },
    "morizon": {
        "label": "Morizon",
        "base": "https://www.morizon.pl",
        "links": [r"(?:https?://www\.morizon\.pl)?/oferta/[a-z0-9\-]+-mzn\d+"],
        "page_param": "page",
    },
    "nieruchomosci_online": {
        "label": "Nieruchomosci-online",
        "base": "https://www.nieruchomosci-online.pl",
        "links": [r"https?://(?:[a-z0-9\-]+\.)?nieruchomosci-online\.pl/[a-z0-9\-]+,[^\"'\s<>/]*/\d+\.html"],
        "page_param": "p",
    },
    "domiporta": {
        "label": "Domiporta",
        "base": "https://www.domiporta.pl",
        "links": [r"(?:https?://www\.domiporta\.pl)?/nieruchomosci/[a-z0-9\-]+/\d{6,}"],
        "page_param": "PageNumber",
    },
}

PRICE_RE = re.compile(r"(\d{1,3}(?:[  \.]\d{3})+|\d{5,})(?:,\d{1,2})?\s*(?:zł|pln)", re.I)
LABEL_RE = {
    "plot": re.compile(r"(?:powierzchnia działki|pow\. działki|działka o powierzchni|wielkość działki|działka)\s*[:\-]?\s*"
                       r"(\d[\d\s\.,]*\s*(?:m²|m2|m\b|ha\b|ar\w*|a\b))", re.I),
    "area": re.compile(r"(?:powierzchnia użytkowa|pow\. użytkowa|powierzchnia domu|powierzchnia)\s*[:\-]?\s*"
                       r"(\d[\d\s\.,]*\s*(?:m²|m2|m\b|ha\b|ar\w*))", re.I),
    "rooms": re.compile(r"(?:liczba pokoi|pokoje|pokoi)\s*[:\-]?\s*(\d{1,2})\b", re.I),
    "year": re.compile(r"rok budowy\s*[:\-]?\s*(\d{4})", re.I),
    "street": re.compile(r"\bul\.\s*([A-ZŁŚŻŹĆŃÓ][\wąćęłńóśźżĄĆĘŁŃÓŚŹŻ\.\-]*(?:\s[A-ZŁŚŻŹĆŃÓ][\wąćęłńóśźż\.\-]*){0,2})"),
}
# Gratka / Morizon (Nuxt): {"center":..,"zoom":..},{"latitude":..,"longitude":..},LAT,LON,ZOOM
NUXT_CENTER_RE = re.compile(r'\{"center":\d+,"zoom":\d+\},\{"latitude":\d+,"longitude":\d+\},(5\d\.\d+),(1\d\.\d+|2[0-4]\.\d+),(\d+)')
SUMMARY_RE = re.compile(r"(?:zł|pln)\s+(\d[\d\s\.]*(?:,\d+)?)\s*m²\s+\d[\d\s\.]*(?:,\d+)?\s*zł\s*/\s*m²", re.I)
COORD_RE = re.compile(r"[\"']?(?:lat|latitude)[\"']?\s*[:=]\s*[\"']?(5[0-4]\.\d{3,})[\"']?\s*[,;]\s*"
                      r"[\"']?(?:lon|lng|longitude)[\"']?\s*[:=]\s*[\"']?(1\d\.\d{3,}|2[0-4]\.\d{3,})", re.I)


STREET_STOP = {"sprzedam", "sprzedaz", "sprzedaż", "działka", "dzialka", "dom", "szczawno", "szczawno-zdrój",
               "na", "oferta", "spokojna", "mieszkanie", "okolica", "cena", "powierzchnia"}


def clean_street(s: str) -> str | None:
    s = s.split(". ")[0].strip(" .,")
    words = []
    for w in s.split():
        if w.lower().strip(".,") in STREET_STOP:
            break
        words.append(w)
    out = " ".join(words).strip(" .,")
    return out or None


def source_id_from_url(url: str) -> str:
    m = re.search(r"mzn(\d+)", url) or re.search(r"(\d{5,})(?:\.html)?/?(?:[?#].*)?$", url)
    return m.group(1) if m else hashlib.sha1(url.encode()).hexdigest()[:12]


class GenericPortal(Source):
    needs_details = True
    strict_city = True

    def __init__(self, fetcher, cfg, name: str):
        super().__init__(fetcher, cfg)
        self.name = name
        self.spec = PORTALS[name]
        self.label = self.spec["label"]
        self.urls = cfg["adresy"].get(name, {})
        # wszystkie te portale mają nazwę miejscowości w adresie ogłoszenia – odsiewa oferty „z okolicy”
        self.town_words = [norm(w) for w in cfg["ogolne"]["filtr_miejscowosci"]]

    # ---------- lista ----------
    def search(self, kind: str) -> list[Offer]:
        base = self.urls.get(kind)
        if not base:
            return []
        out: list[Offer] = []
        for page_no in range(1, self.max_pages + 1):
            sep = "&" if "?" in base else "?"
            url = base if page_no == 1 else f"{base}{sep}{self.spec['page_param']}={page_no}"
            page = self.http.get(url)
            if page.status >= 400:
                if page_no == 1:
                    self.http.save_debug(f"{self.name}_{kind}_1.html", page.text)
                    raise RuntimeError(f"{self.label}: HTTP {page.status}")
                break
            if page_no == 1 and os.environ.get("SMONITOR_DEBUG_PAGES"):
                self.http.save_debug(f"{self.name}_{kind}_lista.html", page.text)
            links = self._links(page.text)
            new = [l for l in links if l not in {o.url for o in out}]
            if page_no == 1 and not links:
                self.http.save_debug(f"{self.name}_{kind}_1.html", page.text)
                log.warning("%s (%s): nie znaleziono linków do ogłoszeń – sprawdź dane/debug/", self.label, kind)
            for l in new:
                out.append(Offer(source=self.name, source_id=source_id_from_url(l), url=l, kind=kind))
            if not new:
                break
        return self.unique(out)

    def _links(self, html: str) -> list[str]:
        found: list[str] = []
        for pat in self.spec["links"]:
            for m in re.finditer(pat, html):
                u = urljoin(self.spec["base"], m.group(0)).split("#")[0]
                if self.town_words and not any(w in norm(u) for w in self.town_words):
                    continue
                if u not in found:
                    found.append(u)
        return found

    # ---------- szczegóły ----------
    def details(self, offer: Offer) -> Optional[Offer]:
        page = self.http.get(offer.url)
        if os.environ.get("SMONITOR_DEBUG_PAGES") and not getattr(self, "_dumped", False):
            self._dumped = True
            self.http.save_debug(f"{self.name}_{offer.kind}_szczegoly.html", page.text)
        if page.status >= 400 or self.alive_from_page(offer.url, page) is False:
            return None
        return parse_detail_html(page.text, offer)


def parse_detail_html(html: str, offer: Offer) -> Offer:
    soup = BeautifulSoup(html, "html.parser")
    ld = json_ld(soup)
    meta = {(t.get("property") or t.get("name") or t.get("itemprop") or ""): t.get("content")
            for t in soup.find_all("meta") if t.get("content")}

    title = meta.get("og:title") or ""
    if not title:
        h1 = soup.find("h1")
        title = h1.get_text(" ", strip=True) if h1 else (soup.title.get_text(strip=True) if soup.title else "")

    price = lat = lon = None
    desc = ""
    # JSON-LD samego portalu (WebSite, Organization…) pomijamy – liczy się opis ogłoszenia
    ld = [d for d in ld if str(d.get("@type", "")).lower() not in
          ("website", "onlinebusiness", "organization", "webpage", "breadcrumblist", "searchaction",
           "collectionpage", "postaladdress", "imageobject")]
    for d in ld:
        if price is None and d.get("price") not in (None, ""):
            price = parse_number(d.get("price"))
        geo = d.get("geo") if isinstance(d.get("geo"), dict) else (d if "latitude" in d else None)
        if geo and lat is None and valid_coords(geo.get("latitude"), geo.get("longitude")):
            lat, lon = float(geo["latitude"]), float(geo["longitude"])
        if not desc and isinstance(d.get("description"), str) and len(d["description"]) > 80:
            desc = d["description"]
    if price is None:
        price = parse_number(meta.get("price") or meta.get("product:price:amount") or meta.get("og:price:amount"))
    if lat is None:
        for a, b in (("place:location:latitude", "place:location:longitude"),
                     ("og:latitude", "og:longitude"), ("latitude", "longitude")):
            if valid_coords(meta.get(a), meta.get(b)):
                lat, lon = float(meta[a]), float(meta[b])
                break
    prec = "przybliżona"
    if lat is not None:
        # Nieruchomosci-online: "isInaccurateLocation":0 = pinezka ogłoszeniodawcy; Domiporta: współrzędne z 7 miejscami
        flag = re.search(r'"isInaccurateLocation"\s*:\s*"?(\d)', html)
        if flag:
            prec = "dokładna" if flag.group(1) == "0" else "przybliżona"
        elif offer.source == "domiporta":
            prec = "dokładna"
    if lat is None and (m := NUXT_CENTER_RE.search(html)):
        zoom = int(m.group(3))
        if zoom >= 15 and valid_coords(m.group(1), m.group(2)):   # niższy zoom = tylko środek miasta
            lat, lon = float(m.group(1)), float(m.group(2))
            prec = "dokładna" if zoom >= 17 else "przybliżona"
    if lat is None:
        m = COORD_RE.search(html)
        if m and valid_coords(m.group(1), m.group(2)):
            lat, lon = float(m.group(1)), float(m.group(2))

    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))

    if price is None:
        cands = [parse_number(m.group(0)) for m in PRICE_RE.finditer(text[:20000])]
        cands = [c for c in cands if c and c >= 10000]
        price = cands[0] if cands else None
    if not desc:
        box = soup.find(attrs={"class": re.compile(r"descr|opis", re.I)}) or soup.find(attrs={"id": re.compile(r"descr|opis", re.I)})
        desc = box.get_text(" ", strip=True) if box else (meta.get("og:description") or meta.get("description") or "")

    plot = area = rooms = year = None
    if (m := LABEL_RE["plot"].search(text)):
        plot = parse_area(m.group(1))
    if (m := LABEL_RE["area"].search(text)):
        area = parse_area(m.group(1))
    if area is None and (m := SUMMARY_RE.search(text)):   # „500 000 zł 993,22 m² 503,41 zł/m²”
        area = parse_area(m.group(1) + " m2")
    if offer.kind == "dzialka":
        plot = plot or area
        area = plot
    else:
        if area and plot and area == plot:
            plot = None
    if offer.kind == "dom" and (m := LABEL_RE["rooms"].search(text)):
        rooms = int(m.group(1))
    if (m := LABEL_RE["year"].search(text)):
        y = int(m.group(1))
        year = y if 1700 < y < 2100 else None
    street = None
    if (m := LABEL_RE["street"].search(title + " " + text[:3000])):
        street = clean_street(m.group(1))

    city = "Szczawno-Zdrój" if "szczawno" in norm(title + " " + text[:4000]) else None
    return Offer(
        source=offer.source, source_id=offer.source_id, url=offer.url, kind=offer.kind,
        title=title.strip(), price=price, area_m2=area, plot_m2=plot, rooms=rooms, year_built=year,
        street=street, city=city, lat=lat, lon=lon, geo_precision=prec if lat else None,
        description=strip_html(desc)[:6000], complete=True,
    )

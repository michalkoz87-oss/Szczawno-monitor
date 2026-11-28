"""Wspólne narzędzia do parsowania ogłoszeń."""
from __future__ import annotations

import html as htmllib
import json
import re
from typing import Iterable, Iterator, Optional

from bs4 import BeautifulSoup

from ..http import Fetcher, Page
from ..models import Offer

INACTIVE_MARKERS = (
    "ogłoszenie nieaktualne", "oferta nieaktualna", "ogłoszenie jest nieaktualne",
    "oferta jest nieaktualna", "ogłoszenie zostało zakończone", "ogłoszenie wygasło",
    "nie jest już dostępne", "nie jest już aktualne", "zostało usunięte", "oferta wygasła",
    "ta oferta jest już nieaktualna", "ogłoszenie zostało zdezaktywowane",
)

# Polska – rozsądne granice współrzędnych (odsiewa śmieci)
LAT_RANGE = (49.0, 55.1)
LON_RANGE = (14.0, 24.2)


def norm(s: Optional[str]) -> str:
    if not s:
        return ""
    s = s.lower()
    for a, b in zip("ąćęłńóśźż", "acelnoszz"):
        s = s.replace(a, b)
    return s


def parse_number(s) -> Optional[float]:
    """'185 000 zł' -> 185000.0 ; '1 234,5 m²' -> 1234.5"""
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    s = str(s).replace(" ", " ").replace(" ", " ")
    m = re.search(r"\d[\d\s\.]*(?:,\d+)?", s)
    if not m:
        return None
    t = m.group(0).strip()
    if "," in t:
        t = t.replace(" ", "").replace(".", "").replace(",", ".")
    else:
        # "1.234" (separator tysięcy) vs "12.5"
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", t.replace(" ", "")):
            t = t.replace(".", "")
        t = t.replace(" ", "")
    try:
        return float(t)
    except ValueError:
        return None


def area_to_m2(value: Optional[float], unit: str) -> Optional[float]:
    if value is None:
        return None
    unit = norm(unit)
    if unit.startswith("ha"):
        return value * 10000
    if unit in ("ar", "ary", "arow", "a"):
        return value * 100
    return value


def parse_area(s) -> Optional[float]:
    """'1 500 m²' -> 1500 ; '0,5 ha' -> 5000 ; '15 arów' -> 1500"""
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    s = str(s).replace(" ", " ")
    m = re.search(r"(\d[\d\s\.]*(?:,\d+)?)\s*(m²|m2|mkw|m\b|ha\b|hektar\w*|ar\w*|a\b)?", s, re.I)
    if not m:
        return None
    return area_to_m2(parse_number(m.group(1)), m.group(2) or "m2")


def strip_html(s: str) -> str:
    if not s:
        return ""
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = htmllib.unescape(s)
    s = re.sub(r"[ \t ]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def walk(obj) -> Iterator[dict]:
    """Przechodzi rekurencyjnie po wszystkich słownikach w strukturze JSON."""
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            yield cur
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)


def json_ld(soup: BeautifulSoup) -> list[dict]:
    out = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or tag.get_text() or "")
        except (json.JSONDecodeError, TypeError):
            continue
        out.extend(walk(data))
    return out


def valid_coords(lat, lon) -> bool:
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    return LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LON_RANGE[0] <= lon <= LON_RANGE[1]


def page_says_inactive(text: str) -> bool:
    low = text.lower()
    return any(m in low for m in INACTIVE_MARKERS)


class Source:
    """Bazowa klasa portalu."""
    name = "base"
    label = "Portal"
    needs_details = True   # czy nowe oferty wymagają pobrania strony szczegółów

    def __init__(self, fetcher: Fetcher, cfg: dict):
        self.http = fetcher
        self.cfg = cfg
        self.max_pages = int(cfg["ogolne"].get("max_stron", 5))

    def search(self, kind: str) -> list[Offer]:
        raise NotImplementedError

    def details(self, offer: Offer) -> Optional[Offer]:
        return None

    def is_alive(self, url: str) -> Optional[bool]:
        """True – aktywna, False – nieaktualna, None – nie wiadomo (błąd sieci)."""
        try:
            page = self.http.get(url)
        except Exception:
            return None
        return self.alive_from_page(url, page)

    def alive_from_page(self, url: str, page: Page) -> Optional[bool]:
        if page.status in (404, 410):
            return False
        if page.status >= 400:
            return None
        if page_says_inactive(page.text[:200000]):
            return False
        ids = re.findall(r"\d{5,}", url)
        if page.redirected and ids and ids[-1] not in page.url:
            return False   # przekierowanie na listę wyników = ogłoszenie usunięte
        return True

    @staticmethod
    def unique(offers: Iterable[Offer]) -> list[Offer]:
        seen, out = set(), []
        for o in offers:
            if o.key not in seen:
                seen.add(o.key)
                out.append(o)
        return out

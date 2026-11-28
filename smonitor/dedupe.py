"""Łączenie tej samej nieruchomości wystawionej na kilku portalach (lub kilka razy)."""
from __future__ import annotations

import math

from .sources.base import norm


def haversine_m(a_lat, a_lon, b_lat, b_lon) -> float:
    r = 6371000
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _close(a, b, tol) -> bool:
    return bool(a and b) and abs(a - b) <= tol * max(a, b)


def _size(r):
    return (r["plot_m2"] or r["area_m2"]) if r["kind"] == "dzialka" else r["area_m2"]


def match_score(a, b) -> float | None:
    """Podobieństwo dwóch ogłoszeń z RÓŻNYCH portali (mniej = bliżej); None = to nie ta sama nieruchomość.

    Ogłoszenia z tego samego portalu nigdy nie są łączone: przy parcelacji (np. kilka działek
    po 992 m² za 185 000 zł) to zwykle osobne działki, a nie duplikaty.
    """
    if a["kind"] != b["kind"] or a["source"] == b["source"]:
        return None
    sa, sb = _size(a), _size(b)
    if not _close(sa, sb, 0.01):
        return None
    if not _close(a["price"], b["price"], 0.05):
        return None
    score = abs(sa - sb) / max(sa, sb) + abs(a["price"] - b["price"]) / max(a["price"], b["price"])
    precise = ("dokładna", "przybliżona", "ulica")
    if a["lat"] and b["lat"] and a["geo_precision"] in precise and b["geo_precision"] in precise:
        dist = haversine_m(a["lat"], a["lon"], b["lat"], b["lon"])
        limit = 250 if "dokładna" in (a["geo_precision"], b["geo_precision"]) else 900
        return score + dist / 10000 if dist <= limit else None
    if a["street"] and b["street"]:
        return score + 0.05 if norm(a["street"]).split()[0] == norm(b["street"]).split()[0] else None
    return score + 0.1   # ta sama cena i powierzchnia, brak sprzecznej lokalizacji


def group(rows) -> dict[str, str]:
    """Zwraca key -> group_id (najstarsza oferta w grupie). W grupie najwyżej jedno ogłoszenie z portalu."""
    rows = list(rows)
    parent = {r["key"]: r["key"] for r in rows}
    sources = {r["key"]: {r["source"]} for r in rows}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    pairs = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            s = match_score(a, b)
            if s is not None:
                pairs.append((s, a["key"], b["key"]))
    for _, ka, kb in sorted(pairs):
        ra, rb = find(ka), find(kb)
        if ra != rb and not (sources[ra] & sources[rb]):
            parent[rb] = ra
            sources[ra] |= sources[rb]
    by_root: dict[str, list] = {}
    for r in rows:
        by_root.setdefault(find(r["key"]), []).append(r)
    out = {}
    for members in by_root.values():
        gid = min(members, key=lambda r: (r["first_seen"], r["key"]))["key"]
        for m in members:
            out[m["key"]] = gid
    return out

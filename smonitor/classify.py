"""Klasyfikacja parametrów ofert: przeznaczenie, media, stan, wielkość, ocena ceny."""
from __future__ import annotations

import json
import re
from statistics import median
from typing import Iterable

from .sources.base import norm

PLOT_PURPOSE = [
    ("budowlana", r"budowlan|pod zabudowe (mieszkaniow|jednorodzinn)|zabudowa jednorodzinna|\bmn\b"),
    ("rolna", r"\brolna\b|rolniczy|grunt orny|\bkl\.? ?(i{1,3}|iv|v|vi)\b"),
    ("leśna", r"(?<!ul\. )(?<!ulica )\blesna\b|grunt\w* lesn|dzialk\w* lesn"),
    ("rekreacyjna", r"dzialk\w* rekreacyjn|rekreacyjno-|letniskow|ogrod\w* dzialkow|pod rekreacj"),
    ("usługowa / inwestycyjna", r"uslugow|inwestycyjn|komercyjn|przemyslow|pod uslugi"),
    ("siedliskowa", r"siedlisk"),
]
PLANNING = [("MPZP", r"\bmpzp\b|miejscow\w* plan\w* zagospodarowania"),
            ("warunki zabudowy", r"warunki zabudowy|\bwz\b|decyzja o warunkach")]
MEDIA = [("prąd", r"prad|energi\w* elektryczn|przylacz\w* energ"),
         ("woda", r"\bwod[ay]\b|wodociag"),
         ("kanalizacja", r"kanalizac"),
         ("gaz", r"\bgaz\b|gazow")]
HOUSE_STATE = [("do remontu", r"do remontu|do odswiezenia|wymaga remontu|do kapitalnego"),
               ("stan surowy", r"stan surowy|surowy (otwarty|zamkniety)"),
               ("stan deweloperski", r"stan deweloperski|do wykonczenia"),
               ("do zamieszkania", r"do zamieszkania|wykonczony|po remoncie|gotowy do wprowadzenia")]
HOUSE_TYPE = [("wolnostojący", r"wolnostojac"), ("bliźniak", r"blizniak|blizniacz"),
              ("szeregowiec", r"szeregow"), ("kamienica / willa", r"kamienic|willa|willi\b|przedwojen")]
OTHER = [("syndyk / komornik", r"syndyk|komornik|licytacj\w* komornicz"),
         ("przetarg", r"przetarg"),
         ("widok", r"widok|panoram"),
         ("asfaltowy dojazd", r"dojazd\w* asfalt|droga asfalt|asfaltow\w* (droga|dojazd)"),
         ("blisko parku", r"park zdrojow|blisko parku|przy parku"),
         ("do negocjacji", r"do negocjacji|negocjacj")]


def _neg(text: str, start: int) -> bool:
    """Czy wzmianka jest zanegowana ("brak prądu", "bez kanalizacji")."""
    before = text[max(0, start - 18):start]
    return bool(re.search(r"\b(brak|bez|nie ma|brak jest)\b[\w\s,]*$", before))


def _hits(text: str, rules, negation=False) -> list[str]:
    out = []
    for label, pat in rules:
        for m in re.finditer(pat, text):
            if negation and _neg(text, m.start()):
                continue
            out.append(label)
            break
    return out


def size_class(m2) -> str | None:
    if not m2:
        return None
    if m2 < 800:
        return "do 8 a"
    if m2 < 1500:
        return "8–15 a"
    if m2 < 3000:
        return "15–30 a"
    if m2 < 10000:
        return "30 a – 1 ha"
    return "ponad 1 ha"


def price_per_m2(row) -> float | None:
    price = row["price"]
    base = row["plot_m2"] or row["area_m2"] if row["kind"] == "dzialka" else row["area_m2"]
    if price and base and base > 0:
        return price / base
    return None


def classify(row, history: list[tuple[str, float]], medians: dict) -> tuple[list[str], dict]:
    params = json.loads(row["params"] or "{}")
    text = norm(" ".join([row["title"] or "", row["description"] or "",
                          " ".join(f"{k} {v}" for k, v in params.items())]))
    tags: list[str] = []
    metrics: dict = {}
    if row["kind"] == "dzialka":
        purpose = _hits(text, PLOT_PURPOSE)
        tags += purpose[:2]
        tags += _hits(text, PLANNING)
        media = _hits(text, MEDIA, negation=True)
        metrics["media"] = media
        tags += [f"media: {', '.join(media)}"] if media else []
        sc = size_class(row["plot_m2"] or row["area_m2"])
    else:
        tags += _hits(text, HOUSE_TYPE)[:1]
        tags += _hits(text, HOUSE_STATE)[:1]
        if row["year_built"]:
            metrics["rok"] = row["year_built"]
        sc = None
        if row["plot_m2"]:
            metrics["dzialka_kl"] = size_class(row["plot_m2"])
    if sc:
        metrics["wielkosc"] = sc
    tags += _hits(text, OTHER, negation=True)
    adv = params.get("ogloszeniodawca")
    if adv:
        tags.append("prywatnie" if adv == "prywatny" else "biuro")

    ppm2 = price_per_m2(row)
    if ppm2:
        metrics["zl_m2"] = round(ppm2, 1)
        med = medians.get(bucket(row))
        if med:
            ratio = ppm2 / med
            metrics["vs_mediana"] = round(ratio, 2)
            if ratio <= 0.8:
                tags.append("okazja cenowa")
            elif ratio >= 1.3:
                tags.append("powyżej mediany")
    if len(history) >= 2:
        first, last = history[0][1], history[-1][1]
        if last < first:
            metrics["obnizka"] = round(first - last)
            tags.append("obniżka ceny")
        elif last > first:
            metrics["podwyzka"] = round(last - first)
    # bez duplikatów, z zachowaniem kolejności
    seen, uniq = set(), []
    for t in tags:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    return uniq, metrics


def bucket(row) -> tuple:
    """Grupa porównawcza: duże działki są naturalnie tańsze za m², więc porównujemy w klasach wielkości."""
    if row["kind"] != "dzialka":
        return ("dom",)
    s = row["plot_m2"] or row["area_m2"] or 0
    return ("dzialka", "do 30 a" if s < 3000 else "30 a – 1 ha" if s < 10000 else "ponad 1 ha")


def medians_by_kind(rows: Iterable) -> dict:
    vals: dict[tuple, list[float]] = {}
    for r in rows:
        p = price_per_m2(r)
        if p:
            vals.setdefault(bucket(r), []).append(p)
    return {k: median(v) for k, v in vals.items() if len(v) >= 3}

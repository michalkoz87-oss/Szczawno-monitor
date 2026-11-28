from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

KINDS = ("dzialka", "dom")
KIND_LABEL = {"dzialka": "Działka", "dom": "Dom"}


@dataclass
class Offer:
    source: str                 # np. "otodom"
    source_id: str              # identyfikator ogłoszenia w portalu
    url: str
    kind: str                   # "dzialka" | "dom"
    title: str = ""
    price: Optional[float] = None
    area_m2: Optional[float] = None     # dom: pow. użytkowa; działka: pow. działki
    plot_m2: Optional[float] = None     # pow. działki (dla domu i działki)
    rooms: Optional[int] = None
    year_built: Optional[int] = None
    street: Optional[str] = None
    city: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    geo_precision: Optional[str] = None  # dokładna | przybliżona | ulica | miasto
    description: str = ""
    params: dict = field(default_factory=dict)
    portal_created: Optional[str] = None
    complete: bool = False      # czy dane pochodzą ze strony szczegółów / pełnej listy

    @property
    def key(self) -> str:
        return f"{self.source}:{self.source_id}"

    def merge(self, other: "Offer") -> "Offer":
        """Uzupełnia puste pola danymi z `other` (np. ze strony szczegółów)."""
        d = asdict(self)
        for k, v in asdict(other).items():
            if k in ("source", "source_id", "url", "kind"):
                continue
            if k == "params":
                d["params"] = {**self.params, **(v or {})}
            elif v is False or v in (None, "", {}):
                continue
            else:
                d[k] = v   # dane ze strony szczegółów są ważniejsze niż z listy
        if not d.get("plot_m2") and d["kind"] == "dzialka":
            d["plot_m2"] = d.get("area_m2")
        return Offer(**d)

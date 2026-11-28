"""Generowanie pliku mapa.html (Leaflet + OpenStreetMap, wszystkie dane w jednym pliku)."""
from __future__ import annotations

import json
from pathlib import Path

from .db import now_iso

HERE = Path(__file__).parent
LABELS = {"otodom": "Otodom", "olx": "OLX", "gratka": "Gratka", "morizon": "Morizon",
          "nieruchomosci_online": "Nieruchomosci-online", "domiporta": "Domiporta"}
PREC_RANK = {"dokładna": 0, "przybliżona": 1, "ulica": 2, "miasto": 3, None: 4}


def build_items(db) -> list[dict]:
    rows = db.all()
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(r["group_id"] or r["key"], []).append(r)
    items = []
    for gid, members in groups.items():
        active = [m for m in members if m["status"] == "active"]
        pool = active or members
        rep = min(pool, key=lambda m: (PREC_RANK.get(m["geo_precision"], 4), -len(m["description"] or "")))
        geo_src = min(members, key=lambda m: PREC_RANK.get(m["geo_precision"], 4))
        metrics = json.loads(rep["metrics"] or "{}")
        tags = json.loads(rep["tags"] or "[]")
        hist = db.history(rep["key"])
        items.append({
            "id": gid, "kind": rep["kind"], "status": "active" if active else "inactive",
            "title": rep["title"] or "", "price": rep["price"], "area": rep["area_m2"], "plot": rep["plot_m2"],
            "rooms": rep["rooms"], "year": rep["year_built"], "street": rep["street"],
            "lat": geo_src["lat"], "lon": geo_src["lon"], "prec": geo_src["geo_precision"] or "miasto",
            "first": min(m["first_seen"] for m in members), "last": max(m["last_seen"] for m in members),
            "removed": None if active else max((m["removed_at"] or "") for m in members) or None,
            "tags": tags, "zlm2": metrics.get("zl_m2"), "vs": metrics.get("vs_mediana"),
            "drop": metrics.get("obnizka"), "size": metrics.get("wielkosc") or metrics.get("dzialka_kl"),
            "links": [{"p": LABELS.get(m["source"], m["source"]), "u": m["url"], "s": m["status"]} for m in members],
            "hist": [[t[:10], p] for t, p in hist],
            "desc": (rep["description"] or "")[:700],
        })
    items.sort(key=lambda i: i["first"], reverse=True)
    return items


def write_map(db, cfg, out: Path) -> Path:
    data = {
        "generated": now_iso(),
        "town": cfg["ogolne"]["miejscowosc"],
        "center": cfg["ogolne"]["srodek_mapy"],
        "items": build_items(db),
    }
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    tpl = (HERE / "templates" / "mapa.html").read_text(encoding="utf-8")
    town = cfg["ogolne"]["miejscowosc"].replace("<", "").replace("&", "")
    html = (tpl.replace("__TOWN__", town)
               .replace("/*__LEAFLET_CSS__*/", (HERE / "static" / "leaflet.css").read_text(encoding="utf-8"))
               .replace("/*__LEAFLET_JS__*/", (HERE / "static" / "leaflet.js").read_text(encoding="utf-8"))
               .replace("__DATA__", payload))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out

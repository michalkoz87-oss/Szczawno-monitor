"""Jeden przebieg monitoringu: szukanie → weryfikacja → klasyfikacja → mapa → powiadomienia."""
from __future__ import annotations

import logging
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import classify, dedupe, geo, mapgen
from .db import DB, now_iso
from .http import Fetcher
from .models import Offer
from .notify import Notifier, describe, passes_filters, zl
from .sources import build_sources
from .sources.base import norm

log = logging.getLogger(__name__)


def _stale(ts: str | None, days: float) -> bool:
    if not ts:
        return True
    try:
        return datetime.fromisoformat(ts) < datetime.now(timezone.utc) - timedelta(days=days)
    except ValueError:
        return True


def city_ok(o: Offer, cfg) -> bool:
    """None = nie wiadomo jeszcze (brak danych), True/False = pasuje / nie pasuje."""
    words = [norm(w) for w in cfg["ogolne"]["filtr_miejscowosci"]]
    if o.lat is not None and o.lon is not None:
        c = cfg["ogolne"]["srodek_mapy"]
        if dedupe.haversine_m(o.lat, o.lon, c[0], c[1]) > float(cfg["ogolne"].get("promien_km", 3.5)) * 1000:
            return False
    if o.city:
        return any(w in norm(o.city) for w in words)
    return None  # type: ignore[return-value]


def run(cfg: dict, notify: bool = True, dry_run: bool = False, fetcher: Fetcher | None = None,
        sources=None) -> dict:
    data_dir: Path = cfg["_data_dir"]
    db = DB(data_dir / "oferty.sqlite")
    fetcher = fetcher or Fetcher(delay=cfg["ogolne"]["opoznienie_s"], debug_dir=data_dir / "debug")
    sources = sources if sources is not None else build_sources(fetcher, cfg)
    by_name = {s.name: s for s in sources}
    ts = now_iso()
    baseline = db.count() == 0
    budget = int(cfg["ogolne"]["max_szczegolow_na_przebieg"])
    refresh_days = float(cfg["ogolne"]["odswiez_szczegoly_dni"])
    events: list[tuple[str, str, float | None]] = []   # (typ, key, stara_cena)
    seen: dict[str, set] = {}
    healthy: set[str] = set()
    stats = {"zrodla": {}, "nowe": 0, "zmiany_cen": 0, "znikniete": 0, "powrot": 0}

    for src in sources:
        seen[src.name] = set()
        src_ok = True
        for kind in cfg["ogolne"]["rodzaje"]:
            found = 0
            try:
                stubs = src.search(kind)
            except Exception as e:
                log.error("%s / %s: %s", src.label, kind, e)
                db.log_run(ts, src.name, kind, 0, False, str(e)[:500])
                src_ok = False
                continue
            for st in stubs:
                if city_ok(st, cfg) is False:
                    continue
                existing = db.get(st.key)
                need = src.needs_details and (existing is None or _stale(existing["details_at"], refresh_days))
                got_details = False
                if need and budget > 0:
                    budget -= 1
                    try:
                        det = src.details(st)
                    except Exception as e:
                        log.warning("%s: szczegóły %s – %s", src.label, st.url, e)
                        det = None
                    if det is not None:
                        st = st.merge(det)
                        got_details = True
                    elif existing is None:
                        continue   # nowe ogłoszenie, którego nie da się otworzyć – pomijamy
                if city_ok(st, cfg) is False:
                    continue
                if getattr(src, "strict_city", False) and got_details and not st.city:
                    continue       # strona ogłoszenia nie wspomina Szczawna – oferta z okolic
                if existing is None and src.needs_details and not got_details:
                    continue       # zabrakło limitu szczegółów – dokończymy w następnym przebiegu
                seen[src.name].add(st.key)
                found += 1
                ev, old = db.upsert(st, ts, with_details=got_details or not src.needs_details)
                if ev == "new":
                    events.append(("new", st.key, None))
                elif ev == "price":
                    events.append(("price", st.key, old))
                elif ev == "back":
                    events.append(("back", st.key, None))
            db.log_run(ts, src.name, kind, found, True)
            stats["zrodla"][f"{src.label} / {kind}"] = found
            log.info("%s / %s: %d ofert", src.label, kind, found)
        if src_ok:
            healthy.add(src.name)
        db.commit()

    # --- weryfikacja aktualności ofert, które zniknęły z wyników ---
    for row in db.all("active"):
        name = row["source"]
        if name not in healthy or row["key"] in seen.get(name, set()) or row["kind"] not in cfg["ogolne"]["rodzaje"]:
            continue
        missed = db.mark_missed(row["key"])
        if missed < 2:
            continue
        alive = by_name[name].is_alive(row["url"])
        if alive is None:
            continue
        db.mark_checked(row["key"], ts, alive)
        if not alive:
            events.append(("gone", row["key"], None))
    db.commit()

    # --- lokalizacja, duplikaty, klasyfikacja ---
    geo.geocode_missing(db, cfg)
    mark_centroids(db, cfg)
    active = db.all("active")
    groups = dedupe.group(active)
    reps = {}
    for r in active:
        reps.setdefault(groups[r["key"]], r)
    medians = classify.medians_by_kind(reps.values())
    for r in db.all():
        tags, metrics = classify.classify(r, db.history(r["key"]), medians)
        db.set_derived(r["key"], tags, metrics, groups.get(r["key"], r["key"]))
    db.commit()

    # --- mapa ---
    out_html = data_dir / "mapa.html"
    mapgen.write_map(db, cfg, out_html)
    copy_to = cfg["ogolne"].get("kopiuj_mape_do")
    if copy_to:
        try:
            Path(copy_to).mkdir(parents=True, exist_ok=True)
            shutil.copy2(out_html, Path(copy_to) / "mapa.html")
        except OSError as e:
            log.error("Nie udało się skopiować mapy do %s: %s", copy_to, e)

    # --- powiadomienia ---
    notifier = Notifier(cfg, dry_run=dry_run)
    stats.update(_notify(db, cfg, events, notifier, baseline, notify))
    stats["mapa"] = str(out_html)
    stats["bazowy"] = baseline
    db.close()
    return stats


def mark_centroids(db, cfg=None, min_count: int = 3):
    """Te same współrzędne u wielu różnych ofert albo znany „środek miasta” = nie dokładne położenie."""
    centers = (cfg or {}).get("ogolne", {}).get("punkty_centrum", [])
    # liczymy RÓŻNE nieruchomości (różne ceny) w punkcie – ta sama oferta na 4 portalach to nie „środek miasta”
    props: dict[tuple, set] = {}
    rows = [r for r in db.all("active") if r["lat"] is not None]
    for r in rows:
        k = (round(r["lat"], 5), round(r["lon"], 5))
        props.setdefault(k, set()).add((r["kind"], round((r["price"] or 0) / 1000)))
    for r in rows:
        near_center = any(dedupe.haversine_m(r["lat"], r["lon"], c[0], c[1]) < 60 for c in centers)
        if (len(props[(round(r["lat"], 5), round(r["lon"], 5))]) >= min_count or near_center) and r["geo_precision"] == "dokładna":
            db.set_geo(r["key"], r["lat"], r["lon"], "przybliżona")
    db.commit()


def _notify(db, cfg, events, notifier: Notifier, baseline: bool, enabled: bool) -> dict:
    pc = cfg["powiadomienia"]
    map_url = cfg["ogolne"].get("adres_mapy") or None
    rows = {k: db.get(k) for _, k, _ in events}
    new, price, gone, back = [], [], [], []
    for typ, key, old in events:
        r = rows[key]
        if typ == "new":
            # duplikat oferty znanej już z innego portalu – bez powiadomienia
            if r["group_id"] and r["group_id"] != key and db.get(r["group_id"]) and \
                    db.get(r["group_id"])["first_seen"] < r["first_seen"]:
                continue
            new.append(r)
        elif typ == "price":
            price.append((r, old))
        elif typ == "gone":
            gone.append(r)
        elif typ == "back":
            back.append(r)
    stats = {"nowe": len(new), "zmiany_cen": len(price), "znikniete": len(gone), "powrot": len(back)}
    if not enabled or not (notifier.configured or notifier.dry):
        return stats

    if baseline:
        groups = {}
        for r in new:
            groups.setdefault(r["group_id"] or r["key"], r["kind"])
        dz = sum(1 for k in groups.values() if k == "dzialka")
        dm = sum(1 for k in groups.values() if k == "dom")
        notifier.send("Monitoring Szczawna-Zdroju działa",
                      f"Na start: {dz} działek i {dm} domów. Od teraz dostaniesz powiadomienie o każdej nowej ofercie.",
                      url=map_url, tags=["white_check_mark"])
        return stats

    limit = int(pc.get("max_pojedynczych", 5))
    if pc.get("nowe", True):
        new = [r for r in new if passes_filters(r, cfg)]
        for r in new[:limit]:
            title, body = describe(r)
            notifier.send("Nowa: " + title, body, url=r["url"],
                          tags=["house" if r["kind"] == "dom" else "round_pushpin"], priority=4)
        if len(new) > limit:
            notifier.send(f"…i {len(new) - limit} kolejnych nowych ofert",
                          "Zobacz wszystkie na mapie.", url=map_url, tags=["world_map"])
    if pc.get("zmiany_cen", True):
        for r, old in price[:limit]:
            if not passes_filters(r, cfg) and not (old and passes_filters({**dict(r), "price": old}, cfg)):
                continue
            title, body = describe(r)
            diff = (r["price"] or 0) - (old or 0)
            arrow = "Obniżka" if diff < 0 else "Podwyżka"
            notifier.send(f"{arrow} {zl(abs(diff))}: {title}", f"Było {zl(old)}\n{body}", url=r["url"],
                          tags=["chart_with_downwards_trend" if diff < 0 else "chart_with_upwards_trend"])
    if pc.get("znikniete", False) and gone:
        lines = [describe(r)[0] for r in gone[:10]]
        notifier.send(f"Nieaktualne oferty: {len(gone)}", "\n".join(lines), url=map_url, tags=["wastebasket"],
                      priority=2)
    return stats

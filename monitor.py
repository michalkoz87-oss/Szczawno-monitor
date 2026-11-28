#!/usr/bin/env python3
"""Monitor ofert działek i domów w Szczawnie-Zdroju.

  python monitor.py                 # pełny przebieg (to samo co: run)
  python monitor.py run --bez-powiadomien
  python monitor.py test-zrodel     # sprawdza każdy portal i pokazuje, ile ofert znalazł
  python monitor.py test-powiadomien
  python monitor.py mapa            # tylko odświeża plik mapa.html
  python monitor.py lista [--nowe]  # oferty w terminalu
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path

from smonitor import config as cfgmod
from smonitor import mapgen, pipeline
from smonitor.db import DB
from smonitor.http import Fetcher
from smonitor.notify import Notifier, describe
from smonitor.sources import build_sources

ROOT = Path(__file__).resolve().parent


def setup_logging(data_dir: Path, verbose: bool):
    data_dir.mkdir(parents=True, exist_ok=True)
    fmt = "%(asctime)s %(levelname)-7s %(message)s"
    handlers: list[logging.Handler] = [logging.FileHandler(data_dir / "monitor.log", encoding="utf-8")]
    if sys.stdout:   # pythonw.exe (Harmonogram zadań Windows) nie ma konsoli
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, format=fmt, handlers=handlers)
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def cmd_run(cfg, args):
    stats = pipeline.run(cfg, notify=not args.bez_powiadomien, dry_run=args.na_sucho)
    print(f"\nNowe: {stats['nowe']} · zmiany cen: {stats['zmiany_cen']} · nieaktualne: {stats['znikniete']}"
          f" · wróciły: {stats['powrot']}")
    for k, v in stats["zrodla"].items():
        print(f"  {k}: {v}")
    print(f"Mapa: {stats['mapa']}")
    if args.otworz:
        webbrowser.open(Path(stats["mapa"]).as_uri())


def cmd_test_sources(cfg, args):
    fetcher = Fetcher(delay=(1.0, 2.0), debug_dir=cfg["_data_dir"] / "debug")
    print(f"Silnik HTTP: {fetcher.engine}\n")
    ok_all = True
    for src in build_sources(fetcher, cfg):
        for kind in cfg["ogolne"]["rodzaje"]:
            try:
                offers = src.search(kind)
            except Exception as e:
                print(f"✗ {src.label:22} {kind:8} BŁĄD: {e}")
                ok_all = False
                continue
            sample = offers[0] if offers else None
            detail = ""
            if sample and src.needs_details:
                try:
                    det = src.details(sample)
                    if det:
                        sample = sample.merge(det)
                        detail = " + szczegóły OK"
                    else:
                        detail = " + szczegóły: BRAK"
                except Exception as e:
                    detail = f" + szczegóły BŁĄD: {e}"
            mark = "✓" if offers else "?"
            print(f"{mark} {src.label:22} {kind:8} {len(offers):3} ofert{detail}")
            if sample:
                print(f"    np. {sample.title[:60]!r} | cena={sample.price} | pow={sample.area_m2} | "
                      f"działka={sample.plot_m2} | miasto={sample.city} | geo={sample.lat},{sample.lon} ({sample.geo_precision})")
                print(f"    {sample.url}")
    print("\nStrony, których nie udało się odczytać, zapisano w dane/debug/." if not ok_all else "")


def cmd_test_notify(cfg, args):
    n = Notifier(cfg)
    if not n.configured:
        print("Brak konfiguracji powiadomień – uzupełnij [powiadomienia] ntfy_temat w config.toml")
        return 1
    n.send("Test: monitor ofert Szczawno-Zdrój", "Jeśli to widzisz, powiadomienia działają.",
           url="https://www.otodom.pl", tags=["white_check_mark"])
    print("Wysłano powiadomienie testowe.")


def cmd_map(cfg, args):
    db = DB(cfg["_data_dir"] / "oferty.sqlite")
    out = mapgen.write_map(db, cfg, cfg["_data_dir"] / "mapa.html")
    db.close()
    print(f"Mapa: {out}")
    if args.otworz:
        webbrowser.open(out.as_uri())


def cmd_list(cfg, args):
    db = DB(cfg["_data_dir"] / "oferty.sqlite")
    rows = db.all("active")
    if args.nowe:
        since = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
        rows = [r for r in rows if r["first_seen"] >= since]
    shown = set()
    for r in rows:
        if r["group_id"] in shown:
            continue
        shown.add(r["group_id"])
        title, body = describe(r)
        print(f"• {title}  [{r['source']}]  od {r['first_seen'][:10]}\n  {body.splitlines()[0] if body else ''}\n  {r['url']}")
    print(f"\nRazem: {len(shown)} (bez duplikatów)")
    db.close()


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):   # polskie znaki w konsoli Windows
        if stream and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    p = argparse.ArgumentParser(description="Monitor ofert działek i domów – Szczawno-Zdrój")
    p.add_argument("--config", default=str(ROOT / "config.toml"))
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="pełny przebieg")
    r.add_argument("--bez-powiadomien", action="store_true")
    r.add_argument("--na-sucho", action="store_true", help="powiadomienia tylko w terminalu")
    r.add_argument("--otworz", action="store_true", help="otwórz mapę po zakończeniu")
    sub.add_parser("test-zrodel", help="sprawdź portale")
    sub.add_parser("test-powiadomien", help="wyślij powiadomienie testowe")
    m = sub.add_parser("mapa", help="odśwież mapa.html")
    m.add_argument("--otworz", action="store_true")
    l = sub.add_parser("lista", help="pokaż oferty")
    l.add_argument("--nowe", action="store_true")
    args = p.parse_args(argv)
    if args.cmd is None:
        args = p.parse_args(["--config", args.config, *(["-v"] if args.verbose else []), "run"])

    cfg = cfgmod.load(args.config)
    if not Path(args.config).exists():
        print(f"Uwaga: brak {args.config} – używam ustawień domyślnych (skopiuj config.example.toml).")
    setup_logging(cfg["_data_dir"], args.verbose)
    return {"run": cmd_run, "test-zrodel": cmd_test_sources, "test-powiadomien": cmd_test_notify,
            "mapa": cmd_map, "lista": cmd_list}[args.cmd](cfg, args) or 0


if __name__ == "__main__":
    sys.exit(main())

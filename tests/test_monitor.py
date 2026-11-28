import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from fake_pages import (FakeFetcher, gratka_detail, gratka_list, olx_ad, olx_search, otodom_ad,  # noqa: E402
                        otodom_item, otodom_search)
from smonitor import config as cfgmod  # noqa: E402
from smonitor import pipeline  # noqa: E402
from smonitor.db import DB  # noqa: E402
from smonitor.sources import build_sources  # noqa: E402
from smonitor.sources.base import parse_area, parse_number  # noqa: E402

OTO_D = "https://www.otodom.pl/pl/wyniki/sprzedaz/dzialka/"
OTO_H = "https://www.otodom.pl/pl/wyniki/sprzedaz/dom/"
OLX_D = "https://www.olx.pl/nieruchomosci/dzialki/"
OLX_H = "https://www.olx.pl/nieruchomosci/domy/"
GR_D = "https://gratka.pl/nieruchomosci/dzialki-grunty/szczawno-zdroj"
GR_LINK = "https://gratka.pl/nieruchomosci/dzialka-szczawno-zdroj-kolonijna/ob/41234567"


def pages(price_992=185000, include_993=True, olx_andersa=True):
    items = [otodom_item(4001, "dzialka-992-m-szczawno-zdroj-ID4DPps", price_992, 992),
             otodom_item(4003, "wyjatkowa-dzialka-ID4xZg9", 6490000, 131985)]
    if include_993:
        items.insert(1, otodom_item(4002, "dzialka-993-m-szczawno-zdroj-ID4DsTg", 185000, 993))
    houses = [otodom_item(5001, "dom-160-m-szczawno-ID5", 1150000, 160, kind="dom", terrain=900, street="Wojska Polskiego")]
    olx_ads = [olx_ad(901, "Słoneczna Działka Szczawno Zdrój", 299000, 1500, "Szczawno-Zdrój",
                      desc="Działka budowlana z MPZP, prąd, woda, brak kanalizacji. Piękny widok."),
               olx_ad(903, "Syndyk sprzeda działkę", 96000, 1734, "Szczawno-Zdrój", desc="Syndyk masy upadłości"),
               olx_ad(904, "Działka Wałbrzych Poniatów", 141000, 822, "Wałbrzych"),
               olx_ad(905, "Z Otodom", 185000, 992, "Szczawno-Zdrój", url="https://www.otodom.pl/pl/oferta/x-ID1")]
    if olx_andersa:
        olx_ads.insert(1, olx_ad(902, "Działka Bud. 9,5Ar | Andersa", 159000, 958, "Szczawno-Zdrój",
                                 desc="Działka budowlana przy ul. Andersa, media w drodze"))
    return {
        OTO_D: otodom_search("dzialka", items),
        OTO_H: otodom_search("dom", houses),
        "https://www.otodom.pl/pl/oferta/dzialka-992": otodom_ad(4001, price_992, 992, 50.8061, 16.2489,
                                                                  "Działka budowlana, MPZP MN, prąd i woda, brak gazu."),
        "https://www.otodom.pl/pl/oferta/dzialka-993": otodom_ad(4002, 185000, 993, 50.8063, 16.2493, "Druga działka."),
        "https://www.otodom.pl/pl/oferta/wyjatkowa": otodom_ad(4003, 6490000, 131985, 50.7990, 16.2700,
                                                              "Teren inwestycyjny pod zabudowę mieszkaniową"),
        "https://www.otodom.pl/pl/oferta/dom-160": otodom_ad(5001, 1150000, 160, 50.8010, 16.2580,
                                                            "Dom wolnostojący do remontu", kind="dom", terrain=900, year=1936),
        OLX_D: olx_search(olx_ads),
        OLX_H: olx_search([]),
        GR_D: gratka_list([GR_LINK]),
        GR_LINK: gratka_detail("Działka 992 m² Szczawno-Zdrój", price_992, 992, 50.8060, 16.2490),
        "https://gratka.pl/nieruchomosci/domy/": gratka_list([]),
        "https://www.morizon.pl": (500, "błąd serwera"),
    }


def make_cfg(tmp_path):
    cfg = cfgmod.load(None)
    cfg["_data_dir"] = tmp_path
    cfg["geokodowanie"]["wlaczone"] = False
    cfg["ogolne"]["max_stron"] = 1
    cfg["zrodla"]["nieruchomosci_online"] = False
    cfg["zrodla"]["domiporta"] = False
    return cfg


def test_number_parsing():
    assert parse_number("185 000 zł") == 185000
    assert parse_number("1 234,5 m²") == 1234.5
    assert parse_number("1.234.000") == 1234000
    assert parse_area("0,5 ha") == 5000
    assert parse_area("15 arów") == 1500
    assert parse_area("958 m²") == 958


def test_full_cycle(tmp_path, capsys):
    cfg = make_cfg(tmp_path)

    # --- przebieg 1: stan bazowy ---
    f = FakeFetcher(pages())
    s1 = pipeline.run(cfg, dry_run=True, fetcher=f, sources=build_sources(f, cfg))
    assert s1["bazowy"] is True
    out = capsys.readouterr().out
    assert "Monitoring Szczawna-Zdroju działa" in out

    db = DB(tmp_path / "oferty.sqlite")
    keys = {r["key"] for r in db.all()}
    assert "olx:904" not in keys, "oferta z Wałbrzycha powinna być odfiltrowana"
    assert "olx:905" not in keys, "ogłoszenie OLX prowadzące do Otodom pomijamy"
    assert {"otodom:4001", "otodom:4002", "otodom:4003", "otodom:5001", "olx:901", "olx:902", "olx:903",
            f"gratka:41234567"} <= keys

    a = db.get("otodom:4001")
    assert a["lat"] == 50.8061 and a["geo_precision"] == "dokładna"
    tags = json.loads(a["tags"])
    assert "budowlana" in tags and "MPZP" in tags
    assert any(t.startswith("media:") and "prąd" in t and "gaz" not in t for t in tags), tags

    # gratka = ta sama działka co otodom:4001 -> jedna grupa
    assert db.get("gratka:41234567")["group_id"] == db.get("otodom:4001")["group_id"]
    assert db.get("otodom:4002")["group_id"] != db.get("otodom:4001")["group_id"]

    sl = json.loads(db.get("olx:901")["tags"])
    assert "MPZP" in sl and "widok" in sl and not any("kanalizacja" in t for t in sl), sl
    assert "syndyk / komornik" in json.loads(db.get("olx:903")["tags"])
    house = db.get("otodom:5001")
    assert house["plot_m2"] == 900 and house["year_built"] == 1936
    assert "do remontu" in json.loads(house["tags"]) and "wolnostojący" in json.loads(house["tags"])
    db.close()

    html = (tmp_path / "mapa.html").read_text(encoding="utf-8")
    assert "L.map(" in html and '"items"' in html and "__DATA__" not in html

    # --- przebieg 2: nowa oferta + obniżka ceny; 993 i Andersa znikają z wyników ---
    p2 = pages(price_992=169000, include_993=False, olx_andersa=False)
    del p2["https://www.otodom.pl/pl/oferta/dzialka-993"]   # ogłoszenie usunięte z portalu -> 404
    p2[OLX_D] = olx_search([olx_ad(906, "Nowa działka przy parku", 210000, 1100, "Szczawno-Zdrój",
                                   desc="Działka budowlana blisko Parku Zdrojowego"),
                            olx_ad(901, "Słoneczna Działka Szczawno Zdrój", 299000, 1500, "Szczawno-Zdrój"),
                            olx_ad(903, "Syndyk sprzeda działkę", 96000, 1734, "Szczawno-Zdrój")])
    cfg["ogolne"]["odswiez_szczegoly_dni"] = 0   # wymuś ponowne czytanie szczegółów
    f2 = FakeFetcher(p2)
    s2 = pipeline.run(cfg, dry_run=True, fetcher=f2, sources=build_sources(f2, cfg))
    out = capsys.readouterr().out
    assert s2["nowe"] == 1 and "Nowa: Działka 1 100 m² – 210 000 zł" in out, out
    assert s2["zmiany_cen"] >= 1 and "Obniżka 16 000 zł" in out, out

    # --- przebieg 3: nadal ich brak -> sprawdzenie strony -> 404 -> nieaktualne ---
    f3 = FakeFetcher(p2)
    s3 = pipeline.run(cfg, dry_run=True, fetcher=f3, sources=build_sources(f3, cfg))
    db = DB(tmp_path / "oferty.sqlite")
    assert db.get("olx:902")["status"] == "inactive"
    assert db.get("otodom:4002")["status"] == "inactive"
    assert db.get("otodom:4001")["status"] == "active"
    hist = db.history("otodom:4001")
    assert [p for _, p in hist] == [185000, 169000]
    assert "obniżka ceny" in json.loads(db.get("otodom:4001")["tags"])
    assert s3["znikniete"] == 2
    db.close()


def test_failed_source_does_not_mark_offers_gone(tmp_path):
    cfg = make_cfg(tmp_path)
    f = FakeFetcher(pages())
    pipeline.run(cfg, dry_run=True, fetcher=f, sources=build_sources(f, cfg))
    broken = pages()
    broken[OLX_D] = "<html>captcha</html>"
    for _ in range(3):
        fb = FakeFetcher(broken)
        pipeline.run(cfg, dry_run=True, fetcher=fb, sources=build_sources(fb, cfg))
    db = DB(tmp_path / "oferty.sqlite")
    assert db.get("olx:902")["status"] == "active", "awaria portalu nie może oznaczać ofert jako nieaktualne"
    db.close()


def test_nuxt_coords_and_town_links(tmp_path):
    from smonitor.models import Offer
    from smonitor.sources.generic import GenericPortal, parse_detail_html
    o = Offer(source="gratka", source_id="1", url="https://gratka.pl/x/ob/1", kind="dzialka")
    town = ('<html><title>Działka</title><script>[{"center":137,"zoom":140},{"latitude":138,"longitude":139},'
            '50.8008,16.2516,13,"Rynek"]</script><body>Szczawno-Zdrój</body></html>')
    assert parse_detail_html(town, o).lat is None          # zoom 13 = środek miasta – ignorujemy
    exact = town.replace("50.8008,16.2516,13", "50.8061,16.2489,17")
    d = parse_detail_html(exact, o)
    assert (d.lat, d.lon, d.geo_precision) == (50.8061, 16.2489, "dokładna")
    cfg = make_cfg(tmp_path)
    g = GenericPortal(FakeFetcher({}), cfg, "domiporta")
    html = ('<a href="/nieruchomosci/sprzedam-dzialke-szczawno-zdroj-1499m2/155394579">a</a>'
            '<a href="/nieruchomosci/sprzedam-dzialke-stare-bogaczowice-1091m2/155394580">b</a>')
    assert g._links(html) == ["https://www.domiporta.pl/nieruchomosci/sprzedam-dzialke-szczawno-zdroj-1499m2/155394579"]


def test_generic_skips_portal_jsonld_and_reads_summary_area():
    from smonitor.models import Offer
    from smonitor.sources.generic import parse_detail_html
    import json as _j
    site = {"@context": "https://schema.org", "@type": "WebSite", "description": "Najlepszy portal z ogłoszeniami nieruchomości – mieszkania, domy, działki, lokale i wiele więcej w całej Polsce"}
    ad = {"@type": "RealEstateListing", "description": "Dom wolnostojący do remontu w Szczawnie-Zdroju, ogród, garaż, spokojna okolica blisko parku.",
          "offers": [{"@type": "Offer", "price": "720000"}]}
    html = (f'<html><script type="application/ld+json">{_j.dumps(site)}</script>'
            f'<script type="application/ld+json">{_j.dumps(ad)}</script><body><h1>Dom</h1>'
            '<p>720&nbsp;000&nbsp;zł 157,90&nbsp;m² 4&nbsp;560&nbsp;zł/m²</p><p>Powierzchnia działki: 712 m²</p>Szczawno-Zdrój</body></html>')
    d = parse_detail_html(html, Offer(source="nieruchomosci_online", source_id="1", url="u", kind="dom"))
    assert d.description.startswith("Dom wolnostojący") and d.area_m2 == 157.9 and d.plot_m2 == 712 and d.price == 720000

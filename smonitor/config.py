from __future__ import annotations

import copy
import os
from pathlib import Path

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore

DEFAULTS = {
    "ogolne": {
        "miejscowosc": "Szczawno-Zdrój",
        "filtr_miejscowosci": ["szczawno"],
        "srodek_mapy": [50.8040, 16.2530],
        "promien_km": 3.5,
        # punkty, które portale podają jako „środek miasta” zamiast położenia oferty
        "punkty_centrum": [[50.79975, 16.25397], [50.8008, 16.2516], [50.8067, 16.2541], [50.8040, 16.2530]],
        "rodzaje": ["dzialka", "dom"],
        "katalog_danych": "dane",
        "max_stron": 5,
        "max_szczegolow_na_przebieg": 150,
        "odswiez_szczegoly_dni": 3,
        "opoznienie_s": [2.0, 4.5],
        "kopiuj_mape_do": "",
        "adres_mapy": "",
    },
    "filtry": {"cena_max": 0, "pow_dzialki_min": 0, "pow_dzialki_max": 0, "pow_domu_min": 0},
    "zrodla": {"otodom": True, "olx": True, "gratka": True, "morizon": True,
               "nieruchomosci_online": True, "domiporta": True},
    "adresy": {
        "otodom": {
            "dzialka": "https://www.otodom.pl/pl/wyniki/sprzedaz/dzialka/dolnoslaskie/walbrzyski/szczawno--zdroj/szczawno--zdroj",
            "dom": "https://www.otodom.pl/pl/wyniki/sprzedaz/dom/dolnoslaskie/walbrzyski/szczawno--zdroj/szczawno--zdroj",
        },
        "olx": {
            "dzialka": "https://www.olx.pl/nieruchomosci/dzialki/sprzedaz/szczawno-zdroj/",
            "dom": "https://www.olx.pl/nieruchomosci/domy/sprzedaz/szczawno-zdroj/",
        },
        "gratka": {
            "dzialka": "https://gratka.pl/nieruchomosci/dzialki-grunty/szczawno-zdroj",
            "dom": "https://gratka.pl/nieruchomosci/domy/szczawno-zdroj",
        },
        "morizon": {
            "dzialka": "https://www.morizon.pl/dzialki/szczawno-zdroj/",
            "dom": "https://www.morizon.pl/domy/szczawno-zdroj/",
        },
        "nieruchomosci_online": {
            "dzialka": "https://www.nieruchomosci-online.pl/szukaj.html?3,dzialka,sprzedaz,,Szczawno-Zdr%C3%B3j",
            "dom": "https://www.nieruchomosci-online.pl/szukaj.html?3,dom,sprzedaz,,Szczawno-Zdr%C3%B3j",
        },
        "domiporta": {
            "dzialka": "https://www.domiporta.pl/dzialka/sprzedam/dolnoslaskie/szczawno-zdroj",
            "dom": "https://www.domiporta.pl/dom/sprzedam/dolnoslaskie/szczawno-zdroj",
        },
    },
    "powiadomienia": {
        "nowe": True, "zmiany_cen": True, "znikniete": False, "max_pojedynczych": 5,
        "ntfy_serwer": "https://ntfy.sh", "ntfy_temat": "", "ntfy_token": "",
        "telegram_token": "", "telegram_chat_id": "",
        "email_smtp": "", "email_port": 587, "email_uzytkownik": "", "email_haslo": "",
        "email_od": "", "email_do": "",
    },
    "geokodowanie": {"wlaczone": True, "kontakt": ""},
}


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load(path: Path | str | None) -> dict:
    data = {}
    if path and Path(path).exists():
        with open(path, "rb") as f:
            data = tomllib.load(f)
    cfg = _merge(DEFAULTS, data)
    # Zmienne środowiskowe (np. sekrety GitHub Actions) mają pierwszeństwo przed plikiem
    env = {"NTFY_TOPIC": ("powiadomienia", "ntfy_temat"), "NTFY_TOKEN": ("powiadomienia", "ntfy_token"),
           "MAP_URL": ("ogolne", "adres_mapy"), "REFRESH_DAYS": ("ogolne", "odswiez_szczegoly_dni"), "GEO_CONTACT": ("geokodowanie", "kontakt")}
    for var, (sec, key) in env.items():
        if os.environ.get(var):
            cfg[sec][key] = os.environ[var]
    root = Path(path).resolve().parent if path else Path.cwd()
    d = Path(cfg["ogolne"]["katalog_danych"])
    cfg["_data_dir"] = d if d.is_absolute() else root / d
    return cfg

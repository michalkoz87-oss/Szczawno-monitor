# Kontekst dla Claude Code

Prywatny monitor ofert sprzedaży działek i domów w Szczawnie-Zdroju (powiat wałbrzyski).
Właściciel: Michał, komunikacja po polsku. Działa w GitHub Actions (`.github/workflows/monitor.yml`, codziennie),
mapa na GitHub Pages, powiadomienia ntfy (sekret `NTFY_TOPIC`). Da się też uruchomić lokalnie (Windows / Raspberry Pi).
Po każdym przebiegu workflow commituje `dane/oferty.sqlite` i `dane/ostatni-przebieg.log`; strony portali zostają w runnerze, ich skrót jest w logu kroku „Diagnostyka” (job logs przez gh api) –
tam szukaj przyczyn błędów parserów.

## Architektura
- `monitor.py` – CLI (run, test-zrodel, test-powiadomien, mapa, lista).
- `smonitor/pipeline.py` – jeden przebieg. Kolejność ma znaczenie: search → details (limit) → filtr miasta → upsert →
  weryfikacja zniknięć (tylko dla portali, które w tym przebiegu zadziałały) → geokodowanie → dedupe → klasyfikacja → mapa → powiadomienia.
- `smonitor/sources/`:
  - `otodom.py` – JSON z `<script id="__NEXT_DATA__">`; lista: słowniki z kluczami `id`, `slug`, `totalPrice`;
    szczegóły: `props.pageProps.ad` (`characteristics`, `location.coordinates`).
  - `olx.py` – `window.__PRERENDERED_STATE__` (JSON zakodowany jako string JSON); `listing.listing.ads`.
    Ogłoszenia OLX z linkiem do otodom.pl są pomijane.
  - `generic.py` – Gratka, Morizon, Nieruchomosci-online, Domiporta: regex linków (`PORTALS[...]["links"]`) +
    `parse_detail_html` (JSON-LD, meta, tekst). `strict_city=True`: strona ogłoszenia musi wspominać Szczawno.
- `db.py` – SQLite (`offers`, `price_history`, `runs`, `geocache`). Klucz oferty: `źródło:id`.
- `dedupe.py` – łączy tylko ogłoszenia z RÓŻNYCH portali (parcelacje mają identyczne ceny i powierzchnie).
- `classify.py` – reguły regex na tekście znormalizowanym `norm()` (bez polskich znaków, małe litery).
- `templates/mapa.html` – Leaflet wbudowany w plik, dane w `<script type="application/json" id="data">`.

## Stan
Parsery napisano i przetestowano na syntetycznych stronach (`tests/fake_pages.py`),
bez dostępu do prawdziwych portali. Przy pierwszym uruchomieniu u użytkownika:
1. `python monitor.py test-zrodel`.
2. Dla każdego portalu z błędem albo 0 ofert obejrzyj `dane/debug/*.html` (albo pobierz stronę) i popraw parser
   lub adres wyszukiwania w `config.example.toml` / `smonitor/config.py` (DEFAULTS).
3. Dopisz test z fragmentem prawdziwej struktury (bez zbędnych danych) i uruchom `python -m pytest tests`.

Zasady: grzeczne opóźnienia (≥ 2 s), nie omijaj captchy, nie loguj się do portali. Awaria źródła nie może
oznaczać ofert jako nieaktualnych (`healthy` w pipeline.py). Nie zmieniaj formatu bazy bez migracji.

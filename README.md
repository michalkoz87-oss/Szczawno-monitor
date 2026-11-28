# Monitor działek i domów – Szczawno-Zdrój

Program sam przegląda portale z ogłoszeniami, zapisuje oferty w bazie, sprawdza ich aktualność i zmiany cen,
klasyfikuje parametry, rysuje mapę i wysyła powiadomienie push na telefon, gdy pojawi się nowa oferta.

**Portale:** Otodom, OLX, Gratka, Morizon, Nieruchomosci-online, Domiporta.

## Co robi każdy przebieg

1. **Szuka** działek i domów na sprzedaż w Szczawnie-Zdroju. Oferty z okolic (np. Wałbrzych) odrzuca.
2. **Otwiera nowe ogłoszenia:** współrzędne, opis, parametry, rok budowy, powierzchnia działki.
3. **Weryfikuje aktualność.** Gdy oferta dwa razy z rzędu nie pojawi się w wynikach, program otwiera jej stronę.
   Przy błędzie 404, napisie „ogłoszenie nieaktualne” albo przekierowaniu na listę oznacza ją jako nieaktualną.
   Awaria portalu (captcha, błąd serwera) nigdy nie usuwa ofert.
4. **Śledzi ceny:** pełna historia, obniżki i podwyżki.
5. **Łączy duplikaty:** ta sama działka na Otodom i Gratce to jeden punkt na mapie z dwoma linkami.
   Ogłoszeń z tego samego portalu nie łączy, bo przy parcelacji (np. kilka działek po 992 m²) to osobne działki.
6. **Klasyfikuje:**
   - działki: przeznaczenie (budowlana, rolna, leśna, rekreacyjna, usługowa), MPZP lub WZ, media (prąd, woda, kanalizacja, gaz, z rozpoznawaniem „brak …”), klasa wielkości;
   - domy: typ zabudowy, stan (do remontu, deweloperski, do zamieszkania), rok budowy;
   - wszystko: zł/m² względem mediany ofert podobnej wielkości („okazja cenowa” ≤ 80%, „powyżej mediany” ≥ 130%), syndyk lub licytacja, widok, asfaltowy dojazd, prywatnie lub biuro.
7. **Lokalizuje:** współrzędne z portalu, a gdy ich brak – z nazwy ulicy przez OpenStreetMap.
8. **Rysuje mapę** `dane/mapa.html`: jeden plik, który otworzysz w przeglądarce, z filtrami, historią cen i linkami.
9. **Powiadamia** przez ntfy, opcjonalnie też Telegram albo e-mail: o nowych ofertach, obniżkach i, jeśli chcesz, o zniknięciach.
   Pierwszy przebieg wysyła tylko jedno podsumowanie startowe.

## Wariant w chmurze (GitHub Actions) – bez komputera, obsługa z iPhone'a
Repozytorium zawiera `.github/workflows/monitor.yml`. GitHub uruchamia program codziennie o 8:15 (zimą; latem 9:15),
zapisuje bazę `dane/oferty.sqlite` z powrotem do repozytorium i publikuje mapę jako stronę
`https://<login>.github.io/szczawno-monitor/`. Temat ntfy jest w sekrecie repozytorium `NTFY_TOPIC`
(Settings → Secrets and variables → Actions). Ręczne uruchomienie: zakładka **Actions** → **Monitor ofert** → **Run workflow**.
Log i strony, których nie dało się odczytać, są w artefakcie „diagnostyka” każdego przebiegu.

## Instalacja na własnym komputerze

### Windows
1. Zainstaluj Pythona 3.11+ z python.org. Przy instalacji zaznacz „Add python.exe to PATH”.
2. Rozpakuj folder, np. do `C:\SzczawnoMonitor`, i uruchom `scripts\instaluj_windows.bat`.
3. Ustaw powiadomienia (niżej) i uruchom:
   ```
   .venv\Scripts\python monitor.py test-zrodel
   .venv\Scripts\python monitor.py test-powiadomien
   .venv\Scripts\python monitor.py run --otworz
   ```
4. Codzienne uruchamianie:
   `powershell -ExecutionPolicy Bypass -File scripts\harmonogram_windows.ps1`.
   Domyślnie zadanie rusza o 8:15, a jeśli komputer był wtedy wyłączony – zaraz po włączeniu.
   Co 3 godziny: dodaj `-CoGodzin 3`.

### Raspberry Pi / Linux
```bash
bash scripts/instaluj_linux.sh
nano config.toml                      # ntfy_temat
.venv/bin/python monitor.py test-zrodel
.venv/bin/python monitor.py run
bash scripts/harmonogram_linux.sh     # cron, codziennie 8:15 ("15 */3 * * *" = co 3 h)
```

## Powiadomienia na telefon (ntfy, za darmo)
1. Zainstaluj aplikację **ntfy** (Google Play / App Store).
2. Wymyśl długi, losowy temat, np. `szczawno-oferty-7f3k9q2x`. Działa jak hasło, bo każdy, kto go zna, widzi powiadomienia.
3. W aplikacji wybierz „+” i wpisz ten temat (serwer ntfy.sh).
4. Wpisz ten sam temat w `config.toml` → `[powiadomienia] ntfy_temat`, potem `python monitor.py test-powiadomien`.

Stuknięcie w powiadomienie otwiera ogłoszenie. Filtry tylko dla powiadomień (np. cena do 250 000 zł,
działka od 800 m²) ustawisz w `[filtry]`. Na mapie zawsze widać wszystkie oferty.

## Mapa na telefonie
Ustaw `kopiuj_mape_do` na folder Dropbox, OneDrive albo Google Drive. Po każdym przebiegu `mapa.html` trafi tam
i otworzysz ją z telefonu. Podkład mapy (OpenStreetMap) wymaga internetu.

## Polecenia
| Polecenie | Co robi |
|---|---|
| `python monitor.py` | pełny przebieg |
| `python monitor.py run --na-sucho` | przebieg, powiadomienia tylko w terminalu |
| `python monitor.py test-zrodel` | sprawdza każdy portal, pokazuje przykładową ofertę |
| `python monitor.py test-powiadomien` | wysyła powiadomienie testowe |
| `python monitor.py mapa --otworz` | odświeża i otwiera mapę |
| `python monitor.py lista --nowe` | oferty z ostatnich 7 dni w terminalu |

## Gdy portal zmieni wygląd
Portale co jakiś czas zmieniają strony. Jeśli `test-zrodel` pokaże przy portalu `BŁĄD` albo `0 ofert`,
strona trafia do `dane/debug/`. Najprościej otworzyć folder w **Claude Code** i napisać:
„test-zrodel pokazuje błąd dla X – popraw parser”. Plik `CLAUDE.md` opisuje mu budowę programu.

Program pyta portale grzecznie: co 2–4,5 s, kilkadziesiąt zapytań na przebieg, tylko do prywatnego użytku.
Nie zwiększaj częstotliwości poniżej 1 godziny.

## Pliki
```
monitor.py              uruchamianie (CLI)
config.toml             Twoje ustawienia (kopia config.example.toml)
smonitor/sources/       parsery portali (otodom.py, olx.py, generic.py)
smonitor/pipeline.py    przebieg: szukanie → weryfikacja → klasyfikacja → mapa → powiadomienia
smonitor/classify.py    reguły klasyfikacji (łatwo dopisać własne)
smonitor/templates/     wygląd mapy
dane/                   oferty.sqlite, mapa.html, monitor.log, debug/
tests/                  testy offline: python -m pytest tests
```

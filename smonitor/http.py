"""Pobieranie stron: grzeczne opóźnienia, ponowienia, opcjonalnie curl_cffi (odcisk przeglądarki Chrome)."""
from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
BASE_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.6",
}


class FetchError(Exception):
    pass


@dataclass
class Page:
    status: int
    url: str          # adres końcowy (po przekierowaniach)
    text: str
    redirected: bool


class Fetcher:
    def __init__(self, delay=(2.0, 4.5), timeout=30, retries=3, debug_dir: Path | None = None):
        self.delay = tuple(delay)
        self.timeout = timeout
        self.retries = retries
        self.debug_dir = debug_dir
        self._last = 0.0
        try:
            from curl_cffi import requests as creq  # type: ignore
            self._session = creq.Session(impersonate="chrome")
            self._headers = dict(BASE_HEADERS)
            self.engine = "curl_cffi"
        except Exception:  # brak biblioteki – zwykłe requests
            import requests
            self._session = requests.Session()
            self._headers = {**BASE_HEADERS, "User-Agent": UA}
            self.engine = "requests"
        log.debug("Silnik HTTP: %s", self.engine)

    def _wait(self):
        gap = random.uniform(*self.delay)
        elapsed = time.monotonic() - self._last
        if elapsed < gap:
            time.sleep(gap - elapsed)

    def get(self, url: str, allow_redirects: bool = True) -> Page:
        last_err = None
        for attempt in range(1, self.retries + 1):
            self._wait()
            try:
                r = self._session.get(url, headers=self._headers, timeout=self.timeout,
                                      allow_redirects=allow_redirects)
            except Exception as e:  # błąd sieci
                last_err = e
                log.warning("Błąd pobierania %s (próba %d): %s", url, attempt, e)
                time.sleep(3 * attempt)
                continue
            finally:
                self._last = time.monotonic()
            if r.status_code in (429, 500, 502, 503, 504):
                last_err = f"HTTP {r.status_code}"
                log.warning("HTTP %s dla %s (próba %d)", r.status_code, url, attempt)
                time.sleep(10 * attempt)
                continue
            page = Page(r.status_code, str(r.url), r.text, bool(getattr(r, "history", None)))
            if r.status_code == 403:
                log.warning("HTTP 403 (blokada antybotowa?) dla %s – zainstaluj curl_cffi: pip install curl_cffi", url)
            return page
        raise FetchError(f"{url}: {last_err}")

    def save_debug(self, name: str, text: str):
        if not self.debug_dir:
            return
        self.debug_dir.mkdir(parents=True, exist_ok=True)
        p = self.debug_dir / name
        p.write_text(text, encoding="utf-8")
        log.info("Zapisano stronę do diagnostyki: %s", p)

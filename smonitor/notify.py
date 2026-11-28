"""Powiadomienia: ntfy (push na telefon), opcjonalnie Telegram i e-mail."""
from __future__ import annotations

import json
import logging
import smtplib
from email.message import EmailMessage

import requests

from .models import KIND_LABEL

log = logging.getLogger(__name__)


def zl(v) -> str:
    return "—" if v is None else f"{round(v):,}".replace(",", " ") + " zł"


def m2(v) -> str:
    return "—" if not v else f"{round(v):,}".replace(",", " ") + " m²"


def describe(row) -> tuple[str, str]:
    kind = KIND_LABEL.get(row["kind"], row["kind"])
    size = row["plot_m2"] or row["area_m2"] if row["kind"] == "dzialka" else row["area_m2"]
    title = f"{kind} {m2(size)} – {zl(row['price'])}"
    tags = json.loads(row["tags"] or "[]")
    metrics = json.loads(row["metrics"] or "{}")
    bits = []
    if metrics.get("zl_m2"):
        bits.append(f"{round(metrics['zl_m2'])} zł/m²")
    if row["kind"] == "dom" and row["plot_m2"]:
        bits.append(f"działka {m2(row['plot_m2'])}")
    bits += tags[:4]
    where = row["street"] or row["city"] or ""
    body = " · ".join(bits)
    if where:
        body += f"\n{where}"
    body += f"\n{row['title'] or ''}".rstrip()
    return title, body.strip()


class Notifier:
    def __init__(self, cfg: dict, dry_run: bool = False):
        self.c = cfg["powiadomienia"]
        self.dry = dry_run
        self.sent = 0
        self.map_url = cfg["ogolne"].get("adres_mapy") or None

    @property
    def configured(self) -> bool:
        c = self.c
        return bool(c.get("ntfy_temat") or (c.get("telegram_token") and c.get("telegram_chat_id"))
                    or (c.get("email_smtp") and c.get("email_do")))

    def send(self, title: str, message: str, url: str | None = None, tags: list[str] | None = None,
             priority: int = 3):
        self.sent += 1
        if self.dry:
            print(f"[powiadomienie] {title}\n  {message.replace(chr(10), chr(10) + '  ')}\n  {url or ''}")
            return
        c = self.c
        if c.get("ntfy_temat"):
            payload = {"topic": c["ntfy_temat"], "title": title, "message": message,
                       "tags": tags or [], "priority": priority}
            if url:
                payload["click"] = url
            map_url = self.map_url
            if map_url and map_url != url:
                payload["actions"] = [{"action": "view", "label": "Mapa ofert", "url": map_url}]
            headers = {"Authorization": f"Bearer {c['ntfy_token']}"} if c.get("ntfy_token") else {}
            try:
                r = requests.post(c.get("ntfy_serwer", "https://ntfy.sh").rstrip("/"), json=payload,
                                  headers=headers, timeout=20)
                r.raise_for_status()
            except Exception as e:
                log.error("ntfy: %s", e)
        if c.get("telegram_token") and c.get("telegram_chat_id"):
            text = f"<b>{_esc(title)}</b>\n{_esc(message)}" + (f"\n<a href=\"{_esc(url)}\">Otwórz ogłoszenie</a>" if url else "")
            try:
                requests.post(f"https://api.telegram.org/bot{c['telegram_token']}/sendMessage",
                              json={"chat_id": c["telegram_chat_id"], "text": text, "parse_mode": "HTML",
                                    "disable_web_page_preview": False}, timeout=20).raise_for_status()
            except Exception as e:
                log.error("Telegram: %s", e)
        if c.get("email_smtp") and c.get("email_do"):
            msg = EmailMessage()
            msg["Subject"] = title
            msg["From"] = c.get("email_od") or c.get("email_uzytkownik")
            msg["To"] = c["email_do"]
            msg.set_content(message + (f"\n\n{url}" if url else ""))
            try:
                with smtplib.SMTP(c["email_smtp"], int(c.get("email_port", 587)), timeout=30) as s:
                    s.starttls()
                    if c.get("email_uzytkownik"):
                        s.login(c["email_uzytkownik"], c.get("email_haslo", ""))
                    s.send_message(msg)
            except Exception as e:
                log.error("E-mail: %s", e)


def _esc(s: str | None) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def passes_filters(row, cfg) -> bool:
    f = cfg["filtry"]
    if f.get("cena_max") and row["price"] and row["price"] > f["cena_max"]:
        return False
    plot = row["plot_m2"] or (row["area_m2"] if row["kind"] == "dzialka" else None)
    if row["kind"] == "dzialka":
        if f.get("pow_dzialki_min") and plot and plot < f["pow_dzialki_min"]:
            return False
        if f.get("pow_dzialki_max") and plot and plot > f["pow_dzialki_max"]:
            return False
    if row["kind"] == "dom" and f.get("pow_domu_min") and row["area_m2"] and row["area_m2"] < f["pow_domu_min"]:
        return False
    return True

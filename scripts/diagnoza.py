"""Wypisuje do logu skrót zapisanych stron portali (dane/debug), bez wrzucania samych stron do repozytorium.

  python scripts/diagnoza.py dane/debug
"""
import collections
import json
import re
import sys
from pathlib import Path


def short(s, n=160):
    s = re.sub(r"\s+", " ", s)
    return s[:n]


def main(folder: str):
    for p in sorted(Path(folder).glob("*.html")):
        html = p.read_text(encoding="utf-8", errors="replace")
        print(f"\n===== {p.name}  ({len(html)} znaków) =====")
        t = re.search(r"<title>(.*?)</title>", html, re.S)
        print("title:", short(t.group(1)) if t else None)
        print("Szczawno w tekście:", len(re.findall(r"[Ss]zczawn", html)))
        hrefs = re.findall(r'href="([^"#]+)"', html)
        pats = collections.Counter(re.sub(r"\d{4,}", "N", h.split("?")[0])[:90] for h in hrefs)
        print("najczęstsze wzorce linków:")
        for pat, n in pats.most_common(25):
            print(f"  {n:3} {pat}")
        print("przykładowe linki z liczbą ≥5 cyfr:")
        for h in list(dict.fromkeys(h for h in hrefs if re.search(r"\d{5,}", h)))[:12]:
            print("   ", h[:140])
        print("skrypty z id/type:", sorted({m for m in re.findall(r'<script[^>]*(?:id|type)="([^"]+)"', html)})[:15])
        for m in re.finditer(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S):
            try:
                d = json.loads(m.group(1))
                print("JSON-LD:", short(json.dumps(d, ensure_ascii=False), 400))
            except Exception:
                print("JSON-LD (błąd):", short(m.group(1), 200))
        for kw in ("latitude", '"lat"', "lat:", "lng", "longitude", "geo"):
            hits = [short(html[max(0, m.start() - 60):m.end() + 80], 200) for m in re.finditer(re.escape(kw), html)][:3]
            for h in hits:
                print(f"[{kw}] …{h}…")
        for kw in ("zł", "Powierzchnia", "Lokalizacja", "ul."):
            hits = [short(re.sub(r"<[^>]+>", " ", html[max(0, m.start() - 120):m.end() + 120]), 200)
                    for m in re.finditer(re.escape(kw), html)][:2]
            for h in hits:
                print(f"[{kw}] …{h}…")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dane/debug")

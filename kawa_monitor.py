#!/usr/bin/env python3
"""
Monitor szkoleń

Powiadamia (push na telefon przez ntfy.sh), gdy:
  1) pojawi się NOWE szkolenie,
  2) w istniejącym szkoleniu zwolnią się miejsca (zniknie "Brak miejsc").

Wymaga tylko Pythona 3.8+ (bez dodatkowych bibliotek).

Użycie:
  python kawa_monitor.py          # jedno sprawdzenie (odpalaj z crona co kilka minut)
  python kawa_monitor.py --test   # wyślij testowe powiadomienie
"""
import json
import os
import re
import sys
import urllib.request
from html import unescape
from pathlib import Path

URL = os.environ["SITE_URL"]  # adres strony ze szkoleniami (sekret SITE_URL)

# >>> ZMIEŃ NA WŁASNY, trudny do odgadnięcia temat (to jest jak "hasło" kanału) <<<
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "kawowy-kraken-1994")

STATE_FILE = Path(__file__).with_name("kawa_state.json")
SOLD_OUT_MARKER = "Brak miejsc"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (kawa-monitor)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def parse_trainings(html):
    """Zwraca {url: {"title": str, "sold_out": bool}}."""
    result = {}
    # Każdy produkt WooCommerce to <li class="... product ...">...</li>
    blocks = re.split(r'<li[^>]+class="[^"]*\bproduct\b[^"]*"', html)[1:]
    for block in blocks:
        block = block.split("</li>")[0]
        link = re.search(r'href="(https://[^"]+/produkt/[^"]+)"', block)
        if not link:
            continue
        title = re.search(r"<h2[^>]*>(.*?)</h2>", block, re.S)
        title = unescape(re.sub(r"<[^>]+>", "", title.group(1))).strip() if title else link.group(1)
        result[link.group(1)] = {"title": title, "sold_out": SOLD_OUT_MARKER in block}
    return result


def notify(title, message, click=URL):
    req = urllib.request.Request(
        f"https://ntfy.sh/{NTFY_TOPIC}",
        data=message.encode("utf-8"),
        headers={"Title": title.encode("utf-8"), "Click": click, "Priority": "urgent", "Tags": "bell"},
    )
    urllib.request.urlopen(req, timeout=30)


def main():
    if "--test" in sys.argv:
        notify("Test monitora", "Jeśli to widzisz, powiadomienia działają.")
        print("Wysłano test.")
        return

    current = parse_trainings(fetch(URL))
    if not current:
        # Strona mogła zmienić układ - lepiej dać znać niż milczeć.
        notify("Monitor: problem", "Nie znaleziono żadnych szkoleń - sprawdź stronę/skrypt.")
        return

    first_run = not STATE_FILE.exists()
    old = {} if first_run else json.loads(STATE_FILE.read_text(encoding="utf-8"))

    if not first_run:
        for url, t in current.items():
            if url not in old:
                state = "BRAK MIEJSC" if t["sold_out"] else "SĄ MIEJSCA!"
                notify(f"Nowe szkolenie: {state}", t["title"], click=url)
            elif old[url]["sold_out"] and not t["sold_out"]:
                notify("Zwolniły się miejsca!", t["title"], click=url)

    STATE_FILE.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK, {len(current)} szkoleń" + (" (pierwsze uruchomienie - zapisano stan wyjściowy)" if first_run else ""))


if __name__ == "__main__":
    main()

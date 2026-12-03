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
import time
import urllib.request
from html import unescape
from pathlib import Path

URL = os.environ["SITE_URL"]  # adres strony pochodzi z sekretu SITE_URL

# Temat ntfy bierzemy z sekretu NTFY_TOPIC (nie wpisuj tu prawdziwego - repozytorium jest publiczne)
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "zmien-mnie")

STATE_FILE = Path(__file__).with_name("kawa_state.json")
SOLD_OUT_MARKER = "Brak miejsc"


def fetch(url, attempts=3):
    """Pobiera stronę; przy chwilowym błędzie ponawia próbę z przerwą."""
    last = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (kawa-monitor)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception as e:  # 429, 5xx, timeout itp.
            last = e
            if i < attempts - 1:
                time.sleep(10 * (i + 1))
    raise last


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
        title = " ".join(unescape(re.sub(r"<[^>]+>", "", title.group(1))).split()) if title else link.group(1)
        result[link.group(1)] = {"title": title, "sold_out": SOLD_OUT_MARKER in block}
    return result


def notify(title, message, click=URL):
    req = urllib.request.Request(
        f"https://ntfy.sh/{NTFY_TOPIC}",
        data=message.encode("utf-8"),
        headers={"Title": title.encode("utf-8"), "Click": click, "Priority": "high", "Tags": "bell"},
    )
    urllib.request.urlopen(req, timeout=30)


FAIL_ALERT_AFTER = 3  # tyle błędów z rzędu, zanim dostaniesz powiadomienie o problemie


def save(current, fails):
    data = dict(current)
    data["__meta__"] = {"fails": fails}
    STATE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    if "--test" in sys.argv:
        notify("Test monitora", "Jeśli to widzisz, powiadomienia działają.")
        print("Wysłano test.")
        return

    first_run = not STATE_FILE.exists()
    old = {} if first_run else json.loads(STATE_FILE.read_text(encoding="utf-8"))
    fails = old.pop("__meta__", {}).get("fails", 0)

    try:
        current = parse_trainings(fetch(URL))
        error = None if current else "nie znaleziono żadnych szkoleń (zmiana układu strony?)"
    except Exception as e:
        current, error = {}, f"błąd pobierania: {e}"

    if error:
        # Chwilowe potknięcia ignorujemy po cichu; alarm dopiero po kilku z rzędu.
        fails += 1
        print(f"Problem ({fails}): {error}")
        if not first_run:
            save(old, fails)
            if fails == FAIL_ALERT_AFTER:
                notify("Monitor: problem", f"{FAIL_ALERT_AFTER} nieudane sprawdzenia z rzędu: {error}")
        return  # kończymy bez błędu, żeby GitHub nie słał maili o czerwonym uruchomieniu

    if not first_run:
        for url, t in current.items():
            if url not in old:
                state = "BRAK MIEJSC" if t["sold_out"] else "SĄ MIEJSCA!"
                notify(f"Nowe szkolenie: {state}", t["title"], click=url)
            else:
                if old[url]["sold_out"] and not t["sold_out"]:
                    notify("Zwolniły się miejsca!", t["title"], click=url)
                if old[url].get("title") != t["title"]:
                    notify("Zmiana w szkoleniu", f'{old[url].get("title")}  ->  {t["title"]}', click=url)

    save(current, 0)
    print(f"OK, {len(current)} szkoleń" + (" (pierwsze uruchomienie - zapisano stan wyjściowy)" if first_run else ""))


if __name__ == "__main__":
    main()

import json
import os
import re
import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK"]
STATE_FILE = "state.json"

URLS = [
    "https://www.imago.cz/pokemon-tcg-30th-celebration-ultra-premium-collection-day",
    "https://www.imago.cz/pokemon-tcg-30th-celebration-elite-trainer-box",
    "https://www.tolarie.cz/koupit_produkty/katalog/pokemon-30th-celebration-ultra-premium-collection-day",
    "https://www.tolarie.cz/koupit_produkty/katalog/pokemon-30th-celebration-ultra-premium-collection-night",
    "https://www.tolarie.cz/koupit_produkty/katalog/pokemon-30th-celebration-poster-collection",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "cs-CZ,cs;q=0.9,sk;q=0.8",
}


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)


def parse_product(html, url):
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    title = h1.get_text(" ", strip=True) if h1 else url

    in_stock = None
    price_text = "Nezistená"

    # 1. Kontrola štruktúrovaných dát (JSON-LD Product)
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
            items = data if isinstance(data, list) else data.get("@graph", [data])
            for item in items:
                if isinstance(item, dict) and item.get("@type") == "Product":
                    offers = item.get("offers", {})
                    if isinstance(offers, list):
                        offers = offers[0] if offers else {}
                    avail = str(offers.get("availability", "")).lower()
                    if "instock" in avail or "limitedavailability" in avail:
                        in_stock = True
                    elif "outofstock" in avail or "preorder" in avail:
                        in_stock = False

                    price = offers.get("price")
                    curr = offers.get("priceCurrency", "Kč")
                    if price:
                        price_text = f"{price} {curr}"
        except Exception:
            continue

    # 2. Kontrola hlavného bloku produktu (odrežeme súvisiace produkty naspodku)
    main_html = re.split(
        r"Mohlo by tě taky bavit|Související|Podobné produkty|Doporučujeme",
        html,
        flags=re.IGNORECASE,
    )[0]
    main_text = BeautifulSoup(main_html, "html.parser").get_text(" ", strip=True).lower()
    main_text = main_text.replace("\xa0", " ")

    # Poistka proti falošným hláseniam (ak na stránke svieti vypredané / hlídací pes)
    if any(phrase in main_text for phrase in ["není skladem", "vyprodáno", "hlídat dostupnost"]):
        in_stock = False
    elif in_stock is None:
        in_stock = "do košíku" in main_text

    if price_text == "Nezistená":
        m = re.search(r"(\d[\d\s]*\d|\d+)\s*Kč", main_text, re.IGNORECASE)
        if m:
            clean_price = re.sub(r"\s+", " ", m.group(1)).strip()
            price_text = f"{clean_price} Kč"

    return title, in_stock, price_text


def send_discord_alert(title, url, price):
    shop = "Imago.cz" if "imago.cz" in url else "Tolarie.cz"
    payload = {
        "content": f"🚨 **NASKLADNENÉ ({shop})!** {title}",
        "embeds": [
            {
                "title": title,
                "url": url,
                "color": 5763719,
                "fields": [
                    {"name": "Obchod", "value": shop, "inline": True},
                    {"name": "Stav", "value": "✅ Skladom", "inline": True},
                    {"name": "Cena", "value": price, "inline": True},
                ],
            }
        ],
    }
    resp = requests.post(WEBHOOK_URL, json=payload, timeout=15)
    resp.raise_for_status()


def main():
    state = load_state()

    for url in URLS:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=20)
            resp.raise_for_status()
            title, in_stock, price = parse_product(resp.text, url)
            was_in_stock = state.get(url, False)

            print(f"[{'SKLADOM' if in_stock else 'VYPREDANÉ'}] {title} ({price})")

            if in_stock and not was_in_stock:
                send_discord_alert(title, url, price)

            state[url] = in_stock
        except Exception as e:
            print(f"Chyba pri kontrole {url}: {e}")

    save_state(state)


if __name__ == "__main__":
    main()

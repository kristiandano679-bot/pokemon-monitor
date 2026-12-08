import json
import os
import re
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK"]
STATE_FILE = "state.json"

URLS = [
    "https://www.imago.cz/pokemon-tcg-30th-celebration-ultra-premium-collection-day",
    "https://www.imago.cz/pokemon-tcg-30th-celebration-elite-trainer-box",
    "https://www.tolarie.cz/koupit_produkty/katalog/pokemon-30th-celebration-ultra-premium-collection-day",
    "https://www.tolarie.cz/koupit_produkty/katalog/pokemon-30th-celebration-ultra-premium-collection-night",
    "https://www.vesely-drak.sk/produkty/pokemon-elite-trainer-box/17298-pokemon-ascended-heroes-elite-trainer-box-dragonite/",
    "https://www.xzone.cz/karetni-hra-pokemon-tcg-mega-evolution-delta-reign-booster-bundle-6-boosteru",
    "https://www.chaotit.cz/pokemon-tcg-30th-celebration-elite-trainer-box/",
    "https://cernyrytir.cz/merch/detail/47517394-b620-4713-8389-ce5779d94441",
    "https://www.pantarhei.sk/690371-pokemon-tcg-30th-celebration-elite-trainer-box",
    "https://www.obchodjotunheim.cz/pokemon/pokemon-tcg--30th-celeblation-etb/",
    "https://www.ihrysko.sk/pokemon-ascended-heroes-elite-trainer-box-dragonite-p121137",
    "https://www.ihrysko.sk/pokemon-30th-celebration-elite-trainer-box-p122315",
    "https://www.ihrysko.sk/pokemon-30th-celebration-ultra-premium-collection-day-espeon-p122331",
    "https://www.ihrysko.sk/pokemon-30th-celebration-ultra-premium-collection-night-umbreon-p122332",
    "https://www.nekonecno.sk/pokemon-tcg-scarlet-violet-151-booster-bundle/",
    "https://www.nekonecno.sk/pokemon-tcg-scarlet-violet-151-binder-collection/",
    "https://www.nekonecno.sk/pokemon-tcg-30th-celebration-elite-trainer-box/",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "sk-SK,sk;q=0.9,cs;q=0.8,en;q=0.7",
    "Referer": "https://www.google.com/",
}

SHOP_NAMES = {
    "imago.cz": "Imago.cz",
    "tolarie.cz": "Tolarie.cz",
    "vesely-drak.sk": "Veselý Drak",
    "xzone.cz": "Xzone.cz",
    "chaotit.cz": "Chaotit.cz",
    "cernyrytir.cz": "Černý Rytíř",
    "pantarhei.sk": "Panta Rhei",
    "obchodjotunheim.cz": "Obchod Jotunheim",
    "ihrysko.sk": "iHRYsko.sk",
    "nekonecno.sk": "Nekonečno.sk",
}


def get_shop_name(url):
    host = urlparse(url).netloc.lower().replace("www.", "")
    return SHOP_NAMES.get(host, host)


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

    # 1. Štruktúrované dáta (JSON-LD Product)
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
                    curr = offers.get("priceCurrency", "")
                    if price:
                        price_text = f"{price} {curr}".strip()
        except Exception:
            continue

    # 2. Hlavný blok produktu (odrežeme súvisiace/odporúčané produkty naspodku)
    main_html = re.split(
        r"Mohlo by tě taky bavit|Související|Podobné produkty|Doporučujeme|Doporučené|Mohlo by vás zaujímať|Súvisiace|Odporúčame|Zákazníci tiež kúpili",
        html,
        flags=re.IGNORECASE,
    )[0]
    main_text = BeautifulSoup(main_html, "html.parser").get_text(" ", strip=True).lower()
    main_text = main_text.replace("\xa0", " ")

    # Špeciálna logika pre Černý Rytíř (rozlišuje e-shop vs. kamennú predajňu)
    if "cernyrytir.cz" in url:
        if "skladem na eshopu" in main_text and "není skladem na eshopu" not in main_text:
            in_stock = True
        else:
            in_stock = False
    else:
        unavailable_phrases = [
            "není skladem",
            "nie je skladom",
            "nie je na sklade",
            "vyprodáno",
            "vypredané",
            "hlídat dostupnost",
            "strážiť dostupnosť",
            "momentálně nedostupné",
            "momentálne nedostupné",
            "dlhodobo nedostupné",
            "dlouhodobě nedostupné",
            "na dotaz",
            "očakávame",
            "očekáváme",
            "objednáme pre vás",
            "předobjednávka",
            "predobjednávka",
        ]
        buy_phrases = ["do košíku", "do košíka", "koupit", "kúpiť"]

        if any(phrase in main_text for phrase in unavailable_phrases):
            in_stock = False
        elif in_stock is None:
            in_stock = any(phrase in main_text for phrase in buy_phrases)

    # Záložné čítanie ceny (Kč aj €)
    if price_text == "Nezistená":
        m_eur = re.search(r"(\d[\d\s]*[.,]\d{2}|\d[\d\s]*)\s*€", main_text)
        m_czk = re.search(r"(\d[\d\s]*\d|\d+)\s*Kč", main_text, re.IGNORECASE)
        if m_eur:
            clean_price = re.sub(r"\s+", " ", m_eur.group(1)).strip()
            price_text = f"{clean_price} €"
        elif m_czk:
            clean_price = re.sub(r"\s+", " ", m_czk.group(1)).strip()
            price_text = f"{clean_price} Kč"

    return title, in_stock, price_text


def send_discord_alert(title, url, price):
    shop = get_shop_name(url)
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

            print(f"[{'SKLADOM' if in_stock else 'VYPREDANÉ'}] ({get_shop_name(url)}) {title} ({price})")

            if in_stock and not was_in_stock:
                send_discord_alert(title, url, price)

            state[url] = in_stock
        except Exception as e:
            print(f"Chyba pri kontrole {url}: {e}")

    save_state(state)


if __name__ == "__main__":
    main()

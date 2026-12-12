"""
Uzum Market chegirmalarini yig'ish moduli.

Sahifadan narx matnini ("3 299 000 so'm") topib, atrofidagi mahsulot kartasini ajratadi,
keyin joriy narx, eski (chizilgan) narx va chegirma foizini aniqlaydi.

O'rnatish:
    pip install pandas playwright beautifulsoup4
    playwright install chromium
"""

import re
from urllib.parse import quote_plus, urljoin, urlparse

import pandas as pd

SEARCH_URL = "https://uzum.uz/uz/search?query={q}"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
COLS = ["title", "price", "old_price", "discount_pct", "discount_som", "url"]

# Narx: "3 299 000 so'm", "3299000 сум", "3.299.000 UZS" ...
PRICE_RE = re.compile(
    r"(\d{1,3}(?:[ \u00a0\u202f.,]\d{3})+|\d{4,})\s*(?:so['’ʻ`]?m|сум|сўм|sum|uzs)", re.I)
# Chegirma belgisi: "-25%"
BADGE_RE = re.compile(r"[-−–]\s?(\d{1,2})\s?%")


def parse_price(text) -> float:
    """'12 990 000 so'm' -> 12990000.0"""
    digits = re.sub(r"[^\d]", "", str(text))
    return float(digits) if digits else float("nan")


def _is_installment(text: str, m: re.Match) -> bool:
    """Oylik bo'lib to'lash narxi (so'm/oy) ni chetlab o'tish uchun."""
    after = text[m.end(): m.end() + 14].lower()
    before = text[max(0, m.start() - 14): m.start()].lower()
    return bool(re.match(r"\s*(/|x\s*\d|oy\b|в\s+мес|мес)", after)
                or re.search(r"\b(oyiga|oylik|мес\.?|ежемесячно)\s*$", before))


def extract_discounts(html: str, base_url: str = "", limit: int = 80) -> pd.DataFrame:
    """Sahifa HTML'idan mahsulotlar: nom, narx, eski narx, chegirma %."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()

    rows, seen = [], set()
    for node in soup.find_all(string=PRICE_RE):
        el, card = node.parent, None
        for _ in range(7):                                   # narxdan yuqoriga qarab karta qidiramiz
            if el is None or el.name in ("body", "html"):
                break
            if (el.name == "a" and el.get("href")) or el.find("a", href=True):
                if len(el.get_text(" ", strip=True)) > 25:
                    card = el
                    break
            el = el.parent
        if card is None or card.find("img") is None:         # mahsulot kartasida doim rasm bo'ladi
            continue

        text = card.get_text(" ", strip=True)
        if len(text) > 900:                                  # juda katta blok = butun ro'yxat
            continue
        matches = list(PRICE_RE.finditer(text))
        if not matches or len(matches) > 5:
            continue

        prices = [parse_price(m.group(1)) for m in matches if not _is_installment(text, m)]
        prices = [p for p in prices if p == p and p > 0]
        if not prices:
            continue

        price = min(prices)                                  # joriy narx = eng pasti
        old = max(prices)
        old_price = old if (old > price * 1.01 and old < price * 10) else float("nan")

        badge = BADGE_RE.search(text)
        if old_price == old_price:                           # eski narx ko'rinib turibdi
            pct = round((old_price - price) / old_price * 100, 1)
            som = old_price - price
        elif badge:                                          # faqat "-25%" belgisi bor
            pct, som = float(badge.group(1)), float("nan")
        else:
            pct, som = 0.0, float("nan")

        # Nom: rasm alt -> eng uzun matn qatori
        title = ""
        img = card.find("img", alt=True)
        if img and len(img["alt"].strip()) >= 8:
            title = img["alt"].strip()
        if not title:
            lines = card.get_text("\n", strip=True).split("\n")
            cands = [l.strip() for l in lines
                     if len(l.strip()) >= 8 and re.search(r"[A-Za-zА-Яа-я]{3}", l)
                     and not PRICE_RE.search(l) and "%" not in l]
            title = max(cands, key=len) if cands else ""
        if not title:
            continue

        links = [card] if card.name == "a" else card.find_all("a", href=True)
        href = max(links, key=lambda x: len(x.get_text(strip=True)))["href"] if links else ""
        url = urljoin(base_url, href)
        key = url.split("?")[0] or title
        if key in seen:
            continue
        seen.add(key)

        rows.append({"title": title, "price": price, "old_price": old_price,
                     "discount_pct": pct, "discount_som": som, "url": url})
        if len(rows) >= limit:
            break
    return pd.DataFrame(rows, columns=COLS)


def _is_captcha(page) -> bool:
    try:
        title = page.title().lower()
    except Exception:
        title = ""
    u = page.url.lower()
    return any(k in u or k in title for k in ("captcha", "robot", "робот"))


def scrape_uzum(target: str, mode: str = "query", limit: int = 80, scrolls: int = 4,
                headless: bool = False, captcha_wait: int = 90) -> pd.DataFrame:
    """
    mode="query": target = qidiruv so'zi (masalan, "telefon")
    mode="url":   target = uzum.uz dagi istalgan sahifa havolasi (kategoriya, aksiya va h.k.)
    headless=False: brauzer oynasi ochiladi, captcha chiqsa uni qo'lda yechish mumkin.
    """
    from playwright.sync_api import sync_playwright

    if mode == "url":
        host = urlparse(target).netloc.lower()
        if not (host == "uzum.uz" or host.endswith(".uzum.uz")):
            raise ValueError("Havola uzum.uz sahifasiga tegishli bo'lishi kerak.")
        url = target
    else:
        url = SEARCH_URL.format(q=quote_plus(target))

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless,
                                    args=["--disable-blink-features=AutomationControlled"])
        ctx = browser.new_context(locale="uz-UZ", user_agent=UA,
                                  viewport={"width": 1366, "height": 900})
        page = ctx.new_page()
        try:
            page.goto(url, timeout=60000, wait_until="domcontentloaded")
        except Exception as e:
            print(f"[!] Sahifa ochilmadi: {e}")

        waited = 0
        while not headless and _is_captcha(page) and waited < captcha_wait:
            if waited == 0:
                print(f"[!] Captcha chiqdi. Brauzer oynasida uni yeching ({captcha_wait}s kutiladi).")
            page.wait_for_timeout(2000)
            waited += 2

        try:
            page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        for _ in range(scrolls):                             # ko'proq mahsulot yuklash uchun
            page.mouse.wheel(0, 2500)
            page.wait_for_timeout(1300)

        html = page.content()
        df = extract_discounts(html, page.url, limit)
        if df.empty:                                         # muammoni aniqlash uchun saqlab qo'yamiz
            with open("debug_uzum.html", "w", encoding="utf-8") as f:
                f.write(html)
            page.screenshot(path="debug_uzum.png")
            print("[!] Mahsulot topilmadi. debug_uzum.html va debug_uzum.png saqlandi.")
        browser.close()
    return df


def demo_data() -> pd.DataFrame:
    """Internetsiz sinash uchun namunaviy (uydirma) ma'lumotlar."""
    items = [
        ("Honor 600 Lite 5G 8/256GB", 3_299_000, 3_799_000),
        ("Samsung Galaxy A55 8/256GB", 4_590_000, 5_490_000),
        ("Xiaomi Redmi Note 13 8/256GB", 2_850_000, 3_350_000),
        ("Apple AirPods Pro 2", 2_650_000, 2_990_000),
        ("Lenovo IdeaPad 3 15.6 i5 8GB", 5_900_000, 7_200_000),
        ("Samsung 55 Smart TV 4K", 6_450_000, 8_900_000),
        ("Tefal elektr choynak 1.7L", 249_000, 389_000),
        ("Philips changyutgich 2000W", 899_000, 1_190_000),
        ("Xiaomi Smart Band 8", 399_000, 399_000),
        ("JBL Flip 6 portativ karnay", 1_390_000, 1_790_000),
        ("Dyson fen HD08", 5_990_000, 6_490_000),
        ("Logitech MX Master 3S sichqoncha", 1_050_000, 1_050_000),
    ]
    rows = []
    for i, (t, p, o) in enumerate(items):
        has = o > p
        rows.append({"title": t, "price": float(p),
                     "old_price": float(o) if has else float("nan"),
                     "discount_pct": round((o - p) / o * 100, 1) if has else 0.0,
                     "discount_som": float(o - p) if has else float("nan"),
                     "url": f"https://uzum.uz/uz/product/demo-{i + 1}"})
    return pd.DataFrame(rows, columns=COLS)
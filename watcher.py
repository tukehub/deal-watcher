import asyncio
import html
import json
import os
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin
import httpx
from playwright.async_api import async_playwright

DEFAULT_MIN_DISCOUNT = 50
INSANE_DISCOUNT = 80
NON_TECH_MAX_EUR = 50.0
EARBUD_MAX_EUR = 61.5  # ~6,000 ALL
MIN_VALID_PRICE_EUR = 1.0
ALL_PER_EUR = 98.0
STATE_FILE = "seen_deals.json"
RESEND_WINDOW_HOURS = 12

WISHLIST = [
    # Android / Streaming TV Boxes
    "android box", "tv box", "mi box", "xiaomi tv", "google tv",
    "chromecast", "nvidia shield", "fire tv", "apple tv", "streaming",
    # Desk, Camera & Lab Gear
    "nvme", "ulanzi", "nd filter", "monitor", "shelly", "ups",
    "scala1", "scala2", "gan charger",
]

EXCLUDED_KEYWORDS = [
    # White goods & kitchen appliances
    "lavatrice", "lavatriçe", "rrobalarëse", "rrobalarese", "washing machine", "πλυντήριο",
    "tharëse", "tharese", "dryer", "στεγνωτήριο",
    "frigorifer", "ngrirës", "ngrires", "fridge", "refrigerator", "ψυγείο",
    "furre", "furrë", "oven", "φούρνος", "pianure", "pianurë", "hob", "εστίες",
    "enëlarëse", "enelarese", "dishwasher",
    "kondicioner", "inverter", "btu", "air conditioner", "κλιματιστικό",
    "fshese", "fshesë", "thithese", "thithëse", "vacuum", "σκούπα",
    "hekur", "iron", "σίδερο",
    "ekspres", "espresso", "aparat kafeje", "kafe", "coffee", "καφετιέρα",
    "air fryer", "mikrovale", "mikrovalë", "microwave",
    "tenxhere", "tigan", "tefal", "kuzhin", "cookware", "blender", "mikser", "toster",
]

# Block over-ear / on-ear headphones & gaming headsets so only earbuds pass
OVER_EAR_KEYWORDS = [
    "over-ear", "over ear", "on-ear", "on ear", "headset", "gaming headset",
    "sankakuulokkeet", "pelikuulokkeet", "around-ear", "studio headphones",
    "wh-1000", "wh-ch", "tune 5", "tune 6", "tune 7", "live 4", "live 6", "live 7",
    "quietcomfort", "momentum 4", "major iv", "major v", "crusher",
    "arctis", "hyperx cloud", "kraken", "blackshark", "barracuda",
]

OUT_OF_STOCK_KEYWORDS = [
    "nuk ka stok", "pa stok", "out of stock", "sold out",
    "μη διαθέσιμο", "εξαντλημένο", "loppu verkkokaupasta", "ei saatavilla",
]

TARGETS = [
    # --- ALBANIA (40% upwards) ---
    {"store": "Vodafone AL", "url": "https://eshop.vodafone.al/en/special-offer", "card_selector": "a[href*='/en/']", "min_discount": 40},
    {"store": "One AL", "url": "https://www.one.al/sq/individi/e-shop/e_shop/telefona", "card_selector": "[class*='product'], .card, article", "min_discount": 40},
    {"store": "Neptun AL", "url": "https://neptun.al/ns-newsarticle-black-friday-oferta-2026", "card_selector": "[class*='product'], .product-item, article", "min_discount": 40},
    {"store": "Neptun Gaming", "url": "https://www.neptun.al/ns-newsarticle-black-friday-gaming", "card_selector": "[class*='product'], .product-item, article", "min_discount": 40},
    {"store": "Globe AL", "url": "https://globe.al/black-friday", "card_selector": ".product-miniature, .product-item, [class*='product']", "min_discount": 40},
    {"store": "Foleja AL", "url": "https://www.foleja.al/", "card_selector": ".product-box, .card-body, [class*='product']", "min_discount": 40},
    {"store": "Tigo AL", "url": "https://tigoalbania.al/collections/all", "card_selector": ".product-item, .grid__item, .card-wrapper, [class*='product']", "min_discount": 40},
    {"store": "Celular.al", "url": "https://www.celular.al/", "card_selector": ".product, .product-item, .grid__item, [class*='product']", "min_discount": 40},
    {"store": "German Computers", "url": "https://www.germancomputers.al/", "card_selector": "li.product, .product-small, [class*='product']", "min_discount": 40},
    {"store": "Shpresa AL", "url": "https://shpresa.al/product-tag/oferta-online/", "card_selector": "li.product, .product, [class*='product']", "min_discount": 40},
    {"store": "American Computers", "url": "https://american-pc.com/", "card_selector": "li.product, .product-small, [class*='product']", "min_discount": 40},
    {"store": "PC Store AL", "url": "https://shop.pcstore.al/", "card_selector": "li.product, .product, [class*='product']", "min_discount": 40},
    {"store": "R&R Tech AL", "url": "https://crs.al/", "card_selector": "li.product, .product, [class*='product']", "min_discount": 40},
    {"store": "GShop AL", "url": "https://gshopdr.al/", "card_selector": ".product-item, .grid__item, .card-wrapper, [class*='product']", "min_discount": 40},

    # --- KOSOVO (50% upwards) ---
    {"store": "Gjirafa50 KS", "url": "https://gjirafa50.com/te-gjitha-ne-zbritje-2026", "card_selector": ".product-item, [class*='product-box'], article", "min_discount": 50},
    {"store": "Neptun KS", "url": "https://www.neptun-ks.com/", "card_selector": "[class*='product'], .product-item, article", "min_discount": 50},
    {"store": "Aztech KS", "url": "https://aztechonline.com/offers", "card_selector": "[class*='product'], .product-item, article", "min_discount": 50},
    {"store": "Albi Online", "url": "https://albionline.com/", "card_selector": "[class*='product'], .product-card, article, a[href*='/products/']", "min_discount": 50},

    # --- FINLAND (Earbuds / Nappikuulokkeet only) ---
    {"store": "Verkkokauppa FI", "url": "https://www.verkkokauppa.com/fi/catalog/earbuds/nappikuulokkeet", "card_selector": "article, [data-product-id], [class*='product']", "min_discount": 35, "earbuds_only": True},
    {"store": "Gigantti FI", "url": "https://www.gigantti.fi/tv-aani-ja-alykoti/kuulokkeet-ja-kaiuttimet/kuulokkeet/nappikuulokkeet", "card_selector": "[class*='product'], article", "min_discount": 35, "earbuds_only": True},
    {"store": "Power FI", "url": "https://www.power.fi/c/3232/tv-ja-aani/kuulokkeet/nappikuulokkeet/", "card_selector": "[class*='product'], article", "min_discount": 35, "earbuds_only": True},
    {"store": "Prisma FI", "url": "https://www.prisma.fi/kategoriat/1088/nappikuulokkeet", "card_selector": "[class*='product'], article", "min_discount": 35, "earbuds_only": True},
    {"store": "Hintaopas FI", "url": "https://hintaopas.fi/c/kuulokkeet?3336=49412", "card_selector": "[class*='product'], article", "min_discount": 35, "earbuds_only": True},

    # --- GREECE (60% upwards) ---
    {"store": "Plaisio GR", "url": "https://www.plaisio.gr/list/statusFlags--BlackFriday", "card_selector": "[class*='product'], .product-item, article", "min_discount": 60},
    {"store": "BestPrice GR", "url": "https://www.bestprice.gr/black-friday", "card_selector": "[class*='product'], .p-item, article", "min_discount": 60},
    {"store": "Public GR", "url": "https://www.public.gr/root/black-friday", "card_selector": "[class*='product'], .product-card, article", "min_discount": 60},
]

ELECTRONICS_KEYWORDS = [
    "laptop", "macbook", "monitor", "ssd", "nvme", "ram", "gpu", "rtx",
    "phone", "celular", "iphone", "samsung", "galaxy", "xiaomi", "redmi", "κινητό",
    "tablet", "ipad", "watch", "tv", "televizor", "oled", "qled", "uhd", "τηλεόραση",
    "android box", "tv box", "mi box", "google tv", "chromecast", "shield", "fire tv", "apple tv", "streaming",
    "speaker", "boks", "earbud", "nappikuulokkeet", "in-ear", "tws", "airpods", "galaxy buds",
    "ps5", "playstation", "nintendo", "switch", "gaming", "mouse", "tastier", "keyboard",
    "router", "wi-fi", "wifi", "camera", "kamera", "lens", "lente",
    "charger", "karikues", "usb", "hdmi", "ups", "shelly", "smart", "box", "powerbank",
]

EARBUD_KEYWORDS = [
    "earbud", "nappikuulokkeet", "in-ear", "in ear", "tws", "true wireless",
    "airpods", "galaxy buds", "wf-c", "wf-1000", "wave beam", "tune beam",
    "vibe beam", "wave flex", "tune flex", "freebuds", "redmi buds", "ear (a)", "ear (2)",
]

UI_NOISE_PATTERNS = re.compile(
    r"^(black\s*friday|go\s*for\s*more|σύγκρινέ\s*το|προσθήκη.*|παράδοση.*|διαθέσιμο|μη\s*διαθέσιμο|κωδ\.\s*πλαίσιο.*|δωροεπιταγή.*|shto\s*në\s*shportë|zgjidhni\s*opsione|me\s*te\s*shiturat|lisää\s*ostoskoriin|vertailuun)$",
    re.IGNORECASE,
)


def is_excluded(text: str, url: str) -> bool:
    haystack = f"{text} {url}".lower()
    if any(oos in haystack for oos in OUT_OF_STOCK_KEYWORDS):
        return True
    if any(oe in haystack for oe in OVER_EAR_KEYWORDS):
        return True
    return any(bad in haystack for bad in EXCLUDED_KEYWORDS)


def is_tech(title: str, url: str) -> bool:
    haystack = f"{title} {url}".lower()
    return any(kw in haystack for kw in ELECTRONICS_KEYWORDS)


def parse_number(raw: str) -> float | None:
    cleaned = raw.strip()
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        parts = cleaned.split(",")
        if len(parts[-1]) == 2:
            cleaned = cleaned.replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "." in cleaned:
        parts = cleaned.split(".")
        if len(parts[-1]) == 3:
            cleaned = cleaned.replace(".", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def strip_savings_and_installments(text: str) -> str:
    # 1. Strip savings labels in GR, AL, EN, and FI ("Säästä 50 €", "Alennus 40 €", "Etusi 30 €")
    cleaned = re.sub(
        r"(?:κέρδος|έκπτωση|όφελος|kurseni|zbritje|save|säästä|alennus|etusi|hyöty)\s*:?\s*[\d.,]+\s*(?:ALL|Lekë|Lek|€|EUR)?",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    # 2. Strip explicit negative discount amounts ("-40 €", "−40,00 €", "–40 €")
    cleaned = re.sub(
        r"[-−–]\s*[\d.,]+\s*(?:ALL|Lekë|Lek|€|EUR)",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )
    # 3. Strip monthly installments ("5,99 €/kk", "12 €/μήνα", "1500 ALL/muaj")
    cleaned = re.sub(
        r"[\d.,]+\s*(?:ALL|Lekë|Lek|€|EUR)\s*/\s*(?:kk|kuukausi|μήνα|μηνα|muaj|month)",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned


def parse_prices_and_eur(text: str) -> tuple[str, float | None, list[float]]:
    sanitized = strip_savings_and_installments(text)
    matches = re.findall(
        r"(\d[\d.,]*)\s*(ALL|Lekë|Lek|€|EUR)(?![a-zA-Z])|(?:€|EUR)\s*(\d[\d.,]*)",
        sanitized,
        re.IGNORECASE,
    )
    parsed = []
    seen_vals = set()
    for num1, curr, num2 in matches:
        raw_num = num1 or num2
        currency = (curr or "€").upper()
        val = parse_number(raw_num)
        if val is None:
            continue
        is_all = currency in {"ALL", "LEKË", "LEK"}
        eur_val = round((val / ALL_PER_EUR) if is_all else val, 2)

        if eur_val < MIN_VALID_PRICE_EUR or eur_val in seen_vals:
            continue
        seen_vals.add(eur_val)

        label = f"{int(round(val)):,} ALL" if is_all else f"€{val:,.2f}"
        parsed.append((eur_val, label))

    if not parsed:
        return "", None, []

    lowest = min(parsed, key=lambda x: x[0])
    eur_values = [p[0] for p in parsed]
    return lowest[1], lowest[0], eur_values


def extract_discount(text: str, eur_prices: list[float]) -> int:
    # 1. Explicit percentage badges (supports -59%, 49,23%, 60% off)
    pct_matches = re.findall(r"(?<!\d)(\d{2})(?:[.,]\d+)?\s*%", text)
    valid = [int(m) for m in pct_matches if 5 <= int(m) <= 95]
    if valid:
        return max(valid)

    # 2. Fallback: only compute from original vs sale price when EXACTLY 2 distinct prices exist
    if len(eur_prices) == 2:
        high, low = max(eur_prices), min(eur_prices)
        if high > low >= MIN_VALID_PRICE_EUR:
            calc = round(((high - low) / high) * 100)
            if 5 <= calc <= 75:
                return calc
    return 0


def classify_bucket(deal: dict) -> str:
    if deal["discount"] >= INSANE_DISCOUNT:
        return "🚨 INSANE DEALS (-80%+)"
    if deal["wishlist"]:
        return "🎯 WISHLIST, EARBUDS & TV BOXES"
    if deal["is_tech"]:
        return "💻 ELECTRONICS & TECH"
    return "📦 OTHER GEAR (≤ €50)"


def load_seen() -> dict:
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError:
            return {}
    return {}


def save_seen(data: dict) -> None:
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def parse_first_seen(value) -> datetime | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value)
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    return None


def is_within_resend_window(value, now: datetime) -> bool:
    first_seen = parse_first_seen(value)
    if first_seen is None:
        return False
    return (now - first_seen) <= timedelta(hours=RESEND_WINDOW_HOURS)


COLOR_WORDS_RE = re.compile(
    r"\b(?:"
    # English
    r"black|white|silver|gold|rose|pink|blue|red|green|gray|grey|purple|violet|"
    r"orange|yellow|beige|brown|navy|graphite|grafir|titanium|midnight|starlight|"
    r"lavender|mint|coral|lilac|turquoise|cream|ivory|champagne|bronze|copper|"
    r"burgundy|charcoal|teal|cyan|magenta|sand|olive|"
    # Albanian
    r"e\s+zez[eë]|i\s+zi|t[eë]\s+zeza|e\s+bardh[eë]|i\s+bardh[eë]|t[eë]\s+bardha|"
    r"roze|vjollc[eë]|gri|blu|e\s+kuqe|i\s+kuq|jeshile|e\s+gjelb[eë]r|portokalli|"
    r"e\s+verdh[eë]|argjend(?:t[eë])?|bezh[eë]|kafe|e\s+kaft[eë]|ari|"
    # Finnish
    r"musta|valkoinen|hopea|kulta|sininen|punainen|vihre[aä]|harmaa|"
    r"vaaleanpunainen|violetti|liila|oranssi|keltainen|turkoosi|ruskea|"
    r"grafiitti|tummanharmaa|vaaleansininen|tummansininen|"
    # Greek
    r"μαύρο|λευκό|άσπρο|ασημί|χρυσό|μπλε|κόκκινο|πράσινο|γκρι|ροζ|μωβ|πορτοκαλί|κίτρινο"
    r")\b",
    re.IGNORECASE,
)


def normalize_product_title(title: str) -> str:
    cleaned = COLOR_WORDS_RE.sub(" ", title.lower())
    cleaned = re.sub(r"[^\w]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


async def post_telegram_text(client: httpx.AsyncClient, token: str, chat_id: str, text: str) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    resp = await client.post(
        url,
        json={
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
    )
    if resp.status_code >= 400:
        print(f"Telegram API error {resp.status_code}: {resp.text}")
        resp.raise_for_status()


async def send_telegram(grouped_deals: dict[str, list[dict]]) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("Telegram secrets not set; skipping push notification.")
        return

    bucket_order = [
        "🚨 INSANE DEALS (-80%+)",
        "🎯 WISHLIST, EARBUDS & TV BOXES",
        "💻 ELECTRONICS & TECH",
        "📦 OTHER GEAR (≤ €50)",
    ]

    async with httpx.AsyncClient(timeout=20) as client:
        for bucket in bucket_order:
            items = grouped_deals.get(bucket, [])
            if not items:
                continue

            items.sort(key=lambda x: x["discount"], reverse=True)
            safe_bucket = html.escape(bucket)
            lines = [f"<b>{safe_bucket} ({len(items)})</b>"]
            for d in items:
                badge = (
                    f"<b>-{d['discount']}%</b>"
                    if d["discount"] > 0
                    else f"<b>{html.escape(str(d['wishlist']))}</b>"
                )
                price = f" • <b>{html.escape(d['price'])}</b>" if d["price"] else ""
                safe_store = html.escape(d["store"])
                safe_title = html.escape(d["title"])
                safe_url = html.escape(d["url"], quote=True)
                lines.append(f'• {badge} | {safe_store} | <a href="{safe_url}">{safe_title}</a>{price}')

            chunk = ""
            for line in lines:
                if len(chunk) + len(line) + 1 > 3800:
                    await post_telegram_text(client, token, chat_id, chunk)
                    chunk = f"<b>{safe_bucket} (cont.)</b>\n{line}"
                else:
                    chunk = f"{chunk}\n{line}" if chunk else line
            if chunk:
                await post_telegram_text(client, token, chat_id, chunk)


async def scrape_store(page, target: dict) -> list[dict]:
    store = target["store"]
    base_url = target["url"]
    min_disc = target.get("min_discount", DEFAULT_MIN_DISCOUNT)
    earbuds_only = target.get("earbuds_only", False)
    print(f"Scanning {store} ({base_url}) [min -{min_disc}%]...")

    try:
        await page.goto(base_url, wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(4500)
        await page.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
        await page.wait_for_timeout(1500)
    except Exception as exc:
        print(f"Failed loading {store}: {exc}")
        return []

    raw_cards = await page.eval_on_selector_all(
        target["card_selector"],
        """els => els.map(el => {
            const anchor = el.tagName === 'A' ? el : el.querySelector('a[href]');
            return {
                text: (el.innerText || '').trim(),
                href: anchor ? anchor.getAttribute('href') : ''
            };
        })""",
    )

    deals = []
    seen_urls = set()
    for card in raw_cards:
        text = card.get("text", "")
        href = card.get("href", "")
        if not text or not href or href.startswith("#") or "javascript:" in href:
            continue

        full_url = urljoin(base_url, href)
        if full_url in seen_urls:
            continue
        seen_urls.add(full_url)

        if is_excluded(text, full_url):
            continue

        lines = [
            l.strip()
            for l in text.splitlines()
            if len(l.strip()) > 6
            and "%" not in l
            and "κέρδος" not in l.lower()
            and "säästä" not in l.lower()
            and not UI_NOISE_PATTERNS.match(l.strip())
            and not re.match(r"^[\d.,\s]+(ALL|Lekë|Lek|€|EUR)?$", l.strip(), re.IGNORECASE)
        ]
        title = lines[0][:75] if lines else full_url.split("/")[-1][:75]

        price_label, price_eur, eur_prices = parse_prices_and_eur(text)
        discount = extract_discount(text, eur_prices)
        tech_flag = is_tech(f"{title} {text}", full_url)

        title_lower = f"{title} {full_url}".lower()
        wishlist_hit = next((w for w in WISHLIST if w in title_lower), None)

        is_earbud = any(k in title_lower for k in EARBUD_KEYWORDS)
        if earbuds_only and not is_earbud:
            continue

        if is_earbud:
            if price_eur is None or price_eur > EARBUD_MAX_EUR:
                continue
            if discount >= 25:
                wishlist_hit = "earbuds ≤6000 ALL"

        if not tech_flag and not wishlist_hit:
            if price_eur is None or price_eur > NON_TECH_MAX_EUR:
                continue

        if discount >= min_disc or wishlist_hit:
            deals.append(
                {
                    "store": store,
                    "title": title,
                    "discount": discount,
                    "price": price_label,
                    "price_eur": price_eur,
                    "wishlist": wishlist_hit,
                    "is_tech": tech_flag,
                    "url": full_url,
                }
            )
    print(f"  -> Found {len(deals)} matching deals on {store} (from {len(raw_cards)} raw cards)")
    return deals


async def launch_browser(p):
    launch_args = [
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--disable-blink-features=AutomationControlled",
    ]
    if os.getenv("GITHUB_ACTIONS"):
        try:
            return await p.chromium.launch(channel="chrome", headless=True, args=launch_args)
        except Exception as exc:
            print(f"System chrome failed ({exc}), falling back to bundled chromium...")
    return await p.chromium.launch(headless=True, args=launch_args)


def select_deals_to_notify(
    all_deals: list[dict],
    seen: dict,
    now: datetime,
) -> tuple[dict[str, list[dict]], int, int]:
    grouped = defaultdict(list)
    included_keys = set()
    included_variants = set()
    new_count = 0
    recent_seen_count = 0
    now_iso = now.replace(microsecond=0).isoformat()

    for d in all_deals:
        key = f"{d['store']}|{d['url']}|{d['discount']}"
        if key in included_keys:
            continue

        price_key = d.get("price_eur") if d.get("price_eur") is not None else d.get("price", "")
        variant_key = (d["store"], normalize_product_title(d["title"]), price_key)
        is_duplicate_variant = variant_key in included_variants

        if key not in seen:
            seen[key] = now_iso
            included_keys.add(key)
            if not is_duplicate_variant:
                included_variants.add(variant_key)
                grouped[classify_bucket(d)].append(d)
                new_count += 1
        elif is_within_resend_window(seen[key], now):
            included_keys.add(key)
            if not is_duplicate_variant:
                included_variants.add(variant_key)
                grouped[classify_bucket(d)].append(d)
                recent_seen_count += 1

    return grouped, new_count, recent_seen_count


async def main() -> None:
    seen = load_seen()
    all_deals = []

    async with async_playwright() as p:
        browser = await launch_browser(p)
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="fi-FI",
            viewport={"width": 1366, "height": 900},
        )
        await context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        page = await context.new_page()
        await page.route(
            "**/*",
            lambda route: route.abort()
            if route.request.resource_type in {"image", "media", "font", "stylesheet"}
            else route.continue_(),
        )
        for target in TARGETS:
            all_deals.extend(await scrape_store(page, target))
        await browser.close()

    now = datetime.now(timezone.utc)
    grouped_deals, new_count, recent_seen_count = select_deals_to_notify(all_deals, seen, now)
    total_count = new_count + recent_seen_count

    if total_count:
        await send_telegram(grouped_deals)
        if new_count:
            save_seen(seen)
        print(
            f"\nSent {total_count} deals "
            f"({new_count} new, {recent_seen_count} seen within {RESEND_WINDOW_HOURS}h)."
        )
    else:
        print(f"\nNo new deals or deals seen within the last {RESEND_WINDOW_HOURS}h.")


if __name__ == "__main__":
    asyncio.run(main())

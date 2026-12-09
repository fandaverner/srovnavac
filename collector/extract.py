"""Vytahování produktů a cen z HTML.

Pořadí metod:
1. strukturovaná data schema.org v JSON-LD (Product, ItemList) – většina e-shopů,
2. specifické šablony velkých obchodů (Alza, Datart), když JSON-LD chybí
   nebo je neúplné,
3. microdata (`itemprop="price"`) a meta značky `product:price:amount`.
"""

from __future__ import annotations

import html as html_lib
import json
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup, Tag


@dataclass
class Offer:
    name: str
    url: str
    price: float
    currency: str = "CZK"
    image: str | None = None
    shop: str = ""
    gtin: str | None = None
    available: bool | None = None  # None = obchod dostupnost neuvádí


# ---------------------------------------------------------------- pomocníci

_PRICE_RE = re.compile(r"\d[\d\s  .,']*")


def parse_price(value: object) -> float | None:
    """Převede '24 590,-', '15 990 Kč', '1.299,90', 15990 na číslo."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    match = _PRICE_RE.search(str(value))
    if not match:
        return None
    text = re.sub(r"[\s  ']", "", match.group(0)).rstrip(".,")
    if "," in text and "." in text:
        # poslední oddělovač je desetinný
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        head, _, tail = text.rpartition(",")
        text = f"{head.replace(',', '')}.{tail}" if len(tail) in (1, 2) else text.replace(",", "")
    elif "." in text:
        head, _, tail = text.rpartition(".")
        if len(tail) == 3:  # tisícový oddělovač
            text = text.replace(".", "")
    try:
        price = float(text)
    except ValueError:
        return None
    return price if price > 0 else None


def canonical_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme or "https", parts.netloc.lower(), parts.path, "", ""))


def shop_of(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(text or "")).strip()


def _first_image(value: object) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and value:
        return _first_image(value[0])
    if isinstance(value, dict):
        return value.get("url") or value.get("contentUrl")
    return None


_SOLD_OUT = ("outofstock", "soldout", "discontinued")
_IN_STOCK = ("instock", "instoreonly", "onlineonly", "limitedavailability", "preorder", "presale", "backorder")


def _availability(offers: object) -> bool | None:
    """schema.org availability → True / False / None (neuvedeno)."""
    if isinstance(offers, list):
        values = [_availability(o) for o in offers]
        if True in values:
            return True
        return False if False in values else None
    if isinstance(offers, dict):
        value = str(offers.get("availability") or "").lower().rsplit("/", 1)[-1]
        if any(v in value for v in _SOLD_OUT):
            return False
        if any(v in value for v in _IN_STOCK):
            return True
    return None


def _gtin(node: dict) -> str | None:
    offers = node.get("offers") if isinstance(node.get("offers"), dict) else {}
    for source in (node, offers):
        for key in ("gtin13", "gtin", "gtin14", "gtin12", "gtin8", "ean"):
            value = re.sub(r"\D", "", str(source.get(key) or ""))
            if len(value) in (8, 12, 13, 14) and set(value) != {"0"}:
                return value.zfill(13) if len(value) == 12 else value
    return None


def _types(node: dict) -> set[str]:
    t = node.get("@type")
    if isinstance(t, list):
        return {str(x) for x in t}
    return {str(t)} if t else set()


# ---------------------------------------------------------------- JSON-LD


def _json_ld_nodes(soup: BeautifulSoup) -> list[dict]:
    nodes: list[dict] = []

    def walk(obj: object) -> None:
        if isinstance(obj, list):
            for item in obj:
                walk(item)
        elif isinstance(obj, dict):
            nodes.append(obj)
            if "@graph" in obj:
                walk(obj["@graph"])

    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or script.get_text() or ""
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            # některé obchody vkládají neescapované konce řádků do řetězců
            try:
                data = json.loads(re.sub(r"[\r\n\t]+", " ", raw))
            except json.JSONDecodeError:
                continue
        walk(data)
    return nodes


def _offer_price(offers: object) -> tuple[float | None, str]:
    if isinstance(offers, list):
        prices = [_offer_price(o) for o in offers]
        prices = [p for p in prices if p[0] is not None]
        return min(prices, key=lambda p: p[0]) if prices else (None, "CZK")
    if isinstance(offers, dict):
        currency = offers.get("priceCurrency") or "CZK"
        for key in ("price", "lowPrice"):
            price = parse_price(offers.get(key))
            if price:
                return price, currency
        spec = offers.get("priceSpecification")
        if spec:
            return _offer_price(spec if isinstance(spec, (list, dict)) else None)
    return None, "CZK"


def _offer_from_product(node: dict, base_url: str) -> Offer | None:
    price, currency = _offer_price(node.get("offers"))
    name = _clean(node.get("name"))
    if not price or not name:
        return None
    url = node.get("url") or node.get("@id") or ""
    if isinstance(node.get("offers"), dict) and not url:
        url = node["offers"].get("url", "")
    url = urljoin(base_url, url) if url else base_url
    image = _first_image(node.get("image"))
    return Offer(
        name=name,
        url=canonical_url(url),
        price=price,
        currency=currency,
        image=urljoin(base_url, image) if image else None,
        shop=shop_of(base_url),
        gtin=_gtin(node),
        available=_availability(node.get("offers")),
    )


def _json_ld_listing(nodes: list[dict], base_url: str) -> list[Offer]:
    offers: list[Offer] = []
    for node in nodes:
        if "ItemList" not in _types(node):
            continue
        for element in node.get("itemListElement") or []:
            if not isinstance(element, dict):
                continue
            item = element.get("item", element)
            if isinstance(item, dict) and "Product" in _types(item):
                offer = _offer_from_product(item, base_url)
                if offer:
                    offers.append(offer)
    return offers


# ---------------------------------------------------------------- šablony obchodů


def _img_src(img: Tag | None, base_url: str) -> str | None:
    if img is None:
        return None
    for attr in ("data-src", "src"):
        value = img.get(attr)
        if value and not value.startswith("data:"):
            return urljoin(base_url, value)
    srcset = img.get("srcset") or img.get("data-srcset")
    if srcset:
        return urljoin(base_url, srcset.split(",")[0].strip().split(" ")[0])
    return None


def _alza_listing(soup: BeautifulSoup, base_url: str) -> list[Offer]:
    offers = []
    for box in soup.select("div.box.browsingitem"):
        link = box.select_one("a.name") or box.select_one("a.browsinglink[href]")
        price_el = box.select_one(".js-price-box__primary-price__value") or box.select_one(
            ".price-box__price, .ads-pb__price, span.price"
        )
        price = parse_price(price_el.get_text()) if price_el else None
        if not link or not price:
            continue
        offers.append(
            Offer(
                name=_clean(link.get_text()),
                url=canonical_url(urljoin(base_url, link["href"])),
                price=price,
                image=_img_src(box.select_one(".bi img, img"), base_url),
                shop=shop_of(base_url),
            )
        )
    return offers


def _datart_listing(soup: BeautifulSoup, base_url: str) -> list[Offer]:
    offers = []
    for box in soup.select(".product-box[data-gtm-data-product]"):
        try:
            data = json.loads(box["data-gtm-data-product"])
        except (json.JSONDecodeError, KeyError):
            continue
        link = box.select_one(".item-title a[href]") or box.select_one("a[href]")
        price = parse_price(data.get("price"))
        if not link or not price:
            continue
        image = None
        for img in box.find_all("img"):
            src = _img_src(img, base_url)
            if src and "/estitky/" not in src and "/ilustrace/" not in src:
                image = src
                break
        offers.append(
            Offer(
                name=_clean(data.get("item_name") or link.get("title") or link.get_text()),
                url=canonical_url(urljoin(base_url, link["href"])),
                price=price,
                image=image,
                shop=shop_of(base_url),
            )
        )
    return offers


def _kavovary_listing(soup: BeautifulSoup, base_url: str) -> list[Offer]:
    """Kávovary.cz (nový web od 12/2026): karty .kv-product, cena s DPH v .kv-price__main.
    JSON-LD ItemList tam ceny nemá."""
    offers = []
    for card in soup.select(".kv-product"):
        link = card.select_one("a.kv-product__link[href]") or card.select_one('a[href*="/produkt/"]')
        name_el = card.select_one(".kv-product__name")
        price_el = card.select_one(".kv-price__main")
        price = parse_price(_clean(price_el.get_text())) if price_el else None
        if not link or not name_el or not price:
            continue
        img = card.select_one("img.kv-product__img") or card.select_one("img")
        available = True if card.select_one(".kv-avail--in") else None  # vyprodání neznáme jistě
        offers.append(
            Offer(
                name=_clean(name_el.get_text()),
                url=canonical_url(urljoin(base_url, link["href"])),
                price=price,
                image=_img_src(img, base_url),
                shop=shop_of(base_url),
                available=available,
            )
        )
    return offers


SHOP_LISTING_PARSERS = {
    "alza.cz": _alza_listing,
    "alza.sk": _alza_listing,
    "datart.cz": _datart_listing,
    "datart.sk": _datart_listing,
    "kavovary.cz": _kavovary_listing,
}


# ---------------------------------------------------------------- veřejné API


def extract_listing(html: str, base_url: str) -> list[Offer]:
    """Produkty z výpisu kategorie. Vrací unikátní nabídky podle URL."""
    soup = BeautifulSoup(html, "html.parser")
    found: dict[str, Offer] = {}

    def merge(items: list[Offer]) -> None:
        for offer in items:
            current = found.get(offer.url)
            if current is None:
                found[offer.url] = offer
            elif not current.image and offer.image:
                current.image = offer.image

    merge(_json_ld_listing(_json_ld_nodes(soup), base_url))
    parser = SHOP_LISTING_PARSERS.get(shop_of(base_url))
    if parser:
        merge(parser(soup, base_url))
    if not found:
        for el in soup.select('[itemtype*="schema.org/Product"]'):
            offer = _microdata_product(el, base_url)
            if offer:
                merge([offer])
    return list(found.values())


def _microdata_product(el: Tag, base_url: str) -> Offer | None:
    name_el = el.select_one('[itemprop="name"]')
    price_el = el.select_one('[itemprop="price"], [itemprop="lowPrice"]')
    if not name_el or not price_el:
        return None
    price = parse_price(price_el.get("content") or price_el.get_text())
    if not price:
        return None
    url_el = el.select_one('a[itemprop="url"], link[itemprop="url"], a[href]')
    url = urljoin(base_url, url_el.get("href")) if url_el and url_el.get("href") else base_url
    img_el = el.select_one('[itemprop="image"]')
    image = None
    if img_el is not None:
        image = img_el.get("content") or img_el.get("href") or _img_src(img_el, base_url)
    return Offer(
        name=_clean(name_el.get("content") or name_el.get_text()),
        url=canonical_url(url),
        price=price,
        image=urljoin(base_url, image) if image else None,
        shop=shop_of(base_url),
    )


def extract_product(html: str, url: str) -> Offer | None:
    """Jeden produkt ze stránky detailu."""
    soup = BeautifulSoup(html, "html.parser")
    for node in _json_ld_nodes(soup):
        if "Product" in _types(node) or "ProductGroup" in _types(node):
            offer = _offer_from_product({**node, "url": url}, url)
            if offer:
                return offer
    micro = soup.select_one('[itemtype*="schema.org/Product"]')
    if micro:
        offer = _microdata_product(micro, url)
        if offer:
            offer.url = canonical_url(url)
            return offer

    def meta(*names: str) -> str | None:
        for name in names:
            tag = soup.find("meta", attrs={"property": name}) or soup.find(
                "meta", attrs={"name": name}
            )
            if tag and tag.get("content"):
                return tag["content"]
        return None

    price = parse_price(meta("product:price:amount", "og:price:amount"))
    title = meta("og:title") or (soup.title.get_text() if soup.title else "")
    if price and title:
        return Offer(
            name=_clean(title),
            url=canonical_url(url),
            price=price,
            currency=meta("product:price:currency", "og:price:currency") or "CZK",
            image=meta("og:image"),
            shop=shop_of(url),
        )
    return None


def next_page_url(html: str, base_url: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    tag = soup.find("link", rel="next") or soup.find("a", rel="next")
    if tag and tag.get("href"):
        return urljoin(base_url, tag["href"])
    return None


def guess_page_url(base_url: str, page: int) -> str:
    """Záložní stránkování pro známé obchody, když chybí rel=next."""
    shop = shop_of(base_url)
    parts = urlsplit(base_url)
    if shop.startswith("alza."):
        path = re.sub(r"(-p\d+)?\.htm$", f"-p{page}.htm", parts.path)
        return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))
    query = re.sub(r"(^|&)page=\d+", "", parts.query).strip("&")
    query = f"{query}&page={page}" if query else f"page={page}"
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))

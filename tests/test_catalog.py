"""Druh, značka, párování modelů napříč obchody, stav produktů a hlídání struktury kategorií."""

import json
from datetime import date, timedelta

import pytest

from collector import anomaly, catalog
from collector.extract import extract_listing, extract_product
from collector.run import build, product_status, run, structure_warning

from .test_collector import FakeFetcher, make_root, series


def d(name, shop="mp.cz"):
    return catalog.describe(name, shop)


def same(a, b):
    return catalog.compatible(d(*a) if isinstance(a, tuple) else d(a), d(*b) if isinstance(b, tuple) else d(b))


# ------------------------------------------------------------------ párování


@pytest.mark.parametrize(
    "a,b",
    [
        ("Samsung Galaxy S26 Ultra 12GB/256GB Cobalt Violet", ("Mobilní telefon Samsung Galaxy S26 Ultra 5G 12 GB / 256 GB (SM-S948B) černý", "datart.cz")),
        ("Apple iPhone 17 Pro 256GB kosmicky oranžová", ("iPhone 17 Pro", "istyle.cz")),
        ("Apple iPhone 16, 128GB růžová", ("Apple iPhone 16 128GB Black", "imobily.eu")),
        ("Xiaomi Redmi Note 17 Pro 5G 8GB/512GB Black", ("Xiaomi Redmi Note 17 Pro 5G/8GB/512GB/Purple", "comfor.cz")),
        ("Apple Watch SE 3 40mm Hvězdně bílé, Pískový S", ("Apple Watch SE 3 (2026) 40mm Hvězdně bílý hliník", "softcom.cz")),
        ("Apple iPad Air 11 (2026) 128GB Wi-Fi vesmírně šedý", ("Apple iPad Air 11 2026 WiFi 128GB fialový", "k24.cz")),
        ("Samsung Galaxy S26+ 12GB/256GB Sky Blue", ("Mobilní telefon Samsung Galaxy S26+ 5G 12 GB / 256 GB modrý", "datart.cz")),
    ],
)
def test_same_model_across_shops(a, b):
    assert same(a, b)


@pytest.mark.parametrize(
    "a,b",
    [
        ("Samsung Galaxy S26 12GB/256GB Black", "Samsung Galaxy S26 Ultra 12GB/256GB Black"),
        ("Samsung Galaxy S26 12GB/256GB Black", "Samsung Galaxy S26 12GB/512GB Black"),
        ("Apple iPhone 17 Pro 256GB černá", "Apple iPhone 17 Pro Max 256GB černá"),
        ("Xiaomi Redmi Note 17 6GB/256GB Black", "Xiaomi Redmi Note 17 5G 6GB/256GB Black"),
        ("Apple Watch SE 3 40mm Hvězdně bílé", "Apple Watch SE 3 44mm Hvězdně bílé"),
        ("Apple iPad Pro 13 (2025) Wi-Fi 256GB stříbrný", "Apple iPad Pro 13 (2025) Wi-Fi + Cellular 256GB stříbrný"),
        ("Apple Watch Series 11 42mm GPS", "Apple Watch Series 11 42mm GPS + Cellular"),
    ],
)
def test_different_variants_do_not_match(a, b):
    assert not same(a, b)


def test_accessories_and_unknown_brands_are_not_matched():
    assert d("Kabel Apple USB-C / Lightning (1m)")["model"] is None
    assert d("Gran Turismo 7 - PS5")["model"] is None
    assert d("Sluchátka Apple AirPods (4. generace)")["kind"] == "Sluchátka a audio"


def test_kind_falls_back_to_watch():
    w = [{"type": "category", "name": "Kávovary a espressa – Kávovary.cz", "url": "https://www.kavovary.cz/59-kavovary"}]
    assert catalog.kind_of("Gaggia Classic Up – černá", w) == "Kávovary"
    assert catalog.brand_of("iPhone 17", "istyle.cz") == "Apple"


def test_gtin_wins_over_name():
    a = catalog.describe("Samsung Galaxy A57 8GB/256GB Awesome Navy", "mp.cz", gtin="8806095000001")
    b = catalog.describe("Galaxy A57 5G 256 GB modrý", "softcom.cz", gtin="8806095000001")
    c = catalog.describe("Samsung Galaxy A57 8GB/256GB Awesome Lilac", "mp.cz", gtin="8806095000002")
    assert catalog.compatible(a, b) and not catalog.compatible(a, c)


# ------------------------------------------------------------------ extrakce dostupnosti a EAN


LISTING = """
<script type="application/ld+json">{"@type":"ItemList","itemListElement":[
 {"@type":"ListItem","item":{"@type":"Product","name":"Telefon A","url":"/a","gtin13":"8806095000001",
   "offers":{"@type":"Offer","price":"9990","availability":"https://schema.org/InStock"}}},
 {"@type":"ListItem","item":{"@type":"Product","name":"Telefon B","url":"/b",
   "offers":{"@type":"Offer","price":"5990","availability":"http://schema.org/OutOfStock"}}},
 {"@type":"ListItem","item":{"@type":"Product","name":"Telefon C","url":"/c","offers":{"price":"4990"}}}
]}</script>"""


def test_availability_and_gtin_from_json_ld():
    offers = {o.name: o for o in extract_listing(LISTING, "https://shop.cz/kategorie")}
    assert offers["Telefon A"].available is True and offers["Telefon A"].gtin == "8806095000001"
    assert offers["Telefon B"].available is False
    assert offers["Telefon C"].available is None and offers["Telefon C"].gtin is None
    product = extract_product(
        '<script type="application/ld+json">{"@type":"Product","name":"X","gtin":"0194253000000",'
        '"offers":[{"price":100,"availability":"SoldOut"}]}</script>',
        "https://shop.cz/x",
    )
    assert product.available is False and product.gtin == "0194253000000"


# ------------------------------------------------------------------ stav produktu


def item(history, **kw):
    return {"history": history, "first_seen": history[0][0], "last_seen": history[-1][0], "sources": ["w"], **kw}


def test_product_status():
    t = "2026-12-03"
    assert product_status(item([[t, 100]]), t, {"w": True}) == "new"
    assert product_status(item([["2026-12-02", 100], [t, 90]]), t, {"w": True}) == "price_down"
    assert product_status(item([["2026-12-02", 100], [t, 110]]), t, {"w": True}) == "price_up"
    assert product_status(item([["2026-12-02", 100], [t, 100]]), t, {"w": True}) == "ok"
    assert product_status(item([["2026-12-02", 100], [t, 90]], available=False), t, {"w": True}) == "sold_out"
    assert product_status(item([["2026-12-02", 100]]), t, {"w": True}) == "missing"
    assert product_status(item([["2026-12-02", 100]]), t, {"w": False}) == "fetch_failed"


# ------------------------------------------------------------------ struktura kategorie


def test_structure_warning():
    hist = [["2026-12-0%d" % i, 36] for i in range(1, 6)]
    assert structure_warning(hist, 34, {}) is None
    assert "obvykle kolem 36" in structure_warning(hist, 5, {})
    assert structure_warning([], 5, {}) is None  # bez historie se neporovnává
    pages = [["2026-12-0%d" % i, 60] for i in range(1, 6)]
    assert "1 z 3 stránek" in structure_warning(pages, 40, {"pages_wanted": 3, "pages_fetched": 1})


# ------------------------------------------------------------------ delší historie


def test_reason_mentions_cheaper_price_a_year_ago():
    hist = series([15000] + [20000] * 120 + [16500])
    hit = anomaly.evaluate(hist, hist[-1][0], anomaly.Rule(min_drop_pct=10, sigma_k=3, min_history=5))
    assert hit and hit.cheaper_before == 15000 and "stál jen 15 000 Kč" in hit.reason


def test_reason_mentions_long_low():
    hist = series([20000] * 120 + [16500])
    hit = anomaly.evaluate(hist, hist[-1][0], anomaly.Rule(min_drop_pct=10, sigma_k=3, min_history=5))
    assert hit and "nejnižší cena za celých 120 dní" in hit.reason
    assert anomaly.stats(hist, hist[-1][0])["min90"] == 16500


# ------------------------------------------------------------------ srovnání obchodů v indexu


def listing(*products):
    items = ",".join(
        '{"@type":"ListItem","item":{"@type":"Product","name":"%s","url":"%s","offers":{"price":"%s"}}}' % p
        for p in products
    )
    return '<script type="application/ld+json">{"@type":"ItemList","itemListElement":[%s]}</script>' % items


def test_index_has_compare_status_and_counts(tmp_path):
    a, b = "https://a.cz/mobily", "https://b.cz/telefony"
    root = make_root(
        tmp_path,
        [
            {"id": "wa", "type": "category", "name": "Mobily A", "url": a, "pages": 1},
            {"id": "wb", "type": "category", "name": "Telefony B", "url": b, "pages": 1},
        ],
    )
    page_a = listing(("Samsung Galaxy S26 12GB/256GB Black", "/s26", 18490), ("Apple iPhone 17 256GB černá", "/i17", 24690))
    page_b = listing(("Mobilní telefon Samsung Galaxy S26 5G 12 GB / 256 GB černý", "/s26", 19990))
    start = date(2026, 11, 25)
    for i in range(8):
        run(root, today=(start + timedelta(days=i)).isoformat(), fetcher=FakeFetcher({a: page_a, b: page_b}))
    # b selže, a ztratí iPhone
    run(root, today="2026-12-03", fetcher=FakeFetcher({a: listing(("Samsung Galaxy S26 12GB/256GB Black", "/s26", 18490))}))

    index = json.loads((root / "data" / "index.json").read_text())
    def by(shop, prefix):
        return next(p for p in index["products"] if p["shop"] == shop and p["name"].startswith(prefix))

    s26_a, s26_b, iphone = by("a.cz", "Samsung Galaxy S26"), by("b.cz", "Mobilní telefon Samsung"), by("a.cz", "Apple iPhone")
    assert s26_a["kind"] == "Telefony" and s26_a["brand"] == "Samsung"
    assert s26_a["status"] == "ok" and iphone["status"] == "missing" and s26_b["status"] == "fetch_failed"
    assert s26_a["compare"]["shops"] == 2 and s26_a["compare"]["is_best"]
    assert s26_b["compare"]["best_price"] == 18490 and not s26_b["compare"]["is_best"]
    counts = json.loads((root / "data" / "counts.json").read_text())
    assert counts["wa"][-1] == ["2026-12-03", 1] and len(counts["wb"]) == 8

    # rebuild zachová datum i čas posledního sběru
    before = index["generated_at"]
    build(root, index["date"], index["status"], None, generated_at=before)
    assert json.loads((root / "data" / "index.json").read_text())["generated_at"] == before

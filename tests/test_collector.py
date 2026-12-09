import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from collector import anomaly
from collector.extract import (
    canonical_url,
    extract_listing,
    extract_product,
    guess_page_url,
    next_page_url,
    parse_price,
)
from collector.robots import RobotsRules
from collector.run import build, run
from collector.watches import matches_model, normalize, validate

FIX = Path(__file__).parent / "fixtures"


def fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


# ------------------------------------------------------------------ ceny


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("24 590,-", 24590),
        ("15 990 Kč", 15990),
        ("1.299,90", 1299.90),
        ("1,299.90", 1299.90),
        ("20990.00", 20990),
        ("7 499,00", 7499),
        ("12.990", 12990),
        (15990, 15990),
        ("zdarma", None),
        (0, None),
    ],
)
def test_parse_price(raw, expected):
    assert parse_price(raw) == expected


# ------------------------------------------------------------------ robots.txt


ALZA_ROBOTS = """
User-agent: Googlebot
Allow: /

User-Agent: *
Disallow: /search.htm*
Disallow: /*?tab=
Allow: /*/filter/o:3
Disallow: /*/filter/
"""


def test_robots_wildcards():
    rules = RobotsRules(ALZA_ROBOTS, "Mozilla/5.0 (compatible; SrovnavacCen/1.0)")
    assert not rules.allowed("https://www.alza.cz/search.htm?exps=galaxy")
    assert rules.allowed("https://www.alza.cz/mobily/18843445.htm")
    assert not rules.allowed("https://www.datart.cz/x.html?tab=2")
    assert rules.allowed("https://www.datart.cz/mobily/filter/o:3")
    assert not rules.allowed("https://www.datart.cz/mobily/filter/brand:apple")


def test_robots_dollar_anchor():
    rules = RobotsRules("User-agent: *\nDisallow: /kosik$\n", "bot")
    assert not rules.allowed("https://a.cz/kosik")
    assert rules.allowed("https://a.cz/kosik/detail")


# ------------------------------------------------------------------ extrakce


def test_datart_listing_jsonld_and_boxes():
    offers = extract_listing(fixture("datart_listing.html"), "https://www.datart.cz/mobilni-telefony.html")
    by_name = {o.name: o for o in offers}
    assert len(offers) == 3
    iphone = by_name["Mobilní telefon Apple iPhone 16e 128 GB černý (MD1Q4SX/A)"]
    assert iphone.price == 15990 and iphone.image.endswith("product_6969529.jpg")
    s25 = by_name["Mobilní telefon Samsung Galaxy S25 12 GB / 256 GB modrý"]
    assert s25.price == 21490
    assert s25.url == "https://www.datart.cz/mobilni-telefon-samsung-galaxy-s25-256.html"
    xiaomi = by_name["Mobilní telefon Xiaomi Redmi Note 14 8 GB / 256 GB"]
    assert xiaomi.price == 5990
    assert xiaomi.image.endswith("product_8105022.jpg")  # ne štítek
    assert xiaomi.shop == "datart.cz"


def test_alza_listing():
    offers = extract_listing(fixture("alza_listing.html"), "https://www.alza.cz/mobily/18843445.htm")
    assert [(o.name, o.price) for o in offers] == [
        ("Samsung Galaxy S25 12GB/256GB Blueblack", 24590),
        ("Apple iPhone 17 256GB černý", 24990),
    ]
    assert offers[0].url == "https://www.alza.cz/samsung-galaxy-s25-12gb-256gb-blueblack-d12981191.htm"
    assert offers[0].image.startswith("https://image.alza.cz/products/SAMO0269c5/")


def test_product_jsonld_with_aggregate_offer_and_raw_newlines():
    offer = extract_product(fixture("product_jsonld.html"), "https://www.datart.cz/s26?ref=1")
    assert offer.price == 20990
    assert offer.url == "https://www.datart.cz/s26"
    assert "Galaxy S26" in offer.name


def test_product_meta_fallback():
    offer = extract_product(fixture("product_meta.html"), "https://shop.example.cz/vysavac")
    assert offer.price == 7499 and offer.image == "https://shop.example.cz/x.jpg"


def test_pagination():
    assert next_page_url(fixture("datart_listing.html"), "https://www.datart.cz/mobilni-telefony.html") == (
        "https://www.datart.cz/mobilni-telefony.html?page=2"
    )
    assert guess_page_url("https://www.alza.cz/mobily/18843445.htm", 3) == "https://www.alza.cz/mobily/18843445-p3.htm"
    assert guess_page_url("https://www.datart.cz/mobilni-telefony.html", 2).endswith("?page=2")


def test_canonical_url():
    assert canonical_url("https://WWW.Shop.cz/a/b?utm=1#x") == "https://www.shop.cz/a/b"


# ------------------------------------------------------------------ modely


def test_normalize_and_matching():
    assert normalize("Galaxy S25 256 GB Černý") == "galaxy s25 256gb cerny"
    watch = {"type": "model", "keywords": "galaxy s25 256gb", "exclude": "kryt fe", "max_price": 23000}
    assert matches_model(watch, "Samsung Galaxy S25 12GB/256GB Blueblack", 21000)
    assert matches_model(watch, "Mobilní telefon Samsung Galaxy S25 12 GB / 256 GB", 21000)
    assert not matches_model(watch, "Samsung Galaxy S25 FE 256GB", 15000)
    assert not matches_model(watch, "Samsung Galaxy S25+ 512GB", 21000)
    assert not matches_model(watch, "Samsung Galaxy S25 256GB", 25000)
    assert not matches_model(watch, "Kryt na Samsung Galaxy S25 256GB", 300)


def test_validate():
    assert validate({"type": "model", "keywords": "iphone 17"}) == []
    assert validate({"type": "category", "url": "https://www.datart.cz/mobilni-telefony.html", "pages": 2}) == []
    assert validate({"type": "category", "url": "ftp://x"})
    assert validate({"type": "model"})
    assert validate({"type": "nic"})


# ------------------------------------------------------------------ anomálie


def series(prices, end="2026-12-03"):
    end_day = date.fromisoformat(end)
    start = end_day - timedelta(days=len(prices) - 1)
    return [[(start + timedelta(days=i)).isoformat(), p] for i, p in enumerate(prices)]


CAT = anomaly.Rule(min_drop_pct=15, sigma_k=3, min_history=5)
MODEL = anomaly.Rule(min_drop_pct=5, sigma_k=0, min_history=3)


def test_stable_price_big_drop_is_anomaly():
    hist = series([10000] * 20 + [8000])
    found = anomaly.evaluate(hist, "2026-12-03", CAT)
    assert found and found.drop_pct == 20.0 and found.all_time_low and not found.low_confidence


def test_small_drop_is_not_anomaly_for_category():
    assert anomaly.evaluate(series([10000] * 20 + [9000]), "2026-12-03", CAT) is None


def test_small_drop_is_reported_for_model_watch():
    found = anomaly.evaluate(series([10000] * 20 + [9400]), "2026-12-03", MODEL)
    assert found and found.drop_pct == 6.0


def test_volatile_product_needs_bigger_drop():
    jumpy = [10000, 8500, 11000, 9000, 10500, 8000, 11500, 9500, 10000, 8200] * 2
    # 20 % pod mediánem, ale cena běžně skáče o ±15 %, takže to není nic neobvyklého
    assert anomaly.evaluate(series(jumpy + [7900]), "2026-12-03", CAT) is None


def test_price_after_artificial_hike_is_not_anomaly():
    # obchod zdražil a pak „zlevnil“ zpět na běžnou cenu – nejde o 30denní minimum
    hist = series([10000] * 10 + [14000] * 15 + [10000])
    assert anomaly.evaluate(hist, "2026-12-03", CAT) is None


def test_short_history_uses_previous_price():
    found = anomaly.evaluate(series([10000, 10000, 7500]), "2026-12-03", CAT)
    assert found and found.low_confidence and found.drop_pct == 25.0
    assert anomaly.evaluate(series([10000, 9000]), "2026-12-03", CAT) is None


def test_only_evaluates_today():
    assert anomaly.evaluate(series([10000] * 20 + [5000], end="2026-12-02"), "2026-12-03", CAT) is None


def test_stats():
    s = anomaly.stats(series([100, 120, 90]), "2026-12-03")
    assert s["price"] == 90 and s["prev_price"] == 120 and s["change_pct"] == -25.0
    assert s["is_all_time_low"] and s["min_price"] == 90 and s["days"] == 3


# ------------------------------------------------------------------ celý běh


class FakeFetcher:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get(self, url):
        self.calls.append(url)
        if url not in self.pages:
            raise RuntimeError(f"404 {url}")
        return self.pages[url]


def make_root(tmp_path, watches):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "watches.json").write_text(json.dumps(watches))
    (tmp_path / "config" / "settings.json").write_text(
        json.dumps(
            {
                "rules": {
                    "category": {"min_drop_pct": 15, "sigma_k": 3, "min_history": 5},
                    "model": {"min_drop_pct": 5, "sigma_k": 0, "min_history": 3},
                }
            }
        )
    )
    return tmp_path


def alza_page(price):
    return fixture("alza_listing.html").replace("24 590,-", f"{price:,},-".replace(",", " ", 1))


def test_end_to_end_run(tmp_path):
    cat_url = "https://www.alza.cz/mobily/18843445.htm"
    root = make_root(
        tmp_path,
        [
            {"id": "w-cat", "type": "category", "name": "Mobily", "url": cat_url, "pages": 2},
            {"id": "w-s25", "type": "model", "name": "S25", "keywords": "galaxy s25 256gb"},
            {"id": "w-broken", "type": "product", "name": "x", "url": "https://shop.cz/neni"},
        ],
    )
    start = date(2026, 11, 20)
    for i in range(13):
        day = (start + timedelta(days=i)).isoformat()
        run(root, today=day, fetcher=FakeFetcher({cat_url: alza_page(24590)}))
    alerts = run(root, today="2026-12-03", fetcher=FakeFetcher({cat_url: alza_page(22990)}))

    index = json.loads((root / "data" / "index.json").read_text())
    s25 = next(p for p in index["products"] if "S25" in p["name"])
    assert s25["watches"] == ["w-cat", "w-s25"]
    assert s25["price"] == 22990 and s25["days"] == 14
    assert s25["anomaly"]["drop_pct"] == pytest.approx(6.5)
    assert [a["name"] for a in alerts] == ["Samsung Galaxy S25 12GB/256GB Blueblack"]

    status = {s["watch"]: s for s in index["status"]}
    assert status["w-cat"]["ok"] and status["w-cat"]["count"] == 2
    assert not status["w-broken"]["ok"] and "404" in status["w-broken"]["error"]

    # stejná sleva podruhé neupozorní
    again = build(root, "2026-12-03", index["status"], None)
    assert again == []


def test_main_writes_notification_and_github_output(tmp_path, monkeypatch):
    from collector import run as run_mod

    root = make_root(tmp_path, [{"id": "w-s25", "type": "model", "name": "S25", "keywords": "galaxy s25"}])
    fake_alert = {"name": "Galaxy S25", "url": "https://a.cz/x", "price": 19990, "drop_pct": 12.0,
                  "shop": "a.cz", "reason": "Test.", "image": None}
    monkeypatch.setattr(run_mod, "run", lambda r: [fake_alert])
    monkeypatch.setenv("GITHUB_REPOSITORY", "FandaVerner/srovnavac")
    out = tmp_path / "gh_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    run_mod.main(["--root", str(root), "--notify-out", str(tmp_path / "alerts.md")])
    text = (tmp_path / "alerts.md").read_text(encoding="utf-8")
    assert "Galaxy S25" in text and "https://fandaverner.github.io/srovnavac/" in text
    assert out.read_text() == "alerts=true\n"


def test_retry_after():
    from collector.fetch import retry_after

    assert retry_after("45", 30) == 45
    assert retry_after("5", 30) == 30
    assert retry_after("9999", 30) == 60
    assert retry_after(None, 30) == 30
    assert retry_after("Wed, 21 Oct 2026 07:28:00 GMT", 60) == 60


class _Resp:
    def __init__(self, status, headers=None):
        self.status_code, self.headers, self.text = status, headers or {}, "<html></html>"
        self.encoding = "utf-8"
        self.apparent_encoding = "utf-8"

    def raise_for_status(self):
        import requests

        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}", response=self)


class _Session:
    def __init__(self, status):
        self.status, self.calls, self.headers = status, [], {}

    def get(self, url, timeout):
        self.calls.append(url)
        return _Resp(404 if url.endswith("/robots.txt") else self.status)


def test_fetcher_gives_up_on_blocked_shop(monkeypatch):
    import pytest
    from collector import fetch

    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    session = _Session(403)
    f = fetch.Fetcher("test", delay_seconds=0, session=session)
    with pytest.raises(Exception):
        f.get("https://shop.example/a")
    assert session.calls.count("https://shop.example/a") == 1  # 403 se neopakuje
    with pytest.raises(fetch.HostUnavailable):
        f.get("https://shop.example/b")
    assert "https://shop.example/b" not in session.calls


def test_fetcher_gives_up_after_repeated_429(monkeypatch):
    import pytest
    from collector import fetch

    waits = []
    monkeypatch.setattr(fetch.time, "sleep", waits.append)
    session = _Session(429)
    f = fetch.Fetcher("test", delay_seconds=0, session=session)
    with pytest.raises(Exception):
        f.get("https://shop.example/a")
    assert max(waits) <= fetch.MAX_RETRY_WAIT
    with pytest.raises(fetch.HostUnavailable):
        f.get("https://shop.example/b")


def test_kavovary_listing_new_site():
    from collector.extract import extract_listing, next_page_url

    url = "https://kavovary.cz/kategorie/kavovary-a-espressa"
    html = fixture("kavovary_listing.html")
    offers = {o.name: o for o in extract_listing(html, url)}
    assert set(offers) == {"NIVONA NIVO 7105", "Asobu Pour Over PO300 nerez 1l"}
    nivo = offers["NIVONA NIVO 7105"]
    assert nivo.price == 24990  # cena s DPH, ne „bez DPH“
    assert nivo.url == "https://kavovary.cz/produkt/nivona-nivo-7105"
    assert nivo.image == "https://kavovary.cz/uploads/products/4/img_9157a85dfeda.webp"
    assert nivo.available is True
    assert offers["Asobu Pour Over PO300 nerez 1l"].price == 1349
    assert offers["Asobu Pour Over PO300 nerez 1l"].available is None
    assert next_page_url(html, url) == url + "?page=2"

import pytest

from collector import render

from .test_collector import fixture


@pytest.fixture(scope="module")
def renderer():
    if not render.available():
        pytest.skip("Playwright není nainstalovaný")
    r = render.Renderer("test")
    try:
        r._ensure()
    except Exception as exc:  # prohlížeč chybí
        pytest.skip(f"Chromium nejde spustit: {exc}")
    yield r
    r.close()


def test_rendered_listing_cards(renderer):
    offers = renderer.listing("https://www.mp.cz/telefony", html=fixture("rendered_listing.html"))
    got = {o.name: (o.price, o.url, o.image) for o in offers}
    assert got == {
        "Samsung Galaxy S25 5G 12GB/256GB Navy": (
            19990, "https://www.mp.cz/telefony/samsung/galaxy-s25-256gb", "https://img.mp.cz/s25.webp"),
        "Apple iPhone 17 256GB černý": (
            24990, "https://www.mp.cz/telefony/iphone/iphone-17-256gb", "https://img.mp.cz/i17.webp"),
        "Xiaomi Redmi Note 14 8GB/256GB": (
            5490, "https://www.mp.cz/telefony/xiaomi/redmi-note-14", "https://img.mp.cz/x.webp"),
    }
    assert all(o.shop == "mp.cz" for o in offers)


def test_rendered_product(renderer):
    offer = renderer.product("https://www.mp.cz/telefony/samsung/galaxy-s25-256gb?x=1", html=fixture("rendered_product.html"))
    assert offer.name == "Samsung Galaxy S25 5G 12GB/256GB Navy"
    assert offer.price == 19990
    assert offer.image == "https://img.mp.cz/s25-big.webp"
    assert offer.url == "https://www.mp.cz/telefony/samsung/galaxy-s25-256gb"


def test_rendered_listing_whole_card_is_link(renderer):
    offers = renderer.listing("https://www.mp.cz/telefony/samsung?quality=novy", html=fixture("rendered_listing_cardlinks.html"))
    got = {o.name: (o.price, o.url) for o in offers}
    assert got == {
        "Samsung Galaxy S26 12GB/256GB Black": (18490, "https://www.mp.cz/samsung-galaxy-s26-12gb-256gb-black-p-291265"),
        "Samsung Galaxy A16 4GB/128GB": (4490, "https://www.mp.cz/samsung-galaxy-a16-p-1"),
        "Samsung Galaxy A26 6GB/128GB": (5990, "https://www.mp.cz/samsung-galaxy-a26-p-2"),
    }


def test_rendered_listing_price_formats(renderer):
    offers = renderer.listing("https://www.fotoskoda.cz/digitalni-fotoaparaty/", html=fixture("rendered_listing_formats.html"))
    got = {o.name: o.price for o in offers}
    assert got == {"Canon EOS R6 Mark III tělo": 94490, "Samsung Galaxy S26 12GB/256GB Black": 19490, "Nikon Z5 II": 42990, "Nivona NIVO 7105": 24999}

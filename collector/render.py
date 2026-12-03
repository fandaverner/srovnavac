"""Vykreslení stránky v prohlížeči (Playwright) pro obchody, které ceny
doplňují až JavaScriptem.

Používá se jen jako záloha: když běžné stažení stránky projde, ale nejsou v ní
žádné ceny. Stránky, které obchod zakazuje v robots.txt nebo které nás odmítnou
(403, timeout), se nevykreslují.

Z vykreslené stránky se nejdřív zkusí strukturovaná data (JSON-LD se někdy
doplňuje až skriptem) a pak heuristika „karet produktů“: najde ceny v Kč,
ke každé nejbližší společný blok s odkazem a obrázkem a vybere v něm cenu
s největším písmem, která není přeškrtnutá.
"""

from __future__ import annotations

import logging
import os
from urllib.parse import urljoin

from .extract import Offer, canonical_url, extract_listing, extract_product, parse_price, shop_of

log = logging.getLogger(__name__)

_JS_COMMON = r"""
const RE = /(\d{1,3}(?:[\s  .]\d{3})+|\d{3,7})(?:[.,]\d{1,2})?(?:\s?(?:Kč|CZK)|,[-–]+(?:\s?(?:Kč|CZK))?)/;
const BAD = /měs|ušetř|úspor|splát|doprav|bod|záloh|cashback|výkup|bonus/i;
function struck(el) {
  for (let i = 0; el && i < 4; i++, el = el.parentElement) {
    if (el.matches && el.matches('del, s, strike')) return true;
    const cs = getComputedStyle(el);
    if (cs.textDecorationLine && cs.textDecorationLine.includes('line-through')) return true;
  }
  return false;
}
function visible(el) {
  const r = el.getBoundingClientRect();
  const cs = getComputedStyle(el);
  return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none';
}
function priceNodes(root) {
  const out = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walker.nextNode())) {
    const text = n.textContent;
    const m = text.match(RE);
    if (!m) continue;
    const el = n.parentElement;
    if (!el || el.closest('script, style, noscript, header, footer, nav, [aria-hidden="true"]')) continue;
    const own = (el.textContent || '').slice(0, 160);
    const near = el.parentElement ? (el.parentElement.textContent || '') : '';
    if (/bez\s*DPH/i.test(own) || (near.length < 80 && /bez\s*DPH/i.test(near))) continue;
    if (BAD.test(own) || /[−-]\s*\d/.test(own.replace(m[0], '').slice(0, 3))) continue;
    if (struck(el) || !visible(el)) continue;
    const cs = getComputedStyle(el);
    const weight = parseFloat(cs.fontSize) * (parseInt(cs.fontWeight, 10) >= 600 ? 1.25 : 1);
    out.push({ el, text: m[0], weight });
  }
  return out;
}
function imgSrc(img) {
  if (!img) return null;
  const src = img.currentSrc || img.getAttribute('data-src') || img.src;
  return src && !src.startsWith('data:') ? src : null;
}
"""

_JS_LISTING = _JS_COMMON + r"""
(() => {
  const okHref = (a) => {
    const h = (a && a.getAttribute('href')) || '';
    return h && !h.startsWith('#') && !h.startsWith('javascript') && !/kosik|cart|login|wishlist|porovn|vykup/i.test(h);
  };
  const outerLink = (el) => { const a = el.closest('a[href]'); return a && okHref(a) ? a : null; };
  const innerLinks = (box) => [...box.querySelectorAll('a[href]')].filter(okHref);
  const found = [];
  for (const p of priceNodes(document.body)) {
    let box = p.el;
    for (let i = 0; i < 10 && box; i++) {
      box = box.parentElement;
      if (!box || box === document.body) { box = null; break; }
      if (box.querySelector('img') && (outerLink(box) || innerLinks(box).length)) break;
    }
    if (!box || (box.innerText || '').length > 1500) continue;
    const outer = outerLink(box);
    const inner = innerLinks(box);
    // blok s odkazy na víc produktů je seznam, ne karta (cena bez vlastní karty)
    if (!outer && new Set(inner.map(a => a.href.split(/[?#]/)[0])).size >= 3) continue;
    const main = outer || inner.find(a => a.querySelector('img')) || inner.find(a => (a.innerText || '').trim().length > 8) || inner[0];
    if (!main) continue;
    found.push({ box, main, p });
  }
  // odkaz sdílený mnoha kartami (např. „výkup“, „splátky“) není odkaz na produkt
  const uses = new Map();
  for (const f of found) {
    const set = uses.get(f.main.href) || new Set(); set.add(f.box); uses.set(f.main.href, set);
  }
  const cards = new Map();
  for (const { box, main, p } of found) {
    if (uses.get(main.href).size >= 3) continue;
    const img = box.querySelector('img');
    const heading = box.querySelector('h2, h3, h4, [class*="title" i], [class*="name" i]');
    const linkText = main.contains(box) ? '' : [...box.querySelectorAll('a[href]')]
      .filter(a => a.href === main.href).map(a => (a.innerText || '').trim())
      .sort((a, b) => b.length - a.length)[0] || '';
    const name = ((heading && heading.innerText) || main.getAttribute('title') || (img && img.alt) || linkText || '').trim();
    const cand = { url: main.href, href: main.getAttribute('href'), name, price: p.text, weight: p.weight, image: imgSrc(img) };
    const prev = cards.get(cand.url);
    if (!prev || cand.weight > prev.weight || (cand.weight === prev.weight && parseFloat(cand.price.replace(/\D/g, '')) < parseFloat(prev.price.replace(/\D/g, '')))) {
      cards.set(cand.url, prev && !cand.name ? { ...cand, name: prev.name } : cand);
    }
  }
  return [...cards.values()].filter(c => c.name.length > 3 && c.name.length < 250);
})()
"""

_JS_PRODUCT = _JS_COMMON + r"""
(() => {
  const h1 = document.querySelector('h1');
  if (!h1) return null;
  const top = h1.getBoundingClientRect().top + window.scrollY;
  const prices = priceNodes(document.body).filter(p => {
    const y = p.el.getBoundingClientRect().top + window.scrollY;
    return y >= top - 200 && y < top + 1400;
  });
  if (!prices.length) return null;
  prices.sort((a, b) => b.weight - a.weight);
  const og = document.querySelector('meta[property="og:image"]');
  const imgs = [...document.querySelectorAll('img')].filter(visible)
    .sort((a, b) => b.clientWidth * b.clientHeight - a.clientWidth * a.clientHeight);
  return { name: h1.innerText.trim(), price: prices[0].text,
           image: (og && og.content) || imgSrc(imgs[0]) };
})()
"""


def available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False
    return True


class Renderer:
    """Líně spuštěný prohlížeč; jeden pro celý běh."""

    def __init__(self, user_agent: str, timeout_ms: int = 45000) -> None:
        self.user_agent = user_agent
        self.timeout_ms = timeout_ms
        self._pw = None
        self._browser = None
        self._context = None

    def _ensure(self):
        if self._context is None:
            from playwright.sync_api import sync_playwright

            self._pw = sync_playwright().start()
            path = os.environ.get("PLAYWRIGHT_CHROMIUM_PATH")
            self._browser = self._pw.chromium.launch(executable_path=path) if path else self._pw.chromium.launch()
            self._context = self._browser.new_context(
                user_agent=self.user_agent,
                locale="cs-CZ",
                viewport={"width": 1366, "height": 900},
            )
        return self._context

    def close(self) -> None:
        for obj in (self._context, self._browser):
            try:
                if obj:
                    obj.close()
            except Exception:  # pragma: no cover
                pass
        if self._pw:
            self._pw.stop()
        self._pw = self._browser = self._context = None

    def _open(self, url: str, html: str | None = None):
        page = self._ensure().new_page()
        page.set_default_timeout(self.timeout_ms)
        if html is not None:
            page.set_content(html, wait_until="load")
        else:
            page.goto(url, wait_until="domcontentloaded")
            try:
                page.wait_for_function(
                    r"/\d[\d\s .]{2,}(\s?(Kč|CZK)|,[-–])/.test(document.body ? document.body.innerText : '')",
                    timeout=20000,
                )
            except Exception:
                log.info("%s: na stránce se neobjevila cena v Kč", url)
            for _ in range(8):  # načíst líně načítané karty a obrázky
                page.mouse.wheel(0, 2500)
                page.wait_for_timeout(700)
            page.wait_for_timeout(800)
        return page

    def listing(self, url: str, html: str | None = None) -> list[Offer]:
        page = self._open(url, html)
        try:
            rendered = page.content()
            offers = extract_listing(rendered, url)
            if offers:
                return offers
            raw = page.evaluate(_JS_LISTING) or []
        finally:
            page.close()
        result: dict[str, Offer] = {}
        for item in raw:
            price = parse_price(item.get("price"))
            if not price or not item.get("url"):
                continue
            offer = Offer(
                name=" ".join(item["name"].split())[:200],
                url=canonical_url(urljoin(url, item.get("href") or item["url"])),
                price=price,
                image=item.get("image"),
                shop=shop_of(url),
            )
            result.setdefault(offer.url, offer)
        offers = list(result.values())
        return offers if len(offers) >= 2 else []  # jedna „karta“ není výpis

    def product(self, url: str, html: str | None = None) -> Offer | None:
        page = self._open(url, html)
        try:
            offer = extract_product(page.content(), url)
            if offer:
                return offer
            raw = page.evaluate(_JS_PRODUCT)
        finally:
            page.close()
        if not raw:
            return None
        price = parse_price(raw.get("price"))
        if not price:
            return None
        return Offer(
            name=" ".join(raw["name"].split())[:200],
            url=canonical_url(url),
            price=price,
            image=raw.get("image"),
            shop=shop_of(url),
        )

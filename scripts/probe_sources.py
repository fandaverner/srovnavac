"""Diagnostika 2: struktura stránek dostupných zdrojů."""
import json, re, sys, time
sys.path.insert(0, ".")
import requests
from bs4 import BeautifulSoup
from collector.extract import extract_listing, extract_product, _json_ld_nodes, _types
from collector.robots import RobotsRules

UA = "Mozilla/5.0 (compatible; SrovnavacCen/1.0; +https://github.com/fandaverner/srovnavac)"
URLS = [
    "https://www.zbozi.cz/telefony-navigace/mobilni-telefony/",
    "https://www.zbozi.cz/vyrobek/apple-iphone-16-128gb/",
    "https://www.kasa.cz/mobilni-telefony/",
    "https://www.euronics.cz/mobilni-telefony",
    "https://www.sunnysoft.cz/mobilni-telefony/",
    "https://istyle.cz/iphone.html",
    "https://www.megapixel.cz/",
]
s = requests.Session(); s.headers.update({"User-Agent": UA, "Accept-Language": "cs-CZ,cs;q=0.9"})
for url in URLS:
    print("=" * 30, url)
    try:
        r = s.get(url, timeout=25)
    except Exception as e:
        print("ERR", e); continue
    body = r.text
    soup = BeautifulSoup(body, "html.parser")
    print("status", r.status_code, "final", r.url, "len", len(body), "title", (soup.title.get_text() if soup.title else "")[:80])
    print("ld types", [sorted(_types(n)) for n in _json_ld_nodes(soup)][:12])
    offers = extract_listing(body, r.url)
    print("listing", len(offers), [(o.name[:50], o.price, bool(o.image)) for o in offers[:4]])
    p = extract_product(body, r.url)
    print("product", p and (p.name[:60], p.price, p.image))
    nxt = soup.find("link", rel="next") or soup.find("a", rel="next")
    print("next", nxt and nxt.get("href"))
    for sc in soup.find_all("script"):
        t = sc.string or ""
        if len(t) > 2000 and ("price" in t.lower() or "cena" in t.lower()):
            print("bigscript", sc.get("id"), sc.get("type"), len(t), t[:300].replace("\n", " "))
    links = [a["href"] for a in soup.find_all("a", href=True) if "/vyrobek/" in a["href"]]
    print("vyrobek links", len(links), links[:3])
    for m in list(re.finditer(r"\d[\d\s ]{2,}\s?Kč", body))[:3]:
        print("ctx:", re.sub(r"\s+", " ", body[max(0, m.start()-400):m.end()+50]))
    rb = s.get(r.url.split('/')[0] + '//' + r.url.split('/')[2] + '/robots.txt', timeout=20)
    if rb.status_code == 200:
        print("robots allowed", RobotsRules(rb.text, UA).allowed(r.url))
    time.sleep(2)

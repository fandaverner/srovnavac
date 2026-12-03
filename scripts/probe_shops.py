import re, sys, time
sys.path.insert(0, ".")
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from collector.extract import extract_listing
from collector.robots import RobotsRules
UA = "Mozilla/5.0 (compatible; SrovnavacCen/1.0; +https://github.com/fandaverner/srovnavac)"
URLS = ["https://www.onlineshop.cz/", "https://www.euroking.cz/", "https://www.kaufland.cz/", "https://www.elektrocz.com/",
 "https://www.softcom.cz/", "https://www.suntech.cz/", "https://www.k24.cz/", "https://www.exasoft.cz/", "https://www.bohemiacomputers.cz/",
 "https://www.abcom.cz/", "https://www.abc-com.cz/", "https://www.100mega.cz/", "https://www.huramobil.cz/", "https://www.imobily.eu/", "https://www.iwant.cz/",
 "https://www.fotoskoda.cz/", "https://www.gme.cz/", "https://www.eta.cz/", "https://www.kavovary.cz/", "https://www.mironet.cz/", "https://www.megapixel.cz/"]
KW = re.compile(r"notebook|televiz|tablet|sluch|monitor|hodink|telefon|mobil|kavovar|vysava|fotoapar|objektiv|konzol|iphone|ipad|macbook|airpods|elektro", re.I)
s = requests.Session(); s.headers.update({"User-Agent": UA, "Accept-Language": "cs-CZ,cs;q=0.9"})
for url in URLS:
    t = time.time()
    try:
        r = s.get(url, timeout=20)
        soup = BeautifulSoup(r.text, "html.parser")
        title = (soup.title.get_text().strip() if soup.title else "")[:50]
        kc = len(re.findall(r"\d[\d\s .]{2,}\s?Kč", r.text))
        ld = len(extract_listing(r.text, r.url))
        host = r.url.split('/')[0] + '//' + r.url.split('/')[2]
        rb = s.get(host + "/robots.txt", timeout=15)
        rules = RobotsRules(rb.text, UA) if rb.status_code == 200 else None
        print(f"SHOP {r.status_code} {time.time()-t:4.1f}s len={len(r.text):7d} kc={kc:3d} ld={ld:3d} robots={'ok' if (rules is None or rules.allowed(r.url)) else 'DENY'} {r.url} | {title}")
        if r.status_code == 200:
            links = []
            for a in soup.find_all("a", href=True):
                h = urljoin(r.url, a["href"]).split("#")[0]
                if h.startswith(host) and KW.search(h) and h not in links and h.count("/") <= 5:
                    links.append(h)
            for h in links[:12]:
                print("   LINK", h, "" if rules is None or rules.allowed(h) else "(robots DENY)")
    except Exception as e:
        print(f"SHOP ERR {time.time()-t:4.1f}s {type(e).__name__} {url} {str(e)[:80]}")

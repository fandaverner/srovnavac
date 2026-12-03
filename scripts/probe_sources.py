"""Diagnostika: které zdroje jsou dostupné ze serverů GitHub Actions."""
import sys, time
sys.path.insert(0, ".")
import requests
from collector.extract import extract_listing, extract_product
from collector.robots import RobotsRules

UA = "Mozilla/5.0 (compatible; SrovnavacCen/1.0; +https://github.com/fandaverner/srovnavac)"
URLS = [
    "https://www.datart.cz/mobilni-telefony.html",
    "https://www.alza.cz/mobily/18843445.htm",
    "https://www.mp.cz/mobilni-telefony",
    "https://www.smarty.cz/mobilni-telefony",
    "https://www.tsbohemia.cz/",
    "https://www.planeo.cz/",
    "https://www.okay.cz/",
    "https://www.electroworld.cz/",
    "https://www.kasa.cz/",
    "https://www.istyle.cz/",
    "https://allegro.cz/",
    "https://www.heureka.cz/",
    "https://mobilni-telefony.heureka.cz/",
    "https://www.zbozi.cz/",
    "https://www.mironet.cz/",
    "https://www.euronics.cz/",
    "https://www.sunnysoft.cz/",
    "https://www.megapixel.cz/",
    "https://www.o2.cz/",
    "https://www.tmobile.cz/",
    "https://www.mall.cz/",
    "https://www.ikea.com/cz/cs/",
]
s = requests.Session(); s.headers.update({"User-Agent": UA, "Accept-Language": "cs-CZ,cs;q=0.9"})
for url in URLS:
    t = time.time()
    try:
        r = s.get(url, timeout=20)
        body = r.text
        n = len(extract_listing(body, r.url))
        p = extract_product(body, r.url)
        print(f"PROBE {r.status_code} {time.time()-t:5.1f}s len={len(body):8d} listing={n:3d} product={'Y' if p else '-'} final={r.url} | {url}")
        host = r.url.split('/')[0] + '//' + r.url.split('/')[2]
        rb = s.get(host + '/robots.txt', timeout=20)
        if rb.status_code == 200:
            print(f"ROBOTS {r.url} allowed={RobotsRules(rb.text, UA).allowed(r.url)}")
    except Exception as e:
        print(f"PROBE ERR {time.time()-t:5.1f}s {type(e).__name__} | {url}")
    time.sleep(1)

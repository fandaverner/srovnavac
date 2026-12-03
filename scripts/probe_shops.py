import re, sys, time
sys.path.insert(0, ".")
import requests
from bs4 import BeautifulSoup
from collector.extract import extract_listing
UA = "Mozilla/5.0 (compatible; SrovnavacCen/1.0; +https://github.com/fandaverner/srovnavac)"
URLS = ["https://www.comfor.cz/", "https://www.okay.cz/", "https://www.4home.cz/", "https://www.bscom.cz/", "https://www.xzone.cz/",
 "https://www.lenovo.com/cz/cs/", "https://www.samsung.com/cz/", "https://www.mi-store.cz/", "https://www.macstore.cz/", "https://www.notino.cz/",
 "https://www.lekarna.cz/", "https://www.rohlik.cz/", "https://www.hornbach.cz/", "https://www.obi.cz/", "https://www.bauhaus.cz/",
 "https://www.decathlon.cz/", "https://www.sportisimo.cz/", "https://www.knihydobrovsky.cz/", "https://www.dm.cz/", "https://www.tescoma.cz/",
 "https://www.siko.cz/", "https://www.mountfield.cz/", "https://www.hp.com/cz-cs/shop/", "https://www.dell.com/cs-cz", "https://www.asus.com/cz/",
 "https://www.dateo.cz/", "https://www.elektrospotrebice.cz/", "https://www.nej.cz/", "https://www.levne-elektro.cz/", "https://www.mobilonline.cz/",
 "https://www.pilulka.cz/", "https://www.benu.cz/", "https://www.knihy.cz/", "https://www.mojekupelna.cz/", "https://www.hej.cz/",
 "https://www.okay.cz/mobilni-telefony/", "https://www.electroworld.cz/", "https://www.kasa.cz/"]
s = requests.Session(); s.headers.update({"User-Agent": UA, "Accept-Language": "cs-CZ,cs;q=0.9"})
for url in URLS:
    t = time.time()
    try:
        r = s.get(url, timeout=20)
        soup = BeautifulSoup(r.text, "html.parser")
        title = (soup.title.get_text().strip() if soup.title else "")[:50]
        kc = len(re.findall(r"\d[\d\s .]{2,}\s?Kč", r.text))
        ld = len(extract_listing(r.text, r.url))
        print(f"SHOP {r.status_code} {time.time()-t:4.1f}s len={len(r.text):7d} kc={kc:3d} ld={ld:3d} {r.url} | {title}")
    except Exception as e:
        print(f"SHOP ERR {time.time()-t:4.1f}s {type(e).__name__} {url} {str(e)[:80]}")

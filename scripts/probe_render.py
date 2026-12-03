import logging, sys
sys.path.insert(0, ".")
from collector.fetch import Fetcher, BlockedByRobots
from collector.extract import extract_listing
from collector.render import Renderer
logging.basicConfig(level=logging.INFO)
UA = "Mozilla/5.0 (compatible; SrovnavacCen/1.0; +https://github.com/fandaverner/srovnavac)"
f = Fetcher(UA, delay_seconds=2); r = Renderer(UA)
for url in ["https://www.mp.cz/telefony", "https://www.kasa.cz/mobilni-telefony/", "https://www.euronics.cz/mobilni-telefony", "https://istyle.cz/collections/iphone"]:
    print("=" * 20, url)
    try:
        html = f.get(url)
        static = extract_listing(html, url)
        print("STATIC", len(static))
        offers = static or r.listing(url)
        print("COUNT", len(offers))
        for o in offers[:8]:
            print("  ", o.price, "|", o.name[:70], "|", o.url, "|", (o.image or "")[:80])
    except BlockedByRobots:
        print("ROBOTS DISALLOW")
    except Exception as e:
        print("ERR", type(e).__name__, str(e)[:200])
r.close()

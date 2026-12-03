import json, logging, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, ".")
from collector.run import run
logging.basicConfig(level=logging.WARNING)
C = {
 "mp-notebooky": "https://www.mp.cz/notebooky-a-pc?quality=novy", "mp-tablety": "https://www.mp.cz/tablety?quality=novy",
 "mp-hodinky": "https://www.mp.cz/smart-watch?quality=novy", "mp-audio": "https://www.mp.cz/audio-foto-video?quality=novy",
 "mp-gaming": "https://www.mp.cz/gaming?quality=novy", "mp-tv": "https://www.mp.cz/xiaomi-televize?quality=novy",
 "is-mba": "https://istyle.cz/collections/macbook-air", "is-mbp": "https://istyle.cz/collections/macbook-pro",
 "is-ipad": "https://istyle.cz/collections/ipad", "is-ipad-air": "https://istyle.cz/collections/ipad-air",
 "is-airpods": "https://istyle.cz/collections/airpods", "is-watch": "https://istyle.cz/collections/apple-watch-series-11",
 "cf-telefony": "https://www.comfor.cz/telefony-tablety-a-hodinky-chytre-telefony-2", "cf-tablety": "https://www.comfor.cz/telefony-tablety-a-hodinky-tablety",
 "cf-hodinky": "https://www.comfor.cz/telefony-tablety-a-hodinky-chytre-hodinky-a-doplnky", "cf-notebooky": "https://www.comfor.cz/notebooky-notebooky",
 "cf-herni-nb": "https://www.comfor.cz/notebooky-herni-notebooky", "cf-sluchatka": "https://www.comfor.cz/sluchatka-sluchatka-bezdratova",
 "cf-monitory": "https://www.comfor.cz/pc-doplnky-monitory",
 "xz-ps5": "https://www.xzone.cz/playstation-5-ps5-konzole", "xz-switch2": "https://www.xzone.cz/nintendo-switch-2-switch-2-konzole",
 "xz-ps5-hry": "https://www.xzone.cz/playstation-5-ps5-hry",
 "4h-robot": "https://www.4home.cz/roboticke-vysavace/", "4h-aku": "https://www.4home.cz/akumulatorove-vysavace/", "4h-male": "https://www.4home.cz/male-spotrebice/",
}
tmp = Path(tempfile.mkdtemp()); (tmp / "config").mkdir()
shutil.copy("config/settings.json", tmp / "config/settings.json")
(tmp / "config/watches.json").write_text(json.dumps([{"id": k, "type": "category", "name": k, "url": u, "pages": 2} for k, u in C.items()]))
run(tmp)
idx = json.loads((tmp / "data/index.json").read_text())
by = {}
for p in idx["products"]:
    for w in p["watches"]: by.setdefault(w, []).append(p)
for s in idx["status"]:
    items = sorted(by.get(s["watch"], []), key=lambda p: p["price"])
    print("STATUS", s["watch"], s["ok"], s.get("count"), s.get("error", "")[:100])
    for p in items[:3] + items[-1:]:
        print("     ", p["price"], "|", p["name"][:70], "|", bool(p.get("image")), "|", p["url"][:90])

import json, logging, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, ".")
from collector.run import run
logging.basicConfig(level=logging.WARNING)
C = {
 "sc-telefony": "https://www.softcom.cz/eshop/telefony_c332.html", "sc-notebooky": "https://www.softcom.cz/eshop/notebooky_c4533.html",
 "sc-tablety": "https://www.softcom.cz/eshop/tablety-ctecky-knih_c8733.html",
 "kav-kavovary": "https://www.kavovary.cz/59-kavovary-a-espressa", "fs-foto": "https://www.fotoskoda.cz/digitalni-fotoaparaty/",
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
    for p in items[:8]:
        print("     ", p["price"], "|", p["name"][:70], "|", bool(p.get("image")), "|", p["url"][:90])

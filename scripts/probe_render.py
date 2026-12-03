import json, logging, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, ".")
from collector.run import run
logging.basicConfig(level=logging.WARNING)
C = {
 "sc-telefony": "https://www.softcom.cz/eshop/telefony_c332.html", "sc-notebooky": "https://www.softcom.cz/eshop/notebooky_c4533.html",
 "sc-tablety": "https://www.softcom.cz/eshop/tablety-ctecky-knih_c8733.html", "sc-hodinky": "https://www.softcom.cz/eshop/chytre-hodinky_c14783.html",
 "sc-konzole": "https://www.softcom.cz/eshop/herni-konzole_c1312.html",
 "k24-tablety": "https://www.k24.cz/category/8923/Tablety.html", "k24-monitory": "https://www.k24.cz/category/1251/Monitory.html",
 "k24-sluchatka": "https://www.k24.cz/category/8077/Sluchatka.html",
 "bpc-notebooky": "https://www.bohemiapc.cz/pocitace-notebooky-prislusenstvi/notebooky-a-ultrabooky/", "bpc-mobily": "https://www.bohemiapc.cz/elektronika/mobilni-telefony-a-tablety/",
 "hura-mobily": "https://www.huramobil.cz/mobilni-telefony/", "imob-mobily": "https://www.imobily.eu/mobilni-telefony",
 "fs-foto": "https://www.fotoskoda.cz/digitalni-fotoaparaty/", "fs-ff": "https://www.fotoskoda.cz/full-frame-fotoaparaty/",
 "eta-vysavace": "https://www.eta.cz/vysavace/", "kav-kavovary": "https://www.kavovary.cz/59-kavovary-a-espressa",
 "abcom": "https://www.abcom.cz/", "elektrocz": "https://www.elektrocz.com/",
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

import json, logging, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, ".")
from collector.run import run
logging.basicConfig(level=logging.INFO)
tmp = Path(tempfile.mkdtemp())
shutil.copytree("config", tmp / "config")
alerts = run(tmp)
idx = json.loads((tmp / "data/index.json").read_text())
for s in idx["status"]:
    print("STATUS", s["watch"], s["ok"], s.get("count"), s.get("error", "")[:120])
for p in sorted(idx["products"], key=lambda p: p["price"])[:15]:
    print("  ", p["price"], "|", p["shop"], "|", p["name"][:70])
print("PRODUCTS", len(idx["products"]))

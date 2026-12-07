"""Druh zboží, značka a model produktu – podle názvu (a sledované kategorie).

Z toho se skládá **klíč modelu**, podle kterého se párují stejné výrobky
z různých obchodů:

    značka | druh | slova názvu před kapacitou + varianta

* Kapacita (největší údaj v GB/TB ≥ 32 GB, menší čísla jsou RAM) se porovnává
  zvlášť. Když ji obchod neuvádí (iStyle „iPhone 17 Pro“), sedí na všechny.
* **Varianta**: u tabletů a hodinek se rozlišuje Wi-Fi a Cellular/LTE, u hodinek
  i velikost pouzdra (40 mm / 44 mm). Barvy, kódy v závorkách a vše za kapacitou
  se ignorují.
* „5G“ se rozlišuje jen u Redmi a Poco, kde 4G a 5G verze jsou jiné telefony;
  jinde ho obchody píšou nahodile (Datart „Galaxy S26 5G“, MP bez 5G).
* **EAN/GTIN**: pokud ho obchod publikuje, mají přednost shody podle něj.

Příslušenství a produkty bez známé značky se nepárují (riziko falešných shod).
"""

from __future__ import annotations

import re

from .watches import normalize

OTHER = "Ostatní"
ACCESSORY = "Příslušenství"

# (druh, regulární výraz pro název, regulární výraz pro název/URL sledování)
KINDS: list[tuple[str, re.Pattern, re.Pattern | None]] = [
    (ACCESSORY, re.compile(r"\b(kabel|nabijec\w*|kryt|pouzdr\w*|obal|mys|mouse|klavesnic\w*|keyboard|adapter|ochranne sklo|tvrzene sklo|powerbank\w*|drzak)\b"), None),
    ("Kávovary", re.compile(r"\b(kavovar\w*|espress\w*)\b"), re.compile(r"kavovar|espress")),
    ("Sluchátka a audio", re.compile(r"\b(sluchat\w*|airpods|buds|headset|reproduktor\w*|soundbar)\b"), re.compile(r"sluchat|airpods|audio")),
    ("Chytré hodinky", re.compile(r"\b(watch\w*|hodinky|band)\b"), re.compile(r"hodinky|watch")),
    ("Tablety", re.compile(r"\b(ipad|tab|galaxytab|pad|tablet\w*|ctecka|ctecky)\b"), re.compile(r"tablet|ipad")),
    ("Notebooky a PC", re.compile(r"\b(macbook|notebook\w*|laptop|thinkpad|ideapad|vivobook|zenbook|omen|chromebook|imac)\b"), re.compile(r"notebook|macbook|pc\b")),
    ("Monitory", re.compile(r"\b(monitor\w*|ultragear|thinkvision)\b"), re.compile(r"monitor")),
    ("Televize", re.compile(r"\b(televiz\w*|tv)\b"), re.compile(r"televiz|\btv\b")),
    ("Foto", re.compile(r"\b(fotoapar\w*|objektiv\w*|bezzrcad\w*)\b"), re.compile(r"foto")),
    ("Konzole a hry", re.compile(r"\b(playstation|xbox|nintendo|ps5|konzol\w*|ovladac|controller|gamepad)\b"), re.compile(r"konzol|gaming|switch|herni")),
    ("Telefony", re.compile(r"\b(iphone|smartphone|mobilni telefon|redmi note|galaxy [sazm]\d+\w*|pixel \d+\w*|5g)\b"), re.compile(r"telefon|mobil|iphone|samsung|xiaomi")),
]

BRANDS = {
    "apple": "Apple", "iphone": "Apple", "ipad": "Apple", "macbook": "Apple", "airpods": "Apple", "imac": "Apple",
    "samsung": "Samsung", "galaxy": "Samsung", "xiaomi": "Xiaomi", "redmi": "Xiaomi", "poco": "Xiaomi",
    "google": "Google", "pixel": "Google", "motorola": "Motorola", "moto": "Motorola", "honor": "Honor", "huawei": "Huawei",
    "oneplus": "OnePlus", "nothing": "Nothing", "realme": "Realme", "oppo": "Oppo", "vivo": "Vivo", "nokia": "Nokia",
    "tcl": "TCL", "zte": "ZTE", "doogee": "Doogee", "blackview": "Blackview", "ulefone": "Ulefone", "cat": "CAT",
    "sony": "Sony", "playstation": "Sony", "microsoft": "Microsoft", "xbox": "Microsoft", "nintendo": "Nintendo",
    "lenovo": "Lenovo", "thinkpad": "Lenovo", "thinkvision": "Lenovo", "ideapad": "Lenovo", "legion": "Lenovo", "thinktab": "Lenovo",
    "hp": "HP", "omen": "HP", "hyperx": "HP", "dell": "Dell", "alienware": "Dell", "asus": "Asus", "rog": "Asus", "zenbook": "Asus", "vivobook": "Asus",
    "acer": "Acer", "predator": "Acer", "msi": "MSI", "gigabyte": "Gigabyte", "lg": "LG", "ultragear": "LG", "philips": "Philips",
    "aoc": "AOC", "iiyama": "iiyama", "benq": "BenQ", "hisense": "Hisense", "panasonic": "Panasonic",
    "nikon": "Nikon", "canon": "Canon", "fujifilm": "Fujifilm", "olympus": "Olympus", "gopro": "GoPro", "dji": "DJI",
    "jbl": "JBL", "bose": "Bose", "sennheiser": "Sennheiser", "marshall": "Marshall", "beats": "Beats", "logitech": "Logitech",
    "razer": "Razer", "redragon": "Redragon", "steelseries": "SteelSeries", "garmin": "Garmin", "amazfit": "Amazfit", "suunto": "Suunto",
    "delonghi": "De'Longhi", "krups": "Krups", "nivona": "Nivona", "jura": "Jura", "siemens": "Siemens", "saeco": "Saeco",
    "melitta": "Melitta", "sencor": "Sencor", "gaggia": "Gaggia", "sage": "Sage", "lelit": "Lelit",
    "smeg": "Smeg", "bosch": "Bosch", "tefal": "Tefal", "rowenta": "Rowenta", "electrolux": "Electrolux", "ecovacs": "Ecovacs",
    "anker": "Anker", "soundcore": "Anker", "belkin": "Belkin", "niceboy": "Niceboy", "iget": "iGET", "carneo": "Carneo",
    "wacom": "Wacom", "tonsil": "Tonsil", "hibrew": "HiBREW", "baseus": "Baseus", "ugreen": "Ugreen", "epico": "Epico",
    "panzerglass": "PanzerGlass", "endorfy": "Endorfy", "leica": "Leica", "timemore": "Timemore", "bialetti": "Bialetti",
    "roborock": "Roborock", "dyson": "Dyson", "tesla": "Tesla", "eta": "ETA", "lauben": "Lauben", "gorenje": "Gorenje",
}
SHOP_BRAND = {"istyle.cz": "Apple"}
# řady, které jsou součástí názvu modelu (značka „Apple“ se z klíče vynechá, „iPhone“ ne)
SERIES = {
    "iphone", "ipad", "macbook", "airpods", "imac", "galaxy", "redmi", "poco", "pixel", "playstation", "xbox",
    "thinkpad", "ideapad", "legion", "rog", "zenbook", "vivobook", "omen", "ultragear", "thinkvision", "predator",
}

MODEL_DROP = {
    "4g", "nfc", "dual", "sim", "ds", "mobilni", "telefon", "chytry", "chytre", "smartphone",
    "sluchatka", "bezdratova", "reproduktor", "kavovar", "poloautomaticky", "automaticky", "konzole", "herni",
    "notebook", "tablet", "hodinky", "fotoaparat", "monitor", "televize", "novy", "nova", "nove",
    "wifi", "wi", "fi",
}
COLORS = re.compile(
    r"^(cern\w*|bil\w*|modr\w*|sed\w*|stribrn\w*|zlat\w*|zelen\w*|fialov\w*|ruzov\w*|cerven\w*|oranzov\w*|zlut\w*"
    r"|hvezdn\w*|temne|tmave|svetle|mlhov\w*|kosmick\w*|nebesk\w*|blankytn\w*|ledovcov\w*|burgund\w*|levandul\w*"
    r"|vesmirn\w*|prirodni|poustni|pruhledn\w*|inkoust\w*|citrus\w*|pantone|awesome|phantom|space"
    r"|black|white|blue|gr[ae]y|silver|gold|green|purple|violet|pink|red|orange|yellow|graphite|midnight"
    r"|starlight|titan\w*|cobalt|lavender|mint|navy|cream|beige)$"
)
CELLULAR = re.compile(r"\b(cellular|lte|esim)\b")
WATCH_SIZE = re.compile(r"^\d{2}mm$")


def kind_of(name: str, watches: list[dict] = ()) -> str:
    text = f" {normalize(name)} "
    # příslušenství jen podle začátku názvu („Kabel Apple…“), ne „AirPods s nabíjecím pouzdrem“
    head = " " + " ".join(text.split()[:4]) + " "
    for kind, by_name, _ in KINDS:
        if by_name.search(head if kind == ACCESSORY else text):
            return kind
    for w in watches:
        if w.get("type") == "model":
            continue
        source = normalize(f"{w.get('name', '')} {w.get('url', '')}")
        for kind, _, by_watch in KINDS:
            if by_watch and by_watch.search(source):
                return kind
    return OTHER


def brand_of(name: str, shop: str = "") -> str:
    words = normalize(name.replace("'", "")).split()
    for w in words:
        if w in BRANDS:
            return BRANDS[w]
    if words and words[0] == "watch":  # „WATCH SE 3 44 …“ na Comforu
        return "Apple"
    return SHOP_BRAND.get(shop, OTHER)


def model_of(name: str, brand: str, kind: str) -> dict | None:
    """Vrátí {"key": …, "storage": GB | None} nebo None, když se produkt párovat nemá."""
    if brand == OTHER or kind == ACCESSORY:
        return None
    text = normalize(name.replace("+", " plus ").replace("'", ""))
    variant = ""
    if kind in ("Tablety", "Chytré hodinky"):
        variant = "cell" if CELLULAR.search(text) or (kind == "Tablety" and re.search(r"\b5g\b", text)) else "wifi"
    toks = text.split()
    storage: float | None = None
    head: list[str] = []
    cut = False
    for i, t in enumerate(toks):
        m = re.fullmatch(r"(\d+(?:\.\d+)?)(gb|tb)", t)
        if m:
            gb = float(m.group(1)) * (1024 if m.group(2) == "tb" else 1)
            if gb >= 32 and (storage is None or gb > storage):
                storage = gb
            cut = True
            continue
        if cut:
            continue
        if kind == "Chytré hodinky" and (WATCH_SIZE.match(t) or (re.fullmatch(r"\d{2}", t) and i + 1 < len(toks) and toks[i + 1] == "mm")):
            head.append(t if t.endswith("mm") else f"{t}mm")
            cut = True  # za velikostí pouzdra bývá barva a řemínek
            continue
        if COLORS.match(t):
            cut = True
            continue
        if t in BRANDS and BRANDS[t] == brand and t not in SERIES:
            continue
        if t in MODEL_DROP or CELLULAR.fullmatch(t) or re.fullmatch(r"(19|20)\d\d", t):
            continue
        if t == "plus" and variant and i > 0 and toks[i - 1] in ("fi", "wifi"):
            continue  # „Wi-Fi + Cellular“
        if t == "5g" and not any(h in ("redmi", "poco") for h in head):
            continue
        head.append(t)
    if not (len(head) >= 2 or any(re.search(r"\d", h) for h in head)):
        return None
    key = f"{brand}|{kind}|{' '.join(head)}" + (f"|{variant}" if variant else "")
    return {"key": key, "storage": int(storage) if storage else None}


def describe(name: str, shop: str, watches: list[dict] = (), gtin: str | None = None) -> dict:
    kind = kind_of(name, watches)
    brand = brand_of(name, shop)
    model = model_of(name, brand, kind)
    if model and gtin:
        model["gtin"] = gtin
    return {"kind": kind, "brand": brand, "model": model}


def same_offer_key(entry: dict) -> str | None:
    """Klíč pro porovnání napříč obchody (model + kapacita), nebo None."""
    m = entry.get("model")
    if not m:
        return None
    return m["key"]


def compatible(a: dict, b: dict) -> bool:
    """Dva produkty se stejným klíčem modelu: sedí i kapacita (nebo ji jeden neuvádí)?"""
    ma, mb = a.get("model"), b.get("model")
    if not ma or not mb:
        return False
    if ma.get("gtin") and mb.get("gtin"):
        return ma["gtin"] == mb["gtin"]
    if ma["key"] != mb["key"]:
        return False
    return ma["storage"] is None or mb["storage"] is None or ma["storage"] == mb["storage"]

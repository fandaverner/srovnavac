"""Sledování (watches) – co se má hlídat a jak se produkty přiřazují.

Typy sledování:

* ``category`` – výpis kategorie e-shopu (URL), sbírají se všechny produkty
  z prvních `pages` stránek,
* ``product`` – konkrétní stránka produktu (URL),
* ``model`` – hledaný model podle klíčových slov (např. „galaxy s25 256“);
  přiřazují se mu produkty ze všech sledovaných kategorií a produktů,
  takže stačí sledovat kategorii „Mobilní telefony“ ve více obchodech.
"""

from __future__ import annotations

import re
import unicodedata

from .anomaly import Rule

VALID_TYPES = ("category", "product", "model")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"(\d)\s*(gb|tb)\b", r"\1\2", text)  # „256 GB“ == „256GB“
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _tokens(value: str | list[str] | None) -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        value = " ".join(value)
    return normalize(value).split()


def matches_model(watch: dict, name: str, price: float | None) -> bool:
    words = f" {normalize(name)} "
    for token in _tokens(watch.get("keywords")):
        if f" {token} " not in words:
            return False
    for token in _tokens(watch.get("exclude")):
        if f" {token} " in words:
            return False
    max_price = watch.get("max_price")
    if max_price and price and price > float(max_price):
        return False
    min_price = watch.get("min_price")
    if min_price and price and price < float(min_price):
        return False
    return True


def rule_for(watch: dict, defaults: dict) -> Rule:
    base = defaults.get(watch.get("type", "category"), {})
    return Rule(
        min_drop_pct=float(watch.get("min_drop_pct", base.get("min_drop_pct", 15))),
        sigma_k=float(watch.get("sigma_k", base.get("sigma_k", 3))),
        min_history=int(base.get("min_history", 5)),
    )


def most_sensitive(rules: list[Rule]) -> Rule:
    return min(rules, key=lambda r: (r.min_drop_pct, r.sigma_k))


def validate(watch: dict) -> list[str]:
    errors = []
    kind = watch.get("type")
    if kind not in VALID_TYPES:
        errors.append(f"Neznámý typ sledování: {kind!r}")
    if kind in ("category", "product"):
        url = str(watch.get("url", ""))
        if not re.match(r"^https?://[^/\s]+\.[a-z]{2,}(/\S*)?$", url, re.I):
            errors.append("Chybí platná adresa (URL) kategorie nebo produktu.")
    if kind == "model" and not _tokens(watch.get("keywords")):
        errors.append("U modelu vyplňte klíčová slova, např. „galaxy s25 256gb“.")
    for key in ("max_price", "min_price", "min_drop_pct"):
        if key in watch and watch[key] not in (None, ""):
            try:
                if float(watch[key]) < 0:
                    raise ValueError
            except (TypeError, ValueError):
                errors.append(f"Hodnota {key} musí být kladné číslo.")
    pages = watch.get("pages")
    if pages is not None and (not isinstance(pages, int) or not 1 <= pages <= 10):
        errors.append("Počet stránek kategorie musí být 1–10.")
    return errors

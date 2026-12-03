"""Zpracuje issue vytvořené z webu (přidání / úprava / zrušení sledování)
a upraví config/watches.json.

Tělo issue obsahuje blok ```json { "action": "add" | "remove", ... } ```.
Výsledek (text komentáře) se zapíše do souboru z argumentu --comment-out.
Návratový kód 0 = změna provedena, 2 = neplatný požadavek.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from collector.watches import validate  # noqa: E402

TYPE_LABELS = {"category": "kategorie", "product": "produkt", "model": "model"}
ALLOWED_KEYS = {
    "id", "type", "name", "url", "pages", "keywords", "exclude",
    "max_price", "min_price", "min_drop_pct",
}


def parse_body(body: str) -> dict:
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", body or "", re.S)
    if not match:
        raise ValueError("V issue chybí blok s JSON daty sledování.")
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON v issue nejde přečíst: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("Data sledování musí být objekt.")
    return data


def make_id(watch: dict) -> str:
    key = f"{watch['type']}|{watch.get('url') or watch.get('keywords')}"
    return "w-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]


def clean_watch(data: dict) -> dict:
    watch = {k: v for k, v in data.items() if k in ALLOWED_KEYS and v not in (None, "", [])}
    for key in ("max_price", "min_price", "min_drop_pct"):
        if key in watch:
            try:
                watch[key] = float(watch[key])
            except (TypeError, ValueError):
                pass
    if "pages" in watch:
        try:
            watch["pages"] = int(watch["pages"])
        except (TypeError, ValueError):
            pass
    for key in ("keywords", "exclude"):
        if isinstance(watch.get(key), list):
            watch[key] = " ".join(str(x) for x in watch[key])
    if "url" in watch:
        watch["url"] = str(watch["url"]).strip()
    if not watch.get("name"):
        watch["name"] = watch.get("keywords") or watch.get("url", "")
    return watch


def apply(watches: list[dict], data: dict) -> tuple[list[dict], str]:
    action = data.get("action", "add")
    if action == "remove":
        wid = data.get("id")
        remaining = [w for w in watches if w["id"] != wid]
        if len(remaining) == len(watches):
            raise ValueError(f"Sledování {wid!r} neexistuje.")
        removed = next(w for w in watches if w["id"] == wid)
        return remaining, f"🗑️ Sledování **{removed.get('name', wid)}** bylo zrušeno."
    if action != "add":
        raise ValueError(f"Neznámá akce {action!r}.")

    watch = clean_watch(data)
    errors = validate(watch)
    if errors:
        raise ValueError(" ".join(errors))
    watch.setdefault("id", make_id(watch))
    existing = next((w for w in watches if w["id"] == watch["id"]), None)
    if existing:
        watch["created"] = existing.get("created", date.today().isoformat())
        watches = [watch if w["id"] == watch["id"] else w for w in watches]
        verb = "upraveno"
    else:
        watch["created"] = date.today().isoformat()
        watches = watches + [watch]
        verb = "přidáno"
    label = TYPE_LABELS[watch["type"]]
    return watches, f"✅ Sledování ({label}) **{watch['name']}** bylo {verb}. Ceny se začnou sbírat při nejbližším běhu (spouštím ho hned)."


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".", type=Path)
    parser.add_argument("--comment-out", type=Path, required=True)
    args = parser.parse_args()

    body = os.environ.get("ISSUE_BODY", "")
    path = args.root / "config" / "watches.json"
    watches = json.loads(path.read_text(encoding="utf-8"))
    try:
        watches, message = apply(watches, parse_body(body))
    except ValueError as exc:
        args.comment_out.write_text(f"⚠️ Požadavek se nepodařilo zpracovat: {exc}", encoding="utf-8")
        return 2
    path.write_text(json.dumps(watches, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.comment_out.write_text(message, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

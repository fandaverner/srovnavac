"""Denní běh: stáhne ceny pro všechna sledování, uloží historii, najde
neobvyklé slevy a připraví data pro web.

Spuštění:  python -m collector.run [--root .] [--notify-out alerts.md]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import anomaly, catalog, render
from .extract import Offer, extract_listing, extract_product, guess_page_url, next_page_url
from .fetch import BlockedByRobots, Fetcher
from .watches import matches_model, most_sensitive, rule_for

log = logging.getLogger("collector")

ALERT_COOLDOWN_DAYS = 7
MAX_ALERTS_KEPT = 500
STALE_AFTER_DAYS = 14


COUNTS_KEPT = 30


def structure_warning(series: list, count: int, info: dict) -> str | None:
    """Upozornění, když kategorie najednou vrací mnohem méně produktů nebo stránek
    (obchod mohl změnit strukturu stránky nebo stránkování)."""
    wanted, fetched = info.get("pages_wanted"), info.get("pages_fetched")
    previous = [c for _, c in series[-7:]]
    if len(previous) >= 2:
        usual = sorted(previous)[len(previous) // 2]
        if usual >= 6 and count < usual * 0.5:
            return (
                f"Našlo se jen {count} produktů, obvykle kolem {usual}. "
                "Obchod možná změnil stránku nebo stránkování – zkontroluj odkaz."
            )
    if wanted and fetched is not None and 1 <= fetched < wanted and len(previous) >= 2 and count < max(previous) * 0.8:
        return f"Načetla se jen {fetched} z {wanted} stránek. Obchod možná změnil stránkování."
    return None


def product_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path: Path, data, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(data, ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8")


# ------------------------------------------------------------------ sběr


def collect_category(fetcher: Fetcher, watch: dict, renderer=None, info: dict | None = None) -> list[Offer]:
    """Produkty z prvních `pages` stránek kategorie. Do `info` zapíše, kolik
    stránek se opravdu načetlo (kvůli hlídání změn stránkování)."""
    info = info if info is not None else {}
    url = watch["url"]
    pages = int(watch.get("pages", 2))
    offers: dict[str, Offer] = {}
    info["pages_wanted"] = pages
    info["pages_fetched"] = 0
    for page in range(1, pages + 1):
        try:
            html = fetcher.get(url)
        except Exception as exc:
            if page == 1:
                raise
            # další stránka nemusí existovat – to, co už máme, si necháme
            log.info("%s: stránka %d nedostupná (%s)", watch["url"], page, exc)
            break
        found = extract_listing(html, url)
        if page == 1 and not found and renderer is not None:
            # obchod doplňuje ceny až JavaScriptem → vykreslit v prohlížeči (jen 1. stránku)
            log.info("%s: bez cen v HTML, vykresluji v prohlížeči", url)
            info["pages_wanted"] = 1  # vykresluje se jen první stránka
            rendered = renderer.listing(url)
            info["pages_fetched"] = 1 if rendered else 0
            return rendered
        if found:
            info["pages_fetched"] = page
        new = [o for o in found if o.url not in offers]
        for offer in new:
            offers[offer.url] = offer
        if page == pages or not new:
            break
        nxt = next_page_url(html, url) or guess_page_url(watch["url"], page + 1)
        if not nxt or nxt == url:
            break
        url = nxt
    return list(offers.values())


def collect_product(fetcher: Fetcher, watch: dict, renderer=None) -> list[Offer]:
    html = fetcher.get(watch["url"])
    offer = extract_product(html, watch["url"])
    if offer is None and renderer is not None:
        log.info("%s: bez ceny v HTML, vykresluji v prohlížeči", watch["url"])
        offer = renderer.product(watch["url"])
    return [offer] if offer else []


def record(products_dir: Path, offer: Offer, watch_id: str, today: str) -> str:
    pid = product_id(offer.url)
    path = products_dir / f"{pid}.json"
    item = read_json(path, None) or {
        "id": pid,
        "url": offer.url,
        "shop": offer.shop,
        "first_seen": today,
        "history": [],
        "sources": [],
    }
    item["name"] = offer.name
    item["currency"] = offer.currency
    if offer.image:
        item["image"] = offer.image
    if offer.gtin:
        item["gtin"] = offer.gtin
    if offer.available is not None or item.get("last_seen") != today:
        item["available"] = offer.available  # None = obchod dostupnost neuvádí
    item["last_seen"] = today
    if watch_id not in item["sources"]:
        item["sources"].append(watch_id)
    history = item["history"]
    if history and history[-1][0] == today:
        history[-1][1] = min(history[-1][1], offer.price)  # více měření za den → nejnižší
    else:
        history.append([today, offer.price])
    write_json(path, item, compact=True)
    return pid


# ------------------------------------------------------------------ vyhodnocení


def matched_watches(item: dict, watches: list[dict]) -> list[dict]:
    price = item["history"][-1][1] if item.get("history") else None
    result = []
    for w in watches:
        if w["type"] in ("category", "product") and w["id"] in item.get("sources", []):
            if w["type"] == "category" and w.get("keywords"):
                if not matches_model(w, item["name"], price):
                    continue
            result.append(w)
        elif w["type"] == "model" and matches_model(w, item["name"], price):
            result.append(w)
    return result


def should_alert(alerts: list[dict], pid: str, price: float, today: str) -> bool:
    limit = date.fromisoformat(today) - timedelta(days=ALERT_COOLDOWN_DAYS)
    for alert in alerts:
        if alert["product_id"] == pid and date.fromisoformat(alert["date"]) > limit:
            if price >= alert["price"] * 0.99:
                return False
    return True


STATUS_TEXT = {
    "new": "Nový",
    "ok": "Beze změny",
    "price_down": "Zlevnil",
    "price_up": "Zdražil",
    "sold_out": "Vyprodáno",
    "missing": "V posledním sběru nenalezen",
    "fetch_failed": "Stahování selhalo",
}


def product_status(item: dict, today: str, watch_ok: dict[str, bool]) -> str:
    """Stav produktu po dnešním sběru.

    * nenalezen / selhalo stahování: produkt dnes nemá cenu – rozlišuje se, jestli
      jeho kategorie dnes prošla (produkt z výpisu zmizel) nebo selhala,
    * vyprodáno: obchod ve strukturovaných datech uvádí, že není skladem,
    * nový / zlevnil / zdražil / beze změny podle předchozího měření.
    """
    history = item["history"]
    if item.get("last_seen", history[-1][0]) != today:
        results = [watch_ok[w] for w in item.get("sources", []) if w in watch_ok]
        if results and not any(results):
            return "fetch_failed"
        return "missing"
    if item.get("available") is False:
        return "sold_out"
    if len(history) < 2 or item.get("first_seen") == today:
        return "new"
    prev, price = history[-2][1], history[-1][1]
    if price < prev:
        return "price_down"
    if price > prev:
        return "price_up"
    return "ok"


def unify_gtins(entries: list[dict]) -> None:
    """Produkty se stejným EAN dostanou stejný klíč modelu (i když se názvy liší)."""
    by_gtin: dict[str, dict] = {}
    for e in entries:
        m = e.get("model")
        gtin = m and m.get("gtin")
        if not gtin:
            continue
        if gtin in by_gtin:
            first = by_gtin[gtin]
            m["key"] = first["key"]
            if m["storage"] is None:
                m["storage"] = first["storage"]
        else:
            by_gtin[gtin] = m


def compare_shops(entries: list[dict], today: str) -> None:
    """Ke každému produktu doplní srovnání stejného modelu v ostatních obchodech."""
    recent = date.fromisoformat(today) - timedelta(days=2)
    groups: dict[str, list[dict]] = {}
    for e in entries:
        m = e.get("model")
        if m and not e["stale"]:
            groups.setdefault(m["key"], []).append(e)
    for e in entries:
        m = e.get("model")
        if not m:
            continue
        offers = [
            x
            for x in groups.get(m["key"], [])
            if catalog.compatible(e, x)
            and date.fromisoformat(x["last_seen"]) >= recent
            and x.get("status") != "sold_out"
        ]
        shops = {x["shop"] for x in offers} | {e["shop"]}
        if len(offers) < 2 and len(shops) < 2:
            continue
        best = min(offers, key=lambda x: x["price"]) if offers else e
        e["compare"] = {
            "shops": len(shops),
            "offers": len(offers),
            "best_price": best["price"],
            "best_shop": best["shop"],
            "best_id": best["id"],
            "best_url": best["url"],
            "is_best": e["price"] <= best["price"],
        }


def watch_ok_today(statuses: list[dict], today: str) -> dict[str, bool]:
    return {s["watch"]: bool(s.get("ok")) for s in statuses if s.get("date", today) == today}


def build(root: Path, today: str, statuses: list[dict], repo: str | None, generated_at: str | None = None) -> list[dict]:
    """Projde všechny produkty, spočítá statistiky, stav, srovnání obchodů a anomálie, zapíše index."""
    data_dir = root / "data"
    watches = read_json(root / "config" / "watches.json", [])
    by_id = {w["id"]: w for w in watches}
    settings = read_json(root / "config" / "settings.json", {})
    defaults = settings.get("rules", {})
    alerts = read_json(data_dir / "alerts.json", [])
    index = []
    found: list[tuple[dict, anomaly.Anomaly]] = []
    stale_limit = date.fromisoformat(today) - timedelta(days=STALE_AFTER_DAYS)
    watch_ok = watch_ok_today(statuses, today)

    for path in sorted((data_dir / "products").glob("*.json")):
        item = read_json(path, None)
        if not item or not item.get("history"):
            continue
        hits = matched_watches(item, watches)
        if not hits:
            continue
        last_seen = item.get("last_seen", item["history"][-1][0])
        sources = [by_id[w] for w in item.get("sources", []) if w in by_id]
        status = product_status(item, today, watch_ok)
        entry = {
            "id": item["id"],
            "name": item["name"],
            "url": item["url"],
            "shop": item["shop"],
            "image": item.get("image"),
            "first_seen": item.get("first_seen"),
            "last_seen": last_seen,
            "stale": date.fromisoformat(last_seen) < stale_limit,
            "status": status,
            "available": item.get("available"),
            "watches": [w["id"] for w in hits],
            **catalog.describe(item["name"], item["shop"], sources, item.get("gtin")),
            **anomaly.stats(item["history"], last_seen),
        }
        if last_seen == today and status != "sold_out":
            rule = most_sensitive([rule_for(w, defaults) for w in hits])
            hit = anomaly.evaluate(item["history"], today, rule)
            if hit:
                entry["anomaly"] = {
                    "drop_pct": hit.drop_pct,
                    "baseline": hit.baseline,
                    "reason": hit.reason,
                    "low_confidence": hit.low_confidence,
                }
                found.append((entry, hit))
        index.append(entry)

    unify_gtins(index)
    compare_shops(index, today)

    new_alerts: list[dict] = []
    for entry, hit in found:
        cmp = entry.get("compare")
        reason = hit.reason
        if cmp and cmp["shops"] > 1:
            if cmp["is_best"]:
                reason += f" Nejlevnější ze {cmp['shops']} obchodů."
            else:
                reason += f" Pozor: v {cmp['best_shop']} je stejný model ještě levněji ({cmp['best_price']:,.0f} Kč).".replace(",", " ")
            entry["anomaly"]["reason"] = reason
        if should_alert(alerts, entry["id"], hit.price, today):
            new_alerts.append(
                {
                    "date": today,
                    "product_id": entry["id"],
                    "name": entry["name"],
                    "url": entry["url"],
                    "shop": entry["shop"],
                    "image": entry.get("image"),
                    "price": hit.price,
                    "baseline": hit.baseline,
                    "drop_pct": hit.drop_pct,
                    "all_time_low": hit.all_time_low,
                    "low_confidence": hit.low_confidence,
                    "reason": reason,
                    "watches": entry["watches"],
                    "compare": cmp,
                }
            )

    alerts = (new_alerts + alerts)[:MAX_ALERTS_KEPT]
    write_json(data_dir / "alerts.json", alerts)
    write_json(
        data_dir / "index.json",
        {
            "generated_at": generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "date": today,
            "repo": repo,
            "runner": os.environ.get("RUNNER_ENVIRONMENT") if generated_at is None else read_json(data_dir / "index.json", {}).get("runner"),
            "watches": watches,
            "status": statuses,
            "status_text": STATUS_TEXT,
            "products": index,
        },
    )
    return new_alerts


def notification_markdown(new_alerts: list[dict], site_url: str | None) -> str:
    lines = [f"Hlídač našel **{len(new_alerts)}** neobvyklých slev:\n"]
    for a in sorted(new_alerts, key=lambda x: -x["drop_pct"]):
        price = f"{a['price']:,.0f}".replace(",", " ")
        badge = " · 🏆 historické minimum" if a.get("all_time_low") else ""
        lines.append(f"### [{a['name']}]({a['url']})")
        if a.get("image"):
            lines.append(f'<img src="{a["image"]}" alt="" width="140">\n')
        lines.append(f"**{price} Kč** (−{a['drop_pct']:.0f} %) · {a['shop']}{badge}\n")
        lines.append(f"{a['reason']}\n")
    if site_url:
        lines.append(f"\n[Otevřít hlídač cen]({site_url})")
    return "\n".join(lines)


# ------------------------------------------------------------------ main


def run(root: Path, today: str | None = None, fetcher: Fetcher | None = None, renderer=None) -> list[dict]:
    today = today or date.today().isoformat()
    settings = read_json(root / "config" / "settings.json", {})
    watches = read_json(root / "config" / "watches.json", [])
    fetcher = fetcher or Fetcher(
        user_agent=settings.get("user_agent", "SrovnavacCen/1.0"),
        delay_seconds=float(settings.get("delay_seconds", 3)),
    )
    products_dir = root / "data" / "products"
    own_renderer = False
    if renderer is None and settings.get("render", True) and render.available():
        renderer = render.Renderer(settings.get("user_agent", "SrovnavacCen/1.0"))
        own_renderer = True
    statuses = []
    counts_path = root / "data" / "counts.json"
    counts: dict[str, list] = read_json(counts_path, {})
    budget = float(settings.get("time_budget_minutes", 25)) * 60
    started = time.monotonic()
    for watch in watches:
        if watch["type"] not in ("category", "product"):
            continue
        status = {"watch": watch["id"], "url": watch["url"], "date": today}
        if time.monotonic() - started > budget:
            # radši uložit, co už máme, než aby GitHub úlohu po limitu zrušil i s daty
            status.update(ok=False, count=0, error="Nestihlo se v časovém limitu sběru.")
            log.warning("%s: vynecháno, vypršel časový limit sběru", watch["url"])
            statuses.append(status)
            continue
        log.info("%s: stahuji", watch["url"])
        try:
            info: dict = {}
            if watch["type"] == "category":
                offers = collect_category(fetcher, watch, renderer, info)
            else:
                offers = collect_product(fetcher, watch, renderer)
            for offer in offers:
                record(products_dir, offer, watch["id"], today)
            status.update(ok=bool(offers), count=len(offers), **info)
            if not offers:
                status["error"] = "Na stránce se nepodařilo najít žádné ceny."
            else:
                warning = structure_warning(counts.get(watch["id"], []), len(offers), info)
                if warning:
                    status["warning"] = warning
            log.info("%s: %d produktů", watch["url"], len(offers))
        except BlockedByRobots:
            status.update(ok=False, count=0, error="Obchod tuto adresu zakazuje robotům (robots.txt).")
            log.warning("%s: zakázáno v robots.txt", watch["url"])
        except Exception as exc:  # jeden rozbitý zdroj nesmí zastavit ostatní
            status.update(ok=False, count=0, error=f"{type(exc).__name__}: {exc}"[:300])
            log.exception("%s: chyba", watch["url"])
        statuses.append(status)
    if own_renderer:
        renderer.close()
    for st in statuses:  # počty produktů na kategorii za posledních 30 sběrů
        if st.get("ok"):
            series = [c for c in counts.get(st["watch"], []) if c[0] != today]
            counts[st["watch"]] = (series + [[today, st["count"]]])[-COUNTS_KEPT:]
    write_json(counts_path, counts)
    return build(root, today, statuses, os.environ.get("GITHUB_REPOSITORY"))


def site_url() -> str | None:
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo or "/" not in repo:
        return None
    owner, name = repo.split("/", 1)
    return f"https://{owner.lower()}.github.io/{name}/"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", type=Path)
    parser.add_argument("--notify-out", type=Path, help="kam zapsat text upozornění (Markdown)")
    parser.add_argument("--site-url")
    parser.add_argument("--rebuild", action="store_true", help="jen přepočítat index bez stahování")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.rebuild:
        index = read_json(args.root / "data" / "index.json", {})
        new_alerts = build(
            args.root,
            index.get("date") or date.today().isoformat(),
            index.get("status", []),
            index.get("repo") or os.environ.get("GITHUB_REPOSITORY"),
            generated_at=index.get("generated_at"),
        )
    else:
        new_alerts = run(args.root)
    log.info("nových upozornění: %d", len(new_alerts))
    if args.notify_out and new_alerts:
        args.notify_out.write_text(notification_markdown(new_alerts, args.site_url or site_url()), encoding="utf-8")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
                out.write("alerts=true\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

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
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import anomaly, render
from .extract import Offer, extract_listing, extract_product, guess_page_url, next_page_url
from .fetch import BlockedByRobots, Fetcher
from .watches import matches_model, most_sensitive, rule_for

log = logging.getLogger("collector")

ALERT_COOLDOWN_DAYS = 7
MAX_ALERTS_KEPT = 500
STALE_AFTER_DAYS = 14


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


def collect_category(fetcher: Fetcher, watch: dict, renderer=None) -> list[Offer]:
    url = watch["url"]
    pages = int(watch.get("pages", 2))
    offers: dict[str, Offer] = {}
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
            return renderer.listing(url)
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


def build(root: Path, today: str, statuses: list[dict], repo: str | None) -> list[dict]:
    """Projde všechny produkty, spočítá statistiky a anomálie, zapíše index."""
    data_dir = root / "data"
    watches = read_json(root / "config" / "watches.json", [])
    settings = read_json(root / "config" / "settings.json", {})
    defaults = settings.get("rules", {})
    alerts = read_json(data_dir / "alerts.json", [])
    new_alerts: list[dict] = []
    index = []
    stale_limit = date.fromisoformat(today) - timedelta(days=STALE_AFTER_DAYS)

    for path in sorted((data_dir / "products").glob("*.json")):
        item = read_json(path, None)
        if not item or not item.get("history"):
            continue
        hits = matched_watches(item, watches)
        if not hits:
            continue
        last_seen = item.get("last_seen", item["history"][-1][0])
        entry = {
            "id": item["id"],
            "name": item["name"],
            "url": item["url"],
            "shop": item["shop"],
            "image": item.get("image"),
            "last_seen": last_seen,
            "stale": date.fromisoformat(last_seen) < stale_limit,
            "watches": [w["id"] for w in hits],
            **anomaly.stats(item["history"], last_seen),
        }
        if last_seen == today:
            rule = most_sensitive([rule_for(w, defaults) for w in hits])
            found = anomaly.evaluate(item["history"], today, rule)
            if found:
                entry["anomaly"] = {
                    "drop_pct": found.drop_pct,
                    "baseline": found.baseline,
                    "reason": found.reason,
                    "low_confidence": found.low_confidence,
                }
                if should_alert(alerts, item["id"], found.price, today):
                    new_alerts.append(
                        {
                            "date": today,
                            "product_id": item["id"],
                            "name": item["name"],
                            "url": item["url"],
                            "shop": item["shop"],
                            "image": item.get("image"),
                            "price": found.price,
                            "baseline": found.baseline,
                            "drop_pct": found.drop_pct,
                            "all_time_low": found.all_time_low,
                            "low_confidence": found.low_confidence,
                            "reason": found.reason,
                            "watches": entry["watches"],
                        }
                    )
        index.append(entry)

    alerts = (new_alerts + alerts)[:MAX_ALERTS_KEPT]
    write_json(data_dir / "alerts.json", alerts)
    write_json(
        data_dir / "index.json",
        {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "date": today,
            "repo": repo,
            "runner": os.environ.get("RUNNER_ENVIRONMENT"),
            "watches": watches,
            "status": statuses,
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
    for watch in watches:
        if watch["type"] not in ("category", "product"):
            continue
        status = {"watch": watch["id"], "url": watch["url"], "date": today}
        try:
            collector = collect_category if watch["type"] == "category" else collect_product
            offers = collector(fetcher, watch, renderer)
            for offer in offers:
                record(products_dir, offer, watch["id"], today)
            status.update(ok=bool(offers), count=len(offers))
            if not offers:
                status["error"] = "Na stránce se nepodařilo najít žádné ceny."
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
            date.today().isoformat(),
            index.get("status", []),
            os.environ.get("GITHUB_REPOSITORY"),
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

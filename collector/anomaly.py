"""Detekce neobvyklých slev.

Nesrovnáváme s „původní cenou“, kterou uvádí obchod (ta bývá nafouknutá),
ale s vlastní historií cen, kterou si hlídač sám nasbíral:

* **základ** = medián ceny za posledních 30 dní (bez dneška),
* **pokles** = o kolik % je dnešní cena pod základem,
* **volatilita** = robustní odchylka (MAD) ceny kolem 90denního mediánu
  v procentech; produkty, jejichž cena běžně skáče, potřebují větší pokles,
* sleva je **neobvyklá**, když pokles ≥ max(minimální %, k × volatilita)
  a zároveň je cena nejnižší za posledních 30 dní.

Historie se ukládá bez omezení. Kromě 30denního základu se proto u každé slevy
uvádí i delší souvislosti: jestli je cena nejnižší za 90 dní / za celou dobu,
nebo jestli v posledním roce už bylo levněji (pak jde spíš o návrat k běžné
akční ceně než o mimořádnou nabídku).

Pro produkty s krátkou historií (méně než `min_history` dní) se hlídá jen
pokles oproti předchozímu měření a výsledek je označen jako méně jistý.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median


@dataclass
class Rule:
    min_drop_pct: float = 15.0
    sigma_k: float = 3.0
    min_history: int = 5


@dataclass
class Anomaly:
    price: float
    baseline: float
    drop_pct: float
    threshold_pct: float
    volatility_pct: float
    all_time_low: bool
    low_confidence: bool
    reason: str
    cheaper_before: float | None = None  # nejnižší cena za posledních 365 dní, je-li nižší než dnešní


def _context(prior: list[tuple[str, float]], price: float, day: date) -> tuple[str, float | None]:
    """Text o delší historii (90 dní, rok, celá doba) a případná dřívější nižší cena."""
    first = _parse(prior[0][0])
    last365 = [p for d, p in prior if _parse(d) >= day - timedelta(days=365)]
    low365 = min(last365) if last365 else None
    if low365 is not None and low365 < price:
        when = max(d for d, p in prior if p == low365)
        return (
            f"; pozor, {_parse(when).day}. {_parse(when).month}. {_parse(when).year} stál jen "
            f"{low365:,.0f} Kč".replace(",", " "),
            low365,
        )
    span = (day - first).days
    if price < min(p for _, p in prior):
        if span >= 365:
            return "; nejnižší cena za více než rok sledování", None
        if span >= 90:
            return f"; nejnižší cena za celých {span} dní sledování", None
        return "; nejnižší cena, jakou jsme kdy viděli", None
    return "", None


def _parse(d: str) -> date:
    return date.fromisoformat(d)


def evaluate(history: list[list], today: str, rule: Rule) -> Anomaly | None:
    """`history` = [[ 'YYYY-MM-DD', cena ], ...] seřazené podle data, včetně dneška."""
    if not history or history[-1][0] != today:
        return None
    price = float(history[-1][1])
    day = _parse(today)
    prior = [(d, float(p)) for d, p in history[:-1]]
    if not prior:
        return None
    all_time_low = price < min(p for _, p in prior)

    last30 = [p for d, p in prior if _parse(d) >= day - timedelta(days=30)]
    if len(last30) < rule.min_history:
        previous = prior[-1][1]
        drop = (previous - price) / previous * 100
        threshold = max(rule.min_drop_pct * 1.5, 20.0) if rule.sigma_k else rule.min_drop_pct
        if drop >= threshold:
            return Anomaly(
                price=price,
                baseline=previous,
                drop_pct=round(drop, 1),
                threshold_pct=round(threshold, 1),
                volatility_pct=0.0,
                all_time_low=all_time_low,
                low_confidence=True,
                reason=f"Cena klesla o {drop:.0f} % oproti poslednímu měření (krátká historie, sledujeme od {_parse(prior[0][0]).day}. {_parse(prior[0][0]).month}.).",
            )
        return None

    baseline = median(last30)
    drop = (baseline - price) / baseline * 100

    last90 = [p for d, p in prior if _parse(d) >= day - timedelta(days=90)]
    med90 = median(last90)
    mad = median(abs(p - med90) / med90 for p in last90)
    volatility = 1.4826 * mad * 100
    threshold = max(rule.min_drop_pct, rule.sigma_k * volatility)

    if drop >= threshold and price < min(last30):
        why = f"Cena je o {drop:.0f} % pod 30denním mediánem ({baseline:,.0f} Kč)".replace(",", " ")
        if rule.sigma_k and volatility > 0:
            why += f"; běžné kolísání tohoto produktu je jen ±{volatility:.1f} %"
        context, cheaper = _context(prior, price, day)
        why += context
        return Anomaly(
            cheaper_before=cheaper,
            price=price,
            baseline=round(baseline, 2),
            drop_pct=round(drop, 1),
            threshold_pct=round(threshold, 1),
            volatility_pct=round(volatility, 1),
            all_time_low=all_time_low,
            low_confidence=False,
            reason=why + ".",
        )
    return None


def stats(history: list[list], today: str) -> dict:
    """Souhrnné ukazatele pro web (bez ohledu na to, zda jde o anomálii)."""
    if not history:
        return {}
    day = _parse(today)
    prices = [float(p) for _, p in history]
    price = prices[-1]
    last30 = [float(p) for d, p in history if _parse(d) >= day - timedelta(days=30)]
    last90 = [float(p) for d, p in history if _parse(d) >= day - timedelta(days=90)]
    last365 = [float(p) for d, p in history if _parse(d) >= day - timedelta(days=365)]
    med30 = median(last30) if last30 else price
    prev = prices[-2] if len(prices) > 1 else None
    return {
        "price": price,
        "prev_price": prev,
        "change_pct": round((price - prev) / prev * 100, 1) if prev else 0.0,
        "min_price": min(prices),
        "max_price": max(prices),
        "median30": round(med30, 2),
        "vs_median30_pct": round((price - med30) / med30 * 100, 1) if med30 else 0.0,
        "is_all_time_low": len(prices) > 1 and price <= min(prices[:-1]),
        "min90": min(last90) if last90 else price,
        "min365": min(last365) if last365 else price,
        "median90": round(median(last90), 2) if last90 else price,
        "since": history[0][0],
        "days": len(prices),
    }

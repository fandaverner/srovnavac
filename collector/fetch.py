"""Šetrné stahování stránek: respektuje robots.txt, má prodlevy mezi požadavky
a omezený počet opakování."""

from __future__ import annotations

import logging
import random
import time
from urllib.parse import urlsplit

import requests

from .robots import RobotsRules

log = logging.getLogger(__name__)


MAX_RETRY_WAIT = 60.0  # déle na jeden obchod nečekáme, jinak sběr nestihne časový limit


def retry_after(value: str | None, default: float) -> float:
    try:
        return min(max(float(value), default), MAX_RETRY_WAIT)
    except (TypeError, ValueError):
        return min(default, MAX_RETRY_WAIT)


class BlockedByRobots(Exception):
    """Adresu zakazuje robots.txt daného e-shopu – nestahujeme ji."""


class HostUnavailable(requests.RequestException):
    """Obchod nás v tomto běhu odmítl (403, opakované 429) nebo neodpovídá.
    Další jeho adresy už nezkoušíme, ať sběr nevisí."""


class Fetcher:
    def __init__(
        self,
        user_agent: str,
        delay_seconds: float = 3.0,
        timeout: float = 20.0,
        retries: int = 1,
        session: requests.Session | None = None,
    ) -> None:
        self.user_agent = user_agent
        self.delay = delay_seconds
        self.timeout = timeout
        self.retries = retries
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "cs-CZ,cs;q=0.9,en;q=0.5",
            }
        )
        self._robots: dict[str, RobotsRules | None] = {}
        self._last_request: dict[str, float] = {}
        self._gave_up: dict[str, str] = {}  # obchod → proč ho v tomto běhu vynecháváme

    def _host(self, url: str) -> str:
        parts = urlsplit(url)
        return f"{parts.scheme}://{parts.netloc}"

    def _wait_turn(self, host: str) -> None:
        last = self._last_request.get(host)
        if last is not None:
            pause = self.delay + random.uniform(0, self.delay / 2) - (time.monotonic() - last)
            if pause > 0:
                time.sleep(pause)
        self._last_request[host] = time.monotonic()

    def robots_for(self, url: str) -> RobotsRules | None:
        host = self._host(url)
        if host not in self._robots:
            try:
                self._wait_turn(host)
                resp = self.session.get(host + "/robots.txt", timeout=self.timeout)
                self._robots[host] = (
                    RobotsRules(resp.text, self.user_agent) if resp.status_code == 200 else None
                )
            except requests.RequestException as exc:
                log.warning("robots.txt pro %s nešel stáhnout: %s", host, exc)
                self._robots[host] = None
        return self._robots[host]

    def allowed(self, url: str) -> bool:
        rules = self.robots_for(url)
        return True if rules is None else rules.allowed(url)

    def give_up(self, host: str, reason: str) -> None:
        if host not in self._gave_up:
            log.warning("%s: %s – další adresy tohoto obchodu v tomto běhu vynechávám", host, reason)
            self._gave_up[host] = reason

    def get(self, url: str) -> str:
        host = self._host(url)
        if host in self._gave_up:
            raise HostUnavailable(f"{host}: {self._gave_up[host]} (vynecháno)")
        if not self.allowed(url):
            raise BlockedByRobots(url)
        error: Exception | None = None
        for attempt in range(self.retries + 1):
            self._wait_turn(host)
            try:
                resp = self.session.get(url, timeout=self.timeout)
            except (requests.Timeout, requests.ConnectionError) as exc:
                error = exc
                if attempt < self.retries:
                    time.sleep(5 * (attempt + 1))
                    continue
                self.give_up(host, f"neodpovídá ({type(exc).__name__})")
                raise
            if resp.status_code in (429, 503):
                if attempt < self.retries:
                    # obchod chce zpomalit: počkat, kolik říká Retry-After (max. minutu)
                    time.sleep(retry_after(resp.headers.get("Retry-After"), 30 * (attempt + 1)))
                    continue
                self.give_up(host, f"pořád hlásí {resp.status_code} (příliš mnoho požadavků)")
            elif resp.status_code in (401, 403):
                self.give_up(host, f"odmítá roboty ({resp.status_code})")
            try:
                resp.raise_for_status()
            except requests.HTTPError as exc:
                if resp.status_code >= 500 and attempt < self.retries:
                    error = exc
                    time.sleep(5 * (attempt + 1))
                    continue
                raise  # 4xx opakovat nemá smysl
            resp.encoding = resp.encoding or resp.apparent_encoding
            return resp.text
        assert error is not None
        raise error

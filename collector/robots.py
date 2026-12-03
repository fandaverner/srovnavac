"""Minimální parser robots.txt s podporou zástupných znaků `*` a `$`.

Standardní `urllib.robotparser` neumí wildcardy (např. `Disallow: /search.htm*`
nebo `Disallow: /*?tab=`), které české e-shopy běžně používají, proto vlastní
implementace podle RFC 9309: vybere se skupina pro náš user-agent (jinak `*`),
vyhrává nejdelší odpovídající pravidlo a při shodě délky má přednost Allow.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit


@dataclass
class _Group:
    agents: list[str] = field(default_factory=list)
    rules: list[tuple[bool, str]] = field(default_factory=list)  # (allow, pattern)


def _compile(pattern: str) -> re.Pattern[str]:
    anchored = pattern.endswith("$")
    if anchored:
        pattern = pattern[:-1]
    regex = "".join(".*" if ch == "*" else re.escape(ch) for ch in pattern)
    return re.compile(regex + ("$" if anchored else ""))


class RobotsRules:
    def __init__(self, text: str, agent: str) -> None:
        self.rules: list[tuple[bool, str, re.Pattern[str]]] = []
        groups: list[_Group] = []
        current: _Group | None = None
        last_was_agent = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, value = (part.strip() for part in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                if current is None or not last_was_agent:
                    current = _Group()
                    groups.append(current)
                current.agents.append(value.lower())
                last_was_agent = True
                continue
            last_was_agent = False
            if current is None:
                continue
            if key in ("allow", "disallow"):
                if key == "disallow" and value == "":
                    continue  # prázdné Disallow = vše povoleno
                current.rules.append((key == "allow", value))

        token = agent.lower()
        chosen = [g for g in groups if any(a != "*" and a in token for a in g.agents)]
        if not chosen:
            chosen = [g for g in groups if "*" in g.agents]
        for group in chosen:
            for allow, pattern in group.rules:
                self.rules.append((allow, pattern, _compile(pattern)))

    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        best: tuple[int, bool] | None = None
        for allow, pattern, regex in self.rules:
            if regex.match(path):
                key = (len(pattern), allow)
                if best is None or key > best:
                    best = key
        return True if best is None else best[1]

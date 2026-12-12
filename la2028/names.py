"""Short player names for plot labels.

Data files keep the full name. A label uses the first six characters and a
dot when the name is longer than seven characters. The count is Unicode
code points, so an accent stays with its letter. If two different players on
the same plot would get the same label, both grow by one character at a time
until the labels differ.
"""
from __future__ import annotations


def short_name(name: str, extra: int = 0) -> str:
    """One player. `extra` is how many characters past the usual six."""
    text = "" if name is None else str(name).strip()
    if len(text) <= 7:
        return text
    stem = 6 + max(0, int(extra))
    if stem >= len(text):
        return text
    return text[:stem] + "."


def short_map(names: list[str]) -> dict[str, str]:
    """Short form for every player name on one plot. Same input, same output."""
    unique: list[str] = []
    seen = set()
    for name in names:
        text = "" if name is None else str(name).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        unique.append(text)
    extra = {name: 0 for name in unique}
    rendered = {name: short_name(name, 0) for name in unique}
    while True:
        groups: dict[str, list[str]] = {}
        for name, label in rendered.items():
            groups.setdefault(label, []).append(name)
        grew = False
        for members in groups.values():
            if len(members) < 2:
                continue
            for name in members:
                if rendered[name] == name:
                    continue
                extra[name] += 1
                rendered[name] = short_name(name, extra[name])
                grew = True
        if not grew:
            return rendered


def player_names(team_name: str) -> list[str]:
    return [part.strip() for part in str(team_name or "").split("/") if part.strip()]


def short_team(team_name: str, mapping: dict[str, str] | None = None) -> str:
    """Team label: each player shortened, joined with a slash."""
    parts = str(team_name or "").split("/")
    labels = []
    for part in parts:
        text = part.strip()
        if not text:
            continue
        if mapping is not None and text in mapping:
            labels.append(mapping[text])
        else:
            labels.append(short_name(text))
    return "/".join(labels)

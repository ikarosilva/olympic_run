"""Short player names for plot labels.

Data files keep the full name. A label is built from VIS Player1FirstName and
Player1LastName (and the same pair for player 2), not from the team Name
string. Whitespace is collapsed first. A label longer than seven characters
keeps the first six and a dot. The count is Unicode code points, so an accent
stays with its letter. If two different players on the same plot would get
the same label, both grow by one character at a time until the labels differ.
"""
from __future__ import annotations


def normalize(name: str | None) -> str:
    """Strip the ends and collapse every run of whitespace to one space."""
    return " ".join(str(name or "").split())


def player_label(first: str | None = None, last: str | None = None) -> str:
    """One player, from VIS PlayerNFirstName and PlayerNLastName."""
    return normalize(f"{first or ''} {last or ''}")


def short_name(name: str, extra: int = 0) -> str:
    """One player. `extra` is how many characters past the usual six."""
    text = normalize(name)
    if len(text) <= 7:
        return text
    stem = 6 + max(0, int(extra))
    if stem >= len(text):
        return text
    # A cut that lands on the space between words would leave "Gerda .".
    # Drop that space. The dot still marks the name as shortened.
    cut = text[:stem].rstrip()
    if not cut or cut == text:
        return text
    return cut + "."


def short_map(names: list[str]) -> dict[str, str]:
    """Short form for every player name on one plot. Same input, same output."""
    unique: list[str] = []
    seen = set()
    for name in names:
        text = normalize(name)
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
    return [normalize(part) for part in str(team_name or "").split("/") if normalize(part)]


def players_of(team: dict) -> list[str]:
    """Player labels for one team.

    VIS first and last name fields win. A team that only has the combined
    Name falls back to that string, split on '/'.
    """
    fields = (
        ("player1_first", "player1_last"),
        ("player2_first", "player2_last"),
    )
    if any(team.get(key) for pair in fields for key in pair):
        return [player_label(team.get(first), team.get(last)) for first, last in fields]
    return player_names(team.get("team_name", ""))


def _apply(text: str, mapping: dict[str, str] | None) -> str:
    if mapping is not None and text in mapping:
        return mapping[text]
    return short_name(text)


def short_team(team_name: str, mapping: dict[str, str] | None = None) -> str:
    """Team label from a stored name. Each player is shortened, then joined."""
    return "/".join(_apply(part, mapping) for part in player_names(team_name))


def team_text(team: dict, mapping: dict[str, str] | None = None) -> str:
    """Plot label for one team. Full names stay in the data files."""
    return "/".join(_apply(part, mapping) for part in players_of(team) if part)

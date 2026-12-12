"""Short player names for plot labels.

The label is the name FIVB shows. That is the VIS team Name, split on "/".
Each part is one player, in that order. Whitespace is stripped and collapsed
before the seven-character rule.

Player1/Player2 FirstName and LastName are not the label. They are used only
when a part is empty or garbled, and when two different players would
otherwise keep the same short label. A part is garbled when initials stand
in for the name, as in "Yan  X./X. Y. Xia" (a doubled space, or more than
one initial, or an initial that is not a single trailing "Surname I.").
A normal "Surname I." or "Surname, I." is kept: that is how FIVB tells
Pavelková K. from Pavelková A. A garbled part is replaced by the last name,
or by the first name when the last name is empty.

A label longer than seven characters keeps the first six and a dot. The
count is Unicode code points. If the cut ends on a space, hyphen or
apostrophe, that character is dropped before the dot ("Marie-Sara" is
"Marie."). A comma in a short name becomes a space, and a first-name
initial has no period ("Mol, H." is "Mol H").
A trailing initial is added only when two different players on the same plot
would otherwise share the short label. The surname is then cut to five letters
and a dot: the Capogrosso brothers are "Capog. N" and "Capog. T".
Data files keep the full name. Every box and line uses team_text.
"""
from __future__ import annotations

import re

_INITIAL = re.compile(r"[A-Za-z](?:\.[A-Za-z])*\.?")
_CUT_ENDS = " -'\u2019"
# "Capogrosso N." or "Sinisalo, S.": the initial is the part the seven-character cut would drop.
_TRAILING_INITIAL = re.compile(r"^(?P<surname>.+?)[,\s]+(?P<initial>[A-Za-z])\.$")


def normalize(name: str | None) -> str:
    """Strip the ends and collapse every run of whitespace to one space."""
    return " ".join(str(name or "").split())


def player_label(first: str | None = None, last: str | None = None) -> str:
    """Legal name, first then last. Used to repair or to grow a collision, not as the plot label."""
    return normalize(f"{first or ''} {last or ''}")


def _is_initial(token: str) -> bool:
    """One letter, or dotted initials such as X. or S.Y."""
    return _INITIAL.fullmatch(token) is not None


def _tokens(part: str) -> list[str]:
    return normalize(part).replace(",", " ").split()


def garbled(part: str | None) -> bool:
    """True when this team-name part should be replaced by the player's last name.

    Empty. A doubled space, as in "Yan  X.". More than a single trailing
    initial, as in "X. Y. Xia" or "Jiang K. Y.". One trailing initial
    ("Grudzinskaite G.", "Sinisalo, S.") is the name FIVB displays.
    """
    raw = str(part or "")
    if re.search(r"\s{2,}", raw.strip()):
        return True
    text = normalize(raw)
    if not text:
        return True
    tokens = _tokens(text)
    initials = [token for token in tokens if _is_initial(token)]
    if not initials:
        return False
    if len(initials) == 1 and tokens[-1] == initials[0] and len(initials[0].replace(".", "")) == 1:
        return False
    return True


def display_name(part: str | None, first: str | None = None, last: str | None = None) -> str:
    """One player's label source: the team-name part, or the last name when that part is garbled."""
    if garbled(part):
        return normalize(last) or normalize(first) or normalize(part)
    return normalize(part)


def _with_initial(surname: str, initial: str, extra: int) -> str:
    """Five letters of the surname, a dot, and the initial. `extra` lengthens the stem."""
    stem_len = 5 + max(0, int(extra))
    if len(surname) <= stem_len:
        stem = surname
    else:
        stem = surname[:stem_len].rstrip(_CUT_ENDS) + "."
    return f"{stem} {initial}"


def _plain(name: str) -> str:
    """Commas are not part of a plot label. The initial's period is removed later."""
    return normalize(str(name or "").replace(",", " "))


def _undotted_initial(text: str) -> str:
    """A first-name initial has no period. "Mol H." is "Mol H"."""
    return re.sub(r"(?<=\s[A-Za-z])\.$", "", text)


def _split_initial(name: str) -> tuple[str, str]:
    """(surname, initial) when a long label ends in one initial. Otherwise ("", "")."""
    text = _plain(name)
    trailing = _TRAILING_INITIAL.match(text)
    if trailing and len(text) > 7:
        return trailing.group("surname"), trailing.group("initial")
    return "", ""


def short_name(name: str, extra: int = 0) -> str:
    """One player. `extra` is how many characters past the usual six.

    A trailing initial is not kept here. `label_map` adds it only when two
    players would otherwise share this short label.
    """
    surname, _initial = _split_initial(name)
    text = surname or _plain(name)
    if len(text) <= 7:
        return _undotted_initial(text)
    stem = 6 + max(0, int(extra))
    if stem >= len(text):
        return _undotted_initial(text)
    # "Gerda " would become "Gerda .", and "Marie-" would become "Marie-.".
    cut = text[:stem].rstrip(_CUT_ENDS)
    if not cut or cut == text:
        return _undotted_initial(text)
    return _undotted_initial(cut + ".")


def _player_key(display: str, first: str, last: str) -> str:
    return "\x1f".join((display, first, last))


def _spare(display: str, first: str, last: str) -> list[str]:
    words = set(display.split())
    spare = []
    for bit in (normalize(first), normalize(last)):
        if bit and bit not in words and bit not in spare:
            spare.append(bit)
    return spare


def label_map(records: list[tuple[str, str, str]]) -> dict[str, str]:
    """Short form for every player on one plot. Same records, same labels.

    `records` are (display, first, last). A bare name with no first or last
    is the same player as the one full record of that display, so the roster
    and another box are not pushed apart. Two different players who share a
    short label grow from the display string, then from the first and last
    name.
    """
    unique: list[tuple[str, str, str, str]] = []
    seen: set[str] = set()
    for display, first, last in records:
        display, first, last = normalize(display), normalize(first), normalize(last)
        if not display:
            continue
        key = _player_key(display, first, last)
        if key in seen:
            continue
        seen.add(key)
        unique.append((key, display, first, last))
    sources = {key: display for key, display, _, _ in unique}
    spare = {key: _spare(display, first, last) for key, display, first, last in unique}
    extra = {key: 0 for key, _, _, _ in unique}
    show_initial = {key: False for key, _, _, _ in unique}
    meta = {key: (display, first, last) for key, display, first, last in unique}

    def rendered() -> dict[str, str]:
        out = {}
        for key, _, _, _ in unique:
            surname, initial = _split_initial(sources[key])
            if show_initial[key] and initial:
                out[key] = _with_initial(surname, initial, extra[key])
            else:
                out[key] = short_name(sources[key], extra[key])
        return out

    def identities(member_keys: list[str]) -> list[list[str]]:
        filled: dict[tuple[str, str, str], list[str]] = {}
        bare: dict[str, list[str]] = {}
        for key in member_keys:
            display, first, last = meta[key]
            if first or last:
                filled.setdefault((display, first, last), []).append(key)
            else:
                bare.setdefault(display, []).append(key)
        # A team-name-only copy is the same player as the one full record of that name.
        if len(filled) == 1:
            bare.pop(next(iter(filled))[0], None)
        groups = list(filled.values()) + list(bare.values())
        if len(groups) < 2:
            return []
        return groups

    for _ in range(60):
        groups: dict[str, list[str]] = {}
        for key, label in rendered().items():
            groups.setdefault(label, []).append(key)
        grew = False
        for members in groups.values():
            if len(members) < 2:
                continue
            split = identities(members)
            if len(split) < 2:
                continue
            for group in split:
                for key in group:
                    surname, initial = _split_initial(sources[key])
                    if initial and not show_initial[key]:
                        show_initial[key] = True
                        grew = True
                        continue
                    if show_initial[key] and initial:
                        current = _with_initial(surname, initial, extra[key])
                        nxt = _with_initial(surname, initial, extra[key] + 1)
                    else:
                        current = short_name(sources[key], extra[key])
                        nxt = short_name(sources[key], extra[key] + 1)
                    if nxt != current:
                        extra[key] += 1
                        grew = True
                        continue
                    while spare[key]:
                        bit = spare[key].pop(0)
                        extended = normalize(sources[key] + " " + bit)
                        trial_extra = extra[key]
                        trial = short_name(extended, trial_extra)
                        if trial == current:
                            trial_extra += 1
                            trial = short_name(extended, trial_extra)
                        if trial != current:
                            sources[key] = extended
                            extra[key] = trial_extra
                            grew = True
                            break
        if not grew:
            break
    return rendered()


def short_map(names: list[str]) -> dict[str, str]:
    """Short form for display strings that carry no separate first or last name."""
    records = []
    seen = set()
    for name in names:
        text = normalize(name)
        if not text or text in seen:
            continue
        seen.add(text)
        records.append((text, "", ""))
    mapped = label_map(records)
    return {text: mapped[_player_key(text, "", "")] for text, _, _ in records}


def player_names(team_name: str) -> list[str]:
    return [normalize(part) for part in str(team_name or "").split("/") if normalize(part)]


def records_of(team: dict) -> list[tuple[str, str, str]]:
    """(display, first, last) for each player, team-name part matched by order."""
    raw = str(team.get("team_name") or "").split("/")
    fields = (
        (team.get("player1_first"), team.get("player1_last")),
        (team.get("player2_first"), team.get("player2_last")),
    )
    if any(normalize(part) for part in raw):
        count = len(raw)
    elif any(normalize(first) or normalize(last) for first, last in fields):
        count = len(fields)
    else:
        return []
    found = []
    for index in range(count):
        part = raw[index] if index < len(raw) else ""
        first, last = fields[index] if index < len(fields) else ("", "")
        display = display_name(part, first, last)
        if display:
            found.append((display, normalize(first), normalize(last)))
    return found


def players_of(team: dict) -> list[str]:
    """Display name of each player, in order."""
    return [display for display, _, _ in records_of(team)]


def _lookup(display: str, first: str, last: str, mapping: dict[str, str] | None) -> str:
    if mapping:
        key = _player_key(display, first, last)
        if key in mapping:
            return mapping[key]
        if display in mapping:
            return mapping[display]
    return short_name(display)


def short_team(team_name: str, mapping: dict[str, str] | None = None) -> str:
    """Team label from a stored name. Each player is shortened, then joined."""
    return team_text({"team_name": team_name}, mapping)


def team_text(team: dict, mapping: dict[str, str] | None = None) -> str:
    """Plot label for one team. Full names stay in the data files."""
    records = records_of(team)
    if mapping is None:
        mapping = label_map(records)
    return "/".join(_lookup(display, first, last, mapping) for display, first, last in records)

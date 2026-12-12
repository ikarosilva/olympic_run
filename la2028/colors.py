"""One plot colour per country, taken from its flag.

White and any colour with contrast below MIN_CONTRAST against a white
background is not used. MIN_CONTRAST is 3, the WCAG 2.1 ratio for non-text
graphics (SC 1.4.11). A country whose every flag colour fails that test gets
the nearest darker shade of its first flag colour, and chosen_from_flag is no.
A country with no sourced flag colour gets FALLBACK_GREY.

Distance is CIE76 (Euclidean distance in CIE L*a*b* under D65). Two different
countries are duplicates when that distance is below DUPLICATE_DELTA_E (10).
The assignment maximises the smallest CIE76 distance, then minimises the
number of pairs below 10. It is deterministic.

A stored country_colors.csv row is kept. Only `reassign=True` (update.py
--reassign-colors) replaces those colours. A later run only assigns countries
that are not in the file.
"""
from __future__ import annotations

from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
FLAG_COLORS = HERE / "data" / "flag_colors.csv"
COUNTRY_COLORS = HERE / "data" / "country_colors.csv"

MIN_CONTRAST = 3.0
# CIE76. Pairs closer than this are the same colour for the assignment.
DUPLICATE_DELTA_E = 10.0
FALLBACK_GREY = "#767676"
_LINESTYLES = ("-", "--", "-.", ":")
_D65 = np.array([0.95047, 1.0, 1.08883])
_RGB_TO_XYZ = np.array([
    [0.4124564, 0.3575761, 0.1804375],
    [0.2126729, 0.7151522, 0.0721750],
    [0.0193339, 0.1191920, 0.9503041],
])


def _rgb(hex_color: str) -> np.ndarray:
    text = str(hex_color).strip().lstrip("#")
    if len(text) != 6:
        raise ValueError(f"expected #RRGGBB, got {hex_color!r}")
    return np.array([int(text[i:i + 2], 16) for i in (0, 2, 4)], dtype=float)


def _hex(rgb: np.ndarray) -> str:
    channels = [int(min(255, max(0, round(float(channel))))) for channel in rgb]
    return "#" + "".join(f"{channel:02X}" for channel in channels)


def _linear(channel: float) -> float:
    value = channel / 255.0
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    red, green, blue = (_linear(channel) for channel in _rgb(hex_color))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_against_white(hex_color: str) -> float:
    """WCAG contrast ratio of this colour on white."""
    return 1.05 / (relative_luminance(hex_color) + 0.05)


def acceptable(hex_color: str) -> bool:
    return contrast_against_white(hex_color) >= MIN_CONTRAST


def lab(hex_color: str) -> np.ndarray:
    """CIE L*a*b* under D65, from sRGB."""
    linear = np.array([_linear(channel) for channel in _rgb(hex_color)])
    xyz = _RGB_TO_XYZ @ linear
    ratio = xyz / _D65
    delta = 6.0 / 29.0

    def f(value: float) -> float:
        if value > delta ** 3:
            return value ** (1.0 / 3.0)
        return value / (3.0 * delta ** 2) + 4.0 / 29.0

    x, y, z = (f(float(value)) for value in ratio)
    return np.array([116.0 * y - 16.0, 500.0 * (x - y), 200.0 * (y - z)])


def delta_e(one: str, other: str) -> float:
    """CIE76 distance. The same pair always gives the same distance."""
    return float(np.linalg.norm(lab(one) - lab(other)))


def closest_acceptable(hex_color: str) -> str:
    """Darken toward black until the colour clears the contrast threshold.

    The result is the lightest mix that still passes, so it stays as close as
    this search can get to the flag colour.
    """
    if acceptable(hex_color):
        return _hex(_rgb(hex_color))
    rgb = _rgb(hex_color)
    low, high = 0.0, 1.0
    best = 0.0
    for _ in range(40):
        mid = (low + high) / 2.0
        if acceptable(_hex(rgb * mid)):
            best = mid
            low = mid
        else:
            high = mid
    return _hex(rgb * best)


def _candidates(group: pd.DataFrame) -> list[tuple[str, str]]:
    """Acceptable flag colours in file order, or one darkened shade."""
    found = []
    first = None
    for row in group.itertuples(index=False):
        hex_color = _hex(_rgb(row.hex))
        if first is None:
            first = hex_color
        if acceptable(hex_color):
            found.append((hex_color, "yes"))
    if found:
        return found
    if first is None:
        return [(FALLBACK_GREY, "no")]
    return [(closest_acceptable(first), "no")]


def _distance(one: str, other: str, cache: dict[tuple[str, str], float]) -> float:
    if one == other:
        return 0.0
    key = (one, other) if one < other else (other, one)
    found = cache.get(key)
    if found is None:
        found = delta_e(one, other)
        cache[key] = found
    return found


def _quality(chosen: dict[str, tuple[str, str]], cache: dict[tuple[str, str], float]) -> tuple[float, int]:
    """Higher is better: largest minimum CIE76, then fewer pairs below 10."""
    hexes = [chosen[code][0] for code in sorted(chosen)]
    if len(hexes) < 2:
        return (1e9, 0)
    smallest = 1e9
    below = 0
    for i, left in enumerate(hexes):
        for right in hexes[i + 1:]:
            distance = _distance(left, right, cache)
            if distance < smallest:
                smallest = distance
            if distance < DUPLICATE_DELTA_E:
                below += 1
    return (smallest, -below)


def greedy_assign(flags: pd.DataFrame, *, required: list[str]) -> pd.DataFrame:
    """Country-code order. Each country takes the colour farthest from those already used.

    The first country takes the first acceptable flag colour. A hex that is the
    only acceptable colour of a country still waiting is left for that country.
    """
    grouped = _grouped(flags)
    needed = _needed(required)
    options_for = {
        code: (_candidates(grouped[code]) if code in grouped else [(FALLBACK_GREY, "no")])
        for code in needed
    }
    reserved: dict[str, set[str]] = {}
    for code in needed:
        options = options_for[code]
        if len(options) == 1:
            reserved.setdefault(options[0][0], set()).add(code)
    kept = []
    taken: list[str] = []
    for code in needed:
        options = options_for[code]
        chosen, origin = options[0]
        if taken:
            best = -1.0
            for hex_color, from_flag in options:
                holders = reserved.get(hex_color, set())
                if holders and code not in holders and len(options) > 1:
                    continue
                score = min(delta_e(hex_color, other) for other in taken)
                if score > best:
                    best = score
                    chosen, origin = hex_color, from_flag
        kept.append({"country_code": code, "hex": chosen, "chosen_from_flag": origin})
        taken.append(chosen)
    return pd.DataFrame(kept, columns=["country_code", "hex", "chosen_from_flag"])


def _grouped(flags: pd.DataFrame) -> dict[str, pd.DataFrame]:
    grouped = {}
    if flags is None or flags.empty:
        return grouped
    for code, group in flags.groupby(flags["country_code"].astype(str).str.upper(), sort=False):
        grouped[str(code)] = group
    return grouped


def _needed(required: list[str]) -> list[str]:
    return sorted({str(item).strip().upper() for item in required if str(item).strip()})


def _as_choice(row) -> tuple[str, str]:
    hex_color = _hex(_rgb(row.hex))
    flag = str(row.chosen_from_flag).strip().lower()
    origin = "yes" if flag in ("yes", "y", "true", "1") else "no"
    return hex_color, origin


def _search(options_for: dict[str, list[tuple[str, str]]],
            fixed: dict[str, tuple[str, str]] | None = None) -> dict[str, tuple[str, str]]:
    """Deterministic local search, then an exact pass on each colliding group."""
    cache: dict[tuple[str, str], float] = {}
    fixed = dict(fixed or {})
    free = [code for code in sorted(options_for) if code not in fixed]
    chosen = dict(fixed)
    for code in free:
        options = options_for[code]
        pick = options[0]
        best = None
        for option in options:
            trial = dict(chosen)
            trial[code] = option
            score = _quality(trial, cache)
            if best is None or score > best:
                best = score
                pick = option
        chosen[code] = pick

    def improve_once() -> bool:
        moved = False
        for code in free:
            current = chosen[code]
            best = _quality(chosen, cache)
            pick = current
            for option in options_for[code]:
                if option[0] == current[0]:
                    continue
                trial = dict(chosen)
                trial[code] = option
                score = _quality(trial, cache)
                if score > best:
                    best = score
                    pick = option
            if pick[0] != current[0]:
                chosen[code] = pick
                moved = True
        return moved

    for _ in range(40):
        if not improve_once():
            break
    for _ in range(8):
        if not _exact_clusters(chosen, options_for, free, cache):
            break
        if not improve_once():
            break
    return _exact_improve(chosen, options_for, free)


def _exact_clusters(chosen: dict[str, tuple[str, str]],
                    options_for: dict[str, list[tuple[str, str]]],
                    free: list[str], cache: dict[tuple[str, str], float]) -> bool:
    """Try every colour combination inside one colliding group. Others stay put."""
    free_set = set(free)
    parent = {code: code for code in chosen}

    def find(code: str) -> str:
        while parent[code] != code:
            parent[code] = parent[parent[code]]
            code = parent[code]
        return code

    codes = sorted(chosen)
    for i, left in enumerate(codes):
        for right in codes[i + 1:]:
            if _distance(chosen[left][0], chosen[right][0], cache) < DUPLICATE_DELTA_E:
                parent[find(left)] = find(right)
    groups: dict[str, list[str]] = {}
    for code in codes:
        groups.setdefault(find(code), []).append(code)
    moved = False
    for group in groups.values():
        varying = [code for code in sorted(group) if code in free_set and len(options_for.get(code, [])) > 1]
        if len(varying) < 1 or len(group) < 2:
            continue
        width = 1
        for code in varying:
            width *= len(options_for[code])
            if width > 50000:
                break
        else:
            best = _quality(chosen, cache)
            base = dict(chosen)
            for combo in product(*(options_for[code] for code in varying)):
                trial = dict(base)
                for code, option in zip(varying, combo):
                    trial[code] = option
                score = _quality(trial, cache)
                if score > best:
                    best = score
                    chosen.update({code: trial[code] for code in varying})
                    moved = True
    return moved


def _exact_improve(chosen: dict[str, tuple[str, str]],
                   options_for: dict[str, list[tuple[str, str]]],
                   free: list[str]) -> dict[str, tuple[str, str]]:
    """Branch and bound. Keeps the minimum CIE76, then drops pairs below 10.

    The country set is small. A node limit keeps a larger set on the same
    deterministic path: the first improvement in option order wins.
    """
    free_set = set(free)
    codes = sorted(chosen, key=lambda code: (
        len(options_for[code]) if code in free_set else 1, code,
    ))
    lists = []
    for code in codes:
        if code in free_set:
            lists.append(options_for[code])
        else:
            lists.append([chosen[code]])
    hexes = sorted({option[0] for options in lists for option in options})
    index = {hex_color: i for i, hex_color in enumerate(hexes)}
    size = len(hexes)
    dist = [[0.0] * size for _ in range(size)]
    for i, left in enumerate(hexes):
        for j in range(i + 1, size):
            distance = delta_e(left, hexes[j])
            dist[i][j] = distance
            dist[j][i] = distance
    numbered = [[(index[option[0]], option) for option in options] for options in lists]
    cache: dict[tuple[str, str], float] = {}
    best_score = _quality(chosen, cache)
    best = dict(chosen)
    picked = [None] * len(codes)
    nodes = 0

    def rec(k: int, partial_min: float, partial_below: int) -> None:
        nonlocal best_score, best, nodes
        nodes += 1
        if nodes > 100000:
            return
        if (partial_min, -partial_below) < best_score:
            return
        if k == len(codes):
            score = (partial_min, -partial_below)
            if score > best_score:
                best_score = score
                best = {codes[i]: picked[i] for i in range(len(codes))}
            return
        for hex_index, option in numbered[k]:
            new_min = partial_min
            added = 0
            blocked = False
            for prev in range(k):
                distance = dist[hex_index][index[picked[prev][0]]]
                if distance < new_min:
                    new_min = distance
                if distance < DUPLICATE_DELTA_E:
                    added += 1
                if (new_min, -(partial_below + added)) < best_score:
                    blocked = True
                    break
            if blocked:
                continue
            picked[k] = option
            rec(k + 1, new_min, partial_below + added)
            if nodes > 100000:
                return

    rec(0, 1e9, 0)
    return best


def _frame(chosen: dict[str, tuple[str, str]]) -> pd.DataFrame:
    rows = [
        {"country_code": code, "hex": chosen[code][0], "chosen_from_flag": chosen[code][1]}
        for code in sorted(chosen)
    ]
    return pd.DataFrame(rows, columns=["country_code", "hex", "chosen_from_flag"])


def assign(flags: pd.DataFrame, *, required: list[str],
           existing: pd.DataFrame | None = None, reassign: bool = False) -> pd.DataFrame:
    """Colour `required`. Stored rows stay unless `reassign` is true.

    With no stored rows, or with `reassign`, every country is chosen again.
    Otherwise only countries missing from `existing` are chosen, and the
    stored hex values are left as they are.
    """
    if reassign:
        existing = None
    grouped = _grouped(flags)
    needed = _needed(required)
    options_for = {
        code: (_candidates(grouped[code]) if code in grouped else [(FALLBACK_GREY, "no")])
        for code in needed
    }
    fixed: dict[str, tuple[str, str]] = {}
    if existing is not None and not existing.empty:
        for row in existing.itertuples(index=False):
            code = str(row.country_code).strip().upper()
            if not code or code in fixed or code not in options_for:
                continue
            fixed[code] = _as_choice(row)
    if len(fixed) == len(needed) and fixed:
        return _frame(fixed)
    free_options = {code: options_for[code] for code in needed if code not in fixed}
    chosen = _search(free_options, fixed)
    return _frame(chosen)


def load_flags(path: Path | None = None) -> pd.DataFrame:
    return pd.read_csv(path or FLAG_COLORS, dtype=str)


def load_assigned(path: Path | None = None) -> pd.DataFrame:
    return pd.read_csv(path or COUNTRY_COLORS, dtype=str)


def hex_for(country_code: str, assigned: pd.DataFrame) -> str:
    code = str(country_code or "").strip().upper()
    match = assigned[assigned["country_code"].astype(str).str.upper() == code]
    if match.empty:
        return FALLBACK_GREY
    return _hex(_rgb(match.iloc[0]["hex"]))


def linestyle_for(country_code: str, base: str, used: dict[str, set[str]]) -> str:
    """Same country, same colour. A second team takes the next free line style."""
    code = str(country_code or "").strip().upper()
    taken = used.setdefault(code, set())
    for option in (base, *_LINESTYLES):
        if option not in taken:
            taken.add(option)
            return option
    taken.add(base)
    return base


def duplicates(assigned: pd.DataFrame) -> list[tuple[str, str, float]]:
    """Pairs of countries whose CIE76 distance is below DUPLICATE_DELTA_E.

    The list is sorted by distance, then by country code. The same input
    always gives the same list.
    """
    rows = [
        (str(row.country_code).strip().upper(), _hex(_rgb(row.hex)))
        for row in assigned.itertuples(index=False)
    ]
    found = []
    for i, (left, left_hex) in enumerate(rows):
        for right, right_hex in rows[i + 1:]:
            distance = delta_e(left_hex, right_hex)
            if distance < DUPLICATE_DELTA_E:
                pair = tuple(sorted((left, right)))
                found.append((pair[0], pair[1], distance))
    found.sort(key=lambda item: (item[2], item[0], item[1]))
    return found


def quality(assigned: pd.DataFrame) -> tuple[float, int]:
    """(smallest CIE76 distance, negative count of pairs below 10). Higher is better."""
    chosen = {
        str(row.country_code).strip().upper(): (_hex(_rgb(row.hex)), "yes")
        for row in assigned.itertuples(index=False)
    }
    return _quality(chosen, {})


def separation(assigned: pd.DataFrame) -> dict:
    """Shared hexes, the smallest CIE76 gap, and the pairs closer than 10."""
    rows = assigned.to_dict("records")
    counts: dict[str, int] = {}
    for row in rows:
        hex_color = _hex(_rgb(row["hex"]))
        counts[hex_color] = counts.get(hex_color, 0) + 1
    sharing = sum(1 for count in counts.values() if count > 1)
    countries_sharing = sum(count for count in counts.values() if count > 1)
    pairs = duplicates(assigned)
    smallest = None
    codes = [(str(row["country_code"]).upper(), _hex(_rgb(row["hex"]))) for row in rows]
    for i, (_, left_hex) in enumerate(codes):
        for _, right_hex in codes[i + 1:]:
            if left_hex == right_hex:
                distance = 0.0
            else:
                distance = delta_e(left_hex, right_hex)
            if smallest is None or distance < smallest:
                smallest = distance
    return {
        "shared_hexes": sharing,
        "countries_sharing_a_hex": countries_sharing,
        "min_delta_e": smallest,
        "duplicate_pairs": len(pairs),
        "duplicates": pairs,
    }


def countries_in_use() -> list[str]:
    """Country codes that already have a colour, a flag row, or a continental place."""
    codes = set()
    if FLAG_COLORS.exists():
        flags = load_flags()
        codes.update(flags["country_code"].astype(str).str.strip().str.upper())
    if COUNTRY_COLORS.exists():
        stored = load_assigned()
        codes.update(stored["country_code"].astype(str).str.strip().str.upper())
    champions = HERE / "data" / "continental_champions.csv"
    if champions.exists():
        table = pd.read_csv(champions, dtype=str)
        if "noc" in table.columns:
            codes.update(table["noc"].dropna().astype(str).str.strip().str.upper())
    return sorted(code for code in codes if code and code != "NAN")


def sync_stored(required: list[str] | None = None, *, reassign: bool = False,
                path: Path | None = None) -> pd.DataFrame:
    """Write country colours. Stored rows change only when `reassign` is true."""
    path = path or COUNTRY_COLORS
    flags = load_flags()
    existing = None
    if path.exists() and not reassign:
        existing = pd.read_csv(path, dtype=str)
    needed = required if required is not None else countries_in_use()
    out = assign(flags, required=needed, existing=existing, reassign=reassign)
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = out.to_csv(index=False)
    if not path.exists() or path.read_text() != rendered:
        path.write_text(rendered)
    return out

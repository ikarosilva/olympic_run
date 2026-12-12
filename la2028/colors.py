"""One plot colour per country, taken from its flag.

White and any colour with contrast below MIN_CONTRAST against a white
background is not used. MIN_CONTRAST is 3, the WCAG 2.1 ratio for non-text
graphics (SC 1.4.11). A country whose every flag colour fails that test gets
the nearest darker shade of its first flag colour, and chosen_from_flag is no.
A country with no sourced flag colour gets FALLBACK_GREY.

Assignment is a deterministic greedy pass in country-code order: each country
takes the acceptable flag colour farthest in CIELAB (CIE76) from the colours
already given to other countries. An existing country_colors.csv row is kept.
A later run only assigns countries that are not in that file.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
FLAG_COLORS = HERE / "data" / "flag_colors.csv"
COUNTRY_COLORS = HERE / "data" / "country_colors.csv"

MIN_CONTRAST = 3.0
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


def assign(flags: pd.DataFrame, *, required: list[str],
           existing: pd.DataFrame | None = None) -> pd.DataFrame:
    """Keep stored colours, then greedily colour any country that is new."""
    kept = []
    taken: list[str] = []
    seen = set()
    if existing is not None and not existing.empty:
        for row in existing.itertuples(index=False):
            code = str(row.country_code).strip().upper()
            if not code or code in seen:
                continue
            seen.add(code)
            hex_color = _hex(_rgb(row.hex))
            flag = str(row.chosen_from_flag).strip().lower()
            kept.append({
                "country_code": code,
                "hex": hex_color,
                "chosen_from_flag": "yes" if flag in ("yes", "y", "true", "1") else "no",
            })
            taken.append(hex_color)
    grouped = {}
    if flags is not None and not flags.empty:
        for code, group in flags.groupby(flags["country_code"].astype(str).str.upper(), sort=False):
            grouped[str(code)] = group
    needed = sorted({str(item).strip().upper() for item in required if str(item).strip()})
    options_for = {
        code: (_candidates(grouped[code]) if code in grouped else [(FALLBACK_GREY, "no")])
        for code in needed
    }
    # A colour that is the only acceptable choice for a country still waiting is
    # left for that country, so two flags are not forced onto one hex.
    reserved = {}
    for code in needed:
        if code in seen:
            continue
        options = options_for[code]
        if len(options) == 1:
            reserved.setdefault(options[0][0], set()).add(code)
    for code in needed:
        if code in seen:
            continue
        options = options_for[code]
        if not taken:
            chosen, origin = options[0]
        else:
            chosen, origin = options[0]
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
        seen.add(code)
    return pd.DataFrame(kept, columns=["country_code", "hex", "chosen_from_flag"])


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


def separation(assigned: pd.DataFrame) -> dict:
    """How many countries share a hex, and the smallest gap between the rest."""
    rows = assigned.to_dict("records")
    counts: dict[str, int] = {}
    for row in rows:
        hex_color = _hex(_rgb(row["hex"]))
        counts[hex_color] = counts.get(hex_color, 0) + 1
    sharing = sum(1 for count in counts.values() if count > 1)
    countries_sharing = sum(count for count in counts.values() if count > 1)
    smallest = None
    for i, left in enumerate(rows):
        for right in rows[i + 1:]:
            if _hex(_rgb(left["hex"])) == _hex(_rgb(right["hex"])):
                continue
            distance = delta_e(left["hex"], right["hex"])
            if smallest is None or distance < smallest:
                smallest = distance
    return {
        "shared_hexes": sharing,
        "countries_sharing_a_hex": countries_sharing,
        "min_delta_e": smallest,
    }

"""One-off backfill of finished 2025-26 events into the match archive.

Owner-approved 22 Dec 2026 (analytics.md section 8, phase 0). The daily freeze job
only archives events from 1 Dec 2026; the set-margin model needs earlier history.
This script writes the same tables, in the same format, for counting-type events
(Worlds, Beach Elite, Challenge, BPT Finals) that ended before 1 Dec 2026.

VIS has no city for these events, so each stop's city is set here by hand and its
coordinates come from Open-Meteo geocoding (city centre). Weather is on a grid of
about 10-25 km, so a city centre is close enough. A guessed city says so in the
venues.csv source column.

Run from the repo root, against a checkout of the data branch:
    ARCHIVE_ROOT=<data checkout>/la2028/data/archive python la2028/backfill.py
It is gentle with VIS and Open-Meteo: one draw at a time with a pause, and every
response is cached. An event already frozen is left as stored.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import archive  # noqa: E402
import ranking  # noqa: E402
import vis  # noqa: E402
import weather  # noqa: E402

START = date(2025, 1, 1)
END = archive.ARCHIVE_START  # the daily freeze job covers events from here on
TYPES = (vis.TYPE_WORLD_CHAMPS, vis.TYPE_BEACH_ELITE, vis.TYPE_CHALLENGE, vis.TYPE_BPT_FINALS)
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
PAUSE_S = 2.0

# Tournament-name keyword -> (city to geocode, country code, guessed?).
# "Guessed" means VIS names only the region and the city is an assumption.
STOP_CITY = {
    "adelaide": ("Adelaide", "AU", False),
    "world championships": ("Adelaide", "AU", False),  # 2025 Worlds, Adelaide
    "yucatan": ("Progreso", "MX", True),
    "veracruz": ("Veracruz", "MX", False),
    "saquarema": ("Saquarema", "BR", False),
    "xiamen": ("Xiamen", "CN", False),
    "warmia mazury": ("Stare Jabłonki", "PL", True),
    "nuvali": ("Santa Rosa", "PH", False),
    "quintana roo": ("Playa del Carmen", "MX", True),
    "brasilia": ("Brasília", "BR", False),
    "ostrava": ("Ostrava", "CZ", False),
    "gstaad": ("Gstaad", "CH", False),
    "hamburg": ("Hamburg", "DE", False),
    "cape town": ("Cape Town", "ZA", False),
    "joão pessoa": ("João Pessoa", "BR", False),
    "rio de janeiro": ("Rio de Janeiro", "BR", False),
    "alanya": ("Alanya", "TR", False),
    "montreal": ("Montréal", "CA", False),
    "baden": ("Baden", "AT", False),
    "newport beach": ("Newport Beach", "US", False),
    "itapema": ("Itapema", "BR", False),
    "bhubaneswar": ("Bhubaneswar", "IN", False),
    "tlaxcala": ("Tlaxcala", "MX", True),
    "nayarit": ("Nuevo Vallarta", "MX", True),
    "shangluo": ("Shangluo", "CN", False),
}


def backfill_events(today: date) -> list:
    """Finished counting-type draws that ended before the daily archive starts."""
    frame = ranking.tournaments_in_window(START, END)
    rows = []
    for event in frame.itertuples(index=False):
        if int(event.type) not in TYPES:
            continue
        end = ranking._as_date(event.end)
        if end >= END or end >= today:
            continue
        rows.append(event)
    rows.sort(key=lambda event: (ranking._as_date(event.start), int(event.no)))
    return rows


def stop_city(name: str) -> tuple[str, str, bool] | None:
    text = " ".join(str(name).lower().split())
    for key, value in STOP_CITY.items():
        if key in text:
            return value
    return None


def geocode(city: str, country: str) -> tuple[float, float, str] | None:
    """Most populous Open-Meteo match in that country: (lat, lon, matched name)."""
    query = urllib.parse.urlencode({"name": city, "count": 5, "countryCode": country})
    request = urllib.request.Request(f"{GEOCODE_URL}?{query}", headers={"User-Agent": vis.USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.load(response)
    results = payload.get("results") or []
    if not results:
        return None
    best = max(results, key=lambda item: item.get("population") or 0)
    return round(float(best["latitude"]), 4), round(float(best["longitude"]), 4), best["name"]


def add_venues(events: list, path: Path = weather.VENUES) -> list[str]:
    """Append a venues.csv row for every backfill draw that has none. Returns notes."""
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = reader.fieldnames
        rows = list(reader)
    known = {int(row["tournament_no"]) for row in rows}
    found: dict[tuple[str, str], tuple] = {}
    notes = []
    for event in events:
        number = int(event.no)
        if number in known:
            continue
        city = stop_city(event.name)
        if city is None:
            notes.append(f"venue {number} {event.name}: no city mapping, weather left blank")
            continue
        name, country, guessed = city
        if (name, country) not in found:
            found[(name, country)] = geocode(name, country)
            time.sleep(0.5)
        hit = found[(name, country)]
        if hit is None:
            notes.append(f"venue {number} {event.name}: {name} not found, weather left blank")
            continue
        lat, lon, matched = hit
        source = f"Open-Meteo geocoding, {matched} city centre"
        if guessed:
            source += f"; city assumed (VIS names the region only: {event.name})"
        rows.append({
            "tournament_no": number, "tournament_code": getattr(event, "code", "") or "",
            "venue_name": "", "city": matched, "country": country,
            "latitude": lat, "longitude": lon, "source": source,
        })
        known.add(number)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return notes


def missing_weather(tables: dict[str, list[dict]]) -> bool:
    """True when the draw has a venue location but no hourly weather came back."""
    rows = tables.get("tournament") or [{}]
    located = not archive._blank(rows[0].get("lat"))
    return located and not tables.get("weather_hourly")


def run(today: date, root: Path, *, dry_run: bool = False) -> list[str]:
    events = backfill_events(today)
    lines = [f"backfill: {len(events)} draws, {START} to {END}"]
    if dry_run:
        lines += [f"  {event.no} {event.gender} {event.start} {event.name}" for event in events]
        return lines
    lines += add_venues(events)
    venues = weather.load_venues()
    for event in events:
        number = int(event.no)
        if archive.is_frozen(number, root):
            lines.append(f"archive {number}: already frozen")
            continue
        try:
            tables, final = archive._load_freeze(event, today, venues)
        except archive.requests_error() as exc:
            lines.append(f"archive {number}: {type(exc).__name__}: {exc}")
            continue
        if not final:
            lines.append(f"archive {number}: not final in VIS (points missing), skipped")
            continue
        if missing_weather(tables):
            # A frozen draw cannot change, so never freeze one whose weather failed
            # (e.g. Open-Meteo's daily limit). Run again later; VIS answers are cached.
            lines.append(f"archive {number}: weather unavailable, not frozen; run again later")
            print(lines[-1], flush=True)
            continue
        archive.freeze(number, tables, today, root=root)
        lines.append(f"archive {number}: froze {event.name} ({event.gender})")
        print(lines[-1], flush=True)
        time.sleep(PAUSE_S)
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    parser.add_argument("--dry-run", action="store_true", help="list the draws, fetch nothing")
    args = parser.parse_args()
    root = archive.configured_root()
    for line in run(args.today, root, dry_run=args.dry_run):
        print(line)
    problems = archive.verify(root)
    for problem in problems:
        print(f"verify: {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

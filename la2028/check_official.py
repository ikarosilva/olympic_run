"""Compare our LA28 ranking with FIVB's published Olympic ranking.

The source is VIS GetBeachOlympicSelectionRanking. FIVB has not published an
LA28 list yet. An empty answer is not a failure: the script prints
"official ranking not published yet" and exits 0. When a list exists, rank and
points are compared and written to la2028/output/official_check.csv.
A difference is reported. It does not fail the run.

Run from the repo root: python la2028/check_official.py
"""
from __future__ import annotations

import csv
import sys
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import requests

# `python la2028/check_official.py` from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ranking
import rules
import vis

HERE = Path(__file__).parent
UNPUBLISHED = "official ranking not published yet"
COLUMNS = ["team", "our rank", "FIVB rank", "our points", "FIVB points", "difference", "as_of"]


def name_key(team_name: str) -> tuple[str, ...]:
    """Sorted display-name tokens. Player order in the VIS name does not matter."""
    parts = str(team_name or "").replace("|", "/").split("/")
    return tuple(sorted(part.strip().upper() for part in parts if part.strip()))


def parse_entries(xml: str, gender: str) -> list[dict]:
    """Rows from one ranking document. An empty document is an empty list."""
    if not xml or "BeachOlympicSelectionRankingEntry" not in xml:
        return []
    rows = []
    for node in ET.fromstring(xml).iter("BeachOlympicSelectionRankingEntry"):
        position = node.attrib.get("Position")
        points = node.attrib.get("Points")
        if position in (None, "") or points in (None, ""):
            continue
        name = node.attrib.get("TeamName", "")
        rows.append({
            "gender": gender,
            "rank": int(position),
            "points": int(points),
            "team": name,
            "key": (gender, name_key(name)),
        })
    return rows


def _request(on: date, gender: str) -> str:
    return (
        "<Requests><Request Type=\"GetBeachOlympicSelectionRanking\" "
        f"ReferenceDate=\"{on.isoformat()}\" Gender=\"{gender}\" "
        "Fields=\"Position Points Status TeamName TeamCountryCode NbParticipations\"/>"
        "</Requests>"
    )


def fetch(on: date) -> list[dict] | None:
    """The published list, or None when VIS has no LA28 ranking yet.

    A network or payload failure is treated as unpublished. There is no retry.
    """
    found = []
    for gender in ("M", "W"):
        try:
            xml = vis.cached_xml(
                _request(on, gender),
                permanent_if=lambda text: "BeachOlympicSelectionRankingEntry" in text,
            )
        except (requests.RequestException, RuntimeError, ET.ParseError, OSError):
            return None
        try:
            found.extend(parse_entries(xml, gender))
        except ET.ParseError:
            return None
    return found or None


def rows_from_standings(table) -> list[dict]:
    """Our computed ranking, one row per team, rank 1 first within each gender."""
    if table is None or getattr(table, "empty", True):
        return []
    rows = []
    for gender in ("M", "W"):
        view = table[table["gender"] == gender] if "gender" in table.columns else table
        for rank, raw in enumerate(view.to_dict("records"), start=1):
            name = raw.get("team_name") or ""
            rows.append({
                "gender": gender,
                "rank": rank,
                "points": int(raw["points"]),
                "team": name,
                "key": (gender, name_key(name)),
            })
    return rows


def compare(ours: list[dict], official: list[dict]) -> list[dict]:
    """One CSV row per team on either side. `differs` is not written to the file."""
    by_us = {row["key"]: row for row in ours}
    by_them = {row["key"]: row for row in official}
    keys = sorted(set(by_us) | set(by_them), key=lambda key: (key[0], key[1]))
    out = []
    for key in keys:
        us = by_us.get(key)
        them = by_them.get(key)
        team = (us or them)["team"]
        our_rank = "" if us is None else us["rank"]
        their_rank = "" if them is None else them["rank"]
        our_points = "" if us is None else us["points"]
        their_points = "" if them is None else them["points"]
        if us is not None and them is not None:
            difference = us["points"] - them["points"]
            differs = us["rank"] != them["rank"] or us["points"] != them["points"]
        else:
            difference = ""
            differs = True
        out.append({
            "team": team,
            "our rank": our_rank,
            "FIVB rank": their_rank,
            "our points": our_points,
            "FIVB points": their_points,
            "difference": difference,
            "differs": differs,
        })
    return out


def summary(compared: list[dict], on: date, *, published: bool) -> str:
    """Blank while FIVB has not published. Otherwise one line for the plot subtitle."""
    if not published:
        return ""
    n = sum(1 for row in compared if row["differs"])
    if n == 0:
        return f"matches FIVB as of {on.isoformat()}"
    return f"{n} differences vs FIVB (see check)"


def write_csv(path: Path, compared: list[dict], *, as_of: date | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    stamped = as_of.isoformat() if as_of is not None else ""
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in compared:
            written = {column: row.get(column, "") for column in COLUMNS}
            if as_of is not None:
                written["as_of"] = stamped
            writer.writerow(written)


def our_standings(on: date):
    events = ranking.tournaments_in_window(rules.RANKING_POINTS_START, rules.RANKING_CUTOFF_WINDOW[1])
    results = ranking.fetch_results(on, events)
    return ranking.standings(results, on, calendar=events)


def main(on: date | None = None) -> int:
    on = on or rules.utc_today()
    official = fetch(on)
    if official is None:
        print(UNPUBLISHED)
        return 0
    compared = compare(rows_from_standings(our_standings(on)), official)
    path = HERE / "output" / "official_check.csv"
    write_csv(path, compared, as_of=on)
    line = summary(compared, on, published=True)
    print(line)
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())

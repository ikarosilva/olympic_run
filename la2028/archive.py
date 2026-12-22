"""Append-only archive of finished events, plus a live folder and a SQLite build.

A finished counting event whose main draw starts on or after 1 Dec 2026 is
written once under la2028/data/archive/<tournament_no>/ and then left alone.
Men and women of the same stop are written together, and only once both draws
are finished (VIS status 7 Finished, 8 PaymentPending, or 9 Paid, and every
main-draw team has a place).
A later run that would produce different bytes prints a warning and does not
rewrite the files. A running event is written to la2028/output/live/ instead,
which is not committed.

CSV bytes are deterministic: fixed columns, sorted rows, blank for a missing
value, no fetch time. The manifest stores a sha256 of each file.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import sqlite3
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

import estimates
import ranking
import rules
import stats
import vis
import weather

HERE = Path(__file__).parent
ARCHIVE = HERE / "data" / "archive"
MANIFEST = ARCHIVE / "manifest.csv"
# Frozen files on the data branch. The update job sets this and only reads it.
ARCHIVE_ENV = "ARCHIVE_ROOT"
MAX_ARCHIVE_BYTES = 5 * 1024 * 1024
_ARCHIVE_PREFIX = "la2028/data/archive/"
_PERSONAL = ("birth", "email", "phone")
_COMMIT_NAME = "github-actions[bot]"
_COMMIT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
LIVE = HERE / "output" / "live"
SQLITE = HERE / "output" / "olympic_run.sqlite"

TABLES = (
    "tournament",
    "teams",
    "matches",
    "match_team_stats",
    "match_player_stats",
    "weather_hourly",
    "match_weather",
)
# 7 Finished, 8 PaymentPending, 9 Paid. 9 is the state after 8, so the draw is done.
FINISHED_STATUS = {7, 8, 9}
CLOSED_MATCH = {12, 13, 14, 15}
WIND_HEIGHT_M = 10

TOURNAMENT_COLUMNS = [
    "tournament_no", "name", "type", "gender", "venue", "city", "country", "federation_code",
    "lat", "lon", "start_date", "end_date", "status", "points_table", "points_status",
]
TEAMS_COLUMNS = [
    "tournament_no", "team_key", "player1_id", "player2_id", "team_name", "noc",
    "entry_status", "seed", "final_place", "vis_points", "est_points", "est_status",
    "entry_position", "entry_points",
    "player1_height_cm", "player2_height_cm", "team_height_cm",
    "player1_age", "player2_age", "team_age",
]
# Main-draw start. Earlier events are before the race and are not stored.
ARCHIVE_START = date(2026, 12, 1)
# Beach Elite, Challenge, World Series, World Championships, BPT Finals. Not Futures.
ARCHIVE_TYPES = (
    vis.TYPE_WORLD_SERIES,
    vis.TYPE_WORLD_CHAMPS,
    vis.TYPE_BEACH_ELITE,
    vis.TYPE_CHALLENGE,
    vis.TYPE_BPT_FINALS,
)
# BeachTeamStatus: 1 Deleted, 2 Withdrawn, 3 WithdrawnWithMedicalCert.
_WITHDRAWN_STATUS = {1, 2, 3}
MATCH_COLUMNS = [
    "tournament_no", "match_no", "round", "phase", "team_a_key", "team_b_key",
    "winner_key", "sets_a", "sets_b", "start_time_utc", "start_time_local",
    "court", "duration_min", "city", "country",
    "set1_a", "set1_b", "set2_a", "set2_b", "set3_a", "set3_b",
    "set1_duration_s", "set2_duration_s", "set3_duration_s",
    "home_a", "home_b",
]
HOURLY_COLUMNS = [
    "tournament_no", "time_utc", "temperature_c", "relative_humidity_pct",
    "wind_speed_ms", "wind_height_m", "shortwave_radiation_w_m2",
    "wet_bulb_c", "wbgt_c", "wbgt_status",
]
MATCH_WEATHER_COLUMNS = [
    "tournament_no", "match_no", "time_utc", "temperature_c", "relative_humidity_pct",
    "wind_speed_ms", "wind_height_m", "shortwave_radiation_w_m2", "wet_bulb_c",
    "wbgt_c", "wbgt_status", "duration_min", "temperature_c_mean",
    "relative_humidity_pct_mean", "wind_speed_ms_mean", "wet_bulb_c_mean", "wbgt_c_mean",
]
COLUMNS = {
    "tournament": TOURNAMENT_COLUMNS,
    "teams": TEAMS_COLUMNS,
    "matches": MATCH_COLUMNS,
    "match_team_stats": [
        "tournament_no", "match_no", "team_key", "stats_available", *stats.COUNT_FIELDS,
    ],
    "match_player_stats": [
        "tournament_no", "match_no", "team_key", "player_id", "stats_available", *stats.COUNT_FIELDS,
    ],
    "weather_hourly": HOURLY_COLUMNS,
    "match_weather": MATCH_WEATHER_COLUMNS,
}
MANIFEST_COLUMNS = (
    ["tournament_no", "frozen_date", "source"]
    + [f"{name}_rows" for name in TABLES]
    + [f"{name}_sha256" for name in TABLES]
)
_DIGITS = {
    "lat": 6, "lon": 6,
    "temperature_c": 1, "relative_humidity_pct": 0, "wind_speed_ms": 2,
    "shortwave_radiation_w_m2": 1, "wet_bulb_c": 1, "wbgt_c": 2,
    "temperature_c_mean": 1, "relative_humidity_pct_mean": 0,
    "wind_speed_ms_mean": 2, "wet_bulb_c_mean": 1, "wbgt_c_mean": 2,
}


def _blank(value) -> bool:
    if value is None:
        return True
    try:
        if pd.isna(value):
            return True
    except TypeError:
        pass
    return str(value).strip() == ""


def _format(column: str, value) -> str:
    if isinstance(value, bool) or type(value).__name__ == "bool_":
        return "True" if bool(value) else "False"
    if _blank(value):
        return ""
    if column in _DIGITS:
        number = float(value)
        if not math.isfinite(number):
            return ""
        return f"{number:.{_DIGITS[column]}f}"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text = str(value).strip()
    if text.endswith(".0") and text[:-2].lstrip("-").isdigit():
        return text[:-2]
    return text


def configured_root() -> Path:
    """Archive directory for this process. Falls back to the repo copy."""
    raw = os.environ.get(ARCHIVE_ENV, "").strip()
    if raw:
        path = Path(raw)
        if path.is_dir():
            return path
    return ARCHIVE


def _reject_personal(columns) -> None:
    """Birth dates, emails and phone numbers are never written."""
    for column in columns:
        low = str(column).lower()
        if any(word in low for word in _PERSONAL):
            raise ValueError(f"refusing column {column}")


def render_csv(rows: list[dict], columns: list[str]) -> bytes:
    _reject_personal(columns)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({column: _format(column, row.get(column)) for column in columns})
    return buffer.getvalue().encode("utf-8")


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _positive_int(value):
    """A VIS 0 here means the field was not filled. Keep it blank."""
    if _blank(value):
        return ""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return ""
    return number if number > 0 else ""


def _int_or_blank(value):
    if _blank(value):
        return ""
    try:
        return int(value)
    except (TypeError, ValueError):
        return ""


def _gender(value) -> str:
    if value in (0, "0", "M"):
        return "M"
    if value in (1, "1", "W"):
        return "W"
    return "" if _blank(value) else str(value)


def _team_key(player_a, player_b) -> str:
    if _blank(player_a) or _blank(player_b):
        return ""
    try:
        return ranking.team_key(player_a, player_b)
    except (TypeError, ValueError):
        return ""


def _stamp(day, clock) -> tuple[str, datetime | None]:
    if _blank(day):
        return "", None
    clock = "00:00:00" if _blank(clock) else str(clock)
    text = f"{str(day)[:10]}T{clock}"
    try:
        moment = datetime.fromisoformat(text).replace(tzinfo=timezone.utc)
    except ValueError:
        return "", None
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ"), moment


def places_complete(teams: list[dict]) -> bool:
    """Every main-draw team has a final place. Qualification teams may still be blank."""
    main = [team for team in teams if team.get("isInMainDraw") in (1, "1", True)]
    if not main:
        return False
    return all(not _blank(team.get("rank")) for team in main)


def finished_event(status, teams: list[dict]) -> bool:
    try:
        code = int(status)
    except (TypeError, ValueError):
        return False
    return code in FINISHED_STATUS and places_complete(teams)


def event_is_final(status, teams: list[dict]) -> bool:
    """Status 7, 8 or 9, and every main-draw team has EarnedPointsTeam.

    Qualification and reserve rows often never receive points, so they do not
    hold the freeze back. A blank or missing value is not zero and is not final.
    """
    try:
        code = int(status)
    except (TypeError, ValueError):
        return False
    if code not in FINISHED_STATUS:
        return False
    main = [team for team in teams if isinstance(team, dict) and _flag(team, "isInMainDraw", "IsInMainDraw")]
    if not main:
        return False
    return all(not _blank(team.get("earnedPointsTeam", team.get("EarnedPointsTeam"))) for team in main)


def _estimate(number: int, place) -> tuple[str, str]:
    """Regulations points for a decided place. Only the Itapema table is known."""
    if number not in estimates.BEACH_ELITE_2026_V1["tournaments"]:
        return "", ""
    place = _positive_int(place)
    if place == "":
        return "", ""
    points = estimates.team_points().get(int(place))
    if points is None:
        return "", ""
    return int(points), estimates.BEACH_ELITE_2026_V1["status"]


def _text(*values) -> str:
    """First value that is not blank, as stripped text. NaN from a CSV cell counts as blank."""
    for value in values:
        if not _blank(value):
            return str(value).strip()
    return ""


def build_tournament(info: dict, venue: dict | None) -> list[dict]:
    venue = venue or {}
    number = int(info["no"])
    points_table = ""
    points_status = ""
    if number in estimates.BEACH_ELITE_2026_V1["tournaments"]:
        points_table = estimates.BEACH_ELITE_2026_V1["id"]
        points_status = estimates.BEACH_ELITE_2026_V1["status"]
    return [{
        "tournament_no": number,
        "name": _text(info.get("name")),
        "type": _int_or_blank(info.get("type")),
        "gender": _gender(info.get("gender")),
        "venue": _text(venue.get("venue_name")),
        "city": _text(venue.get("city")),
        "country": _text(venue.get("country"), info.get("countryCode")),
        "federation_code": _text(info.get("federationCode")),
        "lat": venue.get("latitude") if not _blank(venue.get("latitude")) else "",
        "lon": venue.get("longitude") if not _blank(venue.get("longitude")) else "",
        "start_date": str(info.get("start") or info.get("startDateMainDraw") or "")[:10],
        "end_date": str(info.get("end") or info.get("endDateMainDraw") or "")[:10],
        "status": _int_or_blank(info.get("status")),
        "points_table": points_table,
        "points_status": points_status,
    }]


def _flag(team: dict, *names: str) -> bool:
    for name in names:
        if team.get(name) in (1, "1", True):
            return True
    return False


def _status_code(team: dict):
    raw = team.get("status", team.get("Status"))
    if _blank(raw):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        text = str(raw).replace(" ", "").lower()
        named = {
            "deleted": 1,
            "withdrawn": 2,
            "withdrawnwithmedicalcert": 3,
        }
        return named.get(text)


def entry_status(team: dict) -> str:
    """How the team entered, from the VIS team list.

    Status 2 (Withdrawn) and 3 (WithdrawnWithMedicalCert), and 1 (Deleted),
    are withdrawn. IsInMainDraw is main_draw, including a qualifier who
    reached the main draw. IsInQualification without the main draw is
    qualification. IsInReserve, or neither draw flag, is reserve.
    """
    if _status_code(team) in _WITHDRAWN_STATUS:
        return "withdrawn"
    if _flag(team, "isInMainDraw", "IsInMainDraw"):
        return "main_draw"
    if _flag(team, "isInQualification", "IsInQualification"):
        return "qualification"
    return "reserve"


HEIGHT_RANGE_CM = (140, 230)


def height_cm(raw) -> int | str:
    """VIS height is in micrometres (1760000 = 176 cm). Outside 140-230 cm is treated as missing."""
    if _blank(raw):
        return ""
    try:
        value = int(raw) / 10000
    except (TypeError, ValueError):
        return ""
    low, high = HEIGHT_RANGE_CM
    return int(round(value)) if low <= value <= high else ""


def age_on(birthdate, on: date | None) -> int | str:
    """Whole years on the event's start date. The birth date itself is never stored."""
    if _blank(birthdate) or on is None:
        return ""
    try:
        born = date.fromisoformat(str(birthdate)[:10])
    except ValueError:
        return ""
    years = on.year - born.year - ((on.month, on.day) < (born.month, born.day))
    return years if 14 <= years <= 60 else ""


def _pair_mean(a, b):
    """Mean of both players, blank unless both are known."""
    if a == "" or b == "":
        return ""
    return round((a + b) / 2, 1)


def build_teams(number: int, teams: list[dict], entries: list[dict] | None = None,
                profiles: dict[int, dict] | None = None, start: date | None = None) -> list[dict]:
    entry_by_key = {}
    for entry in entries or []:
        key = _team_key(entry.get("noPlayer1"), entry.get("noPlayer2"))
        if key:
            entry_by_key[key] = entry
    profiles = profiles or {}
    rows = []
    for team in teams:
        key = _team_key(team.get("noPlayer1"), team.get("noPlayer2"))
        if not key:
            continue
        status = entry_status(team)
        place = "" if status in ("reserve", "withdrawn") else _positive_int(team.get("rank"))
        vis_points = _positive_int(team.get("earnedPointsTeam"))
        est_points, est_status = ("", "")
        if vis_points == "" and place != "":
            est_points, est_status = _estimate(number, place)
        player1, player2 = (int(part) for part in key.split("-"))
        entry = entry_by_key.get(key, {})
        one, two = profiles.get(player1, {}), profiles.get(player2, {})
        h1, h2 = height_cm(one.get("height")), height_cm(two.get("height"))
        a1, a2 = age_on(one.get("birthdate"), start), age_on(two.get("birthdate"), start)
        rows.append({
            "tournament_no": number,
            "team_key": key,
            "player1_id": player1,
            "player2_id": player2,
            "team_name": str(team.get("name") or "").strip(),
            "noc": str(team.get("federationCode") or "").strip(),
            "entry_status": status,
            "seed": "",
            "final_place": place,
            "vis_points": vis_points,
            "est_points": est_points,
            "est_status": est_status,
            "entry_position": _positive_int(entry.get("positionInEntry")),
            "entry_points": _positive_int(entry.get("entryPoints")),
            "player1_height_cm": h1,
            "player2_height_cm": h2,
            "team_height_cm": _pair_mean(h1, h2),
            "player1_age": a1,
            "player2_age": a2,
            "team_age": _pair_mean(a1, a2),
        })
    rows.sort(key=lambda row: row["team_key"])
    return rows


def _winner(match: dict, keys: dict[int, str]) -> str:
    winner = match.get("winner")
    if not _blank(winner) and str(winner) not in ("0",):
        try:
            return keys.get(int(winner), "")
        except (TypeError, ValueError):
            return ""
    try:
        status = int(match.get("status"))
        sets_a = int(match.get("matchPointsA"))
        sets_b = int(match.get("matchPointsB"))
    except (TypeError, ValueError):
        return ""
    if status not in CLOSED_MATCH or sets_a == sets_b:
        return ""
    side = match.get("noTeamA") if sets_a > sets_b else match.get("noTeamB")
    try:
        return keys.get(int(side), "")
    except (TypeError, ValueError):
        return ""


def match_minutes(match: dict):
    """Match length in whole minutes: the sum of the played sets' durations.

    VIS has no match-duration field. A set is played when it has a score. Blank when
    any played set has no duration, never a partial sum.
    """
    total = 0
    played = 0
    for n in (1, 2, 3):
        a = match.get(f"pointsTeamASet{n}", match.get(f"set{n}_a"))
        b = match.get(f"pointsTeamBSet{n}", match.get(f"set{n}_b"))
        if _blank(a) and _blank(b):
            continue
        try:
            if int(a) == 0 and int(b) == 0:
                continue
        except (TypeError, ValueError):
            pass
        seconds = _positive_int(match.get(f"durationSet{n}", match.get(f"set{n}_duration_s")))
        if seconds == "":
            return ""
        played += 1
        total += int(seconds)
    if not played:
        return ""
    return int(round(total / 60))


def _local_stamp(day, clock) -> str:
    """Local start as YYYY-MM-DDTHH:MM:SS (no zone: the venue's clock). Blank when missing."""
    if _blank(day) or _blank(clock):
        return ""
    text = f"{str(day).strip()[:10]}T{str(clock).strip()[:8]}"
    try:
        datetime.strptime(text, "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return ""
    return text


def _home(noc: str, federation: str):
    """True when the team's country is the host federation. Blank when either is unknown."""
    if not noc or not federation:
        return ""
    return noc.upper() == federation.upper()


def build_matches(number: int, matches: list[dict], keys: dict[int, str],
                  place: dict | None = None, noc_by_key: dict[str, str] | None = None) -> list[dict]:
    """One row per match. City and country are the tournament's (same for every match).

    Set scores are points per set. Set durations are seconds, as VIS publishes them.
    home_a / home_b: the team plays in its own country (team NOC = host federation code).
    """
    place = place or {}
    noc_by_key = noc_by_key or {}
    federation = str(place.get("federation_code") or "").strip()
    city = str(place.get("city") or "").strip()
    country = str(place.get("country") or "").strip()
    rows = []
    for match in matches:
        try:
            match_no = int(match.get("no"))
        except (TypeError, ValueError):
            continue
        start, _moment = _stamp(match.get("utcDate"), match.get("utcTime"))
        try:
            team_a = keys.get(int(match.get("noTeamA")), "")
        except (TypeError, ValueError):
            team_a = ""
        try:
            team_b = keys.get(int(match.get("noTeamB")), "")
        except (TypeError, ValueError):
            team_b = ""
        rows.append({
            "tournament_no": number,
            "match_no": match_no,
            "round": str(match.get("roundName") or "").strip(),
            "phase": _int_or_blank(match.get("roundPhase")),
            "team_a_key": team_a,
            "team_b_key": team_b,
            "winner_key": _winner(match, keys),
            "sets_a": _int_or_blank(match.get("matchPointsA")),
            "sets_b": _int_or_blank(match.get("matchPointsB")),
            "start_time_utc": start,
            "start_time_local": _local_stamp(match.get("localDate"), match.get("localTime")),
            "court": "" if _blank(match.get("court")) else str(match.get("court")).strip(),
            "duration_min": match_minutes(match),
            "city": city,
            "country": country,
            **{f"set{n}_{side}": _int_or_blank(match.get(f"pointsTeam{side.upper()}Set{n}"))
               for n in (1, 2, 3) for side in ("a", "b")},
            **{f"set{n}_duration_s": _positive_int(match.get(f"durationSet{n}")) for n in (1, 2, 3)},
            "home_a": _home(noc_by_key.get(team_a, ""), federation) if team_a else "",
            "home_b": _home(noc_by_key.get(team_b, ""), federation) if team_b else "",
        })
    rows.sort(key=lambda row: row["match_no"])
    return rows


def _stat_rows(frame: pd.DataFrame, columns: list[str], keys_by_team_no: dict | None) -> list[dict]:
    if frame is None or frame.empty:
        return []
    rows = []
    for raw in frame.to_dict("records"):
        row = {column: raw.get(column, "") for column in columns}
        if not row.get("team_key") and keys_by_team_no is not None:
            try:
                row["team_key"] = keys_by_team_no.get((int(raw["match_no"]), int(raw["team_no"])), "")
            except (TypeError, ValueError, KeyError):
                row["team_key"] = ""
        rows.append(row)
    rows.sort(key=lambda row: (
        _int_or_blank(row.get("match_no")) or 0,
        str(row.get("team_key") or ""),
        _int_or_blank(row.get("player_id")) or 0,
    ))
    return rows


def build_hourly(number: int, payload: dict | None, latitude, longitude) -> list[dict]:
    if not payload or "hourly" not in payload:
        return []
    if _blank(latitude) or _blank(longitude):
        return []
    hourly = payload["hourly"]
    times = hourly.get("time") or []
    rows = []
    lat, lon = float(latitude), float(longitude)
    for index, stamp in enumerate(times):
        def at(name: str):
            values = hourly.get(name) or []
            return values[index] if index < len(values) else None

        text, moment = _stamp(str(stamp)[:10], str(stamp)[11:19] or "00:00:00")
        if moment is None:
            continue
        modelled = weather.model_wbgt(
            at("temperature_2m"), at("relative_humidity_2m"), at("wind_speed_10m"),
            at("shortwave_radiation"), at("direct_radiation"), at("surface_pressure"),
            weather.cos_solar_zenith(moment, lat, lon),
        )
        rows.append({
            "tournament_no": number,
            "time_utc": text,
            "temperature_c": at("temperature_2m"),
            "relative_humidity_pct": at("relative_humidity_2m"),
            "wind_speed_ms": at("wind_speed_10m"),
            "wind_height_m": WIND_HEIGHT_M,
            "shortwave_radiation_w_m2": at("shortwave_radiation"),
            "wet_bulb_c": at("wet_bulb_temperature_2m"),
            "wbgt_c": modelled.get("wbgt"),
            "wbgt_status": modelled.get("wbgt_status") or "",
        })
    rows.sort(key=lambda row: row["time_utc"])
    return rows


def _mean(values: list[float], digits: int) -> str:
    usable = [float(value) for value in values if not _blank(value)]
    if not usable:
        return ""
    return f"{sum(usable) / len(usable):.{digits}f}"


def build_match_weather(number: int, matches: list[dict], hourly: list[dict]) -> list[dict]:
    rows = []
    stamps = []
    for row in hourly:
        _text, moment = _stamp(row["time_utc"][:10], row["time_utc"][11:19])
        if moment is not None:
            stamps.append((moment, row))
    by_time = {moment: row for moment, row in stamps}
    for match in matches:
        start, moment = _stamp(match.get("utcDate") or match.get("start_time_utc"), match.get("utcTime"))
        if moment is None and match.get("start_time_utc"):
            start, moment = _stamp(str(match["start_time_utc"])[:10], str(match["start_time_utc"])[11:19])
        try:
            match_no = int(match.get("match_no") or match.get("no"))
        except (TypeError, ValueError):
            continue
        chosen = None
        if moment is not None and stamps:
            chosen_at = weather.nearest_hour(moment, [item[0] for item in stamps])
            chosen = by_time.get(chosen_at)
        duration = _positive_int(match.get("duration_min")) if not _blank(match.get("duration_min")) \
            else match_minutes(match)
        means = {name: "" for name in (
            "temperature_c_mean", "relative_humidity_pct_mean", "wind_speed_ms_mean",
            "wet_bulb_c_mean", "wbgt_c_mean",
        )}
        if duration != "" and moment is not None and chosen is not None:
            end = moment + timedelta(minutes=int(duration))
            window = [row for stamp, row in stamps if moment <= stamp < end or stamp == chosen_at]
            if not any(row is chosen for row in window):
                window.append(chosen)
            means = {
                "temperature_c_mean": _mean([row.get("temperature_c") for row in window], 1),
                "relative_humidity_pct_mean": _mean([row.get("relative_humidity_pct") for row in window], 0),
                "wind_speed_ms_mean": _mean([row.get("wind_speed_ms") for row in window], 2),
                "wet_bulb_c_mean": _mean([row.get("wet_bulb_c") for row in window], 1),
                "wbgt_c_mean": _mean([row.get("wbgt_c") for row in window], 2),
            }
        base = chosen or {}
        rows.append({
            "tournament_no": number,
            "match_no": match_no,
            "time_utc": base.get("time_utc", ""),
            "temperature_c": base.get("temperature_c", ""),
            "relative_humidity_pct": base.get("relative_humidity_pct", ""),
            "wind_speed_ms": base.get("wind_speed_ms", ""),
            "wind_height_m": WIND_HEIGHT_M if chosen else "",
            "shortwave_radiation_w_m2": base.get("shortwave_radiation_w_m2", ""),
            "wet_bulb_c": base.get("wet_bulb_c", ""),
            "wbgt_c": base.get("wbgt_c", ""),
            "wbgt_status": base.get("wbgt_status", ""),
            "duration_min": duration,
            **means,
        })
    rows.sort(key=lambda row: row["match_no"])
    return rows


def assemble(number: int, info: dict, teams: list[dict], matches: list[dict],
             player_stats: pd.DataFrame | None, team_stats: pd.DataFrame | None,
             hourly_payload: dict | None, venue: dict | None,
             entries: list[dict] | None = None,
             profiles: dict[int, dict] | None = None) -> dict[str, list[dict]]:
    venue = venue or {}
    start = None
    try:
        start = date.fromisoformat(str(info.get("start") or info.get("startDateMainDraw") or "")[:10])
    except ValueError:
        start = None
    team_rows = build_teams(number, teams, entries, profiles, start)
    keys = {}
    for team in teams:
        key = _team_key(team.get("noPlayer1"), team.get("noPlayer2"))
        try:
            keys[int(team.get("no"))] = key
        except (TypeError, ValueError):
            continue
    by_slot = {}
    if team_stats is not None and not team_stats.empty and "team_key" not in team_stats.columns:
        for raw in team_stats.to_dict("records"):
            key = _team_key(raw.get("player1"), raw.get("player2"))
            try:
                by_slot[(int(raw["match_no"]), int(raw["team_no"]))] = key
            except (TypeError, ValueError, KeyError):
                continue
    hourly_rows = build_hourly(number, hourly_payload, venue.get("latitude"), venue.get("longitude"))
    tournament_rows = build_tournament(info, venue)
    return {
        "tournament": tournament_rows,
        "teams": team_rows,
        "matches": build_matches(number, matches, keys, tournament_rows[0],
                                 {row["team_key"]: row["noc"] for row in team_rows}),
        "match_team_stats": _stat_rows(team_stats, COLUMNS["match_team_stats"], by_slot),
        "match_player_stats": _stat_rows(player_stats, COLUMNS["match_player_stats"], by_slot),
        "weather_hourly": hourly_rows,
        "match_weather": build_match_weather(number, matches, hourly_rows),
    }


def rendered(tables: dict[str, list[dict]]) -> dict[str, bytes]:
    return {name: render_csv(tables.get(name) or [], COLUMNS[name]) for name in TABLES}


def folder(number: int, root: Path | None = None) -> Path:
    return (root or ARCHIVE) / str(int(number))


def is_frozen(number: int, root: Path | None = None) -> bool:
    return (folder(number, root) / "tournament.csv").is_file()


def differences(number: int, tables: dict[str, list[dict]], root: Path | None = None) -> list[str]:
    """File names whose new bytes differ from the frozen copy. Empty if not frozen."""
    dest = folder(number, root)
    if not (dest / "tournament.csv").is_file():
        return []
    changed = []
    for name, payload in rendered(tables).items():
        path = dest / f"{name}.csv"
        if not path.is_file() or sha256_bytes(path.read_bytes()) != sha256_bytes(payload):
            changed.append(f"{name}.csv")
    return changed


def _manifest_path(root: Path) -> Path:
    return root / "manifest.csv"


def _read_manifest(root: Path) -> list[dict]:
    path = _manifest_path(root)
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _write_manifest(root: Path, rows: list[dict]) -> None:
    rows = sorted(rows, key=lambda row: int(row["tournament_no"]))
    payload = render_csv(rows, MANIFEST_COLUMNS)
    path = _manifest_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def freeze(number: int, tables: dict[str, list[dict]], frozen_on: date, *,
           root: Path | None = None) -> str:
    """Write the folder and the manifest row. Refuses to replace a frozen event."""
    root = root or ARCHIVE
    if is_frozen(number, root):
        return "frozen"
    dest = folder(number, root)
    dest.mkdir(parents=True, exist_ok=True)
    files = rendered(tables)
    counts = {}
    digests = {}
    for name, payload in files.items():
        (dest / f"{name}.csv").write_bytes(payload)
        counts[name] = max(payload.count(b"\n") - 1, 0)
        digests[name] = sha256_bytes(payload)
    weather_rows = counts["weather_hourly"] + counts["match_weather"]
    row = {
        "tournament_no": int(number),
        "frozen_date": frozen_on.isoformat(),
        "source": "VIS, Open-Meteo" if weather_rows else "VIS",
    }
    for name in TABLES:
        row[f"{name}_rows"] = counts[name]
        row[f"{name}_sha256"] = digests[name]
    existing = [item for item in _read_manifest(root) if int(item["tournament_no"]) != int(number)]
    existing.append(row)
    _write_manifest(root, existing)
    return "wrote"


def write_live(number: int, tables: dict[str, list[dict]], root: Path | None = None) -> Path:
    dest = (root or LIVE) / str(int(number))
    dest.mkdir(parents=True, exist_ok=True)
    for name, payload in rendered(tables).items():
        (dest / f"{name}.csv").write_bytes(payload)
    return dest


def verify(root: Path | None = None) -> list[str]:
    """Problems where a frozen file's bytes no longer match the manifest."""
    root = configured_root() if root is None else root
    problems = []
    for row in _read_manifest(root):
        number = int(row["tournament_no"])
        for name in TABLES:
            path = folder(number, root) / f"{name}.csv"
            if not path.is_file():
                problems.append(f"{number} {name}.csv missing")
                continue
            digest = sha256_bytes(path.read_bytes())
            if digest != row.get(f"{name}_sha256"):
                problems.append(f"{number} {name}.csv hash")
            lines = path.read_bytes().count(b"\n") - 1
            if lines != int(row.get(f"{name}_rows") or 0):
                problems.append(f"{number} {name}.csv rows")
    return problems


def _venue_for(number: int, venues: pd.DataFrame | None) -> dict:
    if venues is None or venues.empty:
        return {}
    found = venues.loc[venues["tournament_no"] == int(number)]
    if found.empty:
        return {}
    return found.iloc[0].to_dict()


def _cached_list(prefix: str, number: int) -> list[dict] | None:
    """Rows already on disk for one tournament. Does not call VIS."""
    chosen = None
    for path in vis.CACHE_DIR.glob(f"{prefix}-{int(number)}-*.json"):
        blob = json.loads(path.read_text(encoding="utf-8"))
        request = str(blob.get("request") or "")
        if prefix == "GetBeachTeamList" and "EarnedPointsTeam" not in request:
            continue
        when = float(blob.get("fetched_at") or 0)
        data = blob.get("payload", {}).get("data")
        if isinstance(data, dict):
            data = [data]
        if chosen is None or when >= chosen[0]:
            chosen = (when, data or [])
    return None if chosen is None else chosen[1]


def _cached_tournament(number: int) -> dict | None:
    found = None
    for path in vis.CACHE_DIR.glob("GetBeachTournamentList-*.json"):
        blob = json.loads(path.read_text(encoding="utf-8"))
        when = float(blob.get("fetched_at") or 0)
        for row in blob.get("payload", {}).get("data") or []:
            if not isinstance(row, dict) or int(row.get("no") or 0) != int(number):
                continue
            if found is None or when >= found[0]:
                found = (when, row)
    return None if found is None else found[1]


def _cached_hourly(number: int, matches: list[dict], venue: dict) -> dict | None:
    dates = []
    for match in matches:
        if match.get("utcDate"):
            dates.append(date.fromisoformat(str(match["utcDate"])[:10]))
    if not dates or _blank(venue.get("latitude")) or _blank(venue.get("longitude")):
        return None
    path = weather._cache_path(
        "archive", float(venue["latitude"]), float(venue["longitude"]), min(dates), max(dates),
    )
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def migrate_cached(number: int, frozen_on: date, *, stats_root: Path, root: Path | None = None) -> str:
    """Freeze one event from the VIS cache and the stats CSVs already on disk."""
    teams = _cached_list("GetBeachTeamList", number)
    matches = _cached_list("GetBeachMatchList", number)
    info = _cached_tournament(number)
    if not teams or not matches or info is None:
        raise RuntimeError(f"{number}: cached teams, matches, or tournament missing")
    if not finished_event(info.get("status"), teams):
        raise RuntimeError(f"{number}: not a finished event with complete main-draw places")
    venue = _venue_for(number, weather.load_venues())
    player_path = stats_root / str(number) / "match_player_stats.csv"
    team_path = stats_root / str(number) / "match_team_stats.csv"
    players = pd.read_csv(player_path) if player_path.is_file() else pd.DataFrame()
    team_frame = pd.read_csv(team_path) if team_path.is_file() else pd.DataFrame()
    tables = assemble(
        number, info, teams, matches, players, team_frame,
        _cached_hourly(number, matches, venue), venue,
    )
    return freeze(number, tables, frozen_on, root=root)


def _read_csv(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def build_sqlite(path: Path | None = None, *, archive_root: Path | None = None,
                 live_root: Path | None = None) -> Path:
    """One SQLite file from the frozen archive plus live folders. Not committed."""
    path = path or SQLITE
    archive_root = configured_root() if archive_root is None else archive_root
    live_root = live_root or LIVE
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    connection = sqlite3.connect(path)
    try:
        frozen = set()
        for name in TABLES:
            rows = []
            for folder_path in sorted(archive_root.glob("*/")):
                if not folder_path.name.isdigit():
                    continue
                frozen.add(int(folder_path.name))
                rows.extend(_read_csv(folder_path / f"{name}.csv"))
            for folder_path in sorted(live_root.glob("*/")) if live_root.is_dir() else []:
                if not folder_path.name.isdigit() or int(folder_path.name) in frozen:
                    continue
                rows.extend(_read_csv(folder_path / f"{name}.csv"))
            columns = COLUMNS[name]
            quoted = ", ".join(column for column in columns)
            connection.execute(f"CREATE TABLE {name} ({quoted})")
            if rows:
                placeholders = ", ".join("?" for _ in columns)
                values = [tuple(_sql_cell(row.get(column, "")) for column in columns) for row in rows]
                connection.executemany(f"INSERT INTO {name} ({quoted}) VALUES ({placeholders})", values)
            for column in ("tournament_no", "match_no", "team_key", "team_a_key",
                           "team_b_key", "winner_key", "player_id"):
                if column in columns:
                    connection.execute(
                        f"CREATE INDEX idx_{name}_{column} ON {name} ({column})"
                    )
        connection.commit()
    finally:
        connection.close()
    return path


def _sql_cell(value: str):
    if value is None or value == "":
        return None
    if value in ("True", "False"):
        return value
    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        return value


def _event_attr(event, name: str):
    if isinstance(event, dict):
        return event.get(name)
    return getattr(event, name, None)


def in_archive_scope(event) -> bool:
    """Counting events whose main draw starts on or after 1 Dec 2026."""
    try:
        kind = int(_event_attr(event, "type"))
    except (TypeError, ValueError):
        return False
    if kind not in ARCHIVE_TYPES:
        return False
    start = _event_attr(event, "start")
    if start is None or (isinstance(start, float) and pd.isna(start)):
        return False
    try:
        return ranking._as_date(start) >= ARCHIVE_START
    except (TypeError, ValueError):
        return False


def pair_key(event) -> tuple:
    """Men and women of one stop share the name, the main-draw start, and the type."""
    name = " ".join(str(_event_attr(event, "name") or "").split()).casefold()
    start = ranking._as_date(_event_attr(event, "start")).isoformat()
    return (name, start, int(_event_attr(event, "type")))


def _fetch_draw(event, today: date, venues: pd.DataFrame):
    """One request set for one draw: teams, matches, stats, and weather."""
    number = int(_event_attr(event, "no"))
    end = ranking._as_date(_event_attr(event, "end"))
    finished_flag = end < today
    teams = vis.team_results(number, finished=finished_flag)
    matches = vis.match_list(number, finished=finished_flag)
    info = {
        "no": number,
        "name": _event_attr(event, "name") or "",
        "type": int(_event_attr(event, "type")),
        "gender": _event_attr(event, "gender") or "",
        "status": _event_attr(event, "status") if _event_attr(event, "status") is not None else "",
        "start": _event_attr(event, "start") or "",
        "end": _event_attr(event, "end") or "",
        "countryCode": _event_attr(event, "country") or "",
        "federationCode": _event_attr(event, "federation") or "",
    }
    entries, profiles = _fetch_people(number, teams)
    try:
        stat_rows = vis.statistics(number, finished=finished_flag)
        players = stats.player_table(stat_rows, teams)
        team_frame = stats.team_table(players)
    except (requests_error()):
        players = pd.DataFrame()
        team_frame = pd.DataFrame()
    venue = _venue_for(number, venues)
    payload = None
    if not _blank(venue.get("latitude")):
        dates = [date.fromisoformat(str(match["utcDate"])[:10]) for match in matches if match.get("utcDate")]
        if dates:
            try:
                payload = weather.fetch_hourly(
                    float(venue["latitude"]), float(venue["longitude"]),
                    min(dates), max(dates), today,
                )
            except requests_error():
                payload = _cached_hourly(number, matches, venue)
    tables = assemble(number, info, teams, matches, players, team_frame, payload, venue,
                      entries, profiles)
    return tables, teams, info


def _fetch_people(number: int, teams: list[dict]) -> tuple[list[dict], dict[int, dict]]:
    """Entry list and player profiles for teams in a draw. A failed request leaves blanks."""
    try:
        entries = vis.entry_list(number)
    except requests_error():
        entries = []
    profiles: dict[int, dict] = {}
    for team in teams:
        if entry_status(team) not in ("main_draw", "qualification"):
            continue
        for field in ("noPlayer1", "noPlayer2"):
            try:
                player = int(team.get(field))
            except (TypeError, ValueError):
                continue
            if player in profiles:
                continue
            try:
                profiles[player] = vis.player_profile(player)
            except requests_error():
                profiles[player] = {}
    return entries, profiles


def _load_tables(event, today: date, venues: pd.DataFrame):
    """Fetch one draw and build its tables. The second value is whether the draw is finished."""
    tables, teams, info = _fetch_draw(event, today, venues)
    return tables, finished_event(info["status"], teams)


def _load_freeze(event, today: date, venues: pd.DataFrame):
    """Same single request set, judged by points rather than by place alone."""
    tables, teams, info = _fetch_draw(event, today, venues)
    return tables, event_is_final(info["status"], teams)


def _store(number: int, tables: dict, today: date, *, freeze_now: bool,
           archive_root: Path | None, live_root: Path | None) -> str:
    if freeze_now:
        changed = differences(number, tables, archive_root)
        if is_frozen(number, archive_root):
            if changed:
                names = ", ".join(changed)
                return f"warning: frozen tournament {number} would change ({names}); left as stored"
            return f"archive {number}: frozen"
        freeze(number, tables, today, root=archive_root)
        return f"archive {number}: froze"
    dest = write_live(number, tables, live_root)
    return f"live {number} -> {dest.name}"


def _read_or_live(events, today: date, venues: pd.DataFrame, archive_root: Path,
                  live_root: Path | None) -> list[str]:
    """Read a frozen draw. Anything not frozen yet is fetched once and kept live."""
    lines = []
    for event in events:
        if not in_archive_scope(event):
            continue
        start = ranking._as_date(_event_attr(event, "start"))
        if start > today:
            continue
        number = int(_event_attr(event, "no"))
        if is_frozen(number, archive_root):
            lines.append(f"archive {number}: read frozen")
            continue
        try:
            tables, _done = _load_tables(event, today, venues)
        except requests_error() as exc:
            gender = _event_attr(event, "gender")
            lines.append(f"archive {gender} {number}: {type(exc).__name__}: {exc}")
            continue
        dest = write_live(number, tables, live_root)
        lines.append(f"live {number} -> {dest.name}")
    return lines


def update_events(events, today: date, venues: pd.DataFrame | None = None, *,
                  archive_root: Path | None = None, live_root: Path | None = None,
                  allow_freeze: bool = True) -> list[str]:
    """Freeze a stop only when both genders are finished. Otherwise refresh live copies.

    An event before 1 Dec 2026, or a type that does not count, is ignored.
    allow_freeze is false on the update job: that job only reads the data branch.
    """
    venues = weather.load_venues() if venues is None else venues
    archive_root = configured_root() if archive_root is None else archive_root
    if not allow_freeze:
        return _read_or_live(events, today, venues, archive_root, live_root)
    groups: dict[tuple, list] = {}
    for event in events:
        if not in_archive_scope(event):
            continue
        start = ranking._as_date(_event_attr(event, "start"))
        if start > today:
            continue
        groups.setdefault(pair_key(event), []).append(event)
    lines = []
    for group in groups.values():
        loaded = []
        failed = False
        for event in group:
            number = int(_event_attr(event, "no"))
            try:
                loaded.append((event, *_load_tables(event, today, venues)))
            except requests_error() as exc:
                gender = _event_attr(event, "gender")
                lines.append(f"archive {gender} {number}: {type(exc).__name__}: {exc}")
                failed = True
                break
        if failed or not loaded:
            continue
        genders = {str(_event_attr(event, "gender")) for event, _tables, _done in loaded}
        ready = "M" in genders and "W" in genders and all(done for _event, _tables, done in loaded)
        for event, tables, _done in loaded:
            lines.append(_store(
                int(_event_attr(event, "no")), tables, today, freeze_now=ready,
                archive_root=archive_root, live_root=live_root,
            ))
    return lines


def requests_error():
    import requests
    return (requests.RequestException, RuntimeError, OSError, json.JSONDecodeError)


def in_freeze_scope(event) -> bool:
    """Counted types only, main draw starting on or after 1 Dec 2026."""
    try:
        kind = int(_event_attr(event, "type"))
    except (TypeError, ValueError):
        return False
    if kind not in ranking.counting_types():
        return False
    start = _event_attr(event, "start")
    if start is None or (isinstance(start, float) and pd.isna(start)):
        return False
    try:
        return ranking._as_date(start) >= ARCHIVE_START
    except (TypeError, ValueError):
        return False


def _event_label(event) -> tuple[int, str, str]:
    number = int(_event_attr(event, "no"))
    name = " ".join(str(_event_attr(event, "name") or "event").split())
    gender = str(_event_attr(event, "gender") or "")
    return number, name, gender


def _changed_rows(old: bytes, new: bytes) -> int:
    old_lines = [line for line in old.decode("utf-8").splitlines()[1:] if line]
    new_lines = [line for line in new.decode("utf-8").splitlines()[1:] if line]
    if len(old_lines) == len(new_lines):
        return sum(left != right for left, right in zip(old_lines, new_lines))
    old_count = {}
    new_count = {}
    for line in old_lines:
        old_count[line] = old_count.get(line, 0) + 1
    for line in new_lines:
        new_count[line] = new_count.get(line, 0) + 1
    removed = added = 0
    for line, count in old_count.items():
        removed += max(count - new_count.get(line, 0), 0)
    for line, count in new_count.items():
        added += max(count - old_count.get(line, 0), 0)
    return removed + added


def _point_changes(path: Path, teams: list[dict]) -> list[str]:
    stored = {row["team_key"]: row for row in _read_csv(path)}
    lines = []
    for row in teams:
        key = str(row.get("team_key") or "")
        previous = stored.get(key)
        if previous is None:
            continue
        old = previous.get("vis_points") or ""
        new = _format("vis_points", row.get("vis_points"))
        if old != new:
            name = row.get("team_name") or key
            lines.append(f"{name} points {old or '—'} -> {new or '—'}")
    return lines


def describe_changes(number: int, tables: dict[str, list[dict]], root: Path) -> list[str]:
    """Files, row counts, and per-team points, against the frozen original."""
    changed = differences(number, tables, root)
    files = rendered(tables)
    lines = [f"files: {', '.join(changed) or 'none'}"]
    dest = folder(number, root)
    total = 0
    for name in changed:
        key = name[:-4]
        old = (dest / name).read_bytes() if (dest / name).is_file() else b""
        count = _changed_rows(old, files[key])
        total += count
        lines.append(f"{name}: {count} rows changed")
    lines.append(f"rows changed: {total}")
    if "teams.csv" in changed:
        lines.extend(_point_changes(dest / "teams.csv", tables.get("teams") or []))
    return lines


def _revision_dir(number: int, day: date, root: Path) -> Path:
    return folder(number, root) / "revisions" / day.isoformat()


def write_revision(number: int, tables: dict[str, list[dict]], day: date, *,
                   root: Path) -> str:
    """Write a dated copy next to the frozen original. Never replaces either."""
    dest = _revision_dir(number, day, root)
    if dest.exists() and any(dest.iterdir()):
        return "exists"
    dest.mkdir(parents=True, exist_ok=True)
    files = rendered(tables)
    counts = {}
    digests = {}
    for name, payload in files.items():
        (dest / f"{name}.csv").write_bytes(payload)
        counts[name] = max(payload.count(b"\n") - 1, 0)
        digests[name] = sha256_bytes(payload)
    weather_rows = counts["weather_hourly"] + counts["match_weather"]
    row = {
        "tournament_no": int(number),
        "frozen_date": day.isoformat(),
        "source": "VIS, Open-Meteo" if weather_rows else "VIS",
    }
    for name in TABLES:
        row[f"{name}_rows"] = counts[name]
        row[f"{name}_sha256"] = digests[name]
    payload = render_csv([row], MANIFEST_COLUMNS)
    (dest / "manifest.csv").write_bytes(payload)
    return "wrote"


class SyncResult:
    def __init__(self):
        self.lines: list[str] = []
        self.actions: list[dict] = []

    @property
    def summary(self) -> str:
        return "\n".join(self.lines) if self.lines else "Nothing to freeze."


def sync_archive(events, today: date, *, root: Path, venues: pd.DataFrame | None = None,
                 load=None, on_write=None) -> SyncResult:
    """Freeze each final counted event. A later difference is a revision.

    Events are handled one at a time. `load` is one request set per event.
    `on_write` runs after each new folder so a commit can land before the next
    event updates the manifest.
    """
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    venues = weather.load_venues() if venues is None else venues
    load = load or _load_freeze
    result = SyncResult()
    for event in events:
        if not in_freeze_scope(event):
            continue
        start = ranking._as_date(_event_attr(event, "start"))
        if start > today:
            continue
        number, name, gender = _event_label(event)
        try:
            code = int(_event_attr(event, "status"))
        except (TypeError, ValueError):
            code = None
        if code not in FINISHED_STATUS:
            result.lines.append(f"skipped {number} {name} ({gender}): not final")
            continue
        try:
            tables, final = load(event, today, venues)
        except requests_error() as exc:
            result.lines.append(f"skipped {number} {name} ({gender}): {type(exc).__name__}: {exc}")
            continue
        if not final:
            result.lines.append(f"skipped {number} {name} ({gender}): not final")
            continue
        if not is_frozen(number, root):
            freeze(number, tables, today, root=root)
            result.lines.append(f"froze {number} {name} ({gender})")
            action = {"kind": "freeze", "number": number, "name": name, "gender": gender,
                      "day": today.isoformat()}
            result.actions.append(action)
            if on_write is not None:
                on_write(action)
            continue
        changed = differences(number, tables, root)
        if not changed:
            result.lines.append(f"unchanged {number} {name} ({gender})")
            continue
        report = describe_changes(number, tables, root)
        status = write_revision(number, tables, today, root=root)
        if status == "wrote":
            result.lines.append(f"revision {number} {today.isoformat()} {name} ({gender})")
            result.lines.extend(report)
            action = {"kind": "revision", "number": number, "name": name, "gender": gender,
                      "day": today.isoformat()}
            result.actions.append(action)
            if on_write is not None:
                on_write(action)
        else:
            result.lines.append(
                f"revision {number} {today.isoformat()} already stored; original left unchanged"
            )
            result.lines.extend(report)
    return result


def _normalise_rel(path: str) -> str:
    rel = path.strip().replace("\\", "/")
    while rel.startswith("./"):
        rel = rel[2:]
    if not rel or rel.startswith("/"):
        raise ValueError(path)
    parts = []
    for part in rel.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise ValueError(path)
        parts.append(part)
    return "/".join(parts)


def guard_staged(paths, *, root: Path | None = None) -> list[str]:
    """Fail unless every staged path is a small .csv or .md inside the archive."""
    checked = []
    for raw in paths:
        if not str(raw).strip():
            continue
        rel = _normalise_rel(str(raw))
        if not rel.startswith(_ARCHIVE_PREFIX) or rel == _ARCHIVE_PREFIX.rstrip("/"):
            raise ValueError(f"path outside la2028/data/archive/: {rel}")
        suffix = Path(rel).suffix.lower()
        if suffix not in {".csv", ".md"}:
            raise ValueError(f"refusing file type: {rel}")
        if root is not None:
            size = (Path(root) / rel).stat().st_size
            if size > MAX_ARCHIVE_BYTES:
                raise ValueError(f"file over 5 MB: {rel}")
        checked.append(rel)
    return checked


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, check=check, capture_output=True, text=True)


def commit_action(repo: Path, action: dict) -> None:
    """Stage one freeze or revision, refuse anything else, then commit."""
    number = int(action["number"])
    if action["kind"] == "freeze":
        rels = [f"la2028/data/archive/{number}", "la2028/data/archive/manifest.csv"]
        message = f"Freeze {number} {action['name']} ({action['gender']})"
    elif action["kind"] == "revision":
        rels = [f"la2028/data/archive/{number}/revisions/{action['day']}"]
        message = f"Revision {number} {action['day']}"
    else:
        raise ValueError(f"unknown action {action['kind']}")
    _git(repo, "add", "--", *rels)
    staged = _git(repo, "diff", "--cached", "--name-only")
    names = [line for line in staged.stdout.splitlines() if line.strip()]
    guard_staged(names, root=repo)
    if not names:
        return
    subprocess.run(
        ["git", "-c", f"user.name={_COMMIT_NAME}", "-c", f"user.email={_COMMIT_EMAIL}",
         "commit", "-m", message],
        cwd=repo, check=True,
    )


def _sync_from_vis(today: date, root: Path, repo: Path | None) -> SyncResult:
    # Same calendar request as the update job, so an event that has started
    # but not ended is still in the list. in_freeze_scope drops anything
    # before 1 Dec 2026, and sync_archive skips a start after today.
    frame = ranking.tournaments_in_window(
        rules.RANKING_POINTS_START, rules.RANKING_CUTOFF_WINDOW[1],
    )
    events = [] if frame is None or frame.empty else list(frame.itertuples(index=False))
    on_write = None if repo is None else (lambda action: commit_action(repo, action))
    return sync_archive(events, today, root=root, on_write=on_write)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Freeze final counted events")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sync = sub.add_parser("sync")
    sync.add_argument("--root", type=Path, required=True)
    sync.add_argument("--today", type=date.fromisoformat, default=None)
    sync.add_argument("--repo", type=Path, default=None)
    guard = sub.add_parser("guard")
    guard.add_argument("--root", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.cmd == "guard":
        import sys
        guard_staged(sys.stdin.read().splitlines(), root=args.root)
        return 0
    today = args.today or rules.utc_today()
    # The data branch is ahead of the runner clock only when --today is set.
    result = _sync_from_vis(today, args.root, args.repo)
    print(result.summary)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(result.summary + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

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

import csv
import hashlib
import io
import json
import math
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

import estimates
import ranking
import stats
import vis
import weather

HERE = Path(__file__).parent
ARCHIVE = HERE / "data" / "archive"
MANIFEST = ARCHIVE / "manifest.csv"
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
    "tournament_no", "name", "type", "gender", "venue", "city", "country",
    "lat", "lon", "start_date", "end_date", "status", "points_table", "points_status",
]
TEAMS_COLUMNS = [
    "tournament_no", "team_key", "player1_id", "player2_id", "team_name", "noc",
    "entry_status", "seed", "final_place", "vis_points", "est_points", "est_status",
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
    "court", "duration_min",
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


def render_csv(rows: list[dict], columns: list[str]) -> bytes:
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
        "name": (info.get("name") or "").strip(),
        "type": _int_or_blank(info.get("type")),
        "gender": _gender(info.get("gender")),
        "venue": (venue.get("venue_name") or "").strip(),
        "city": (venue.get("city") or "").strip(),
        "country": (venue.get("country") or info.get("countryCode") or "").strip(),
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


def build_teams(number: int, teams: list[dict]) -> list[dict]:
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


def build_matches(number: int, matches: list[dict], keys: dict[int, str]) -> list[dict]:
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
            "start_time_local": "",
            "court": "" if _blank(match.get("court")) else str(match.get("court")).strip(),
            "duration_min": _positive_int(match.get("duration")),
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
        duration = _positive_int(match.get("duration") or match.get("duration_min"))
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
             hourly_payload: dict | None, venue: dict | None) -> dict[str, list[dict]]:
    venue = venue or {}
    team_rows = build_teams(number, teams)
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
    return {
        "tournament": build_tournament(info, venue),
        "teams": team_rows,
        "matches": build_matches(number, matches, keys),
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
    root = root or ARCHIVE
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
    archive_root = archive_root or ARCHIVE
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


def _load_tables(event, today: date, venues: pd.DataFrame):
    """Fetch one draw and build its tables. The second value is whether the draw is finished."""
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
    }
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
    tables = assemble(number, info, teams, matches, players, team_frame, payload, venue)
    return tables, finished_event(info["status"], teams)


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


def update_events(events, today: date, venues: pd.DataFrame | None = None, *,
                  archive_root: Path | None = None, live_root: Path | None = None) -> list[str]:
    """Freeze a stop only when both genders are finished. Otherwise refresh live copies.

    An event before 1 Dec 2026, or a type that does not count, is ignored.
    """
    venues = weather.load_venues() if venues is None else venues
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

"""Places and points for teams already out of a running counting event.

A team is out once it loses a match and has no further match, or once its pool
is complete and a later round has been drawn without that team. The place is
the number of teams who are still in, or who reached a further round, plus one.
Points are copied from a finished event with the same round names and the same
main-draw size. An unknown structure keeps the place and leaves points empty.

beach_elite_2026_v1 is the Itapema regulations table. Its status stays
"unverified", so estimates do not use it. A later commit may set "verified"
only after official VIS points for 9582 and 9583 match every place. If VIS
differs, VIS is the value that counts.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from pathlib import Path

import pandas as pd

import vis

# Beach Elite Itapema 2026 Specific Competition Regulations, "-28 DAYS", p.9.
# Not stored in the repo. Per athlete; a team's points are double.
# https://images.volleyballworld.com/image/upload/fl_attachment/fivb-prd/l6ipnb4y3zr1awkk2g17.pdf
BEACH_ELITE_2026_V1 = {
    "id": "beach_elite_2026_v1",
    "status": "unverified",
    "per_athlete": {
        1: 600, 2: 510, 3: 465, 4: 420, 5: 330,
        9: 240, 17: 195, 25: 150, 33: 128,
    },
    "place_meaning": {
        17: "round-of-24 losers",
        25: "pool 4th",
        33: "qualification-tournament losers",
    },
    # Modified pool play: round 1 is seed 1 v 4 and seed 2 v 3. Winners play for
    # 1st/2nd, losers for 3rd/4th. Pool 1st-3rd enter the 24-team playoff.
    "draw": {
        "qualification_round": "Round 1",
        "qualification_loser_place": 33,
        "pool_matches": 2,
        "pool_fourth_place": 25,
        "playoff": (
            {"round": "Round of 24", "loser_place": 17, "advance_floor": 9},
            {"round": "Round of 16", "loser_place": 9, "advance_floor": 5},
            {"round": "Quarterfinals", "loser_place": 5, "advance_floor": 4},
            {"round": "Semifinals", "open_floor": 4, "open_ceiling": 1,
             "win_floor": 2, "win_ceiling": 1, "loss_floor": 4, "loss_ceiling": 3},
            {"round": "Final 3rd Place", "open_floor": 4, "open_ceiling": 3,
             "win_place": 3, "loss_place": 4},
            {"round": "Final 1st Place", "open_floor": 2, "open_ceiling": 1,
             "win_place": 1, "loss_place": 2},
        ),
    },
    "tournaments": (9582, 9583),
    # Round names and main-draw size of Itapema 2026. Same key as structure_key.
    "rounds": (
        "Final 1st Place", "Final 3rd Place",
        "Pool A", "Pool B", "Pool C", "Pool D", "Pool E", "Pool F", "Pool G", "Pool H",
        "Quarterfinals", "Round 1", "Round of 16", "Round of 24", "Semifinals",
    ),
    "main_draw": 32,
}

FINISHED_MATCH = {12, 13, 14, 15}  # Finished, Official, Corrected, Closed
FINALS = {"Final 1st Place", "Final 3rd Place"}


def _phase(round_name: str) -> str:
    name = str(round_name or "")
    if name.startswith("Pool"):
        return "Pool"
    return name


def _match_done(match: dict) -> tuple[bool, int | None]:
    """A finished match with an unequal set score. Winner team number, if any."""
    try:
        status = int(match.get("status"))
    except (TypeError, ValueError):
        return False, None
    if status not in FINISHED_MATCH:
        return False, None
    try:
        points_a = int(match.get("matchPointsA"))
        points_b = int(match.get("matchPointsB"))
    except (TypeError, ValueError):
        return False, None
    if points_a == points_b:
        return False, None
    winner = match.get("noTeamA") if points_a > points_b else match.get("noTeamB")
    try:
        return True, int(winner)
    except (TypeError, ValueError):
        return False, None


def _phase_extent(matches: list[dict]) -> dict[str, tuple[int, int]]:
    extent: dict[str, list[int]] = {}
    for match in matches:
        phase = _phase(match.get("roundName"))
        if not phase:
            continue
        number = int(match.get("noInTournament") or 0)
        span = extent.setdefault(phase, [number, number])
        span[0] = min(span[0], number)
        span[1] = max(span[1], number)
    return {phase: (span[0], span[1]) for phase, span in extent.items()}


def _team_matches(matches: list[dict]) -> dict[int, list[dict]]:
    by_team: dict[int, list[dict]] = defaultdict(list)
    for match in matches:
        done, winner = _match_done(match)
        try:
            teams = [int(match.get("noTeamA") or 0), int(match.get("noTeamB") or 0)]
        except (TypeError, ValueError):
            continue
        phase = _phase(match.get("roundName"))
        number = int(match.get("noInTournament") or 0)
        try:
            open_match = int(match.get("status")) not in FINISHED_MATCH
        except (TypeError, ValueError):
            open_match = True
        for team in teams:
            if team <= 0:
                continue
            by_team[team].append({
                "phase": phase,
                "number": number,
                "done": done,
                "open": open_match,
                "won": (winner == team) if done else None,
            })
    return by_team


def knocked_out(matches: list[dict]) -> list[dict]:
    """Teams with a place, and teams still in (place is None).

    Each row is team, phase, won, place. `place` is None while the team can
    still play. Medal matches keep the usual 1-4. Everyone else shares a place
    with the other teams who stopped in the same phase.
    """
    if not matches:
        return []
    extent = _phase_extent(matches)
    by_team = _team_matches(matches)
    phases_with_teams = {game["phase"] for games in by_team.values() for game in games}

    def further_drawn(phase: str) -> bool:
        my_max = extent.get(phase, (0, 0))[1]
        for other in phases_with_teams:
            if other == phase:
                continue
            if extent.get(other, (0, 0))[1] > my_max:
                return True
        return False

    medals: dict[int, tuple[str, bool, int]] = {}
    eliminated: dict[int, tuple[str, bool]] = {}
    alive: list[int] = []
    for team, games in by_team.items():
        if any(game["open"] for game in games):
            alive.append(team)
            continue
        done = [game for game in games if game["done"]]
        if not done:
            continue
        last = max(done, key=lambda game: game["number"])
        phase, won = last["phase"], bool(last["won"])
        if phase == "Final 1st Place" and won:
            medals[team] = (phase, True, 1)
            continue
        if phase == "Final 1st Place" and not won:
            medals[team] = (phase, False, 2)
            continue
        if phase == "Final 3rd Place" and won:
            medals[team] = (phase, True, 3)
            continue
        if phase == "Final 3rd Place" and not won:
            medals[team] = (phase, False, 4)
            continue
        if won and not further_drawn(phase):
            alive.append(team)
            continue
        if won and phase not in FINALS:
            # Won, and a later round exists, but this team was not placed in it.
            eliminated[team] = (phase, True)
            continue
        eliminated[team] = (phase, False)

    groups: dict[str, list[int]] = defaultdict(list)
    for team, (phase, _won) in eliminated.items():
        groups[phase].append(team)
    places: dict[int, int] = {team: place for team, (_p, _w, place) in medals.items()}
    for phase, members in groups.items():
        my_max = extent.get(phase, (0, 0))[1]
        better = len(alive) + len(medals)
        for other, other_members in groups.items():
            if extent.get(other, (0, 0))[1] > my_max:
                better += len(other_members)
        place = 1 + better
        for team in members:
            places[team] = place

    rows = []
    for team, (phase, won, place) in medals.items():
        rows.append({"team": team, "phase": phase, "won": won, "place": place})
    for team, (phase, won) in eliminated.items():
        rows.append({"team": team, "phase": phase, "won": won, "place": places[team]})
    return rows


def structure_key(matches: list[dict], teams: list[dict]) -> tuple:
    """Round names plus how many teams are in the main draw."""
    rounds = tuple(sorted({
        str(match.get("roundName")) for match in matches if match.get("roundName")
    }))
    main = 0
    for team in teams:
        if team.get("isInMainDraw") in (1, True, "1"):
            main += 1
    return (rounds, main)


def _points_by_rank(teams: list[dict]) -> dict[int, int] | None:
    table: dict[int, int] = {}
    for team in teams:
        rank, points = team.get("rank"), team.get("earnedPointsTeam")
        if rank is None or points is None:
            continue
        rank, points = int(rank), int(points)
        if rank in table and table[rank] != points:
            return None
        table[rank] = points
    return table


def _phase_ranks(matches: list[dict], teams: list[dict]) -> dict[str, int] | None:
    official = {}
    for team in teams:
        if team.get("no") is None or team.get("rank") is None:
            continue
        official[int(team["no"])] = int(team["rank"])
    found: dict[str, int] = {}
    for row in knocked_out(matches):
        rank = official.get(row["team"])
        if rank is None:
            continue
        key = _phase_key(row["phase"], row["won"])
        if key in found and found[key] != rank:
            return None
        found[key] = rank
    return found


def _phase_key(phase: str, won: bool) -> str:
    if phase in FINALS:
        return f"{phase}:{'win' if won else 'loss'}"
    return phase


class Catalogue:
    """Points and phase-to-place maps learned from finished events."""

    def __init__(self):
        self._points: dict[tuple, dict[int, int] | None] = {}
        self._phases: dict[tuple, dict[str, int] | None] = {}

    def add(self, matches: list[dict], teams: list[dict]) -> None:
        key = structure_key(matches, teams)
        points = _points_by_rank(teams)
        phases = _phase_ranks(matches, teams)
        if key not in self._points:
            self._points[key] = points
            self._phases[key] = phases
            return
        if self._points[key] != points:
            self._points[key] = None
        if self._phases[key] != phases:
            self._phases[key] = None

    def points_for(self, key: tuple, place: int) -> int | None:
        table = self._points.get(key)
        if not table:
            return None
        return table.get(int(place))

    def place_for(self, key: tuple, phase: str, won: bool) -> int | None:
        phases = self._phases.get(key)
        if not phases:
            return None
        return phases.get(_phase_key(phase, won))

    def known(self, key: tuple) -> bool:
        return bool(self._points.get(key))


def beach_elite_2026_v1_key() -> tuple:
    fmt = BEACH_ELITE_2026_V1
    return (fmt["rounds"], fmt["main_draw"])


def team_points(fmt: dict = BEACH_ELITE_2026_V1) -> dict[int, int]:
    """Team points are twice the per-athlete figure."""
    return {int(place): int(points) * 2 for place, points in fmt["per_athlete"].items()}


def _payload_rows(blob) -> list[dict]:
    payload = blob.get("payload") if isinstance(blob, dict) else None
    data = payload.get("data") if isinstance(payload, dict) else None
    rows = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    return [row for row in rows if isinstance(row, dict)]


def _read_cache(path: Path) -> dict | None:
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return blob if isinstance(blob, dict) else None


def _cached_team_lists(tournament_no: int, cache_dir: Path) -> list[dict] | None:
    """Team rows already on disk. Does not call VIS. Newest file wins."""
    paths = list(cache_dir.glob(f"GetBeachTeamList-{int(tournament_no)}-*.json"))
    if not paths:
        return None
    newest = max(paths, key=lambda path: (_fetched_at(path), path.stat().st_mtime))
    blob = _read_cache(newest)
    if blob is None:
        return None
    return _payload_rows(blob)


def _fetched_at(path: Path) -> float:
    blob = _read_cache(path)
    if blob is None:
        return path.stat().st_mtime
    try:
        return float(blob.get("fetched_at") or 0)
    except (TypeError, ValueError):
        return 0.0


def _cached_tournament_status(tournament_no: int, cache_dir: Path) -> int | None:
    """Status from the newest cached tournament list that names this event."""
    found: tuple[float, int] | None = None
    for path in cache_dir.glob("GetBeachTournamentList-*.json"):
        blob = _read_cache(path)
        if blob is None:
            continue
        when = _fetched_at(path)
        for row in _payload_rows(blob):
            number = row.get("no", row.get("No"))
            status = row.get("status", row.get("Status"))
            if number in (None, "") or status in (None, ""):
                continue
            try:
                number, status = int(number), int(status)
            except (TypeError, ValueError):
                continue
            if number != int(tournament_no):
                continue
            if found is None or when >= found[0]:
                found = (when, status)
    return None if found is None else found[1]


def _flag_on(team: dict, *names: str) -> bool:
    for name in names:
        if name in team and team[name] in (1, True, "1"):
            return True
    return False


def _in_main_or_qualification(team: dict) -> bool:
    return _flag_on(team, "isInMainDraw", "IsInMainDraw") or _flag_on(
        team, "isInQualification", "IsInQualification",
    )


def _points_filled(team: dict) -> bool:
    points = team.get("earnedPointsTeam", team.get("EarnedPointsTeam"))
    return points not in (None, "")


def _team_label(team: dict) -> str:
    name = team.get("name", team.get("Name"))
    return "" if name in (None, "") else str(name)


# BeachTournamentStatus: 7 Finished, 8 PaymentPending (common on completed events).
OFFICIAL_TOURNAMENT_STATUS = (7, 8)


def _not_official_reason(tournament_no: int, status: int | None, teams: list[dict] | None) -> str | None:
    """Why this draw is not an official result yet. None when it is."""
    if teams is None:
        return f"{tournament_no}: no cached team list"
    draw = [team for team in teams if _in_main_or_qualification(team)]
    missing_points = not draw or any(not _points_filled(team) for team in draw)
    status_ok = status in OFFICIAL_TOURNAMENT_STATUS
    if status_ok and not missing_points:
        return None
    parts = []
    if missing_points:
        parts.append(f"{tournament_no}: no EarnedPointsTeam yet")
    if not status_ok:
        shown = "unknown" if status is None else str(status)
        parts.append(f"{tournament_no}: tournament status {shown}")
    return "; ".join(parts)


def _place_rows(teams: list[dict], expected: dict[int, int]) -> list[dict]:
    """One mismatch row per team whose place is in the table and whose points differ.

    A table place with no team is a mismatch too. VIS points are what count.
    """
    grouped: dict[int, list[dict]] = {place: [] for place in expected}
    for team in teams:
        if not _in_main_or_qualification(team):
            continue
        rank = team.get("rank", team.get("Rank"))
        if rank in (None, ""):
            continue
        try:
            rank = int(rank)
        except (TypeError, ValueError):
            continue
        if rank not in expected:
            continue
        points = team.get("earnedPointsTeam", team.get("EarnedPointsTeam"))
        try:
            points = int(points)
        except (TypeError, ValueError):
            points = None
        grouped[rank].append({"vis": points, "team": _team_label(team)})
    mismatches = []
    for place, want in expected.items():
        seen = grouped[place]
        if not seen:
            mismatches.append({
                "place": place,
                "expected_team": want,
                "vis": None,
                "teams": [],
            })
            continue
        for row in seen:
            if row["vis"] != want:
                mismatches.append({
                    "place": place,
                    "expected_team": want,
                    "vis": row["vis"],
                    "teams": [row["team"]],
                })
    return mismatches


def compare_beach_elite_2026_v1(cache_dir: Path | None = None) -> dict:
    """Compare the regulations table with cached VIS EarnedPointsTeam.

    Not official until both Itapema draws are tournament status 7 or 8 and
    every main-draw and qualification team has EarnedPointsTeam. Until then
    the result is unverified and estimates do not use the table.

    When both draws are official, every place in the table is compared.
    A difference is a mismatch: the format stays unused and VIS counts.
    Agreement does not change the recorded status. That stays "unverified"
    until a later commit sets it to "verified".
    """
    fmt = BEACH_ELITE_2026_V1
    expected = team_points(fmt)
    cache_dir = cache_dir or vis.CACHE_DIR
    gaps = []
    loaded = []
    for tournament_no in fmt["tournaments"]:
        teams = _cached_team_lists(tournament_no, cache_dir)
        status = _cached_tournament_status(tournament_no, cache_dir)
        reason = _not_official_reason(tournament_no, status, teams)
        if reason:
            gaps.append(reason)
        loaded.append((tournament_no, teams or []))
    if gaps:
        return {
            "status": "unverified",
            "usable": False,
            "skip_reason": "; ".join(gaps),
            "mismatches": [],
            "message": "",
        }
    mismatches = []
    for tournament_no, teams in loaded:
        for row in _place_rows(teams, expected):
            row = {**row, "tournament_no": tournament_no}
            mismatches.append(row)
    if mismatches:
        message = (
            f"VIS EarnedPointsTeam differs from {fmt['id']}; VIS counts. "
            + "; ".join(
                f"place {row['place']}: expected team {row['expected_team']}, "
                f"VIS {row['vis'] if row['vis'] is not None else 'none'}, "
                f"{', '.join(row['teams']) or 'no team'} "
                f"(tournament {row['tournament_no']})"
                for row in mismatches
            )
        )
        return {
            "status": "mismatch",
            "usable": False,
            "skip_reason": "",
            "mismatches": mismatches,
            "message": message,
        }
    usable = fmt["status"] == "verified"
    return {
        "status": "agrees",
        "usable": usable,
        "skip_reason": "",
        "mismatches": [],
        "message": "",
    }


def regulation_points(key: tuple, place: int, *, cache_dir: Path | None = None) -> int | None:
    """Points from beach_elite_2026_v1 once its recorded status is verified.

    The status string is not changed here. While it says "unverified", or when
    cached VIS points disagree, the result is None.
    """
    if key != beach_elite_2026_v1_key():
        return None
    if BEACH_ELITE_2026_V1["status"] != "verified":
        return None
    if not compare_beach_elite_2026_v1(cache_dir)["usable"]:
        return None
    return team_points().get(int(place))


def learn_catalogue(events: pd.DataFrame, today: date) -> Catalogue:
    """Read finished counting events and remember their points tables.

    Running events are skipped. Each event is one VIS match list and one team
    list, in order, and both sit in the normal cache.
    """
    import ranking

    catalogue = Catalogue()
    if events is None or events.empty:
        return catalogue
    ruleset = ranking.rules.la28_rules()
    for event in events.itertuples(index=False):
        if int(event.type) not in ruleset.counting_types:
            continue
        end = ranking._as_date(event.end)
        if end > today:
            continue
        teams = vis.read_or_skip(
            f"catalogue {event.no}", vis.team_results, int(event.no), finished=end < today,
        )
        if teams is None or not ranking.event_is_finished(getattr(event, "status", None), teams):
            continue
        matches = vis.read_or_skip(
            f"catalogue matches {event.no}", vis.match_list, int(event.no), finished=True,
        )
        if matches:
            catalogue.add(matches, teams)
    return catalogue


def detect_format(matches: list[dict], teams: list[dict]) -> dict | None:
    """The format definition for this draw, or None when the structure is unknown."""
    if structure_key(matches, teams) == beach_elite_2026_v1_key():
        return BEACH_ELITE_2026_V1
    rounds = {str(match.get("roundName")) for match in matches if match.get("roundName")}
    pools = {f"Pool {letter}" for letter in "ABCDEFGH"}
    if pools <= rounds:
        return BEACH_ELITE_2026_V1
    return None


def _sides(match: dict) -> tuple[int, int]:
    try:
        a = int(match.get("noTeamA") or 0)
        b = int(match.get("noTeamB") or 0)
    except (TypeError, ValueError):
        return 0, 0
    return a, b


def _positive_sides(match: dict) -> tuple[int, ...]:
    return tuple(side for side in _sides(match) if side > 0)


def _on(team: dict, *names: str) -> bool:
    for name in names:
        if team.get(name) in (1, True, "1"):
            return True
    return False


def _playoff_places(team: int, matches: list[dict], playoff: tuple) -> tuple[int, int] | None:
    """Floor and ceiling once a team has a playoff match. None if it has not."""
    found: list[tuple[dict, dict]] = []
    for spec in playoff:
        for match in matches:
            if str(match.get("roundName") or "") != spec["round"]:
                continue
            if team not in _positive_sides(match):
                continue
            found.append((spec, match))
    if not found:
        return None
    spec, match = found[-1]
    done, winner = _match_done(match)
    if "win_place" in spec:
        if not done:
            return int(spec["open_floor"]), int(spec["open_ceiling"])
        place = int(spec["win_place"] if winner == team else spec["loss_place"])
        return place, place
    if "win_floor" in spec:
        if not done:
            return int(spec["open_floor"]), int(spec["open_ceiling"])
        if winner == team:
            return int(spec["win_floor"]), int(spec["win_ceiling"])
        return int(spec["loss_floor"]), int(spec["loss_ceiling"])
    if not done:
        return int(spec["loser_place"]), 1
    if winner == team:
        return int(spec["advance_floor"]), 1
    place = int(spec["loser_place"])
    return place, place


def _pool_places(team: int, matches: list[dict], draw: dict) -> tuple[int, int] | None:
    """Floor and ceiling from modified pool play. None if the team is not in a pool."""
    mine = []
    for match in matches:
        if not str(match.get("roundName") or "").startswith("Pool "):
            continue
        if team not in _positive_sides(match):
            continue
        mine.append(match)
    if not mine:
        return None
    wins = 0
    played = 0
    open_left = 0
    for match in mine:
        done, winner = _match_done(match)
        if done:
            played += 1
            if winner == team:
                wins += 1
        else:
            open_left += 1
    target = int(draw["pool_matches"])
    if played + open_left < target:
        open_left += target - played - open_left
    fourth = int(draw["pool_fourth_place"])
    if wins == 0 and open_left == 0:
        return fourth, fourth
    if wins == 0:
        # Losing the matches still left finishes the team 4th in the pool.
        return fourth, 1
    # One win is enough to avoid 4th. Losing the rest, then the first playoff match,
    # is the worst finish still open.
    return int(draw["playoff"][0]["loser_place"]), 1


def live_places(matches: list[dict], teams: list[dict], fmt: dict | None = None) -> dict[int, dict]:
    """Worst and best place still open for each team in a known format.

    An unknown structure returns nothing: the caller keeps the place for teams
    already out and leaves the range empty. A qualification loser who is also
    in the main draw (a lucky loser) is scored from the main draw.
    """
    if fmt is None:
        fmt = detect_format(matches, teams)
    draw = None if not fmt else fmt.get("draw")
    if not draw:
        return {}
    main_ids = set()
    for team in teams:
        number = team.get("no")
        if number is None:
            continue
        if _on(team, "isInMainDraw", "IsInMainDraw"):
            main_ids.add(int(number))
    for match in matches:
        name = str(match.get("roundName") or "")
        if name.startswith("Pool ") or any(name == spec["round"] for spec in draw["playoff"]):
            main_ids.update(_positive_sides(match))

    places: dict[int, tuple[int, int]] = {}
    qual_round = draw["qualification_round"]
    qual_loser = int(draw["qualification_loser_place"])
    for match in matches:
        if str(match.get("roundName") or "") != qual_round:
            continue
        sides = _positive_sides(match)
        done, winner = _match_done(match)
        for team in sides:
            if team in main_ids:
                continue
            if not done:
                places[team] = (qual_loser, 1)
            elif winner == team:
                places[team] = (int(draw["pool_fourth_place"]), 1)
            else:
                places[team] = (qual_loser, qual_loser)

    for team in main_ids:
        pool = _pool_places(team, matches, draw)
        playoff = _playoff_places(team, matches, draw["playoff"])
        if pool is not None and pool[0] == pool[1] == int(draw["pool_fourth_place"]):
            places[team] = pool
        elif playoff is not None:
            places[team] = playoff
        elif pool is not None:
            places[team] = pool
        else:
            # In the main draw, with no match yet. Losing every pool match is 4th.
            places[team] = (int(draw["pool_fourth_place"]), 1)

    for team in teams:
        number = team.get("no")
        if number is None:
            continue
        number = int(number)
        if number in places or number in main_ids:
            continue
        if _on(team, "isInQualification", "IsInQualification"):
            places[number] = (qual_loser, 1)

    return {
        team: {"floor_place": floor, "ceiling_place": ceiling, "finished": floor == ceiling}
        for team, (floor, ceiling) in places.items()
    }


def _range_points(fmt: dict | None, place: int | None) -> int | None:
    """Team points for a place. Blank unless that format's table is verified."""
    if fmt is None or place is None or fmt.get("status") != "verified":
        return None
    return team_points(fmt).get(int(place))


ESTIMATE_COLUMNS = [
    "as_of", "date", "tournament", "tournament_no", "gender", "team_key", "team_name", "noc",
    "rank", "points", "floor_place", "ceiling_place", "floor_points", "ceiling_points",
    "points_status", "player1", "player2",
]


def write_estimates(rows: list[dict], path: Path, *, as_of: date | None = None) -> None:
    """Write the estimates table. Missing points stay blank, never zero."""
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    if as_of is not None:
        frame["as_of"] = as_of.isoformat()
    elif frame.empty or "date" not in frame.columns:
        frame["as_of"] = None
    else:
        frame["as_of"] = frame["date"].map(lambda value: value.isoformat() if hasattr(value, "isoformat") else value)
    for column in ESTIMATE_COLUMNS:
        if column not in frame.columns:
            frame[column] = None
    frame = frame.reindex(columns=ESTIMATE_COLUMNS)
    frame.to_csv(path, index=False)


def estimates_for_event(event, matches: list[dict], teams: list[dict],
                        catalogue: Catalogue, today: date) -> list[dict]:
    """One row per team in a running event.

    Teams already out keep a place. A known format also fills floor_place and
    ceiling_place for every team. Points for that range stay blank while the
    format table is unverified, and are never stored as zero.
    """
    import ranking

    key = structure_key(matches, teams)
    fmt = detect_format(matches, teams)
    outlook = live_places(matches, teams, fmt)
    by_no = {}
    for team in teams:
        if team.get("no") is None:
            continue
        by_no[int(team["no"])] = team
    eliminated = {row["team"]: row for row in knocked_out(matches)}
    team_ids = set(by_no) | set(eliminated) | set(outlook)
    rows = []
    for team_no in sorted(team_ids):
        team = by_no.get(team_no, {})
        out = eliminated.get(team_no)
        span = outlook.get(team_no)
        if out is None and span is None:
            continue
        p1 = team.get("noPlayer1")
        p2 = team.get("noPlayer2")
        if p1 is None or p2 is None:
            continue
        if span is not None and span["finished"]:
            place = span["floor_place"]
        elif out is not None:
            learned = catalogue.place_for(key, out["phase"], out["won"])
            place = learned if learned is not None else out["place"]
        else:
            place = None
        points = None
        if place is not None:
            points = catalogue.points_for(key, place)
            if points is None:
                points = regulation_points(key, place)
        floor = None if span is None else span["floor_place"]
        ceiling = None if span is None else span["ceiling_place"]
        if fmt is None:
            floor = ceiling = None
        floor_points = _range_points(fmt, floor)
        ceiling_points = _range_points(fmt, ceiling)
        row = ranking.result_row(
            on=today,
            tournament=getattr(event, "name", "") or "",
            tournament_no=int(getattr(event, "no")),
            gender=getattr(event, "gender"),
            event_type=int(getattr(event, "type")),
            name=team.get("name") or "",
            noc=team.get("federationCode") or "",
            rank=place,
            points=0,
            player_a=p1,
            player_b=p2,
        )
        row["points"] = None if points is None else int(points)
        row["estimated"] = points is not None
        row["points_pending"] = place is not None and points is None
        row["floor_place"] = floor
        row["ceiling_place"] = ceiling
        row["floor_points"] = floor_points
        row["ceiling_points"] = ceiling_points
        if fmt is None:
            row["points_status"] = None
        elif fmt.get("status") == "verified":
            row["points_status"] = "verified"
        else:
            row["points_status"] = "unverified"
        rows.append(row)
    return rows


# Finished (7), PaymentPending (8), Paid (9): over, but points may not be posted yet.
AWAITING_POINTS_STATUSES = (7, 8, 9)


def running_estimates(events: pd.DataFrame, today: date, catalogue: Catalogue) -> list[dict]:
    """Estimates for counting events that are running or awaiting official points.

    VIS can mark a draw Finished (status 7, or 8/9) a day or more before it
    posts rank and EarnedPointsTeam. Until every main-draw team has both, the
    event is estimated from its matches as if it were still running, so the
    table does not drop it. Once the official points are complete they replace
    the estimate (fetch_results takes over and merge_results drops this).
    """
    import ranking

    if events is None or events.empty:
        return []
    ruleset = ranking.rules.la28_rules()
    rows = []
    for event in events.itertuples(index=False):
        if int(event.type) not in ruleset.counting_types:
            continue
        try:
            status = int(getattr(event, "status", None))
        except (TypeError, ValueError):
            continue
        end = ranking._as_date(event.end)
        if end < ruleset.window_start or end >= ruleset.cutoff:
            continue
        if status == vis.TOURNAMENT_RUNNING:
            # A running event past its end date is left to the official result.
            if end < today:
                continue
        elif status not in AWAITING_POINTS_STATUSES or end > today:
            continue
        teams = vis.read_or_skip(
            f"estimates {event.no}", vis.team_results, int(event.no), finished=False,
        )
        if teams is None or vis.main_draw_complete({"data": teams}):
            continue
        if status == vis.TOURNAMENT_RUNNING and ranking.event_is_finished(status, teams):
            continue
        matches = vis.read_or_skip(
            f"estimates matches {event.no}", vis.match_list, int(event.no), finished=False,
        )
        if matches is None:
            continue
        rows.extend(estimates_for_event(event, matches, teams, catalogue, today))
    return rows


def merge_results(official: pd.DataFrame, estimated: list[dict]) -> pd.DataFrame:
    """Official rank and points replace estimates for the same tournament."""
    import ranking

    if not estimated:
        return official
    frame = pd.DataFrame(estimated)
    if official is not None and not official.empty and "tournament_no" in official.columns:
        done = set(int(n) for n in official["tournament_no"])
        frame = frame[~frame["tournament_no"].astype(int).isin(done)]
    usable = frame[frame["points"].notna()].copy()
    if usable.empty:
        return official if official is not None else ranking.empty_results()
    usable["points"] = usable["points"].astype(int)
    if official is None or official.empty:
        return usable.reset_index(drop=True)
    return pd.concat([official, usable], ignore_index=True)

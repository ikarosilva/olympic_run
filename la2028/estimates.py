"""Places and points for teams already out of a running counting event.

A team is out once it loses a match and has no further match, or once its pool
is complete and a later round has been drawn without that team. The place is
the number of teams who are still in, or who reached a further round, plus one.
Points are copied from a finished event with the same round names and the same
main-draw size. An unknown structure keeps the place and leaves points empty.
Nothing here invents a points table.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

import pandas as pd

import vis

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
        teams = vis.team_results(int(event.no), finished=end < today)
        if not ranking.event_is_finished(getattr(event, "status", None), teams):
            continue
        matches = vis.match_list(int(event.no), finished=True)
        if matches:
            catalogue.add(matches, teams)
    return catalogue


def estimates_for_event(event, matches: list[dict], teams: list[dict],
                        catalogue: Catalogue, today: date) -> list[dict]:
    """One row per team already out. `points` is None when no table matches."""
    import ranking

    key = structure_key(matches, teams)
    by_no = {}
    for team in teams:
        if team.get("no") is None:
            continue
        by_no[int(team["no"])] = team
    rows = []
    for out in knocked_out(matches):
        learned = catalogue.place_for(key, out["phase"], out["won"])
        place = learned if learned is not None else out["place"]
        points = catalogue.points_for(key, place)
        team = by_no.get(out["team"], {})
        p1 = team.get("noPlayer1")
        p2 = team.get("noPlayer2")
        if p1 is None or p2 is None:
            continue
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
        row["points_pending"] = points is None
        rows.append(row)
    return rows


def running_estimates(events: pd.DataFrame, today: date, catalogue: Catalogue) -> list[dict]:
    """Estimates for counting events that are still running."""
    import ranking

    if events is None or events.empty:
        return []
    ruleset = ranking.rules.la28_rules()
    rows = []
    for event in events.itertuples(index=False):
        if int(event.type) not in ruleset.counting_types:
            continue
        try:
            running = int(getattr(event, "status", None)) == vis.TOURNAMENT_RUNNING
        except (TypeError, ValueError):
            running = False
        if not running:
            continue
        end = ranking._as_date(event.end)
        # A past end date is left to the official result. The cut-off is exclusive.
        if end < ruleset.window_start or end >= ruleset.cutoff or end < today:
            continue
        teams = vis.team_results(int(event.no), finished=False)
        if ranking.event_is_finished(getattr(event, "status", None), teams):
            continue
        matches = vis.match_list(int(event.no), finished=False)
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

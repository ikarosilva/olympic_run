"""Match statistics from VIS GetBeachStatisticList.

ItemType 30 is a player in one match. ItemType 11 team rows are empty (the
feed puts zeros in them), so a team total is the sum of its two players.
An empty string is a missing value, not a zero. A failed request is not written.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

import vis

HERE = Path(__file__).parent
STATS_DIR = HERE / "data" / "stats"

COUNT_FIELDS = [
    "spikeTotal", "spikePoint", "spikeFault", "spikeContinue",
    "blockTotal", "blockPoint", "blockFault", "blockContinue",
    "serveTotal", "servePoint", "serveFault", "serveContinue",
    "receptionTotal", "receptionFault", "receptionContinue",
    "digTotal", "digExcellent", "digFault", "digContinue",
    "setTotal", "setFault", "setContinue",
    "pointTotal", "attemptTotal", "faultTotal",
    "nbRallies", "nbMatches", "nbSets",
]
# Scouted action counts. nbRallies is not a usable rally count, and nbMatches /
# nbSets are match size, not a sign that the match was scouted.
SCOUT_FIELDS = [name for name in COUNT_FIELDS if not name.startswith("nb")]

# total field, then the parts that should add up to it. Checked only when every
# part is present. Dig has no "point" field; DigExcellent is the positive one.
IDENTITIES = (
    ("spikeTotal", ("spikePoint", "spikeFault", "spikeContinue")),
    ("blockTotal", ("blockPoint", "blockFault", "blockContinue")),
    ("serveTotal", ("servePoint", "serveFault", "serveContinue")),
    ("digTotal", ("digExcellent", "digFault", "digContinue")),
    ("pointTotal", ("spikePoint", "blockPoint", "servePoint")),
)


def _missing(value) -> bool:
    if value is None or value == "":
        return True
    try:
        return bool(pd.isna(value))
    except TypeError:
        return False


def _number(value):
    if _missing(value):
        return None
    return int(value)


def _player_team(teams: list[dict]) -> dict[int, dict]:
    found = {}
    for team in teams:
        try:
            number = int(team.get("no"))
        except (TypeError, ValueError):
            continue
        for key in ("noPlayer1", "noPlayer2"):
            try:
                player = int(team.get(key))
            except (TypeError, ValueError):
                continue
            if player > 0:
                found[player] = team
    return found


def player_table(stat_rows: list[dict], teams: list[dict]) -> pd.DataFrame:
    """Player-match rows. ItemType 11 is ignored. Blanks stay missing."""
    by_player = _player_team(teams)
    rows = []
    for raw in stat_rows:
        if raw.get("itemType") not in (30, "30"):
            continue
        try:
            player = int(raw.get("noItem"))
            match = int(raw.get("noMatch"))
            tournament = int(raw.get("noTournament"))
        except (TypeError, ValueError):
            continue
        team = by_player.get(player, {})
        try:
            team_no = int(team["no"]) if team else None
        except (TypeError, ValueError, KeyError):
            team_no = None
        rec = {
            "tournament_no": tournament,
            "match_no": match,
            "team_no": team_no,
            "player_id": player,
        }
        for field in COUNT_FIELDS:
            rec[field] = _number(raw.get(field))
        rows.append(rec)
    columns = ["tournament_no", "match_no", "team_no", "player_id", "stats_available", *COUNT_FIELDS]
    frame = pd.DataFrame(rows, columns=[c for c in columns if c != "stats_available"])
    return mark_unscouted(frame)


def mark_unscouted(players: pd.DataFrame) -> pd.DataFrame:
    """All-zero scout rows mean the match was not scouted. Store those as missing.

    A single non-zero counting field keeps the match, including real zeros in
    the other fields.
    """
    if players is None or players.empty:
        out = players.copy() if players is not None else pd.DataFrame()
        if "stats_available" not in getattr(out, "columns", []):
            out["stats_available"] = pd.Series(dtype=bool)
        return out
    out = players.copy()
    out["stats_available"] = True
    for match_no, grp in out.groupby("match_no"):
        values = grp[SCOUT_FIELDS]
        if (values.fillna(0) != 0).any().any():
            continue
        out.loc[grp.index, "stats_available"] = False
        for field in SCOUT_FIELDS:
            out.loc[grp.index, field] = pd.NA
    return out


def team_table(players: pd.DataFrame) -> pd.DataFrame:
    """Sum of the two players on a team in a match. A missing part stays missing."""
    columns = ["tournament_no", "match_no", "team_no", "player1", "player2",
               "stats_available", *COUNT_FIELDS]
    if players is None or players.empty:
        return pd.DataFrame(columns=columns)
    rows = []
    grouped = players.dropna(subset=["team_no"]).groupby(["tournament_no", "match_no", "team_no"])
    for (tournament, match, team_no), grp in grouped:
        ids = sorted(int(v) for v in grp["player_id"])
        rec = {
            "tournament_no": int(tournament),
            "match_no": int(match),
            "team_no": int(team_no),
            "player1": ids[0] if ids else None,
            "player2": ids[1] if len(ids) > 1 else None,
        }
        available = True
        if "stats_available" in grp.columns:
            available = bool(grp["stats_available"].fillna(False).all()) and bool(grp["stats_available"].iloc[0])
        rec["stats_available"] = available
        both = len(grp) == 2 and available
        for field in COUNT_FIELDS:
            if not both or grp[field].isna().any():
                rec[field] = None
            else:
                rec[field] = int(grp[field].sum())
        rows.append(rec)
    return pd.DataFrame(rows, columns=columns)


def identity_failures(players: pd.DataFrame) -> list[dict]:
    """Rows where a published total does not equal its parts."""
    failures = []
    if players is None or players.empty:
        return failures
    for row in players.to_dict("records"):
        for total, parts in IDENTITIES:
            values = [row.get(total), *[row.get(part) for part in parts]]
            if row.get("stats_available") is False or any(_missing(value) for value in values):
                continue
            if int(values[0]) != sum(int(value) for value in values[1:]):
                failures.append({
                    "tournament_no": row.get("tournament_no"),
                    "match_no": row.get("match_no"),
                    "player_id": row.get("player_id"),
                    "check": total,
                    "total": int(values[0]),
                    "parts": int(sum(int(value) for value in values[1:])),
                })
    return failures


def coverage(matches: list[dict], players: pd.DataFrame) -> dict:
    """Matches whose scout rows are real. All-zero rows count as missing."""
    ids = set()
    for match in matches:
        try:
            ids.add(int(match.get("no")))
        except (TypeError, ValueError):
            continue
    with_stats = set()
    if players is not None and not players.empty:
        usable = players
        if "stats_available" in players.columns:
            usable = players[players["stats_available"].fillna(False).astype(bool)]
        with_stats = set(int(v) for v in usable["match_no"])
    return {"matches": len(ids), "with_stats": len(ids & with_stats)}


def stats_skipped(event_type) -> bool:
    """Futures (VIS type 53) are not scouted. Do not fetch or store them."""
    try:
        return int(event_type) == vis.TYPE_FUTURES
    except (TypeError, ValueError):
        return False


def save_tournament(tournament_no: int, *, finished: bool, root: Path | None = None,
                    event_type: int | None = None) -> dict:
    """Fetch one tournament and write the two CSVs. Raises if VIS returns nothing usable.

    Does not write a file of zeros when the request fails. Futures are skipped
    and nothing is written for them.
    """
    root = root or STATS_DIR
    if stats_skipped(event_type):
        return {
            "tournament_no": int(tournament_no),
            "skipped": "futures",
            "players": 0,
            "coverage": {"matches": 0, "with_stats": 0},
            "failures": [],
        }
    stat_rows = vis.statistics(int(tournament_no), finished=finished)
    if not any(row.get("itemType") in (30, "30") for row in stat_rows):
        raise RuntimeError(f"no player statistics for tournament {tournament_no}")
    matches = vis.match_list(int(tournament_no), finished=finished)
    teams = vis.team_results(int(tournament_no), finished=finished)
    players = player_table(stat_rows, teams)
    teams_out = team_table(players)
    points = {}
    for team in teams:
        try:
            number = int(team.get("no"))
        except (TypeError, ValueError):
            continue
        raw = team.get("earnedPointsTeam")
        points[number] = None if raw in (None, "") else int(raw)
    teams_out["event_points"] = teams_out["team_no"].map(points) if not teams_out.empty else None
    dest = root / str(int(tournament_no))
    dest.mkdir(parents=True, exist_ok=True)
    players.to_csv(dest / "match_player_stats.csv", index=False)
    teams_out.to_csv(dest / "match_team_stats.csv", index=False)
    return {
        "tournament_no": int(tournament_no),
        "players": len(players),
        "coverage": coverage(matches, players),
        "failures": identity_failures(players),
    }

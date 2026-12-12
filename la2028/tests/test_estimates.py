"""Knockout places and estimated points. No network."""
import json
from datetime import date

import pandas as pd
import pytest

import estimates
import ranking


def _match(number, round_name, team_a, team_b, sets_a, sets_b, status=15):
    return {
        "noInTournament": number,
        "roundName": round_name,
        "noTeamA": team_a,
        "noTeamB": team_b,
        "matchPointsA": sets_a,
        "matchPointsB": sets_b,
        "status": status,
    }


def _team(number, p1, p2, name, *, main=1, rank=None, points=None):
    return {
        "no": number,
        "noPlayer1": p1,
        "noPlayer2": p2,
        "name": name,
        "federationCode": "BRA",
        "isInMainDraw": main,
        "rank": rank,
        "earnedPointsTeam": points,
    }


def _hamburg_matches():
    """28-team shape. Winners of each round are the teams who play on."""
    rows = []
    # Round 1 (1-8). Losers 1-8. Winners are the quarterfinalists and medalists.
    winners = [31, 32, 33, 34, 21, 22, 23, 24]
    for i, winner in enumerate(winners):
        rows.append(_match(i + 1, "Round 1", winner, 1 + i, 2, 0))
    # Round 2 (9-12). Losers 9-12, winners are the round-of-12 losers (they play on).
    for i in range(4):
        rows.append(_match(9 + i, "Round 2", 17 + i, 9 + i, 2, 0))
    # Pools, ending at match 24. Losers 13-16, winners are the quarterfinal losers.
    for i in range(3):
        rows.append(_match(13 + i, "Pool A", 21 + i, 13 + i, 2, 0))
    rows.append(_match(24, "Pool D", 24, 16, 2, 0))
    # Round of 12 (25-28). Medalists beat 17-20.
    for i in range(4):
        rows.append(_match(25 + i, "Round of 12", 31 + i, 17 + i, 2, 0))
    # Quarterfinals (29-32).
    rows.append(_match(29, "Quarterfinals", 31, 21, 2, 0))
    rows.append(_match(30, "Quarterfinals", 32, 22, 2, 0))
    rows.append(_match(31, "Quarterfinals", 33, 23, 2, 0))
    rows.append(_match(32, "Quarterfinals", 34, 24, 2, 0))
    rows.append(_match(33, "Semifinals", 31, 32, 2, 0))
    rows.append(_match(34, "Semifinals", 33, 34, 2, 0))
    rows.append(_match(35, "Final 3rd Place", 32, 34, 2, 0))
    rows.append(_match(36, "Final 1st Place", 31, 33, 2, 1))
    return rows


def _main_teams():
    teams = []
    for number in range(1, 35):
        teams.append(_team(number, number * 2, number * 2 + 1, f"T{number}", main=1 if number > 8 else 0))
    return teams


def test_knockout_loss_with_no_further_match_is_out():
    matches = [_match(1, "Round 1", 10, 11, 2, 0)]
    out = {row["team"]: row for row in estimates.knocked_out(matches)}
    assert out[11]["place"] == 2
    assert 10 not in out  # winner, and no later round has been drawn


def test_an_open_classification_match_keeps_the_loser_in():
    matches = [
        _match(1, "Semifinals", 1, 2, 2, 0),
        _match(2, "Final 3rd Place", 2, 4, 0, 0, status=1),
    ]
    out = {row["team"]: row for row in estimates.knocked_out(matches)}
    assert 2 not in out


def test_pool_winner_left_out_of_a_drawn_next_round_is_eliminated():
    matches = [
        _match(1, "Pool A", 1, 2, 2, 0),
        _match(2, "Pool A", 1, 3, 2, 0),
        _match(10, "Quarterfinals", 1, 9, 0, 0, status=1),
    ]
    out = {row["team"]: row for row in estimates.knocked_out(matches)}
    assert 2 in out and 3 in out
    assert 1 not in out


def test_finished_bracket_places_match_the_shared_ranks():
    places = {row["team"]: row["place"] for row in estimates.knocked_out(_hamburg_matches())}
    assert places[31] == 1
    assert places[33] == 2
    assert places[32] == 3
    assert places[34] == 4
    assert {places[n] for n in range(21, 25)} == {5}
    assert {places[n] for n in range(17, 21)} == {9}
    assert {places[n] for n in range(13, 17)} == {13}
    assert {places[n] for n in range(9, 13)} == {17}
    assert {places[n] for n in range(1, 9)} == {21}


def test_same_structure_copies_the_points_table():
    matches = _hamburg_matches()
    teams = _main_teams()
    # Official ranks and the 28-team points, for the teams that are out.
    points = {1: 1200, 2: 1100, 3: 1000, 4: 900, 5: 760, 9: 600, 13: 460, 17: 400, 21: 340}
    places = {row["team"]: row["place"] for row in estimates.knocked_out(matches)}
    for team in teams:
        place = places.get(team["no"])
        if place is None:
            continue
        team["rank"] = place
        team["earnedPointsTeam"] = points[place]
    catalogue = estimates.Catalogue()
    catalogue.add(matches, teams)

    # A second event with the same rounds and main-draw size, only Round 1 done.
    live = [_match(i + 1, "Round 1", 201 + i, 301 + i, 2, 0) for i in range(8)]
    # Same round names as the template, otherwise the structure would not match.
    for row in matches:
        if row["roundName"] == "Round 1":
            continue
        copy = dict(row)
        copy["noTeamA"] = 0
        copy["noTeamB"] = 0
        copy["status"] = 1
        copy["matchPointsA"] = 0
        copy["matchPointsB"] = 0
        live.append(copy)
    live_teams = [_team(301 + i, 5000 + i, 6000 + i, f"Out{i}", main=0) for i in range(8)]
    live_teams += [_team(201 + i, 7000 + i, 8000 + i, f"In{i}", main=1) for i in range(8)]
    # Pad the main draw to the template size (teams numbered above 8 in _main_teams).
    while sum(t["isInMainDraw"] == 1 for t in live_teams) < sum(t["isInMainDraw"] == 1 for t in teams):
        n = 900 + len(live_teams)
        live_teams.append(_team(n, n * 2, n * 2 + 1, f"Pad{n}", main=1))

    event = pd.Series({
        "no": 999, "name": "Live", "gender": "M", "type": 51,
    })
    rows = estimates.estimates_for_event(event, live, live_teams, catalogue, date(2026, 12, 11))
    losers = [row for row in rows if row["team_name"].startswith("Out")]
    assert len(losers) == 8
    assert {row["rank"] for row in losers} == {21}
    assert {row["points"] for row in losers} == {340}
    assert all(row["estimated"] is True for row in losers)


def test_unknown_structure_records_the_place_only():
    matches = [
        _match(i + 1, "Round 1", 10 + i, 30 + i, 2, 0) for i in range(8)
    ]
    matches += [
        _match(33 + i, "Round of 24", 10 + i, 50 + i, 2, 0) for i in range(8)
    ]
    # 16 teams still in the round of 16.
    matches += [
        _match(41 + i, "Round of 16", 10 + i, 70 + i, 0, 0, status=1) for i in range(8)
    ]
    teams = []
    for i in range(8):
        teams.append(_team(30 + i, 100 + i, 200 + i, f"Qual{i}", main=0))
        teams.append(_team(50 + i, 300 + i, 400 + i, f"R24{i}", main=1))
        teams.append(_team(10 + i, 500 + i, 600 + i, f"AliveA{i}", main=1))
        teams.append(_team(70 + i, 700 + i, 800 + i, f"AliveB{i}", main=1))
    catalogue = estimates.Catalogue()
    event = pd.Series({"no": 7, "name": "New", "gender": "W", "type": 51})
    rows = estimates.estimates_for_event(event, matches, teams, catalogue, date(2026, 12, 11))
    by_name = {row["team_name"]: row for row in rows}
    assert by_name["R240"]["rank"] == 17
    assert by_name["R240"]["points"] is None
    assert by_name["R240"]["points_pending"] is True
    assert by_name["Qual0"]["rank"] == 25
    assert by_name["Qual0"]["points"] is None


def _cache_teams(tmp_path, tournament, rows):
    path = tmp_path / f"GetBeachTeamList-{tournament}-test.json"
    path.write_text(json.dumps({"payload": {"data": rows}}), encoding="utf-8")


def _cache_status(tmp_path, status_by_no):
    rows = [{"no": number, "status": status} for number, status in status_by_no.items()]
    path = tmp_path / "GetBeachTournamentList-test.json"
    path.write_text(json.dumps({"fetched_at": 1, "payload": {"data": rows}}), encoding="utf-8")


def _official_rows(points_override=None, extra=()):
    points = dict(estimates.team_points())
    if points_override:
        points.update(points_override)
    rows = []
    for place, team_points in points.items():
        qualification = place == 33
        rows.append({
            "name": f"Pair {place}",
            "rank": place,
            "earnedPointsTeam": team_points,
            "isInMainDraw": 0 if qualification else 1,
            "isInQualification": 1 if qualification else 0,
        })
    rows.append({
        "name": "Reserve", "rank": None, "earnedPointsTeam": None,
        "isInMainDraw": 0, "isInQualification": 0,
    })
    rows.extend(extra)
    return rows


def test_beach_elite_2026_v1_team_points_are_double_the_athlete_figures():
    fmt = estimates.BEACH_ELITE_2026_V1
    assert fmt["id"] == "beach_elite_2026_v1"
    assert fmt["status"] == "unverified"
    assert fmt["place_meaning"][17] == "round-of-24 losers"
    assert fmt["place_meaning"][25] == "pool 4th"
    assert fmt["place_meaning"][33] == "qualification-tournament losers"
    points = estimates.team_points()
    assert points[1] == 1200
    assert points[2] == 1020
    assert points[3] == 930
    assert points[4] == 840
    assert points[5] == 660
    assert points[9] == 480
    assert points[17] == 390
    assert points[25] == 300
    assert points[33] == 256


def test_unverified_format_is_not_used_for_estimates(tmp_path):
    report = estimates.compare_beach_elite_2026_v1(tmp_path)
    assert report["status"] == "unverified"
    assert report["usable"] is False
    assert "9582: no cached team list" in report["skip_reason"]
    assert "9583: no cached team list" in report["skip_reason"]
    assert estimates.regulation_points(
        estimates.beach_elite_2026_v1_key(), 17, cache_dir=tmp_path,
    ) is None


def test_missing_points_or_a_running_status_is_not_official(tmp_path):
    rows = _official_rows()
    rows.append({
        "name": "Qual extra", "rank": 33, "earnedPointsTeam": None,
        "isInMainDraw": 0, "isInQualification": 1,
    })
    for tournament in (9582, 9583):
        _cache_teams(tmp_path, tournament, rows)
    _cache_status(tmp_path, {9582: 7, 9583: 6})
    report = estimates.compare_beach_elite_2026_v1(tmp_path)
    assert report["status"] == "unverified"
    assert report["usable"] is False
    assert "9582: no EarnedPointsTeam yet" in report["skip_reason"]
    assert "9583: no EarnedPointsTeam yet" in report["skip_reason"]
    assert "9583: tournament status 6" in report["skip_reason"]


def test_agreement_does_not_flip_the_recorded_status(tmp_path, monkeypatch):
    for tournament in (9582, 9583):
        _cache_teams(tmp_path, tournament, _official_rows())
    _cache_status(tmp_path, {9582: 7, 9583: 8})
    report = estimates.compare_beach_elite_2026_v1(tmp_path)
    assert report["status"] == "agrees"
    assert report["usable"] is False
    assert estimates.BEACH_ELITE_2026_V1["status"] == "unverified"
    assert estimates.regulation_points(
        estimates.beach_elite_2026_v1_key(), 17, cache_dir=tmp_path,
    ) is None
    monkeypatch.setitem(estimates.BEACH_ELITE_2026_V1, "status", "verified")
    assert estimates.regulation_points(
        estimates.beach_elite_2026_v1_key(), 1, cache_dir=tmp_path,
    ) == 1200


def test_a_vis_mismatch_keeps_the_regulations_table_unused(tmp_path, monkeypatch):
    rows = _official_rows({17: 400})
    for tournament in (9582, 9583):
        _cache_teams(tmp_path, tournament, rows)
    _cache_status(tmp_path, {9582: 7, 9583: 7})
    report = estimates.compare_beach_elite_2026_v1(tmp_path)
    assert report["status"] == "mismatch"
    assert report["usable"] is False
    assert "place 17: expected team 390, VIS 400, Pair 17 (tournament 9582)" in report["message"]
    assert "place 17: expected team 390, VIS 400, Pair 17 (tournament 9583)" in report["message"]
    assert "VIS counts" in report["message"]
    monkeypatch.setitem(estimates.BEACH_ELITE_2026_V1, "status", "verified")
    assert estimates.regulation_points(
        estimates.beach_elite_2026_v1_key(), 17, cache_dir=tmp_path,
    ) is None


def test_cached_itapema_points_match_the_table_or_stay_unused():
    """Official VIS rows, once cached, are the points that count."""
    report = estimates.compare_beach_elite_2026_v1()
    if report["status"] == "unverified":
        pytest.skip(report["skip_reason"])
    if report["status"] != "agrees":
        pytest.fail(report["message"])


def test_official_results_replace_estimates():
    official = pd.DataFrame([ranking.result_row(
        on=date(2026, 12, 13), tournament="Live", tournament_no=999, gender="M",
        event_type=51, name="Official", noc="BRA", rank=5, points=760,
        player_a=1, player_b=2,
    )])
    estimated = [ranking.result_row(
        on=date(2026, 12, 11), tournament="Live", tournament_no=999, gender="M",
        event_type=51, name="Guess", noc="BRA", rank=21, points=340,
        player_a=3, player_b=4,
    )]
    estimated[0]["estimated"] = True
    estimated[0]["points_pending"] = False
    merged = estimates.merge_results(official, estimated)
    assert list(merged["team_name"]) == ["Official"]
    assert "estimated" not in merged.columns or not bool(merged["estimated"].fillna(False).any())

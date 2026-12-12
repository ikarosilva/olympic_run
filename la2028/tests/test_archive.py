"""The archive is written once. A later run must not rewrite a frozen file."""
import sqlite3
from datetime import date
from types import SimpleNamespace

import pandas as pd

import archive


def _event():
    info = {
        "no": 7, "name": "Test Elite", "type": 51, "gender": "W", "status": 8,
        "start": "2026-12-10", "end": "2026-12-13", "countryCode": "BR",
    }
    teams = [
        {"no": 10, "noPlayer1": 2, "noPlayer2": 1, "name": "B/A", "federationCode": "BRA",
         "rank": 1, "earnedPointsTeam": 0, "isInMainDraw": 1},
        {"no": 11, "noPlayer1": 4, "noPlayer2": 3, "name": "D/C", "federationCode": "USA",
         "rank": None, "earnedPointsTeam": None, "isInMainDraw": 0},
    ]
    matches = [{
        "no": 100, "noTeamA": 10, "noTeamB": 11, "roundName": "Final", "roundPhase": 4,
        "status": 15, "matchPointsA": 2, "matchPointsB": 0, "utcDate": "2026-12-13",
        "utcTime": "18:00:00", "court": "1", "duration": 70,
    }]
    players = pd.DataFrame([{
        "tournament_no": 7, "match_no": 100, "team_no": 10, "player_id": 1,
        "stats_available": True, "spikeTotal": 3, "spikePoint": "",
    }])
    team_stats = pd.DataFrame([{
        "tournament_no": 7, "match_no": 100, "team_no": 10, "player1": 1, "player2": 2,
        "stats_available": True, "spikeTotal": 3,
    }])
    hourly = {"hourly": {
        "time": ["2026-12-13T18:00", "2026-12-13T19:00"],
        "temperature_2m": [28.0, 26.0],
        "relative_humidity_2m": [60, 62],
        "wind_speed_10m": [3.0, 4.0],
        "shortwave_radiation": [100.0, 0.0],
        "direct_radiation": [40.0, 0.0],
        "surface_pressure": [1010.0, 1010.0],
        "wet_bulb_temperature_2m": [22.0, 21.0],
    }}
    venue = {"venue_name": "Arena", "city": "Itapema", "country": "BR",
             "latitude": -27.14, "longitude": -48.59}
    return info, teams, matches, players, team_stats, hourly, venue


def test_a_missing_point_stays_blank_and_a_zero_vis_point_is_not_stored():
    info, teams, matches, players, team_stats, hourly, venue = _event()
    tables = archive.assemble(7, info, teams, matches, players, team_stats, hourly, venue)
    stored = {row["team_key"]: row for row in tables["teams"]}
    assert stored["1-2"]["vis_points"] == ""
    assert stored["1-2"]["final_place"] == 1
    assert stored["1-2"]["entry_status"] == "main_draw"
    assert stored["3-4"]["entry_status"] == "reserve"
    assert stored["1-2"]["player1_id"] == 1
    text = archive.render_csv(tables["match_player_stats"], archive.COLUMNS["match_player_stats"]).decode()
    assert ",," in text or text.split("\n")[1].split(",")[archive.COLUMNS["match_player_stats"].index("spikePoint")] == ""


def test_freeze_is_append_only_and_hashes_match(tmp_path):
    info, teams, matches, players, team_stats, hourly, venue = _event()
    tables = archive.assemble(7, info, teams, matches, players, team_stats, hourly, venue)
    assert archive.freeze(7, tables, date(2026, 12, 12), root=tmp_path) == "wrote"
    assert archive.freeze(7, tables, date(2026, 12, 13), root=tmp_path) == "frozen"
    first = (tmp_path / "7" / "tournament.csv").read_bytes()
    assert archive.differences(7, tables, tmp_path) == []
    assert archive.verify(tmp_path) == []
    changed = dict(tables)
    changed["teams"] = [dict(tables["teams"][0], team_name="Other")] + tables["teams"][1:]
    assert "teams.csv" in archive.differences(7, changed, tmp_path)
    assert (tmp_path / "7" / "tournament.csv").read_bytes() == first
    weather = (tmp_path / "7" / "match_weather.csv").read_text(encoding="utf-8")
    assert "temperature_c_mean" in weather.split("\n")[0]
    assert "27.0" in weather


def test_the_committed_archive_matches_its_manifest():
    assert archive.verify() == []


def test_sqlite_indexes_the_team_and_the_match(tmp_path):
    info, teams, matches, players, team_stats, hourly, venue = _event()
    tables = archive.assemble(7, info, teams, matches, players, team_stats, hourly, venue)
    archive.freeze(7, tables, date(2026, 12, 12), root=tmp_path / "archive")
    archive.write_live(8, tables, tmp_path / "live")
    path = archive.build_sqlite(tmp_path / "olympic_run.sqlite",
                                archive_root=tmp_path / "archive", live_root=tmp_path / "live")
    connection = sqlite3.connect(path)
    names = {row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='index'"
    )}
    assert "idx_matches_tournament_no" in names
    assert "idx_matches_match_no" in names
    assert "idx_teams_team_key" in names
    count = connection.execute("SELECT COUNT(*) FROM teams").fetchone()[0]
    assert count == 4
    connection.close()


def _draw(number, gender, start, status, name="Beach Elite Itapema"):
    return SimpleNamespace(
        no=number, name=name, type=51, gender=gender, status=status,
        start=start, end=date(2026, 12, 13), country="BR",
    )


def test_an_event_before_1_dec_2026_is_never_archived(tmp_path, monkeypatch):
    called = []

    def load(event, today, venues):
        called.append(event.no)
        return {name: [] for name in archive.TABLES}, True

    monkeypatch.setattr(archive, "_load_tables", load)
    early = _draw(7575, "M", date(2026, 11, 30), 7, name="BPT Elite16 Hamburg")
    partner = _draw(7576, "W", date(2026, 11, 30), 7, name="BPT Elite16 Hamburg")
    lines = archive.update_events(
        [early, partner], date(2026, 12, 14), venues=pd.DataFrame(),
        archive_root=tmp_path / "archive", live_root=tmp_path / "live",
    )
    assert called == []
    assert lines == []
    assert not (tmp_path / "archive").exists()


def test_both_genders_of_one_event_are_archived_together(tmp_path, monkeypatch):
    def load(event, today, venues):
        return {name: [] for name in archive.TABLES}, int(event.status) in (7, 8, 9)

    monkeypatch.setattr(archive, "_load_tables", load)
    start = date(2026, 12, 10)
    men = _draw(9582, "M", start, 7)
    women = _draw(9583, "W", start, 6)
    root = tmp_path / "archive"
    live = tmp_path / "live"
    archive.update_events(
        [men, women], date(2026, 12, 14), venues=pd.DataFrame(),
        archive_root=root, live_root=live,
    )
    assert not (root / "9582" / "tournament.csv").exists()
    assert (live / "9582" / "tournament.csv").is_file()
    assert (live / "9583" / "tournament.csv").is_file()
    women.status = 7
    archive.update_events(
        [men, women], date(2026, 12, 14), venues=pd.DataFrame(),
        archive_root=root, live_root=live,
    )
    assert (root / "9582" / "tournament.csv").is_file()
    assert (root / "9583" / "tournament.csv").is_file()


def test_entry_status_is_set_for_every_row():
    teams = [
        {"no": 1, "noPlayer1": 1, "noPlayer2": 2, "name": "Main", "federationCode": "BRA",
         "isInMainDraw": 1, "isInQualification": 1, "rank": 1, "status": 0},
        {"no": 2, "noPlayer1": 3, "noPlayer2": 4, "name": "Qual", "federationCode": "USA",
         "isInMainDraw": 0, "isInQualification": 1, "rank": 17, "status": 0},
        {"no": 3, "noPlayer1": 5, "noPlayer2": 6, "name": "Reserve", "federationCode": "SUI",
         "isInReserve": 1, "rank": 5, "status": 0},
        {"no": 4, "noPlayer1": 7, "noPlayer2": 8, "name": "Out", "federationCode": "GER",
         "isInMainDraw": 1, "rank": 9, "status": 2},
    ]
    rows = archive.build_teams(9582, teams)
    by_name = {row["team_name"]: row for row in rows}
    assert [row["entry_status"] for row in rows]
    assert all(row["entry_status"] in {"main_draw", "qualification", "reserve", "withdrawn"} for row in rows)
    assert by_name["Main"]["entry_status"] == "main_draw"
    assert by_name["Main"]["final_place"] == 1
    assert by_name["Qual"]["entry_status"] == "qualification"
    assert by_name["Qual"]["final_place"] == 17
    assert by_name["Reserve"]["entry_status"] == "reserve"
    assert by_name["Reserve"]["final_place"] == ""
    assert by_name["Out"]["entry_status"] == "withdrawn"
    assert by_name["Out"]["final_place"] == ""

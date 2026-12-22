"""The archive is written once. A later run must not rewrite a frozen file."""
import csv
import sqlite3
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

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
        "utcTime": "18:00:00", "court": "1",
        "pointsTeamASet1": 21, "pointsTeamBSet1": 15, "pointsTeamASet2": 21, "pointsTeamBSet2": 17,
        "durationSet1": 2100, "durationSet2": 2100,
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


def test_final_requires_a_finished_status_and_points_on_every_main_draw_team():
    ready = {"isInMainDraw": 1, "earnedPointsTeam": 200}
    missing = {"isInMainDraw": 1, "earnedPointsTeam": None}
    assert archive.event_is_final(6, [ready]) is False
    assert archive.event_is_final(7, [ready, missing]) is False
    assert archive.event_is_final(8, [ready, {"isInMainDraw": 0, "earnedPointsTeam": None}]) is True


def _stored(number: int, points, name: str = "A/B") -> dict:
    tables = {key: [] for key in archive.TABLES}
    tables["tournament"] = [{
        "tournament_no": number, "name": "Elite", "type": 51, "gender": "W", "status": 8,
        "start_date": "2026-12-10", "end_date": "2026-12-13",
    }]
    tables["teams"] = [{
        "tournament_no": number, "team_key": "1-2", "player1_id": 1, "player2_id": 2,
        "team_name": name, "noc": "BRA", "entry_status": "main_draw", "seed": "",
        "final_place": 1, "vis_points": points, "est_points": "", "est_status": "",
    }]
    return tables


def _snapshot(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


def test_freeze_writes_the_files_and_the_manifest_hashes(tmp_path):
    event = _draw(51, "W", date(2026, 12, 10), 8, name="Elite")
    tables = _stored(51, 100, name="Ana/Bia")

    def load(item, today, venues):
        return tables, True

    result = archive.sync_archive(
        [event], date(2026, 12, 12), root=tmp_path, venues=pd.DataFrame(), load=load,
    )
    assert result.actions[0]["kind"] == "freeze"
    for name in archive.TABLES:
        assert (tmp_path / "51" / f"{name}.csv").is_file()
    rows = list(csv.DictReader((tmp_path / "manifest.csv").open(encoding="utf-8")))
    assert len(rows) == 1
    for name in archive.TABLES:
        payload = (tmp_path / "51" / f"{name}.csv").read_bytes()
        assert rows[0][f"{name}_sha256"] == archive.sha256_bytes(payload)
    assert archive.verify(tmp_path) == []


def test_a_second_run_with_the_same_vis_data_writes_nothing(tmp_path):
    event = _draw(51, "W", date(2026, 12, 10), 8, name="Elite")
    tables = _stored(51, 100)

    def load(item, today, venues):
        return tables, True

    kwargs = {"root": tmp_path, "venues": pd.DataFrame(), "load": load}
    archive.sync_archive([event], date(2026, 12, 12), **kwargs)
    before = _snapshot(tmp_path)
    result = archive.sync_archive([event], date(2026, 12, 13), **kwargs)
    assert result.actions == []
    assert "unchanged" in result.summary
    assert _snapshot(tmp_path) == before
    assert not (tmp_path / "51" / "revisions").exists()


def test_changed_points_are_a_revision_and_the_original_stays(tmp_path):
    event = _draw(51, "W", date(2026, 12, 10), 8, name="Elite")
    state = {"points": 100}

    def load(item, today, venues):
        return _stored(51, state["points"], name="Ana/Bia"), True

    kwargs = {"root": tmp_path, "venues": pd.DataFrame(), "load": load}
    archive.sync_archive([event], date(2026, 12, 12), **kwargs)
    original = (tmp_path / "51" / "teams.csv").read_bytes()
    state["points"] = 80
    result = archive.sync_archive([event], date(2026, 12, 20), **kwargs)
    assert (tmp_path / "51" / "teams.csv").read_bytes() == original
    revision = tmp_path / "51" / "revisions" / "2026-12-20"
    assert (revision / "teams.csv").is_file()
    assert (revision / "manifest.csv").is_file()
    text = (revision / "teams.csv").read_text(encoding="utf-8")
    assert "80" in text
    assert "Ana/Bia" in result.summary
    assert "100" in result.summary and "80" in result.summary
    assert "teams.csv" in result.summary
    path = archive.build_sqlite(tmp_path / "olympic_run.sqlite",
                                archive_root=tmp_path, live_root=tmp_path / "live")
    connection = sqlite3.connect(path)
    stored = connection.execute("SELECT vis_points FROM teams").fetchone()[0]
    assert stored == 100
    connection.close()


def test_the_path_guard_rejects_escape_wrong_type_and_large_files(tmp_path):
    archive.guard_staged(["la2028/data/archive/README.md"], root=None)
    with pytest.raises(ValueError):
        archive.guard_staged(["la2028/output/race_women.png"])
    with pytest.raises(ValueError):
        archive.guard_staged(["la2028/data/archive/51/notes.txt"])
    big = tmp_path / "la2028" / "data" / "archive" / "big.csv"
    big.parent.mkdir(parents=True)
    big.write_bytes(b"x" * (archive.MAX_ARCHIVE_BYTES + 1))
    with pytest.raises(ValueError):
        archive.guard_staged(["la2028/data/archive/big.csv"], root=tmp_path)


def test_a_birth_date_column_is_refused():
    with pytest.raises(ValueError):
        archive.render_csv([{"birth_date": "2000-01-01"}], ["team_key", "birth_date"])


def test_only_counted_events_from_1_dec_2026_are_frozen(tmp_path):
    called = []

    def load(item, today, venues):
        called.append(item.no)
        return _stored(item.no, 10), True

    futures = SimpleNamespace(
        no=53, name="Futures", type=53, gender="W", status=8,
        start=date(2026, 12, 2), end=date(2026, 12, 5), country="BR",
    )
    early = _draw(11, "W", date(2026, 11, 30), 8, name="November Elite")
    elite = _draw(51, "W", date(2026, 12, 10), 8, name="Elite")
    archive.sync_archive(
        [futures, early, elite], date(2026, 12, 14),
        root=tmp_path, venues=pd.DataFrame(), load=load,
    )
    assert called == [51]
    assert (tmp_path / "51" / "tournament.csv").is_file()
    assert not (tmp_path / "53").exists()
    assert not (tmp_path / "11").exists()


def test_the_workflow_lets_only_the_freeze_job_write():
    import re
    text = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "update.yml").read_text(
        encoding="utf-8",
    )
    assert "pull_request" not in text
    head, _, jobs = text.partition("\njobs:")
    assert "contents: read" in head
    assert "contents: write" not in head
    blocks = re.split(r"\n  (?=[A-Za-z0-9_-]+:)", jobs)
    freeze = [block for block in blocks if block.startswith("freeze:")]
    assert len(freeze) == 1
    assert "contents: write" in freeze[0]
    assert "pages:" not in freeze[0]
    assert "id-token:" not in freeze[0]
    for block in blocks:
        if block.startswith("freeze:"):
            continue
        assert "contents: write" not in block
    for line in text.splitlines():
        if "uses:" not in line:
            continue
        token = line.split("uses:", 1)[1].strip().split()[0]
        assert re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}", token)
    checkouts = list(re.finditer(r"uses: actions/checkout@[0-9a-f]{40}", text))
    assert checkouts
    for match in checkouts:
        body = []
        for line in text[match.end():].splitlines()[1:]:
            if line.strip().startswith("- name:"):
                break
            body.append(line)
        block = "\n".join(body)
        assert "persist-credentials: false" in block
        assert "persist-credentials: true" not in block


def test_every_match_carries_the_tournament_city_and_country():
    matches = [
        {"no": 2, "noTeamA": 10, "noTeamB": 11, "matchPointsA": 2, "matchPointsB": 0},
        {"no": 1, "noTeamA": 11, "noTeamB": 10, "matchPointsA": 1, "matchPointsB": 2},
    ]
    keys = {10: "1-2", 11: "3-4"}
    rows = archive.build_matches(9583, matches, keys, {"city": "Itapema", "country": "BRA"})
    assert [row["match_no"] for row in rows] == [1, 2]
    assert all(row["city"] == "Itapema" and row["country"] == "BRA" for row in rows)
    assert {"city", "country"} <= set(archive.MATCH_COLUMNS)
    blank = archive.build_matches(9583, matches, keys)
    assert all(row["city"] == "" and row["country"] == "" for row in blank)


def test_set_scores_durations_and_home_flags():
    matches = [{
        "no": 1, "noTeamA": 10, "noTeamB": 11, "matchPointsA": 2, "matchPointsB": 1,
        "pointsTeamASet1": 21, "pointsTeamBSet1": 18, "pointsTeamASet2": 19,
        "pointsTeamBSet2": 21, "pointsTeamASet3": 15, "pointsTeamBSet3": 12,
        "durationSet1": 803, "durationSet2": 866, "durationSet3": None,
    }, {
        "no": 2, "noTeamA": 11, "noTeamB": 12, "matchPointsA": 2, "matchPointsB": 0,
        "pointsTeamASet1": 21, "pointsTeamBSet1": 15, "pointsTeamASet2": 21,
        "pointsTeamBSet2": 11, "pointsTeamASet3": "", "pointsTeamBSet3": "",
    }]
    keys = {10: "1-2", 11: "3-4", 12: "5-6"}
    nocs = {"1-2": "BRA", "3-4": "USA", "5-6": ""}
    place = {"city": "Itapema", "country": "BR", "federation_code": "BRA"}
    first, second = archive.build_matches(9583, matches, keys, place, nocs)
    assert (first["set1_a"], first["set1_b"], first["set3_a"], first["set3_b"]) == (21, 18, 15, 12)
    assert (first["set1_duration_s"], first["set3_duration_s"]) == (803, "")
    assert first["home_a"] is True and first["home_b"] is False
    assert second["set3_a"] == "" and second["set3_b"] == ""
    assert second["home_a"] is False and second["home_b"] == ""
    no_host = archive.build_matches(9583, matches, keys, {"city": "X"}, nocs)
    assert all(row["home_a"] == "" and row["home_b"] == "" for row in no_host)


def test_height_and_age_are_derived_and_birth_dates_are_not_stored():
    assert archive.height_cm(1760000) == 176
    assert archive.height_cm("") == "" and archive.height_cm(None) == ""
    assert archive.height_cm(5000000) == ""
    start = date(2026, 12, 10)
    assert archive.age_on("2000-11-01", start) == 26
    assert archive.age_on("2000-12-11", start) == 25
    assert archive.age_on("", start) == "" and archive.age_on("2000-11-01", None) == ""
    teams = [{"no": 1, "noPlayer1": 1, "noPlayer2": 2, "name": "A/B", "federationCode": "BRA",
              "isInMainDraw": 1, "rank": 9, "earnedPointsTeam": 480}]
    entries = [{"noPlayer1": 2, "noPlayer2": 1, "positionInEntry": 13, "entryPoints": 2180}]
    profiles = {1: {"height": 1760000, "birthdate": "2000-11-01"},
                2: {"height": "", "birthdate": "1995-01-01"}}
    (row,) = archive.build_teams(9583, teams, entries, profiles, start)
    assert (row["entry_position"], row["entry_points"]) == (13, 2180)
    assert row["player1_height_cm"] == 176 and row["player2_height_cm"] == ""
    assert row["team_height_cm"] == ""
    assert (row["player1_age"], row["player2_age"], row["team_age"]) == (26, 31, 28.5)
    assert not any("birth" in column for column in archive.TEAMS_COLUMNS)
    assert not any("1995" in str(value) or "2000-11" in str(value) for value in row.values())


def test_match_duration_is_the_sum_of_played_sets_and_local_time_is_kept():
    two_sets = {
        "no": 1, "noTeamA": 10, "noTeamB": 11, "matchPointsA": 2, "matchPointsB": 0,
        "pointsTeamASet1": 21, "pointsTeamBSet1": 17, "pointsTeamASet2": 23, "pointsTeamBSet2": 21,
        "pointsTeamASet3": 0, "pointsTeamBSet3": 0,
        "durationSet1": 1126, "durationSet2": 1280, "durationSet3": None,
        "localDate": "2026-12-13", "localTime": "18:00:00",
        "utcDate": "2026-12-13", "utcTime": "21:00:00",
    }
    missing = dict(two_sets, no=2, durationSet2=None, localTime="")
    keys = {10: "1-2", 11: "3-4"}
    first, second = archive.build_matches(9583, [two_sets, missing], keys)
    assert first["duration_min"] == 40  # 2406 s
    assert first["start_time_local"] == "2026-12-13T18:00:00"
    # A played set without a duration leaves the match blank, never a partial sum.
    assert second["duration_min"] == "" and second["start_time_local"] == ""
    assert archive.match_minutes({"set1_a": 21, "set1_b": 19, "set1_duration_s": 600}) == 10


def test_blank_venue_cells_from_the_venues_csv_do_not_crash():
    """Dubai's row has no venue name; pandas reads the empty cell as NaN."""
    venue = {"venue_name": float("nan"), "city": "Dubai", "country": "AE",
             "latitude": float("nan"), "longitude": float("nan")}
    info = {"no": 9584, "name": "Beach World Series Dubai", "type": 3, "gender": "M",
            "countryCode": float("nan"), "federationCode": "UAE"}
    (row,) = archive.build_tournament(info, venue)
    assert row["venue"] == "" and row["city"] == "Dubai" and row["country"] == "AE"
    assert row["lat"] == "" and row["federation_code"] == "UAE"

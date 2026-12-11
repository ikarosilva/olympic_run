"""Player and team match stats. No network."""
import pandas as pd

import stats


def _player(player, match, **fields):
    row = {
        "noItem": player, "itemType": 30, "noMatch": match, "noTournament": 1,
    }
    row.update(fields)
    return row


def _teams():
    return [{
        "no": 10, "noPlayer1": 1, "noPlayer2": 2, "name": "A/B",
    }]


def test_blank_stat_is_missing_not_zero():
    rows = [_player(1, 7, spikeTotal="", spikePoint=1, spikeFault="", spikeContinue=0)]
    frame = stats.player_table(rows, _teams())
    assert pd.isna(frame.loc[0, "spikeTotal"])
    assert int(frame.loc[0, "spikePoint"]) == 1


def test_team_total_is_the_sum_of_both_players_and_ignores_item_type_11():
    rows = [
        _player(1, 7, spikePoint=2, spikeFault=1, spikeTotal=3, spikeContinue=0, pointTotal=2),
        _player(2, 7, spikePoint=4, spikeFault=0, spikeTotal=4, spikeContinue=0, pointTotal=4),
        {"noItem": 10, "itemType": 11, "noMatch": 7, "noTournament": 1, "spikePoint": 0, "pointTotal": 0},
    ]
    players = stats.player_table(rows, _teams())
    assert len(players) == 2
    teams = stats.team_table(players)
    assert int(teams.loc[0, "spikePoint"]) == 6
    assert int(teams.loc[0, "pointTotal"]) == 6
    assert list(teams.loc[0, ["player1", "player2"]]) == [1, 2]


def test_team_total_stays_missing_when_one_player_is_blank():
    rows = [
        _player(1, 7, spikePoint=2),
        _player(2, 7, spikePoint=""),
    ]
    teams = stats.team_table(stats.player_table(rows, _teams()))
    assert pd.isna(teams.loc[0, "spikePoint"])


def test_identity_check_flags_a_bad_total():
    rows = [_player(
        1, 7, spikeTotal=9, spikePoint=1, spikeFault=1, spikeContinue=1,
        blockTotal=0, blockPoint=0, blockFault=0, blockContinue=0,
        serveTotal=1, servePoint=1, serveFault=0, serveContinue=0,
        digTotal=1, digExcellent=1, digFault=0, digContinue=0,
        pointTotal=2, 
    )]
    failures = stats.identity_failures(stats.player_table(rows, _teams()))
    checks = {row["check"] for row in failures}
    assert "spikeTotal" in checks
    assert "pointTotal" not in checks


def _zero_row(player, match):
    fields = {name: 0 for name in stats.SCOUT_FIELDS}
    return _player(player, match, **fields)


def test_all_zero_match_is_stored_as_missing():
    rows = [_zero_row(1, 7), _zero_row(2, 7)]
    frame = stats.player_table(rows, _teams())
    assert bool(frame["stats_available"].iloc[0]) is False
    assert pd.isna(frame["spikeTotal"].iloc[0])
    assert pd.isna(frame["pointTotal"].iloc[0])


def test_a_non_zero_field_keeps_the_match():
    blank = _zero_row(1, 7)
    blank["spikePoint"] = 1
    blank["spikeTotal"] = 1
    other = _zero_row(2, 7)
    frame = stats.player_table([blank, other], _teams())
    assert bool(frame["stats_available"].all()) is True
    assert int(frame.loc[frame["player_id"] == 1, "spikePoint"].iloc[0]) == 1
    assert int(frame.loc[frame["player_id"] == 2, "blockTotal"].iloc[0]) == 0


def test_futures_are_not_fetched(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise AssertionError("Futures stats must not be requested")
    monkeypatch.setattr(stats.vis, "statistics", fail)
    report = stats.save_tournament(8940, finished=True, root=tmp_path, event_type=53)
    assert report["skipped"] == "futures"
    assert list(tmp_path.iterdir()) == []


def test_coverage_counts_matches_that_have_a_player_row():
    matches = [{"no": 1}, {"no": 2}, {"no": 3}]
    players = stats.player_table([
        _player(1, 1, spikePoint=1),
        _player(2, 1, spikePoint=1),
    ], _teams())
    found = stats.coverage(matches, players)
    assert found == {"matches": 3, "with_stats": 1}

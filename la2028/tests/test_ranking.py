"""Ranking rules, with hand-made results. No network."""
import logging
from datetime import date, timedelta

import pandas as pd

import ranking
import rules
import vis

AS_OF = date(2027, 6, 1)
START = date(2026, 11, 1)


def _row(p1, p2, name, noc, points, *, day=0, gender="W", event_type=51, tournament="T"):
    return ranking.result_row(
        on=START + timedelta(days=day), tournament=tournament, tournament_no=1000 + day,
        gender=gender, event_type=event_type, name=name, noc=noc, rank=1, points=points,
        player_a=p1, player_b=p2,
    )


def _events(p1, p2, name, noc, points, *, gender="W"):
    return [_row(p1, p2, name, noc, pts, day=i, gender=gender) for i, pts in enumerate(points)]


def _table(rows, **kwargs):
    return ranking.standings(pd.DataFrame(rows), AS_OF, **kwargs)


def _status(rows, quotas=(), **kwargs):
    mode = kwargs.get("min_events_mode", "auto")
    table = _table(rows, **kwargs)
    gender = rows[0]["gender"]
    proj = ranking.project(table, list(quotas), gender=gender, as_of=AS_OF, min_events_mode=mode)
    return proj, {row["team_key"]: row["status"] for row in proj.table.to_dict("records")}


def test_team_key_ignores_player_order():
    assert ranking.team_key(20, 5) == ranking.team_key(5, 20) == "5-20"
    table = _table([
        _row(20, 5, "A/B", "BRA", 100, day=0),
        _row(5, 20, "B/A", "BRA", 40, day=1),
    ], min_events=1)
    assert len(table) == 1
    assert table.iloc[0]["team_key"] == "5-20"
    assert table.iloc[0]["points"] == 140
    assert table.iloc[0]["player1"] == 5 and table.iloc[0]["player2"] == 20


def test_playing_now_is_the_main_draw_of_a_running_event(monkeypatch):
    def fake(no, finished=False):
        assert finished is False
        return [
            {"name": "A/B", "noPlayer1": 2, "noPlayer2": 1, "federationCode": "bra",
             "isInMainDraw": 1, "rank": None, "earnedPointsTeam": None},
            {"name": "C/D", "noPlayer1": 3, "noPlayer2": 4, "federationCode": "usa",
             "isInMainDraw": 0, "rank": None, "earnedPointsTeam": None},
        ]

    monkeypatch.setattr(vis, "team_results", fake)
    monkeypatch.setattr(vis, "player_name_list", lambda number: [])
    cal = pd.DataFrame([{
        "no": 9583, "name": "Beach Elite Itapema", "type": 51, "gender": "W",
        "start": date(2026, 12, 10), "end": date(2026, 12, 13), "status": vis.TOURNAMENT_RUNNING,
    }])
    rows = ranking.playing_now(date(2026, 12, 11), cal)
    assert [row["team_key"] for row in rows] == ["1-2"]
    assert rows[0]["noc"] == "BRA"
    assert rows[0]["player1"] == 1 and rows[0]["player2"] == 2
    finished = cal.copy()
    finished["status"] = vis.TOURNAMENT_FINISHED
    assert ranking.playing_now(date(2026, 12, 11), finished) == []


def test_unfinished_main_draw_is_left_out_of_the_ranking(monkeypatch):
    def fake(no, finished=False):
        return [
            {"name": "A", "rank": 1, "earnedPointsTeam": 100,
             "noPlayer1": 1, "noPlayer2": 2, "federationCode": "BRA", "isInMainDraw": 1},
            {"name": "B", "rank": None, "earnedPointsTeam": None,
             "noPlayer1": 3, "noPlayer2": 4, "federationCode": "USA", "isInMainDraw": 1},
        ]

    monkeypatch.setattr(vis, "team_results", fake)
    cal = pd.DataFrame([{
        "no": 9, "name": "Beach Elite", "type": 51, "gender": "W",
        "end": date(2026, 12, 1), "status": vis.TOURNAMENT_RUNNING,
    }])
    assert ranking.fetch_results(date(2026, 12, 2), cal).empty


def test_finished_when_status_is_7_or_the_main_draw_is_complete():
    complete = [
        {"isInMainDraw": 1, "rank": 1, "earnedPointsTeam": 100},
        {"isInMainDraw": 0, "rank": None, "earnedPointsTeam": None},
    ]
    partial = [
        {"isInMainDraw": 1, "rank": 1, "earnedPointsTeam": 100},
        {"isInMainDraw": 1, "rank": None, "earnedPointsTeam": None},
    ]
    assert ranking.event_is_finished(vis.TOURNAMENT_FINISHED, partial)
    assert ranking.event_is_finished(8, complete)  # live data uses 8 for completed events
    assert ranking.event_is_finished(vis.TOURNAMENT_RUNNING, complete)
    assert not ranking.event_is_finished(vis.TOURNAMENT_RUNNING, partial)
    assert not ranking.event_is_finished(None, [])


def test_one_unreadable_event_stays_missing(monkeypatch, capsys):
    import requests

    def fake(no, finished=False):
        if int(no) == 1:
            raise requests.ConnectionError("down")
        return [{"name": "A/B", "rank": 1, "earnedPointsTeam": 50,
                 "noPlayer1": 1, "noPlayer2": 2, "federationCode": "BRA", "isInMainDraw": 1}]

    monkeypatch.setattr(vis, "team_results", fake)
    cal = pd.DataFrame([
        {"no": 1, "name": "Gone", "type": 51, "gender": "W",
         "end": date(2026, 12, 1), "status": 7},
        {"no": 2, "name": "Kept", "type": 51, "gender": "W",
         "end": date(2026, 12, 2), "status": 7},
    ])
    frame = ranking.fetch_results(date(2026, 12, 3), cal)
    assert list(frame["tournament"]) == ["Kept"]
    assert "results W 1" in capsys.readouterr().out


def test_fetch_results_sorts_player_ids(monkeypatch):
    def fake(no, finished=False):
        assert no == 77 and finished is True
        return [{"name": "B/A", "rank": 1, "earnedPointsTeam": 10,
                 "noPlayer1": 20, "noPlayer2": 5, "federationCode": "bra"}]

    monkeypatch.setattr(vis, "team_results", fake)
    cal = pd.DataFrame([{"no": 77, "name": "Beach Elite Test", "type": 51,
                         "gender": "W", "end": date(2026, 12, 1)}])
    df = ranking.fetch_results(date(2026, 12, 2), cal)
    assert df.iloc[0]["team_key"] == "5-20"
    assert df.iloc[0]["noc"] == "BRA"
    assert list(df.iloc[0][["player1", "player2"]]) == [5, 20]


def test_best_n_drops_the_worst_result():
    table = _table(_events(1, 2, "A", "BRA", list(range(1, 14))), best_n=12, min_events=1)
    assert table.iloc[0]["n_events"] == 13
    assert table.iloc[0]["n_counted"] == 12
    assert table.iloc[0]["points"] == sum(range(2, 14))


def test_paris_continental_result_is_any_type_7_event():
    assert ranking.is_continental_tour_final(7, "CEV European Championships - Vienna")
    assert ranking.is_continental_tour_final(7, "NORCECA CONTINENTAL TOUR")
    assert ranking.is_continental_tour_final(7, "2023 Asian Senior")
    assert not ranking.is_continental_tour_final(12, "NORCECA CONTINENTAL TOUR")
    assert not ranking.is_continental_tour_final(11, "Beach Volley Nations Cup Pool A")
    assert not ranking.is_continental_tour_final(8, "CEV Queen&King of the Court European Final")
    assert not ranking.is_continental_tour_final(7, "Something cancelled")


def test_only_the_best_continental_final_counts():
    # Paris rule: several Continental Tour Finals, only the best one is kept.
    rows = [
        _row(1, 2, "A", "BRA", 300, day=0, event_type=51),
        ranking.result_row(
            on=START + timedelta(days=1), tournament="CSVP Finals", tournament_no=1,
            gender="W", event_type=7, name="A", noc="BRA", rank=1, points=400,
            player_a=1, player_b=2, best_one=True,
        ),
        ranking.result_row(
            on=START + timedelta(days=2), tournament="Norceca Final", tournament_no=2,
            gender="W", event_type=7, name="A", noc="BRA", rank=1, points=180,
            player_a=1, player_b=2, best_one=True,
        ),
    ]
    rs = rules.RuleSet(
        name="t", window_start=START, cutoff=date(2028, 2, 29),
        counting_types=(51,), best_n=12, min_events=1, continental_finals=True,
    )
    table = _table(rows, ruleset=rs, min_events=1)
    assert table.iloc[0]["points"] == 700  # 300 + best final 400, not 180
    assert table.iloc[0]["n_events"] == 2


def test_paris_window_does_not_use_the_la28_dates():
    row = _row(1, 2, "A", "BRA", 100)
    assert ranking.standings(pd.DataFrame([row]), AS_OF, ruleset=rules.PARIS).empty


def test_world_series_follows_the_setting(monkeypatch):
    row = _row(1, 2, "A", "BRA", 100, event_type=vis.TYPE_WORLD_SERIES)
    monkeypatch.setattr(rules, "COUNT_WORLD_SERIES", True)
    counted = ranking.standings(pd.DataFrame([row]), AS_OF, min_events=1)
    assert counted.iloc[0]["points"] == 100
    monkeypatch.setattr(rules, "COUNT_WORLD_SERIES", False)
    assert ranking.standings(pd.DataFrame([row]), AS_OF, min_events=1).empty


def test_futures_and_results_outside_the_window_do_not_count():
    rows = [
        _row(1, 2, "A", "BRA", 1000, day=-1),                       # 31 Oct 2026
        _row(1, 2, "A", "BRA", 10, day=0),
        _row(1, 2, "A", "BRA", 5000, day=0, event_type=vis.TYPE_FUTURES),
        ranking.result_row(
            on=rules.RANKING_CUTOFF, tournament="Late", tournament_no=9,
            gender="W", event_type=51, name="A", noc="BRA", rank=1, points=800,
            player_a=1, player_b=2,
        ),
    ]
    table = _table(rows, min_events=1)
    assert len(table) == 1
    assert table.iloc[0]["points"] == 10
    assert table.iloc[0]["n_events"] == 1


def test_eight_event_minimum_blocks_a_higher_total():
    rows = _events(1, 2, "Short", "BRA", [1000] * 7)
    rows += _events(3, 4, "Long", "SUI", [10] * 8)
    proj, status = _status(rows, min_events_mode="strict")  # official minimum is 8
    assert status[ranking.team_key(1, 2)] == "ineligible"
    assert status[ranking.team_key(3, 4)] == "qualifier"
    assert proj.cut_points is None
    assert int(proj.table.iloc[0]["points"]) == 7000


def test_one_event_is_not_enough_to_qualify():
    # The official minimum (PDF p3). auto would not apply it yet: only one event has finished.
    proj, status = _status([_row(1, 2, "A", "BRA", 1200)], min_events_mode="strict")
    assert status[ranking.team_key(1, 2)] == "ineligible"
    assert proj.mode == "strict"
    assert proj.cut_points is None


def _calendar(n_future, *, gender="W", start_no=5000):
    rows = []
    for i in range(n_future):
        rows.append({
            "no": start_no + i, "name": f"Future {i}", "type": 51, "gender": gender,
            "end": START + timedelta(days=30 + i), "status": 1,
        })
    return pd.DataFrame(rows)


def test_provisional_ignores_the_minimum_and_keeps_the_other_rules():
    quota = ranking.Quota("W", frozenset((1, 2)), "NED", "continental",
                          date(2026, 8, 16), "Nijeboer/Schoon", "EuroBeachVolley")
    rows = [
        _row(1, 2, "Champions", "NED", 900),
        _row(1, 9, "New partner", "NED", 800),
        _row(3, 4, "US1", "USA", 700),
        _row(5, 6, "US2", "USA", 600),
        _row(7, 8, "Next", "SUI", 500),
    ]
    proj, status = _status(rows, quotas=[quota], min_events_mode="provisional")
    assert proj.mode == "provisional"
    assert status[ranking.team_key(1, 2)] == "qualified_other"
    assert status[ranking.team_key(1, 9)] == "qualified_other"  # one place per athlete
    assert status[ranking.team_key(3, 4)] == "qualifier"
    assert status[ranking.team_key(5, 6)] == "noc_cap"          # host already used one USA slot
    assert status[ranking.team_key(7, 8)] == "qualifier"
    assert proj.cut_points is None  # two ranking places, fourteen required


def test_auto_switches_when_fourteen_teams_meet_the_minimum():
    # One team with 8 events is not enough. The plot stays provisional until
    # RANKING_PLACES teams have played the minimum.
    eight = _events(1, 2, "A", "BRA", [100] * 8)
    proj, status = _status(eight)
    assert proj.mode == "provisional"
    assert status[ranking.team_key(1, 2)] == "qualifier"

    eligible = []
    for i in range(rules.RANKING_PLACES - 1):
        eligible += _events(10 + 2 * i, 11 + 2 * i, f"T{i}", f"N{i:02d}", [10] * 8)
    short = _events(3, 4, "Short", "SUI", [1000] * 7)
    proj, status = _status(eligible + short)
    assert proj.mode == "provisional"
    assert status[ranking.team_key(3, 4)] == "qualifier"

    fourteenth = _events(80, 81, "Full", "GER", [10] * 8)
    proj, status = _status(eligible + fourteenth + short)
    assert proj.mode == "strict"
    assert status[ranking.team_key(3, 4)] == "ineligible"
    assert status[ranking.team_key(80, 81)] == "qualifier"

    proj, status = _status(eligible + fourteenth + short, min_events_mode="provisional")
    assert proj.mode == "provisional"
    assert status[ranking.team_key(3, 4)] == "qualifier"


def test_auto_is_strict_from_the_cutoff_without_fourteen_eligible_teams():
    rows = _events(1, 2, "A", "BRA", [100] * 7)
    before = ranking.standings(pd.DataFrame(rows), date(2027, 6, 1))
    early = ranking.project(before, [], gender="W", as_of=date(2027, 6, 1))
    assert early.mode == "provisional"
    assert early.cutoff_forced is False

    on_cutoff = ranking.standings(pd.DataFrame(rows), rules.RANKING_CUTOFF)
    late = ranking.project(on_cutoff, [], gender="W", as_of=rules.RANKING_CUTOFF)
    assert late.mode == "strict"
    assert late.cutoff_forced is True
    assert late.table.iloc[0]["status"] == "ineligible"

    override = ranking.project(
        on_cutoff, [], gender="W", as_of=rules.RANKING_CUTOFF, min_events_mode="provisional",
    )
    assert override.mode == "provisional"
    assert override.cutoff_forced is False


def test_last_published_counting_event_ignores_later_non_counting_events():
    # U21 worlds (type 13) end 31 Oct 2027. They are not a counting event, so the
    # calendar note stays on the World Championships.
    ev = pd.DataFrame([
        {"type": vis.TYPE_WORLD_CHAMPS, "end": date(2027, 8, 22)},
        {"type": 13, "end": date(2027, 10, 31)},
    ])
    assert ranking.last_published_counting_end(ev) == date(2027, 8, 22)


def test_on_track_uses_only_the_published_counting_calendar():
    played = _events(1, 2, "A", "BRA", [100, 100])
    # 4 future elites, plus a futures event and one elite on the cut-off day.
    cal = _calendar(4)
    extra = pd.DataFrame([
        {"no": 9, "name": "Futures", "type": vis.TYPE_FUTURES, "gender": "W",
         "end": START + timedelta(days=40), "status": 1},
        {"no": 10, "name": "Too late", "type": 51, "gender": "W",
         "end": rules.RANKING_CUTOFF, "status": 1},
    ])
    cal = pd.concat([cal, extra], ignore_index=True)
    table = ranking.standings(pd.DataFrame(played), AS_OF, calendar=cal)
    # 2 played + 4 remaining = 6, short of 8. The futures event and the cut-off day do not count.
    assert bool(table.iloc[0]["on_track_for_min"]) is False

    # Later elites on their own days. A second event on the same day would overlap.
    later = pd.DataFrame([
        {"no": 6000 + i, "name": f"Later {i}", "type": 51, "gender": "W",
         "end": START + timedelta(days=50 + i), "status": 1}
        for i in range(3)
    ])
    longer = pd.concat([cal, later], ignore_index=True)
    table = ranking.standings(pd.DataFrame(played), AS_OF, calendar=longer)
    # 2 + 7 = 9
    assert bool(table.iloc[0]["on_track_for_min"]) is True


def _rs():
    return rules.la28_rules()


def test_overlapping_main_draws_count_as_one_playable_event():
    # Europe and Ostrava both end 30 May 2027. A team can enter only one.
    cal = pd.DataFrame([
        {"no": 1, "name": "Europe", "type": 51, "gender": "W",
         "start": date(2027, 5, 27), "end": date(2027, 5, 30)},
        {"no": 2, "name": "Ostrava", "type": 51, "gender": "W",
         "start": date(2027, 5, 27), "end": date(2027, 5, 30)},
    ])
    n = ranking.remaining_playable_events(
        cal, gender="W", ruleset=_rs(), cutoff=rules.RANKING_CUTOFF,
        finished_nos=set(), played=[],
    )
    assert n == 1


def test_missing_main_draw_start_logs_a_warning(caplog):
    cal = pd.DataFrame([{
        "no": 42, "code": "WX", "name": "Somewhere Elite", "type": 51, "gender": "W",
        "end": date(2027, 6, 13),
    }])
    with caplog.at_level(logging.WARNING, logger="ranking"):
        n = ranking.remaining_playable_events(
            cal, gender="W", ruleset=rules.la28_rules(), cutoff=rules.RANKING_CUTOFF,
            finished_nos=set(), played=[],
        )
    assert n == 1
    text = caplog.text
    assert "no=42" in text
    assert "code=WX" in text
    assert "name=Somewhere Elite" in text
    assert "one-day event" in text


def test_non_overlapping_events_count_separately():
    cal = pd.DataFrame([
        {"no": 1, "name": "May", "type": 51, "gender": "W",
         "start": date(2027, 5, 27), "end": date(2027, 5, 30)},
        {"no": 2, "name": "June", "type": 51, "gender": "W",
         "start": date(2027, 6, 10), "end": date(2027, 6, 13)},
    ])
    n = ranking.remaining_playable_events(
        cal, gender="W", ruleset=_rs(), cutoff=rules.RANKING_CUTOFF,
        finished_nos=set(), played=[],
    )
    assert n == 2


def test_a_played_event_blocks_the_overlapping_one():
    # Seven results, the last of them Ostrava. Europe shares those dates, so it
    # is not another event this team can still count. One later event is.
    rows = _events(1, 2, "A", "BRA", [100] * 6)
    rows.append(ranking.result_row(
        on=date(2027, 5, 30), tournament="Ostrava", tournament_no=2, gender="W",
        event_type=51, name="A", noc="BRA", rank=1, points=100, player_a=1, player_b=2,
    ))
    overlap = pd.DataFrame([
        {"no": 1, "name": "Europe", "type": 51, "gender": "W",
         "start": date(2027, 5, 27), "end": date(2027, 5, 30)},
        {"no": 2, "name": "Ostrava", "type": 51, "gender": "W",
         "start": date(2027, 5, 27), "end": date(2027, 5, 30)},
    ])
    table = ranking.standings(pd.DataFrame(rows), date(2027, 6, 1), calendar=overlap)
    assert int(table.iloc[0]["n_events"]) == 7
    assert bool(table.iloc[0]["on_track_for_min"]) is False

    later = pd.concat([
        overlap,
        pd.DataFrame([{"no": 3, "name": "June", "type": 51, "gender": "W",
                       "start": date(2027, 6, 10), "end": date(2027, 6, 13)}]),
    ], ignore_index=True)
    table = ranking.standings(pd.DataFrame(rows), date(2027, 6, 1), calendar=later)
    assert bool(table.iloc[0]["on_track_for_min"]) is True


def test_noc_cap_keeps_two_teams():
    rows = [
        _row(1, 2, "A", "BRA", 300),
        _row(3, 4, "B", "BRA", 200),
        _row(5, 6, "C", "BRA", 100),
        _row(7, 8, "D", "SUI", 50),
    ]
    proj, status = _status(rows, min_events=1)
    assert status[ranking.team_key(1, 2)] == "qualifier"
    assert status[ranking.team_key(3, 4)] == "qualifier"
    assert status[ranking.team_key(5, 6)] == "noc_cap"
    assert status[ranking.team_key(7, 8)] == "qualifier"
    assert len(proj.qualifiers) == 3


def test_a_third_team_over_the_noc_cap_is_skipped_and_the_cut_moves():
    rows = [
        _row(1, 2, "A", "BRA", 300),
        _row(3, 4, "B", "BRA", 200),
        _row(5, 6, "C", "BRA", 150),
        _row(7, 8, "D", "SUI", 100),
    ]
    table = _table(rows, min_events=1)
    proj = ranking.project(table, [], gender="W", as_of=AS_OF, places=3, min_events_mode="strict")
    status = {row["team_key"]: row["status"] for row in proj.table.to_dict("records")}
    assert status[ranking.team_key(1, 2)] == "qualifier"
    assert status[ranking.team_key(3, 4)] == "qualifier"
    assert status[ranking.team_key(5, 6)] == "noc_cap"
    assert status[ranking.team_key(7, 8)] == "qualifier"
    assert list(proj.qualifiers["team_key"]) == [
        ranking.team_key(1, 2), ranking.team_key(3, 4), ranking.team_key(7, 8),
    ]
    assert proj.cut_points == 100


def test_the_host_place_moves_the_cut_to_the_next_eligible_team():
    rows = [
        _row(1, 2, "US1", "USA", 300, gender="M"),
        _row(3, 4, "US2", "USA", 200, gender="M"),
        _row(5, 6, "Other", "BRA", 100, gender="M"),
    ]
    table = _table(rows, min_events=1)
    proj = ranking.project(table, [], gender="M", as_of=AS_OF, places=2, min_events_mode="strict")
    status = {row["team_key"]: row["status"] for row in proj.table.to_dict("records")}
    assert status[ranking.team_key(1, 2)] == "qualifier"
    assert status[ranking.team_key(3, 4)] == "noc_cap"
    assert status[ranking.team_key(5, 6)] == "qualifier"
    assert proj.cut_points == 100


def test_usa_host_place_leaves_one_ranking_slot():
    rows = [
        _row(1, 2, "US1", "USA", 300, gender="M"),
        _row(3, 4, "US2", "USA", 200, gender="M"),
        _row(5, 6, "Other", "BRA", 100, gender="M"),
    ]
    _, status = _status(rows, min_events=1)
    assert status[ranking.team_key(1, 2)] == "qualifier"
    assert status[ranking.team_key(3, 4)] == "noc_cap"
    assert status[ranking.team_key(5, 6)] == "qualifier"


def test_usa_continental_place_fills_the_second_slot():
    quota = ranking.Quota("M", frozenset((1, 2)), "USA", "continental",
                          date(2026, 11, 8), "Crabb/Budinger", "NORCECA")
    rows = [
        _row(1, 2, "Crabb/Budinger", "USA", 500, gender="M"),
        _row(3, 4, "Other US", "USA", 400, gender="M"),
        _row(5, 6, "Other", "BRA", 300, gender="M"),
    ]
    _, status = _status(rows, quotas=[quota], min_events=1)
    assert status[ranking.team_key(1, 2)] == "qualified_other"
    assert status[ranking.team_key(3, 4)] == "noc_cap"
    assert status[ranking.team_key(5, 6)] == "qualifier"


def test_one_place_per_athlete():
    quota = ranking.Quota("W", frozenset((1, 2)), "NED", "continental",
                          date(2026, 8, 16), "Nijeboer/Schoon", "EuroBeachVolley")
    rows = [
        _row(1, 2, "Champions", "NED", 500),
        _row(1, 9, "New partner", "NED", 400),
        _row(3, 4, "Next", "SUI", 300),
    ]
    proj, status = _status(rows, quotas=[quota], min_events=1)
    assert status[ranking.team_key(1, 2)] == "qualified_other"
    assert status[ranking.team_key(1, 9)] == "qualified_other"
    assert status[ranking.team_key(3, 4)] == "qualifier"
    # The second Dutch team is blocked by the athlete, and the NOC already has
    # one continental place, so a different Dutch pair could still take the second
    # slot. This pair cannot, because athlete 1 already has the continental place.
    assert list(proj.qualifiers["team_key"]) == [ranking.team_key(3, 4)]


def test_shared_athlete_inside_the_ranking():
    rows = [
        _row(1, 2, "A", "BRA", 500),
        _row(1, 9, "B", "ARG", 400),
        _row(3, 4, "C", "SUI", 300),
    ]
    _, status = _status(rows, min_events=1)
    assert status[ranking.team_key(1, 2)] == "qualifier"
    assert status[ranking.team_key(1, 9)] == "shared_athlete"
    assert status[ranking.team_key(3, 4)] == "qualifier"


def test_more_events_beats_a_higher_single_result():
    # Best 2 sum to 200 either way. The team with more events ranks higher (PDF p4)
    # even though the other team has the better single result.
    rows = _events(1, 2, "More", "BRA", [100, 100, 10])
    rows += _events(3, 4, "Bigger", "SUI", [110, 90])
    table = _table(rows, best_n=2, min_events=1)
    assert list(table["team_key"]) == [ranking.team_key(1, 2), ranking.team_key(3, 4)]


def test_best_then_second_best_result():
    rows = _events(1, 2, "K", "BRA", [300, 100])
    rows += _events(3, 4, "L", "SUI", [250, 150])
    first = _table(rows, best_n=2, min_events=1)
    assert list(first["team_key"]) == [ranking.team_key(1, 2), ranking.team_key(3, 4)]

    rows = _events(1, 2, "M", "BRA", [200, 150, 50])
    rows += _events(3, 4, "N", "SUI", [200, 140, 60])
    second = _table(rows, best_n=3, min_events=1)
    assert list(second["team_key"]) == [ranking.team_key(1, 2), ranking.team_key(3, 4)]
    assert second.iloc[0]["points"] == second.iloc[1]["points"] == 400


def test_unbroken_tie_is_flagged_for_a_draw():
    rows = [
        _row(1, 2, "A", "BRA", 100),
        _row(3, 4, "B", "SUI", 100),
    ]
    table = _table(rows, min_events=1)
    proj = ranking.project(table, [], gender="W", as_of=AS_OF, places=1)
    assert proj.unbroken_tie is True
    assert proj.cut_points == 100
    assert len(proj.qualifiers) == 1


def test_fourteen_ranking_places_set_the_cut():
    rows = [_row(i * 2, i * 2 + 1, f"T{i}", f"N{i:02d}", 1000 - i) for i in range(15)]
    table = _table(rows, min_events=1)
    proj = ranking.project(table, [], gender="W", as_of=AS_OF)
    assert proj.places == 14
    assert len(proj.qualifiers) == 14
    assert proj.cut_points == int(proj.qualifiers.iloc[-1]["points"])
    assert proj.cut_points == 1000 - 13
    assert proj.table.iloc[14]["status"] == "outside"


def test_worlds_place_already_taken_moves_to_the_next_ranking_team():
    # PDF p3: if the world champions already have a continental place, the Worlds
    # quota goes to the next eligible ranking team. That is not one of the 14.
    continental = ranking.Quota("W", frozenset((1, 2)), "BRA", "continental",
                                date(2026, 9, 1), "Champs", "CSV")
    worlds = ranking.Quota("W", frozenset((1, 2)), "BRA", "worlds",
                           date(2027, 8, 22), "Champs", "Worlds")
    rows = [_row(10 + i, 100 + i, f"R{i}", f"N{i}", 300 - i) for i in range(3)]
    # Worlds is 13-22 Aug 2027, so the reallocation only exists after that.
    later = date(2027, 9, 1)
    table = ranking.standings(pd.DataFrame(rows), later, min_events=1)
    proj = ranking.project(table, [continental, worlds], gender="W", as_of=later, places=2)
    status = {row["team_key"]: row["status"] for row in proj.table.to_dict("records")}
    assert status[ranking.team_key(10, 100)] == "qualified_other"
    assert proj.worlds_reallocated == 1
    assert list(proj.qualifiers["team_key"]) == [ranking.team_key(11, 101), ranking.team_key(12, 102)]
    assert proj.cut_points == 298


def test_empty_standings_do_not_crash():
    table = ranking.standings(ranking.empty_results(), date(2026, 12, 11))
    proj = ranking.project(table, [], gender="W", as_of=date(2026, 12, 11))
    assert proj.qualifiers.empty
    assert proj.cut_points is None


def test_continental_file_lists_verified_winners_only():
    df = pd.read_csv(ranking.CONTINENTAL_CSV)
    for column in ("gender", "confederation", "event", "player1", "player2", "noc", "notes"):
        assert column in df.columns
    assert df["player1"].notna().all() and df["player2"].notna().all()
    assert df["notes"].str.contains("VIS").all()
    quotas = ranking.load_continental_quotas()
    assert len(quotas) == 10
    assert {q.gender for q in quotas} == {"M", "W"}
    usa = [q for q in quotas if q.noc == "USA"]
    assert len(usa) == 1 and usa[0].gender == "M"
    assert usa[0].players == frozenset((147689, 167494))
    canada = [q for q in quotas if q.noc == "CAN"]
    assert len(canada) == 1 and canada[0].players == frozenset((124979, 141868))

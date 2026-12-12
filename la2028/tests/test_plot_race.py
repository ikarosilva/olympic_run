"""The race figure has to draw with no events and has to use the computed cut."""
from datetime import date, timedelta

import pandas as pd

import colors
import plot_race
import ranking

START = date(2026, 11, 1)


def _row(p1, p2, name, noc, points, gender="W"):
    return ranking.result_row(
        on=START, tournament="Elite", tournament_no=1, gender=gender, event_type=51,
        name=name, noc=noc, rank=1, points=points, player_a=p1, player_b=p2,
    )


def _events():
    return pd.DataFrame([{
        "no": 1, "code": "WTEST", "name": "Beach Elite Itapema", "type": 51,
        "gender": "W", "start": date(2026, 12, 10), "end": date(2026, 12, 13),
        "country": "BR", "status": 6,
    }])


def test_empty_race_saves(tmp_path):
    today = date(2026, 12, 11)
    table = ranking.standings(ranking.empty_results(), today)
    proj = ranking.project(table, [], gender="W", as_of=today)
    fig = plot_race.plot_gender(
        gender="W", gender_name="women", results=ranking.empty_results(), projection=proj,
        events=_events(), quotas=[], today=today, best_n=12, show_challenge=True,
    )
    out = tmp_path / "race_women.png"
    fig.savefig(out, dpi=80)
    assert out.stat().st_size > 1000
    text = " ".join(t.get_text() for t in fig.findobj(match=lambda a: hasattr(a, "get_text")))
    assert "No finished counting events" in text
    assert "Itapema" in text

    playing = [{
        "gender": "W", "event": "Beach Elite Itapema", "event_end": date(2026, 12, 13),
        "team_key": "1-2", "team_name": "A/B", "noc": "BRA", "player1": 1, "player2": 2,
    }]
    fig2 = plot_race.plot_gender(
        gender="W", gender_name="women", results=ranking.empty_results(), projection=proj,
        events=_events(), quotas=[], today=today, best_n=12, show_challenge=True, playing=playing,
    )
    text2 = " ".join(t.get_text() for t in fig2.findobj(match=lambda a: hasattr(a, "get_text")))
    assert "playing now (Itapema)" in text2
    assert "Still in (Itapema)" in text2
    assert "A/B (BRA)" in text2


def test_live_range_uses_best_n_and_draws_only_when_points_are_filled():
    assert plot_race.total_with_live([1000] * 12, 390, 12) == 12000
    assert plot_race.total_with_live([1000] * 12, 2000, 12) == 13000
    assert plot_race.total_with_live([], None, 12) is None
    today = START + timedelta(days=30)
    rows = [_row(1, 2, "Live", "BRA", 100, gender="M")]
    table = ranking.standings(pd.DataFrame(rows), today, min_events=1, min_events_mode="strict")
    proj = ranking.project(table, [], gender="M", as_of=today, places=1, min_events_mode="strict")
    fig = plot_race.plot_gender(
        gender="M", gender_name="men", results=pd.DataFrame(rows), projection=proj,
        events=pd.DataFrame(), quotas=[], today=today, best_n=12, show_challenge=False,
        live_ranges=[{
            "gender": "M", "team_key": ranking.team_key(1, 2), "tournament_no": 999,
            "floor_points": 390, "ceiling_points": 1200,
        }],
    )
    labels = [line.get_label() for line in fig.axes[0].lines]
    assert "range during live event" in labels
    bars = [line.get_ydata() for line in fig.axes[0].lines if list(line.get_ydata()) == [490, 1300]]
    assert bars

    blank = plot_race.plot_gender(
        gender="M", gender_name="men", results=pd.DataFrame(rows), projection=proj,
        events=pd.DataFrame(), quotas=[], today=today, best_n=12, show_challenge=False,
        live_ranges=[{
            "gender": "M", "team_key": ranking.team_key(1, 2), "tournament_no": 999,
            "floor_points": None, "ceiling_points": None,
        }],
    )
    assert "range during live event" not in [line.get_label() for line in blank.axes[0].lines]


def test_cut_line_and_styles_come_from_the_rules():
    today = START + timedelta(days=30)
    rows = [
        _row(1, 2, "US1", "USA", 300, gender="M"),
        _row(3, 4, "US2", "USA", 200, gender="M"),
        _row(10, 11, "Champs", "SWE", 500, gender="M"),
        _row(5, 6, "Other", "BRA", 100, gender="M"),
    ]
    # One event is below the 8-event minimum, so add a team that stays ineligible
    # on the default rule, and qualify the others by lowering the minimum.
    short = [_row(7, 8, "Short", "GER", 50, gender="W")]
    quota = ranking.Quota("M", frozenset((10, 11)), "SWE", "continental",
                          date(2026, 8, 16), "Champs", "EuroBeachVolley")
    table = ranking.standings(pd.DataFrame(rows), today, min_events=1, min_events_mode="strict")
    proj = ranking.project(table, [quota], gender="M", as_of=today, places=2, min_events_mode="strict")
    fig = plot_race.plot_gender(
        gender="M", gender_name="men", results=pd.DataFrame(rows), projection=proj,
        events=pd.DataFrame(), quotas=[quota], today=today, best_n=12, show_challenge=False,
    )
    text = " ".join(t.get_text() for t in fig.findobj(match=lambda a: hasattr(a, "get_text")))
    assert f"Projected cut  {proj.cut_points}" in text
    styles = {line.get_label(): line for line in fig.axes[0].lines if line.get_label() and not line.get_label().startswith("_")}
    dashed = next(line for label, line in styles.items() if "NOC cap" in label)
    starred = next(line for label, line in styles.items() if "(qualified)" in label)
    assert dashed.get_linestyle() == "--"
    assert starred.get_marker() == "*"

    faded_table = ranking.standings(pd.DataFrame(short), today, min_events_mode="strict")
    faded = ranking.project(faded_table, [], gender="W", as_of=today, min_events_mode="strict")
    fig2 = plot_race.plot_gender(
        gender="W", gender_name="women", results=pd.DataFrame(short), projection=faded,
        events=pd.DataFrame(), quotas=[], today=today, best_n=12, show_challenge=False,
    )
    faded_line = next(line for line in fig2.axes[0].lines if "8 events" in (line.get_label() or ""))
    assert faded_line.get_alpha() < 0.5


def test_provisional_plot_labels_the_cut_and_fades_teams_that_cannot_reach_eight():
    today = date(2026, 12, 11)
    rows = [_row(1, 2, "Kraft/Cheng", "USA", 1840)]
    calendar = pd.DataFrame([{
        "no": 2, "type": 51, "gender": "W", "end": date(2026, 12, 20), "name": "Later",
    }])
    table = ranking.standings(pd.DataFrame(rows), today, calendar=calendar, min_events_mode="provisional")
    assert bool(table.iloc[0]["on_track_for_min"]) is False
    proj = ranking.project(table, [], gender="W", as_of=today, places=1, min_events_mode="provisional")
    fig = plot_race.plot_gender(
        gender="W", gender_name="women", results=pd.DataFrame(rows), projection=proj,
        events=pd.DataFrame(), quotas=[], today=today, best_n=12, show_challenge=False,
    )
    text = " ".join(t.get_text() for t in fig.findobj(match=lambda a: hasattr(a, "get_text")))
    assert "provisional cut" in text
    assert "Kraft/Cheng (USA) 1,840 pts, 1/8 events" in text
    cut = next(line for line in fig.axes[0].lines if line.get_linestyle() == "--" and line.get_ydata() is not None)
    assert cut.get_linestyle() == "--"
    team = next(line for line in fig.axes[0].lines if "Kraft/Cheng" in (line.get_label() or ""))
    assert team.get_alpha() < 0.5


def test_roster_and_qualified_box_use_the_same_label():
    """Müller/Tillmann and the garbled Yan/Xia pair, from the 9583 cache."""
    today = date(2026, 12, 11)
    table = ranking.standings(ranking.empty_results(), today)
    proj = ranking.project(table, [], gender="W", as_of=today)
    muller = {
        "gender": "W", "event": "Beach Elite Itapema", "team_key": "1-2",
        "team_name": "Müller/Tillmann", "noc": "GER",
        "player1_first": "Svenja", "player1_last": "Müller",
        "player2_first": "Cinja", "player2_last": "Tillmann",
    }
    yan = {
        "gender": "W", "event": "Beach Elite Itapema", "team_key": "3-4",
        "team_name": "Yan  X./X. Y. Xia", "noc": "CHN",
        "player1_first": "Xu", "player1_last": "Yan",
        "player2_first": "Xinyi", "player2_last": "Xia",
    }
    playing = [muller, yan]
    ranges = [
        {"gender": "W", "team_key": "1-2", "floor_place": 9, "ceiling_place": 1},
        {"gender": "W", "team_key": "3-4", "floor_place": 17, "ceiling_place": 17},
    ]
    quotas = [
        ranking.Quota("W", frozenset({1, 2}), "GER", "continental", date(2026, 8, 16),
                      "Müller/Tillmann", "Euro"),
        ranking.Quota("W", frozenset({3, 4}), "CHN", "continental", date(2026, 8, 16),
                      "Yan  X./X. Y. Xia", "Test"),
    ]
    fig = plot_race.plot_gender(
        gender="W", gender_name="women", results=ranking.empty_results(), projection=proj,
        events=_events(), quotas=quotas, today=today, best_n=12, show_challenge=True,
        playing=playing, live_ranges=ranges,
    )
    labels = [artist.get_text() for artist in fig.texts]
    assert labels.count("Müller/Tillma. (GER)") == 2
    assert labels.count("Yan/Xia (CHN) 17th") == 1
    assert labels.count("Yan/Xia (CHN)") == 1
    assert not any("Svenja" in label or "Cinja" in label or "Xinyi" in label for label in labels)


def test_teams_already_out_are_drawn_at_the_unverified_table_points():
    today = date(2026, 12, 12)
    table = ranking.standings(ranking.empty_results(), today)
    proj = ranking.project(table, [], gender="W", as_of=today)
    playing = [{
        "gender": "W", "event": "Beach Elite Itapema", "team_key": "3-4",
        "team_name": "C/D", "noc": "GER", "player1": 3, "player2": 4,
    }, {
        "gender": "W", "event": "Beach Elite Itapema", "team_key": "1-2",
        "team_name": "A/B", "noc": "BRA", "player1": 1, "player2": 2,
    }]
    ranges = [
        {"gender": "W", "team_key": "3-4", "team_name": "C/D", "noc": "GER",
         "floor_place": 17, "ceiling_place": 17},
        {"gender": "W", "team_key": "1-2", "team_name": "A/B", "noc": "BRA",
         "floor_place": 9, "ceiling_place": 1},
    ]
    fig = plot_race.plot_gender(
        gender="W", gender_name="women", results=ranking.empty_results(), projection=proj,
        events=_events(), quotas=[], today=today, best_n=12, show_challenge=True,
        playing=playing, live_ranges=ranges,
    )
    palette = colors.load_assigned()
    ger = colors.hex_for("GER", palette)
    texts = [artist for artist in fig.findobj(match=lambda a: hasattr(a, "get_text")) if artist.get_text()]
    finished = next(artist for artist in texts if artist.get_text() == "C/D 17th est.")
    assert finished.get_color() == ger
    assert not any(artist.get_text().endswith("est.") and artist.get_text().startswith("A/B") for artist in texts)
    assert not any("No finished counting events" in artist.get_text() for artist in texts)
    line = next(
        artist for artist in fig.axes[0].lines
        if artist.get_color() == ger and list(artist.get_ydata()) == [390, 390]
    )
    assert [value.date() if hasattr(value, "date") else value for value in line.get_xdata()] == [
        date(2026, 12, 1), date(2026, 12, 14),
    ]


def test_roster_splits_out_teams_and_colours_them_without_overlap():
    today = date(2026, 12, 11)
    table = ranking.standings(ranking.empty_results(), today)
    proj = ranking.project(table, [], gender="W", as_of=today)
    playing = []
    ranges = []
    for index, (name, noc, floor, ceiling) in enumerate((
        ("A/B", "BRA", 9, 1),
        ("C/D", "GER", 17, 17),
        ("Longname/Longname", "USA", 25, 25),
        ("E/F", "SUI", 9, 1),
    )):
        key = ranking.team_key(index * 2 + 1, index * 2 + 2)
        playing.append({
            "gender": "W", "event": "Beach Elite Itapema", "team_key": key,
            "team_name": name, "noc": noc, "player1": index, "player2": index + 1,
        })
        ranges.append({
            "gender": "W", "team_key": key, "floor_place": floor, "ceiling_place": ceiling,
        })
    fig = plot_race.plot_gender(
        gender="W", gender_name="women", results=ranking.empty_results(), projection=proj,
        events=_events(), quotas=[], today=today, best_n=12, show_challenge=True,
        playing=playing, live_ranges=ranges,
    )
    texts = [artist for artist in fig.texts if artist.get_text()]
    by_text = {artist.get_text(): artist for artist in texts}
    assert "Still in (Itapema)" in by_text
    assert "Out (Itapema)" in by_text
    assert "A/B (BRA)" in by_text
    assert "C/D (GER) 17th" in by_text
    assert "Longna./Longna. (USA) 25th" in by_text
    palette = colors.load_assigned()
    assert by_text["C/D (GER) 17th"].get_color() == colors.hex_for("GER", palette)
    assert by_text["A/B (BRA)"].get_color() == colors.hex_for("BRA", palette)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    boxes = []
    for artist in texts:
        if artist.get_text() in ("A/B (BRA)", "E/F (SUI)", "C/D (GER) 17th", "Longna./Longna. (USA) 25th"):
            window = artist.get_window_extent(renderer)
            boxes.append((artist.get_position()[1], window.x0, window.x1))
    boxes.sort()
    for (y0, x0, x1), (y1, a0, a1) in zip(boxes, boxes[1:]):
        if abs(y0 - y1) < 1e-6:
            assert x1 <= a0 + 1 or a1 <= x0 + 1


def test_projection_history_is_one_snapshot_per_day(tmp_path):
    today = date(2026, 12, 11)
    table = ranking.standings(pd.DataFrame([_row(1, 2, "A/B", "BRA", 100)]), today,
                              min_events_mode="strict")
    proj = ranking.project(table, [], gender="W", as_of=today, min_events_mode="strict")
    path = tmp_path / "projections.csv"
    assert plot_race.append_projections(path, today, {"W": proj}) == "appended"
    assert plot_race.append_projections(path, today, {"W": proj}) == "duplicate"
    saved = pd.read_csv(path)
    assert list(saved.columns) == plot_race.PROJECTION_COLUMNS
    assert len(saved) == 1
    assert saved.iloc[0]["status"] == "not-eligible"
    assert saved.iloc[0]["eligible"] == "no"
    assert saved.iloc[0]["mode"] == "strict"
    assert pd.isna(saved.iloc[0]["on_track_for_min"])
    assert int(saved.iloc[0]["n_events"]) == 1
    assert plot_race.append_projections(path, today + timedelta(days=1), {"W": proj}) == "appended"
    assert len(pd.read_csv(path)) == 2

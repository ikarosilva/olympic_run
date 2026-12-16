"""The race figure has to draw with no events and has to use the computed cut."""
import json
from datetime import date, timedelta

import pandas as pd
import pytest

import colors
import estimates
import plot_race
import ranking
import vis

START = date(2026, 11, 1)


def _row(p1, p2, name, noc, points, gender="W"):
    return ranking.result_row(
        on=START, tournament="Elite", tournament_no=1, gender=gender, event_type=51,
        name=name, noc=noc, rank=1, points=points, player_a=p1, player_b=p2,
    )


def _has_cell(words, place):
    """The event cell is the place alone, or the place then that event's points."""
    return any(word == place or word.startswith(f"{place} · ") for word in words)


def _events():
    return pd.DataFrame([{
        "no": 1, "code": "WTEST", "name": "Beach Elite Itapema", "type": 51,
        "gender": "W", "start": date(2026, 12, 10), "end": date(2026, 12, 13),
        "country": "BR", "status": 6,
    }])


def test_an_official_note_is_the_subtitle():
    today = date(2026, 12, 11)
    table = ranking.standings(ranking.empty_results(), today)
    proj = ranking.project(table, [], gender="W", as_of=today)
    fig = plot_race.plot_gender(
        gender="W", gender_name="women", results=ranking.empty_results(), projection=proj,
        events=_events(), quotas=[], today=today, best_n=12, show_challenge=False,
        official_note="2 differences vs FIVB (see check)",
    )
    text = " ".join(t.get_text() for t in fig.findobj(match=lambda a: hasattr(a, "get_text")))
    assert "2 differences vs FIVB (see check)" in text
    assert fig._suptitle.get_text() == "LA 2028 Race - Women - 11 Dec 2026"
    assert "as of 11 Dec 2026" not in text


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
    words2 = [t.get_text() for t in fig2.findobj(match=lambda a: hasattr(a, "get_text"))]
    text2 = " ".join(words2)
    assert "A/B" in text2
    assert _has_cell(words2, "in")
    assert "Elite Itapema" in words2
    assert "USA host place" not in text2
    assert plot_race._LEGEND in words2
    assert "Points" in words2
    assert "Still in (Itapema)" not in text2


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
    assert f"projected cut: {proj.cut_points}" in text
    assert "— projected cut —" in text
    assert "✗" in text and "out on country limit" in text
    assert "USA host place" not in text
    lines = fig.axes[0].lines
    assert any(line.get_linestyle() == "--" for line in lines)
    assert any(line.get_marker() == "*" for line in lines)

    faded_table = ranking.standings(pd.DataFrame(short), today, min_events_mode="strict")
    faded = ranking.project(faded_table, [], gender="W", as_of=today, min_events_mode="strict")
    fig2 = plot_race.plot_gender(
        gender="W", gender_name="women", results=pd.DataFrame(short), projection=faded,
        events=pd.DataFrame(), quotas=[], today=today, best_n=12, show_challenge=False,
    )
    faded_line = next(line for line in fig2.axes[0].lines if (line.get_alpha() or 1) < 0.5)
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
    assert "Kraft/Cheng" in text
    assert "1840" in text
    assert "USA host place" not in text
    assert "out on country limit" in text
    team = next(line for line in fig.axes[0].lines if (line.get_alpha() or 1) < 0.5)
    assert team.get_alpha() < 0.5


def test_event_column_follows_the_type_and_olympic_marks_stay_on_the_name():
    today = date(2026, 12, 12)
    for kind, header in (
        (vis.TYPE_BEACH_ELITE, "Elite Live"),
        (vis.TYPE_WORLD_SERIES, "WS Live"),
        (vis.TYPE_WORLD_CHAMPS, "Worlds BR"),
        (vis.TYPE_CHALLENGE, "Challenge Live"),
    ):
        events = pd.DataFrame([{
            "no": 9, "code": "LIVE", "name": "Live", "type": kind, "gender": "W",
            "start": date(2026, 12, 10), "end": date(2026, 12, 13), "country": "BR", "status": 6,
        }])
        table = ranking.standings(ranking.empty_results(), today)
        proj = ranking.project(table, [], gender="W", as_of=today)
        fig = plot_race.plot_gender(
            gender="W", gender_name="women", results=ranking.empty_results(), projection=proj,
            events=events, quotas=[], today=today, best_n=12, show_challenge=False,
        )
        words = [artist.get_text() for artist in fig.findobj(match=lambda item: hasattr(item, "get_text"))]
        assert header in words
        assert "Status" not in words

    earlier = pd.DataFrame([
        _row(1, 2, "Skip/Skip", "BRA", 400),
        _row(3, 4, "Star/Star", "SUI", 500),
        _row(5, 6, "Cap/One", "USA", 350),
        _row(7, 8, "Cap/Two", "USA", 250),
    ])
    quota = ranking.Quota("W", frozenset((3, 4)), "SUI", "continental", date(2026, 8, 16),
                          "Star/Star", "Euro")
    standings = ranking.standings(earlier, today, min_events=1, min_events_mode="strict")
    proj = ranking.project(standings, [quota], gender="W", as_of=today, places=3,
                           min_events_mode="strict")
    playing = [{
        "gender": "W", "team_key": ranking.team_key(3, 4), "team_name": "Star/Star",
        "noc": "SUI", "player1": 3, "player2": 4,
    }]
    ranges = [{
        "gender": "W", "team_key": ranking.team_key(3, 4), "floor_place": 9, "ceiling_place": 1,
    }]
    fig = plot_race.plot_gender(
        gender="W", gender_name="women", results=earlier, projection=proj,
        events=_events(), quotas=[quota], today=today, best_n=12, show_challenge=False,
        playing=playing, live_ranges=ranges,
    )
    texts = [artist for artist in fig.findobj(match=lambda item: hasattr(item, "get_text")) if artist.get_text()]
    words = [artist.get_text() for artist in texts]
    assert "Elite Itapema" in words
    assert "★ Star/Star" in words and _has_cell(words, "in")
    crossed = next(artist for artist in texts if artist.get_text().startswith("✗ "))
    assert crossed.get_color() == plot_race.MUTED
    assert crossed.get_fontname() == "DejaVu Sans"
    star = next(artist for artist in texts if artist.get_text() == "★ Star/Star")
    assert star.get_fontname() == "DejaVu Sans"
    assert "Skip/Skip" in words
    rows, _ = plot_race._race_rows(proj, playing, ranges, [quota], "W", today, {})
    skipped = next(row for row in rows if row["name"] == "Skip/Skip")
    assert skipped["event_cell"] == ""
    assert plot_race._LEGEND in words
    assert "USA host place" not in words
    assert not any(word.startswith("Qualified:") for word in words)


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
    labels = [artist.get_text() for artist in fig.findobj(match=lambda a: hasattr(a, "get_text"))]
    assert "★ Müller/Tillma." in labels and _has_cell(labels, "in")
    assert "★ Yan/Xia" in labels
    assert _has_cell(labels, "17th")
    assert not any(label.startswith("Qualified:") for label in labels)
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
    words = [artist.get_text() for artist in texts]
    assert "C/D" in words
    assert _has_cell(words, "17th")
    assert any(artist.get_text() == "(GER)" and artist.get_color() == plot_race.NOC_INK for artist in texts)
    assert any("est. = unverified Beach Elite table" in artist.get_text() for artist in texts)
    assert not any(artist.get_text().startswith("A/B") and artist.get_text().endswith("est.") for artist in texts)
    assert not any("No finished counting events" in artist.get_text() for artist in texts)
    line = next(artist for artist in fig.axes[0].lines if _flat_level(artist) == 390)
    assert line.get_linestyle() == "--"
    assert line.get_markerfacecolor() in ("none", "None")
    assert [_as_date(value) for value in line.get_xdata()] == [plot_race.SERIES_START, today]
    still = next(artist for artist in fig.axes[0].lines if _flat_level(artist) == 480)
    assert still.get_linestyle() == "--"
    assert [_as_date(value) for value in still.get_xdata()] == [plot_race.SERIES_START, today]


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
    words = [artist.get_text() for artist in fig.findobj(match=lambda a: hasattr(a, "get_text"))]
    assert "A/B" in words and _has_cell(words, "in")
    assert "C/D" in words and _has_cell(words, "17th")
    assert "Longna./Longna." in words and _has_cell(words, "25th")
    assert "17th x2 - 390 est." not in words
    palette = colors.load_assigned()
    ger = next(artist for artist in fig.findobj(match=lambda a: hasattr(a, "get_text")) if artist.get_text() == "(GER)")
    bra = next(artist for artist in fig.findobj(match=lambda a: hasattr(a, "get_text")) if artist.get_text() == "(BRA)")
    # The flag carries the country; the NOC text is one light colour on the navy panel.
    assert ger.get_color() == plot_race.NOC_INK and bra.get_color() == plot_race.NOC_INK
    drawn = [artist for artist in fig.findobj() if artist.get_gid() == "flag"]
    assert len(drawn) >= 2
    joined = " ".join(words)
    assert "17th x" not in joined
    assert "T1 x2" in words
    assert "T1 x2 - ≥480 est." not in words


def test_tied_places_share_one_timeline_label():
    today = date(2026, 12, 12)
    table = ranking.standings(ranking.empty_results(), today)
    proj = ranking.project(table, [], gender="M", as_of=today)
    playing = []
    ranges = []
    for index in range(8):
        key = ranking.team_key(index * 2 + 1, index * 2 + 2)
        playing.append({
            "gender": "M", "event": "Beach Elite Itapema", "team_key": key,
            "team_name": f"A{index}/B{index}", "noc": "BRA",
            "player1": index, "player2": index + 10,
        })
        ranges.append({
            "gender": "M", "team_key": key, "floor_place": 17, "ceiling_place": 17,
        })
    events = _events()
    events["gender"] = "M"
    fig = plot_race.plot_gender(
        gender="M", gender_name="men", results=ranking.empty_results(), projection=proj,
        events=events, quotas=[], today=today, best_n=12, show_challenge=False,
        playing=playing, live_ranges=ranges,
    )
    words = [artist.get_text() for artist in fig.findobj(match=lambda a: hasattr(a, "get_text"))]
    assert "17th x8" in words
    assert words.count("17th x8") == 1
    assert "17th x8 - 390 est." not in words
    assert not any("/" in word and word.endswith("est.") for word in words)
    flat = [line for line in fig.axes[0].lines if _flat_level(line) == 390]
    assert len(flat) == 1
    assert [_as_date(value) for value in flat[0].get_xdata()] == [plot_race.SERIES_START, today]
    assert round(fig.get_size_inches()[0] * plot_race.SAVE_DPI) == 2400
    assert plot_race.MIN_FONT == plot_race.LABEL_FONT == 18
    assert plot_race.TITLE_FONT == 20
    assert fig.axes[0].xaxis.get_ticklabels()[0].get_fontsize() == 18


def _busy_calendar(gender: str) -> pd.DataFrame:
    return pd.DataFrame([
        {"no": 1, "code": f"{gender}1", "name": "Beach Elite Itapema", "type": 51,
         "gender": gender, "start": date(2026, 12, 10), "end": date(2026, 12, 13),
         "country": "BR", "status": 6},
        {"no": 2, "code": f"{gender}2", "name": "Beach World Series Dubai", "type": 3,
         "gender": gender, "start": date(2027, 1, 20), "end": date(2027, 1, 24),
         "country": "UAE", "status": 1},
        {"no": 3, "code": f"{gender}3", "name": "FIVB Beach Volleyball World Championships", "type": 4,
         "gender": gender, "start": date(2027, 8, 13), "end": date(2027, 8, 22),
         "country": "NL", "status": 1},
        {"no": 4, "code": f"{gender}4", "name": "Europe", "type": 51,
         "gender": gender, "start": date(2027, 6, 1), "end": date(2027, 6, 6),
         "country": "", "status": 1},
        {"no": 5, "code": f"{gender}5", "name": "Beach Elite Doha", "type": 51,
         "gender": gender, "start": date(2027, 2, 10), "end": date(2027, 2, 14),
         "country": "QA", "status": 1},
        {"no": 6, "code": f"{gender}6", "name": "Beach Elite Recife", "type": 51,
         "gender": gender, "start": date(2027, 2, 17), "end": date(2027, 2, 21),
         "country": "BR", "status": 1},
    ])


def test_text_boxes_do_not_overlap_for_either_gender():
    today = date(2026, 12, 12)
    roster = [
        ("A/B", "BRA", 9, 1),
        ("C/D", "NED", 33, 33),
        ("Longname/Longname", "USA", 25, 25),
        ("E/F", "SUI", 9, 1),
    ] + [(f"P{index}/Q{index}", "GER", 17, 17) for index in range(6)]
    for gender, name in (("W", "women"), ("M", "men")):
        table = ranking.standings(ranking.empty_results(), today)
        proj = ranking.project(table, [], gender=gender, as_of=today)
        playing, ranges = [], []
        for index, (team, noc, floor, ceiling) in enumerate(roster):
            key = ranking.team_key(index * 2 + 1, index * 2 + 2)
            playing.append({
                "gender": gender, "event": "Beach Elite Itapema", "team_key": key,
                "team_name": team, "noc": noc, "player1": index, "player2": index + 40,
            })
            ranges.append({
                "gender": gender, "team_key": key, "floor_place": floor, "ceiling_place": ceiling,
            })
        fig = plot_race.plot_gender(
            gender=gender, gender_name=name, results=ranking.empty_results(), projection=proj,
            events=_busy_calendar(gender), quotas=[], today=today, best_n=12,
            show_challenge=False, playing=playing, live_ranges=ranges,
        )
        hits = plot_race.overlapping_texts(fig)
        assert hits == [], hits
        words = [artist.get_text() for artist in fig.findobj(match=lambda item: hasattr(item, "get_text"))]
        assert "WS Dubai" in words
        assert "Europe (TBC)" in words
        assert "Worlds NL 13-22 Aug 2027" in words
        assert "(NED)" in words and _has_cell(words, "33rd")
        assert not any(" x" in word and "est." in word for word in words)


def _as_date(value):
    return value.date() if hasattr(value, "date") else value


def _flat_level(line) -> float | None:
    ys = [float(value) for value in line.get_ydata()]
    if not ys or any(value != ys[0] for value in ys):
        return None
    return ys[0]


def _cache_rows(prefix: str, number: int, *, request_has: str | None = None):
    """Rows already on disk. Does not call VIS."""
    chosen = None
    for path in vis.CACHE_DIR.glob(f"{prefix}-{number}-*.json"):
        blob = json.loads(path.read_text(encoding="utf-8"))
        if request_has and request_has not in str(blob.get("request") or ""):
            continue
        when = float(blob.get("fetched_at") or 0)
        if chosen is None or when > chosen[0]:
            chosen = (when, blob.get("payload", {}).get("data"))
    if not chosen or not isinstance(chosen[1], list):
        return None
    return chosen[1]


def _main_draw_end(number: int):
    found = None
    for path in vis.CACHE_DIR.glob("GetBeachTournamentList-*.json"):
        blob = json.loads(path.read_text(encoding="utf-8"))
        when = float(blob.get("fetched_at") or 0)
        for row in blob.get("payload", {}).get("data") or []:
            if not isinstance(row, dict) or int(row.get("no") or 0) != number:
                continue
            if not row.get("endDateMainDraw"):
                continue
            if found is None or when > found[0]:
                found = (when, ranking._as_date(row["endDateMainDraw"]))
    return None if found is None else found[1]


def test_a_team_still_in_ranks_at_its_itapema_floor_and_counts_the_event():
    """9th is 480 team points. A team still in ties with a team out on those points."""
    today = date(2026, 12, 12)
    ranges = [
        {"gender": "W", "team_key": "1-2", "team_name": "Still/In", "noc": "BRA",
         "floor_place": 9, "ceiling_place": 1, "player1": 1, "player2": 2, "tournament_no": 1},
        {"gender": "W", "team_key": "3-4", "team_name": "Also/Ninth", "noc": "GER",
         "floor_place": 9, "ceiling_place": 9, "player1": 3, "player2": 4, "tournament_no": 1},
        {"gender": "W", "team_key": "5-6", "team_name": "Out/Low", "noc": "SUI",
         "floor_place": 17, "ceiling_place": 17, "player1": 5, "player2": 6, "tournament_no": 1},
    ]
    playing = [
        {"gender": "W", "team_key": item["team_key"], "team_name": item["team_name"],
         "noc": item["noc"], "player1": item["player1"], "player2": item["player2"]}
        for item in ranges
    ]
    table = ranking.standings(ranking.empty_results(), today)
    proj = ranking.project(table, [], gender="W", as_of=today)
    rows, _ = plot_race._race_rows(proj, playing, ranges, [], "W", today, {})
    by_name = {row["name"]: row for row in rows}
    still, ninth, low = by_name["Still/In"], by_name["Also/Ninth"], by_name["Out/Low"]
    assert still["status"] == "still in"
    assert still["points"] == 480 and still["minimum"] is True and still["events"] == 1
    assert plot_race._points_text(still["points"], still["estimated"], minimum=True) == "≥480 est."
    assert ninth["status"] == "out 9th" and ninth["points"] == 480 and ninth["events"] == 1
    assert still["rank"] == ninth["rank"] and still["tied"] and ninth["tied"]
    assert low["points"] == 390 and low["events"] == 1
    assert still["rank"] < low["rank"]
    for row in rows:
        if row["status"] != "still in":
            continue
        for other in rows:
            if str(other["status"]).startswith("out") and other["points"] <= row["points"]:
                assert row["rank"] <= other["rank"]


def test_a_running_event_is_counted_with_finished_results():
    today = date(2026, 12, 12)
    key = ranking.team_key(1, 2)
    table = ranking.standings(pd.DataFrame([_row(1, 2, "A/B", "BRA", 100)]), today,
                              min_events_mode="strict")
    proj = ranking.project(table, [], gender="W", as_of=today, min_events_mode="strict")
    ranges = [{
        "gender": "W", "team_key": key, "team_name": "A/B", "noc": "BRA",
        "floor_place": 9, "ceiling_place": 1, "player1": 1, "player2": 2, "tournament_no": 1,
    }]
    playing = [{
        "gender": "W", "team_key": key, "team_name": "A/B", "noc": "BRA", "player1": 1, "player2": 2,
    }]
    rows, _ = plot_race._race_rows(proj, playing, ranges, [], "W", today, {})
    row = next(item for item in rows if item["key"] == key)
    assert int(table.iloc[0]["n_events"]) == 1
    assert row["events"] == 2
    assert row["points"] == 480 and row["minimum"] is True
    assert row["status"] == "still in"


def test_cutoff_label_stays_inside_the_timeline_axes():
    today = date(2026, 12, 12)
    table = ranking.standings(ranking.empty_results(), today)
    proj = ranking.project(table, [], gender="W", as_of=today)
    fig = plot_race.plot_gender(
        gender="W", gender_name="women", results=ranking.empty_results(), projection=proj,
        events=_events(), quotas=[], today=today, best_n=12, show_challenge=False,
    )
    fig.canvas.draw()
    label = next(text for text in fig.axes[0].texts if "cut-off window" in text.get_text())
    assert label.get_ha() == "right"
    assert label.get_clip_on()
    renderer = fig.canvas.get_renderer()
    box = label.get_window_extent(renderer)
    left = fig.axes[0].get_window_extent(renderer)
    below = fig.axes[1].get_window_extent(renderer)
    assert box.x0 >= left.x0 - 1
    assert box.x1 <= left.x1 + 1
    assert box.y1 <= left.y1 + 1
    assert below.y1 <= left.y0 + 2


def test_current_itapema_still_in_teams_rank_by_the_floor():
    """The cached Itapema draws, read from disk. No VIS request."""
    today = date(2026, 12, 12)
    checked = 0
    points_for = estimates.team_points()
    for number, gender in ((9582, "M"), (9583, "W")):
        teams = _cache_rows("GetBeachTeamList", number, request_has="IsInMainDraw")
        matches = _cache_rows("GetBeachMatchList", number)
        end = _main_draw_end(number)
        if not teams or not matches or end is None:
            continue
        event = pd.Series({
            "no": number, "name": "Beach Elite Itapema", "gender": gender, "type": 51,
        })
        live = estimates.estimates_for_event(
            event, matches, teams, estimates.Catalogue(), today,
        )
        assert live
        table = ranking.standings(ranking.empty_results(), today)
        proj = ranking.project(table, [], gender=gender, as_of=today)
        playing = [{
            "gender": gender, "team_key": item["team_key"], "team_name": item.get("team_name"),
            "noc": item.get("noc"), "player1": item.get("player1"), "player2": item.get("player2"),
            "tournament_no": number,
        } for item in live if item.get("floor_place") != item.get("ceiling_place")]
        rows, _ = plot_race._race_rows(proj, playing, live, [], gender, today, {})
        by_key = {item["team_key"]: item for item in live}
        still = [row for row in rows if row["status"] == "still in"]
        if not still:
            # The cached draw is complete (Itapema finished on 13 Dec 2026).
            continue
        for row in still:
            floor = int(by_key[row["key"]]["floor_place"])
            assert row["points"] == points_for[floor]
            assert row["minimum"] is True
            assert row["events"] >= 1
            assert plot_race._points_text(
                row["points"], row["estimated"], minimum=True,
            ) == f"≥{int(row['points'])} est."
            for other in rows:
                if str(other["status"]).startswith("out") and other["points"] is not None and other["points"] <= row["points"]:
                    assert row["rank"] <= other["rank"]
        open_floor = min(int(by_key[row["key"]]["floor_place"]) for row in still)
        main = [row for row in still if int(by_key[row["key"]]["floor_place"]) == open_floor]
        assert main and {row["points"] for row in main} == {points_for[open_floor]}
        events = pd.DataFrame([{
            "no": number, "code": "ITAP", "name": "Beach Elite Itapema", "type": 51,
            "gender": gender, "start": date(2026, 12, 10), "end": end,
            "country": "BR", "status": 6,
        }])
        fig = plot_race.plot_gender(
            gender=gender, gender_name="men" if gender == "M" else "women",
            results=ranking.empty_results(), projection=proj, events=events, quotas=[],
            today=today, best_n=12, show_challenge=False, playing=playing, live_ranges=live,
        )
        drawn = [
            line for line in fig.axes[0].lines
            if line.get_linestyle() == "--" and _flat_level(line) in (660, 480, 390, 300, 256)
        ]
        assert drawn
        for line in drawn:
            assert [_as_date(value) for value in line.get_xdata()] == [plot_race.SERIES_START, today]
        checked += 1
    if checked == 0:
        pytest.skip("no Itapema cache with teams still in")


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
    assert saved.iloc[0]["as_of"] == today.isoformat()
    assert plot_race.append_projections(path, today + timedelta(days=1), {"W": proj}) == "appended"
    assert len(pd.read_csv(path)) == 2
    old = tmp_path / "old_projections.csv"
    pd.DataFrame(columns=plot_race.PROJECTION_COLUMNS).rename(columns={"as_of": "run_date"}).to_csv(old, index=False)
    assert plot_race.append_projections(old, today, {}) == "empty"
    assert list(pd.read_csv(old).columns) == plot_race.PROJECTION_COLUMNS


def _limit_row(noc: str, rank: int, *, qualified: bool = False, status: str | None = None,
               points: int | None = None) -> dict:
    return {
        "name": f"{noc}-{rank}",
        "noc": noc,
        "rank": rank,
        "points": points if points is not None else 1000 - rank,
        "qualified": qualified,
        "projection_status": status,
        "country_out": False,
        "tied": False,
    }


def test_country_limit_marks_the_team_that_is_certainly_out():
    bra = [_limit_row("BRA", 1), _limit_row("BRA", 2), _limit_row("BRA", 3)]
    plot_race._mark_country_limits(bra)
    assert [plot_race._olympic_mark(row) for row in bra] == ["", "", "✗"]

    usa = [_limit_row("USA", 4), _limit_row("USA", 9)]
    plot_race._mark_country_limits(usa)
    assert [plot_race._olympic_mark(row) for row in usa] == ["", "✗"]

    tied = [_limit_row("USA", 2), _limit_row("USA", 2), _limit_row("USA", 2)]
    plot_race._mark_country_limits(tied)
    assert [plot_race._olympic_mark(row) for row in tied] == ["", "", ""]

    # The star does not use a ranking slot, so the two others stay inside the limit of 2.
    starred = [
        _limit_row("BRA", 1, qualified=True),
        _limit_row("BRA", 2),
        _limit_row("BRA", 5),
    ]
    plot_race._mark_country_limits(starred)
    assert [plot_race._olympic_mark(row) for row in starred] == ["★", "", ""]

    below = [_limit_row("GER", 20), _limit_row("GER", 21), _limit_row("GER", 40)]
    plot_race._mark_country_limits(below)
    assert [row["country_out"] for row in below] == [False, False, True]


class _Cut:
    def __init__(self, cut, places=14):
        self.cut_points = cut
        self.places = places


def test_cut_row_counts_skipped_teams_and_a_straddling_tie():
    rows = [
        _limit_row("BRA", 1, points=100),
        _limit_row("BRA", 2, points=99),
        _limit_row("BRA", 3, points=98),
        _limit_row("USA", 4, points=97),
        _limit_row("USA", 5, points=96),
        _limit_row("SUI", 6, points=95, qualified=True),
    ]
    for index in range(11):
        rows.append(_limit_row(f"N{index}", 7 + index, points=90 - index))
    plot_race._mark_country_limits(rows)
    shown = plot_race._with_cut_row(rows, _Cut(50))
    assert shown[17].get("cut") is True
    assert not any(row.get("cut") for row in shown[:17])

    tied = [_limit_row(f"C{index}", index + 1, points=200 - index) for index in range(13)]
    tied.extend(_limit_row(f"T{index}", 14, points=100) for index in range(3))
    plot_race._mark_country_limits(tied)
    shown = plot_race._with_cut_row(tied, _Cut(100))
    assert [row.get("cut") is True for row in shown].index(True) == 16

    blank = [_limit_row("BRA", 1, points=None)]
    blank[0]["rank"] = None
    plot_race._mark_country_limits(blank)
    assert plot_race._with_cut_row(blank, _Cut(None)) == blank
    assert not any(row.get("cut") for row in plot_race._with_cut_row(blank, _Cut(10)))


def test_points_column_marks_estimates_and_never_prints_a_missing_zero():
    assert plot_race._points_cell({"points": 480, "estimated": True, "minimum": False}) == "480 est."
    assert plot_race._points_cell({"points": 480, "estimated": True, "minimum": True}) == "≥480 est."
    assert plot_race._points_cell({"points": None, "estimated": False}) == "—"
    assert plot_race._points_cell({}) == "—"
    assert "0" not in plot_race._points_cell({"points": None})

    today = date(2026, 12, 12)
    table = ranking.standings(ranking.empty_results(), today)
    proj = ranking.project(table, [], gender="W", as_of=today)
    fig = plot_race.plot_gender(
        gender="W", gender_name="women", results=ranking.empty_results(), projection=proj,
        events=pd.DataFrame(), quotas=[], today=today, best_n=12, show_challenge=False,
    )
    words = [artist.get_text() for artist in fig.findobj(match=lambda item: hasattr(item, "get_text"))]
    assert "Points" in words
    assert "Beach Elite" not in words and "Event" not in words
    assert "USA host place" not in words
    assert plot_race._LEGEND in words


def test_event_header_is_the_short_event_name():
    short = plot_race.short_event_name
    assert short("Beach Elite Itapema", vis.TYPE_BEACH_ELITE) == "Elite Itapema"
    assert short("Beach Elite Joao Pessoa ", vis.TYPE_BEACH_ELITE) == "Elite J. Pessoa"
    assert short("Beach Elite Saquarema", vis.TYPE_BEACH_ELITE) == "Elite Saquarema"
    assert short("Beach Elite - Hamburg", vis.TYPE_BEACH_ELITE) == "Elite Hamburg"
    assert short("Beach Elite - Europe ", vis.TYPE_BEACH_ELITE) == "Elite Europe"
    assert short("Beach World Series Dubai", vis.TYPE_WORLD_SERIES) == "WS Dubai"
    assert short("FIVB Beach Volleyball World Championships ", vis.TYPE_WORLD_CHAMPS, "NL") == "Worlds NL"
    for name in ("Beach Elite Something Very Long Indeed", "Beach Elite Supercalifragilistic"):
        text = short(name, vis.TYPE_BEACH_ELITE)
        assert len(text) <= 15 and text.endswith(".")
    focus = {"type": vis.TYPE_BEACH_ELITE, "no": 1, "running": True, "name": "Beach Elite Itapema"}
    assert plot_race.event_column_header(focus) == "Elite Itapema"
    assert plot_race.event_column_header({"type": vis.TYPE_BEACH_ELITE, "no": 1}) == "Beach Elite"


def test_event_cell_shows_place_then_event_points():
    cell = plot_race._event_cell
    assert cell({"event_cell": "9th", "event_points": 480}) == "9th · 480"
    assert cell({"event_cell": "in", "event_points": 660, "event_minimum": True}) == "in · ≥660"
    assert cell({"event_cell": "33rd", "event_points": None}) == "33rd"
    assert cell({"event_cell": "", "event_points": 480}) == ""
    assert "est." not in cell({"event_cell": "9th", "event_points": 480, "estimated": True})
    assert " 0" not in cell({"event_cell": "17th"})


def test_no_table_text_runs_off_the_figure():
    """Five columns in three blocks are too wide at 18 pt: the table falls back to two blocks."""
    today = date(2026, 12, 12)
    roster = [(f"Longname{i}/Longname{i}", "USA" if i % 3 else "BRA", 9 + (i // 8) * 8, 9 + (i // 8) * 8)
              for i in range(40)]
    for gender, name in (("W", "women"), ("M", "men")):
        table = ranking.standings(ranking.empty_results(), today)
        proj = ranking.project(table, [], gender=gender, as_of=today)
        playing, ranges = [], []
        for index, (team, noc, floor, ceiling) in enumerate(roster):
            key = ranking.team_key(index * 2 + 1, index * 2 + 2)
            playing.append({
                "gender": gender, "event": "Beach Elite Itapema", "team_key": key,
                "team_name": team, "noc": noc, "player1": index, "player2": index + 100,
            })
            ranges.append({"gender": gender, "team_key": key, "floor_place": floor,
                           "ceiling_place": ceiling})
        fig = plot_race.plot_gender(
            gender=gender, gender_name=name, results=ranking.empty_results(), projection=proj,
            events=_busy_calendar(gender), quotas=[], today=today, best_n=12,
            show_challenge=False, playing=playing, live_ranges=ranges,
        )
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        width = fig.bbox.width
        for artist in fig.findobj(match=lambda item: hasattr(item, "get_text")):
            if not artist.get_text() or not artist.get_visible():
                continue
            box = artist.get_window_extent(renderer)
            assert box.x0 >= -1 and box.x1 <= width + 1, artist.get_text()
        assert plot_race.overlapping_texts(fig) == []


def test_qualified_team_from_a_finished_unofficial_event_is_one_row():
    """Itapema after VIS marked it Finished: nobody on court, points still estimated."""
    today = date(2026, 12, 14)
    table = ranking.standings(ranking.empty_results(), today)
    proj = ranking.project(table, [], gender="M", as_of=today)
    quota = ranking.Quota("M", frozenset((3, 4)), "BRA", "continental", date(2026, 9, 6),
                          "Andre/Renato", "South America")
    ranges = [{
        "gender": "M", "tournament_no": 9582, "team_key": ranking.team_key(3, 4),
        "team_name": "Andre/Renato", "noc": "BRA", "player1": 3, "player2": 4,
        "floor_place": 5, "ceiling_place": 5,
    }]
    rows, _ = plot_race._race_rows(proj, [], ranges, [quota], "M", today, {})
    assert len(rows) == 1
    assert rows[0]["qualified"] and rows[0]["event_cell"] == "5th"


def test_series_starts_flat_at_the_first_result_not_at_zero():
    today = date(2026, 12, 15)
    results = pd.DataFrame([_row(1, 2, "A/B", "BRA", 480)])
    results["date"] = date(2026, 12, 13)
    key = ranking.team_key(1, 2)
    xs, ys = plot_race._cumulative(results, key, [date(2026, 12, 13)], 12, today)
    assert 0 not in ys
    assert xs[0] == date(2026, 12, 13) and ys == [480, 480]


def test_every_noc_in_the_map_has_a_flag_file():
    import flags

    missing = [noc for noc in flags.NOC_TO_ISO if flags.flag_path(noc) is None]
    assert missing == []
    assert flags.flag_image("XXX") is None

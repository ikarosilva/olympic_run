"""Generated files keep a fixed name. The date is inside the figure or the CSV."""
import matplotlib
matplotlib.use("Agg")

from datetime import date
from pathlib import Path

import pandas as pd

import plot_team_stats
import plot_timeline
import plot_weather
import rules

ROOT = Path(__file__).resolve().parents[2]
AS_OF = date(2026, 12, 12)


def _text(fig) -> str:
    return " ".join(artist.get_text() for artist in fig.findobj(match=lambda item: hasattr(item, "get_text")))


def test_the_as_of_label_is_the_utc_day_in_the_figure():
    assert rules.as_of_label(AS_OF) == "as of 12 Dec 2026"


def test_output_names_have_no_date():
    assert plot_timeline.TIMELINE.name == "timeline.png"
    assert plot_timeline.CALENDAR.name == "calendar.csv"
    assert plot_team_stats.EVENT_PLOT.name == "team_stats_event.png"
    assert plot_team_stats.SEASON_PLOT.name == "team_stats_season.png"
    assert plot_weather.OUTPUT.joinpath("weather_explore.png").name == "weather_explore.png"
    assert plot_weather.OUTPUT.joinpath("weather_timeline_9582.png").name == "weather_timeline_9582.png"


def test_the_timeline_and_calendar_carry_the_run_date(tmp_path):
    events = pd.DataFrame([{
        "key": "ITAPEMA", "category": "Beach Elite", "type": 51,
        "start": date(2026, 12, 10), "end": date(2026, 12, 13),
        "label": "Itapema", "name": "Beach Elite Itapema", "country": "BR",
    }])
    fig = plot_timeline.plot(events, AS_OF, show_challenge=False)
    assert "LA 2028 Timeline - 12 Dec 2026" in _text(fig)
    path = tmp_path / "calendar.csv"
    plot_timeline.write_calendar(events, AS_OF, path)
    saved = pd.read_csv(path)
    assert "key" not in saved.columns
    assert list(saved["as_of"]) == ["2026-12-12"]


def test_stat_and_weather_figures_say_as_of(tmp_path):
    teams = pd.DataFrame({
        "team_no": [1, 1],
        "spikeTotal": [10, 8],
        "spikePoint": [4, 3],
        "spikeFault": [1, 1],
        "serveTotal": [10, 8],
        "serveFault": [1, 2],
        "event_points": [390, 390],
        "match_no": [1, 2],
    })
    event = plot_team_stats.plot_event(teams, "Tournament 1", tmp_path / "team_stats_event.png", AS_OF)
    season = plot_team_stats.plot_season(teams, tmp_path / "team_stats_season.png", AS_OF)
    assert "as of 12 Dec 2026" in _text(event)
    assert "as of 12 Dec 2026" in _text(season)
    hours = pd.DataFrame({
        "time": [pd.Timestamp("2026-12-12T15:00:00Z")],
        "temperature_2m": [28.0],
        "wbgt": [27.0],
        "wind_speed_10m": [3.0],
        "wind_gusts_10m": [5.0],
    })
    matches = pd.DataFrame({"utc": ["2026-12-12T15:00:00+00:00"]})
    weather = plot_weather.plot_timeline(9582, hours, matches, tmp_path / "weather_timeline_9582.png", AS_OF)
    assert "as of 12 Dec 2026" in _text(weather)
    compared = pd.DataFrame({
        "wind_speed_10m": [3.0], "serve_error": [0.1], "attack_eff": [0.3], "wbgt": [27.0],
    })
    plot_weather.plot_explore(compared, tmp_path / "weather_explore.png", AS_OF)
    assert (tmp_path / "weather_explore.png").stat().st_size > 1000


def test_the_workflow_artifact_is_dated_and_fails_when_output_is_empty():
    text = (ROOT / ".github" / "workflows" / "update.yml").read_text(encoding="utf-8")
    assert "path: la2028/output/" in text
    assert "if-no-files-found: error" in text
    assert "name: la28-output-${{ steps.stamp.outputs.day }}" in text
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "la2028/output/*" in ignored
    assert "!la2028/output/validate_paris.md" in ignored

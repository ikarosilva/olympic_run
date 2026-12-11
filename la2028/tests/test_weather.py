"""Weather join. WBGT is not computed. No network."""
from datetime import date, datetime, timezone

import pandas as pd

import weather


def test_wbgt_is_not_computed():
    assert weather.WBGT_STATUS == "not_computed"
    assert not hasattr(weather, "estimated_globe_c")
    assert not hasattr(weather, "estimated_wbgt")


def test_nearest_hour_picks_the_closer_stamp():
    stamps = [
        datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 11, 16, 0, tzinfo=timezone.utc),
    ]
    moment = datetime(2026, 12, 11, 15, 20, tzinfo=timezone.utc)
    assert weather.nearest_hour(moment, stamps) == stamps[0]


def test_match_weather_joins_the_nearest_hour():
    hours = pd.DataFrame({
        "time": pd.to_datetime(["2026-12-11T15:00:00Z", "2026-12-11T16:00:00Z"], utc=True),
        "temperature_2m": [30.0, 31.0],
        "wet_bulb_temperature_2m": [22.0, 23.0],
        "shortwave_radiation": [0.0, 0.0],
        "wind_speed_10m": [2.0, 2.0],
    })
    matches = [{"no": 5, "utcDate": "2026-12-11", "utcTime": "15:20:00"}]
    joined = weather.match_weather(matches, hours)
    assert int(joined.iloc[0]["match_no"]) == 5
    assert joined.iloc[0]["temperature_2m"] == 30.0
    assert joined.iloc[0]["wet_bulb_temperature_2m"] == 22.0
    assert pd.isna(joined.iloc[0]["wbgt"])
    assert joined.iloc[0]["wbgt_status"] == "not_computed"
    assert joined.iloc[0]["weather_source"] == "Weather data by Open-Meteo.com"


def test_missing_coordinates_do_not_call_the_api(monkeypatch):
    venues = pd.DataFrame([{"tournament_no": 1, "latitude": None, "longitude": None}])
    called = []
    monkeypatch.setattr(weather, "fetch_hourly", lambda *args, **kwargs: called.append(1))
    path = weather.save_tournament_weather(
        1, [{"no": 1, "utcDate": "2026-12-11"}], date(2026, 12, 11), venues,
    )
    assert path is None
    assert called == []

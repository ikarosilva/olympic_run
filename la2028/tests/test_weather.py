"""Weather join and estimated WBGT. No network."""
from datetime import date, datetime, timezone

import pandas as pd
import pytest

import weather


def test_iso_wbgt_uses_the_outdoor_weights():
    # 0.7*26.06 + 0.2*47.76 + 0.1*31 = 30.908
    # The components are from a published worked example. This checks the weights.
    assert weather.iso_wbgt(31, 26.06, 47.76) == pytest.approx(30.894, abs=0.001)


def test_globe_equals_air_temperature_without_sun():
    assert weather.estimated_globe_c(28.0, 0, 3.0) == 28.0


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
    assert joined.iloc[0]["estimated_wbgt"] == pytest.approx(weather.iso_wbgt(30, 22, 30))


def test_missing_coordinates_do_not_call_the_api(monkeypatch):
    venues = pd.DataFrame([{"tournament_no": 1, "latitude": None, "longitude": None}])
    called = []
    monkeypatch.setattr(weather, "fetch_hourly", lambda *args, **kwargs: called.append(1))
    path = weather.save_tournament_weather(
        1, [{"no": 1, "utcDate": "2026-12-11"}], date(2026, 12, 11), venues,
    )
    assert path is None
    assert called == []

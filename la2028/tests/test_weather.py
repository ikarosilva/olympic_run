"""Weather join and Liljegren WBGT. No network."""
import math
from datetime import date, datetime, timezone

import pandas as pd
import pytest
from thermofeel import calculate_relative_humidity_percent

import weather


def test_solar_zenith_matches_the_nrel_spa_example():
    # Reda and Andreas (2004) / NREL SPA: 2003-10-17 19:30:30 UTC,
    # 39.742476 N, 105.1786 W, zenith 50.11162 degrees.
    moment = datetime(2003, 10, 17, 19, 30, 30, tzinfo=timezone.utc)
    cosine = weather.cos_solar_zenith(moment, 39.742476, -105.1786)
    zenith = math.degrees(math.acos(cosine))
    assert zenith == pytest.approx(50.11162, abs=0.5)


def test_liljegren_wbgt_matches_thermofeel_baseline():
    # First row of thermofeel 2.3.0 tests/thermofeel_testcases.csv and the
    # matching tests/wbgt_liljegren.csv value (Kelvin). Their test converts
    # the hourly accumulated fluxes by dividing by 3600.
    humidity = float(calculate_relative_humidity_percent(310.0, 280.0))
    found = weather.model_wbgt(
        310.0 - 273.15, humidity, 2.0, 604146.4934 / 3600,
        (374150.1613 / 604146.4934) * (604146.4934 / 3600),
        1013.25, 0.5,
    )
    assert found["wbgt_status"] == "computed"
    assert found["wbgt_label"] == weather.WBGT_LABEL
    assert found["wbgt"] + 273.15 == pytest.approx(298.4340833516603, abs=1e-6)


def test_sunny_globe_stays_in_a_realistic_range_and_brackets_wbgt():
    # 1000 W/m2 and a 0.5 m/s wind. The unpublished globe formula this replaced
    # put the globe about 45 C above the air.
    found = weather.model_wbgt(30.0, 40.0, 0.5, 1000.0, 800.0, 1013.25, 0.8)
    gap = found["globe_c"] - 30.0
    assert 5.0 < gap < 40.0
    assert found["natural_wet_bulb_c"] <= found["wbgt"] <= found["globe_c"]


def test_night_globe_stays_close_to_air_temperature():
    found = weather.model_wbgt(30.0, 40.0, 1.0, 0.0, 0.0, 1013.25, -0.2)
    assert abs(found["globe_c"] - 30.0) < 3.0


def test_missing_pressure_does_not_invent_a_wbgt():
    found = weather.model_wbgt(30.0, 40.0, 1.0, 1000.0, 800.0, None, 0.8)
    assert found["wbgt_status"] == "missing input"
    assert found["wbgt"] is None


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
        "relative_humidity_2m": [50.0, 50.0],
        "direct_radiation": [0.0, 0.0],
        "surface_pressure": [1013.0, 1013.0],
    })
    matches = [{"no": 5, "utcDate": "2026-12-11", "utcTime": "15:20:00"}]
    joined = weather.match_weather(matches, hours, latitude=-27.14, longitude=-48.59)
    assert int(joined.iloc[0]["match_no"]) == 5
    assert joined.iloc[0]["temperature_2m"] == 30.0
    assert joined.iloc[0]["wet_bulb_temperature_2m"] == 22.0
    assert joined.iloc[0]["wbgt_status"] == "computed"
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

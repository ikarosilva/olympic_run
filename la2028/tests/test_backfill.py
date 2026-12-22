import backfill


def test_a_located_draw_without_weather_is_not_frozen():
    located = {"tournament": [{"lat": -22.9}], "weather_hourly": []}
    assert backfill.missing_weather(located)
    assert not backfill.missing_weather({"tournament": [{"lat": -22.9}], "weather_hourly": [{"t": 1}]})
    # No venue location: there is no weather to wait for.
    assert not backfill.missing_weather({"tournament": [{"lat": ""}], "weather_hourly": []})


def test_stop_names_map_to_a_city():
    assert backfill.stop_city("BPT Elite João Pessoa") == ("João Pessoa", "BR", False)
    assert backfill.stop_city("BPT Challenge Yucatan")[2] is True  # city assumed
    assert backfill.stop_city("Some New Stop") is None

"""Hourly weather at a venue, joined to match times.

WBGT is the Liljegren et al. 2008 model via thermofeel.calculate_wbgt_liljegren
(Apache-2.0). wet_bulb_temperature_2m from Open-Meteo stays the psychrometric
wet bulb. natural_wet_bulb_c and globe_c are the Liljegren sensor temperatures.

Data licence: CC BY 4.0. Attribution: Weather data by Open-Meteo.com
https://open-meteo.com/
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from thermofeel import calculate_wbgt_liljegren, calculate_wind_speed_2m_liljegren, scale_windspeed
from thermofeel.liljegren import CZA_MIN, MIN_WIND_10M, solve_globe, solve_wetbulb

import vis

HERE = Path(__file__).parent
VENUES = HERE / "data" / "venues.csv"
WEATHER_DIR = HERE / "data" / "weather"

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
HOURLY = ",".join([
    "temperature_2m",
    "relative_humidity_2m",
    "dew_point_2m",
    "wind_speed_10m",
    "wind_gusts_10m",
    "wind_direction_10m",
    "shortwave_radiation",
    "direct_radiation",
    "diffuse_radiation",
    "cloud_cover",
    "wet_bulb_temperature_2m",
    "surface_pressure",
])
# Recent dates stay on the forecast API (it can look back a few days). Older
# dates use the historical archive. Five days is inside the archive delay.
ARCHIVE_LAG_DAYS = 5
# Required credit for the CC BY 4.0 licence: https://open-meteo.com/en/licence
ATTRIBUTION = "Weather data by Open-Meteo.com"
# thermofeel 2.3.0. "liljegren" is the KNMI stability-dependent power law
# (Liljegren et al. 2008): 10 m wind times (2/10)**p. "brode" is
# thermofeel.scale_windspeed, a log profile with roughness length 0.01 m
# (Bröde et al. 2012, doi:10.1007/s00484-011-0454-1). The WBGT function expects
# 10 m wind and scales it itself, so this setting is passed through and the
# wind is not scaled twice.
WIND_SCALING = "liljegren"
WBGT_LABEL = "modelled WBGT (Liljegren 2008, via thermofeel)"


def load_venues(path: Path | None = None) -> pd.DataFrame:
    frame = pd.read_csv(path or VENUES)
    for column in ("latitude", "longitude"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame


def nearest_hour(moment: datetime, times: list[datetime]) -> datetime | None:
    if not times:
        return None
    return min(times, key=lambda stamp: abs(stamp - moment))


def _cache_path(kind: str, lat: float, lon: float, start: date, end: date) -> Path:
    # v2 adds surface_pressure. Older cache files do not have it.
    name = f"openmeteo-v2-{kind}-{lat:.4f}-{lon:.4f}-{start}-{end}.json"
    return vis.CACHE_DIR / name


def _get_json(url: str, params: dict) -> dict:
    response = requests.get(url, params=params, headers={"User-Agent": vis.USER_AGENT}, timeout=60)
    response.raise_for_status()
    payload = response.json()
    if "hourly" not in payload:
        raise RuntimeError("Open-Meteo response has no hourly data")
    return payload


def fetch_hourly(lat: float, lon: float, start: date, end: date, today: date) -> dict:
    """Hourly Open-Meteo JSON, cached under la2028/data/cache/.

    A failed request is not cached.
    """
    use_archive = end < today - timedelta(days=ARCHIVE_LAG_DAYS)
    kind = "archive" if use_archive else "forecast"
    path = _cache_path(kind, lat, lon, start, end)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": HOURLY,
        "timezone": "UTC",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "wind_speed_unit": "ms",
    }
    payload = _get_json(ARCHIVE_URL if use_archive else FORECAST_URL, params)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    tmp.replace(path)
    return payload


def hourly_frame(payload: dict) -> pd.DataFrame:
    hourly = payload["hourly"]
    frame = pd.DataFrame(hourly)
    frame["time"] = pd.to_datetime(frame["time"], utc=True)
    return frame


def cos_solar_zenith(moment: datetime, latitude: float, longitude: float) -> float:
    """Cosine of the solar zenith angle at a UTC time and location.

    thermofeel does not include a solar-position helper. These are the NOAA
    solar-calculator equations (fractional year, equation of time, declination,
    hour angle): https://gml.noaa.gov/grad/solcalc/solareqns.PDF
    Longitude is degrees east. The result is not clipped to the daytime range.
    """
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)
    doy = moment.timetuple().tm_yday
    hour = moment.hour + moment.minute / 60 + moment.second / 3600
    gamma = 2 * math.pi / 365 * (doy - 1 + (hour - 12) / 24)
    eqtime = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma)
        - 0.040849 * math.sin(2 * gamma)
    )
    decl = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma)
        + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma)
        + 0.00148 * math.sin(3 * gamma)
    )
    time_offset = eqtime + 4 * longitude
    hour_angle = math.radians((hour * 60 + time_offset) / 4 - 180)
    lat = math.radians(latitude)
    return (
        math.sin(lat) * math.sin(decl)
        + math.cos(lat) * math.cos(decl) * math.cos(hour_angle)
    )


def _finite(value) -> bool:
    if value is None:
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _wind_at_2m(wind_10m, cossza, shortwave, wind_scaling: str) -> float:
    """10 m wind to about 2 m. See WIND_SCALING. Not applied twice."""
    floored = max(float(wind_10m), float(MIN_WIND_10M))
    if wind_scaling == "liljegren":
        speed = calculate_wind_speed_2m_liljegren(floored, cossza, shortwave)
    elif wind_scaling == "brode":
        speed = scale_windspeed(floored, 2.0)
    else:
        raise ValueError(f"wind_scaling must be 'liljegren' or 'brode', got {wind_scaling!r}")
    return float(np.asarray(speed).reshape(-1)[0])


def model_wbgt(temperature_c, relative_humidity, wind_10m, shortwave, direct,
               pressure_hpa, cossza, *, wind_scaling: str = WIND_SCALING) -> dict:
    """Liljegren WBGT in Celsius, plus the natural wet bulb and globe.

    Returns blank values and a status when an input is missing. A night-time
    shortwave of 0 is a real zero, not a missing value.
    """
    blank = {
        "wbgt": None,
        "natural_wet_bulb_c": None,
        "globe_c": None,
        "wbgt_status": "missing input",
        "wbgt_label": None,
    }
    needed = (temperature_c, relative_humidity, wind_10m, shortwave, pressure_hpa, cossza)
    if not all(_finite(value) for value in needed):
        return blank
    sun = float(shortwave)
    if sun > 0 and not _finite(direct):
        return blank
    beam = 0.0 if sun <= 0 else float(direct) / sun
    air_c = float(temperature_c)
    air_k = air_c + 273.15
    humidity = float(relative_humidity)
    pressure = float(pressure_hpa)
    zenith = float(cossza)
    wbgt_k = calculate_wbgt_liljegren(
        air_k, humidity, pressure, float(wind_10m), sun, beam, zenith,
        wind_scaling=wind_scaling,
    )
    wbgt_k = float(np.asarray(wbgt_k).reshape(-1)[0])
    if not math.isfinite(wbgt_k):
        blank["wbgt_status"] = "not converged"
        return blank
    speed = _wind_at_2m(wind_10m, zenith, sun, wind_scaling)
    fraction = 0.0 if zenith < float(CZA_MIN) else min(max(beam, 0.0), 0.9)
    rh_frac = humidity / 100.0
    globe = float(solve_globe(air_k, rh_frac, pressure, speed, sun, fraction, zenith))
    wet = float(solve_wetbulb(air_k, rh_frac, pressure, speed, sun, fraction, zenith, 1.0))
    if not (math.isfinite(globe) and math.isfinite(wet)):
        blank["wbgt_status"] = "not converged"
        return blank
    return {
        "wbgt": wbgt_k - 273.15,
        "natural_wet_bulb_c": wet,
        "globe_c": globe,
        "wbgt_status": "computed",
        "wbgt_label": WBGT_LABEL,
    }


def match_weather(matches: list[dict], hours: pd.DataFrame, *,
                  latitude: float | None = None, longitude: float | None = None) -> pd.DataFrame:
    """One row per match: the hourly values closest to UtcDate/UtcTime."""
    stamps = list(hours["time"])
    rows = []
    located = _finite(latitude) and _finite(longitude)
    for match in matches:
        day, clock = match.get("utcDate"), match.get("utcTime") or "00:00:00"
        if not day:
            continue
        try:
            moment = datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        chosen = nearest_hour(moment, stamps)
        if chosen is None:
            continue
        rec = hours.loc[hours["time"] == chosen].iloc[0].to_dict()
        rec["match_no"] = int(match["no"])
        rec["utc"] = moment.isoformat()
        if not located:
            modelled = {
                "wbgt": None, "natural_wet_bulb_c": None, "globe_c": None,
                "wbgt_status": "missing location", "wbgt_label": None,
            }
            rec["cos_solar_zenith"] = None
        else:
            zenith = cos_solar_zenith(moment, float(latitude), float(longitude))
            rec["cos_solar_zenith"] = zenith
            modelled = model_wbgt(
                rec.get("temperature_2m"), rec.get("relative_humidity_2m"),
                rec.get("wind_speed_10m"), rec.get("shortwave_radiation"),
                rec.get("direct_radiation"), rec.get("surface_pressure"), zenith,
            )
        rec.update(modelled)
        rec["weather_source"] = ATTRIBUTION
        rows.append(rec)
    return pd.DataFrame(rows)


def daily_summary(match_rows: pd.DataFrame) -> pd.DataFrame:
    if match_rows is None or match_rows.empty:
        return pd.DataFrame()
    frame = match_rows.copy()
    frame["day"] = pd.to_datetime(frame["utc"]).dt.date
    return frame.groupby("day", as_index=False).agg(
        temperature_2m_mean=("temperature_2m", "mean"),
        wet_bulb_temperature_2m_mean=("wet_bulb_temperature_2m", "mean"),
        relative_humidity_2m_mean=("relative_humidity_2m", "mean"),
        wind_speed_10m_max=("wind_speed_10m", "max"),
        shortwave_radiation_mean=("shortwave_radiation", "mean"),
        cloud_cover_mean=("cloud_cover", "mean"),
        wbgt_mean=("wbgt", "mean"),
        matches=("match_no", "nunique"),
    ).assign(weather_source=ATTRIBUTION)


def save_tournament_weather(tournament_no: int, matches: list[dict], today: date,
                            venues: pd.DataFrame | None = None) -> Path | None:
    """Write la2028/data/weather/<tournament>.csv. None when the venue has no coordinates."""
    venues = load_venues() if venues is None else venues
    row = venues.loc[venues["tournament_no"] == int(tournament_no)]
    if row.empty or pd.isna(row.iloc[0]["latitude"]) or pd.isna(row.iloc[0]["longitude"]):
        return None
    dates = []
    for match in matches:
        if match.get("utcDate"):
            dates.append(date.fromisoformat(str(match["utcDate"])[:10]))
    if not dates:
        return None
    payload = fetch_hourly(
        float(row.iloc[0]["latitude"]), float(row.iloc[0]["longitude"]),
        min(dates), max(dates), today,
    )
    hours = hourly_frame(payload)
    joined = match_weather(
        matches, hours,
        latitude=float(row.iloc[0]["latitude"]),
        longitude=float(row.iloc[0]["longitude"]),
    )
    dest = WEATHER_DIR / f"{int(tournament_no)}.csv"
    dest.parent.mkdir(parents=True, exist_ok=True)
    joined.to_csv(dest, index=False)
    daily_summary(joined).to_csv(WEATHER_DIR / f"{int(tournament_no)}_daily.csv", index=False)
    return dest

"""Hourly weather at a venue, joined to match times.

Open-Meteo has no WBGT variable. wet_bulb_temperature_2m is a psychrometric wet
bulb, not the natural wet bulb in ISO 7243. WBGT is not computed until a cited
method is in place (Liljegren et al. 2008, J. Occup. Environ. Hyg. 5:645-655,
is the usual model). The stored field is blank and wbgt_status is not_computed.

Data licence: CC BY 4.0. Attribution: Weather data by Open-Meteo.com
https://open-meteo.com/
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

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
])
# Recent dates stay on the forecast API (it can look back a few days). Older
# dates use the historical archive. Five days is inside the archive delay.
ARCHIVE_LAG_DAYS = 5
# Required credit for the CC BY 4.0 licence: https://open-meteo.com/en/licence
ATTRIBUTION = "Weather data by Open-Meteo.com"


def load_venues(path: Path | None = None) -> pd.DataFrame:
    frame = pd.read_csv(path or VENUES)
    for column in ("latitude", "longitude"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame


# WBGT is intentionally not calculated. A previous globe estimate
# (air + shortwave/(40*wind)) was not from a published source and overstated
# the globe-air gap in strong sun. Liljegren et al. 2008 is the method to use
# once it is implemented or a library is approved. Do not fill this from the
# psychrometric wet bulb.
WBGT_STATUS = "not_computed"


def nearest_hour(moment: datetime, times: list[datetime]) -> datetime | None:
    if not times:
        return None
    return min(times, key=lambda stamp: abs(stamp - moment))


def _cache_path(kind: str, lat: float, lon: float, start: date, end: date) -> Path:
    name = f"openmeteo-{kind}-{lat:.4f}-{lon:.4f}-{start}-{end}.json"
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


def match_weather(matches: list[dict], hours: pd.DataFrame) -> pd.DataFrame:
    """One row per match: the hourly values closest to UtcDate/UtcTime."""
    stamps = list(hours["time"])
    rows = []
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
        rec["wbgt"] = None
        rec["wbgt_status"] = WBGT_STATUS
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
    joined = match_weather(matches, hours)
    dest = WEATHER_DIR / f"{int(tournament_no)}.csv"
    dest.parent.mkdir(parents=True, exist_ok=True)
    joined.to_csv(dest, index=False)
    daily_summary(joined).to_csv(WEATHER_DIR / f"{int(tournament_no)}_daily.csv", index=False)
    return dest

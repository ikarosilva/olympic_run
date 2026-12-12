"""Weather timelines and an exploratory stats comparison. Not part of the ranking.

Usage (from the repo root):
    python la2028/plot_weather.py

Writes la2028/output/weather_timeline_<tournament>.png and
la2028/output/weather_explore.png.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import rules
import stats
import weather

HERE = Path(__file__).parent
OUTPUT = HERE / "output"
NOTE = "Exploratory, small samples. Not a ranking result."


def _stamp(value) -> datetime:
    moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def hourly_series(tournament_no: int, today: date, venues: pd.DataFrame) -> pd.DataFrame:
    """Cached hourly weather with modelled WBGT. Empty when the court is unknown."""
    row = venues.loc[venues["tournament_no"] == int(tournament_no)]
    matches = pd.read_csv(weather.WEATHER_DIR / f"{int(tournament_no)}.csv")
    if row.empty or matches.empty or pd.isna(row.iloc[0]["latitude"]):
        return pd.DataFrame()
    moments = [_stamp(value) for value in matches["utc"]]
    start, end = min(moments).date(), max(moments).date()
    payload = weather.fetch_hourly(
        float(row.iloc[0]["latitude"]), float(row.iloc[0]["longitude"]),
        start, end, today,
    )
    hours = weather.hourly_frame(payload)
    rows = []
    lat, lon = float(row.iloc[0]["latitude"]), float(row.iloc[0]["longitude"])
    for rec in hours.to_dict("records"):
        moment = rec["time"].to_pydatetime()
        zenith = weather.cos_solar_zenith(moment, lat, lon)
        modelled = weather.model_wbgt(
            rec.get("temperature_2m"), rec.get("relative_humidity_2m"),
            rec.get("wind_speed_10m"), rec.get("shortwave_radiation"),
            rec.get("direct_radiation"), rec.get("surface_pressure"), zenith,
        )
        rec.update(modelled)
        rows.append(rec)
    return pd.DataFrame(rows)


def _rates(teams: pd.DataFrame) -> pd.DataFrame:
    frame = teams.copy()
    if "stats_available" in frame.columns:
        frame = frame[frame["stats_available"].fillna(False).astype(bool)]
    spike = frame["spikeTotal"]
    serve = frame["serveTotal"]
    frame["attack_eff"] = (frame["spikePoint"] - frame["spikeFault"]) / spike.where(spike > 0)
    frame["serve_error"] = frame["serveFault"] / serve.where(serve > 0)
    return frame


def explore_frame(root: Path | None = None) -> pd.DataFrame:
    """Team-match rates joined to that match's wind and modelled WBGT."""
    root = root or stats.STATS_DIR
    frames = []
    for path in sorted(root.glob("*/match_team_stats.csv")):
        teams = pd.read_csv(path)
        if teams.empty:
            continue
        tournament = int(teams["tournament_no"].iloc[0])
        weather_path = weather.WEATHER_DIR / f"{tournament}.csv"
        if not weather_path.exists():
            continue
        hours = pd.read_csv(weather_path)
        rates = _rates(teams)
        merged = rates.merge(
            hours[["match_no", "wind_speed_10m", "wbgt", "wbgt_status"]],
            on="match_no", how="inner",
        )
        frames.append(merged)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def _credit(fig) -> None:
    fig.text(0.01, 0.01, weather.ATTRIBUTION, fontsize=9, color="0.35")


def plot_timeline(tournament_no: int, hours: pd.DataFrame, matches: pd.DataFrame, path: Path,
                  as_of: date) -> plt.Figure:
    fig, axes = plt.subplots(2, 1, figsize=(12, 7), sharex=True)
    axes[0].plot(hours["time"], hours["temperature_2m"], label="Air temperature", color="tab:orange")
    axes[0].plot(hours["time"], hours["wbgt"], label=weather.WBGT_LABEL, color="tab:red")
    axes[1].plot(hours["time"], hours["wind_speed_10m"], label="Wind 10 m", color="tab:blue")
    axes[1].plot(hours["time"], hours["wind_gusts_10m"], label="Gusts", color="tab:cyan")
    for moment in matches["utc"]:
        stamp = _stamp(moment)
        axes[0].axvline(stamp, color="0.7", linewidth=0.4, zorder=0)
        axes[1].axvline(stamp, color="0.7", linewidth=0.4, zorder=0)
    axes[0].set_ylabel("Celsius")
    axes[1].set_ylabel("m/s")
    axes[0].legend(loc="upper right", fontsize=8)
    axes[1].legend(loc="upper right", fontsize=8)
    axes[0].set_title(f"Tournament {tournament_no}: match times marked")
    fig.suptitle(f"{NOTE}\n{rules.as_of_label(as_of)}")
    _credit(fig)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return fig


def plot_explore(frame: pd.DataFrame, path: Path, as_of: date) -> dict:
    panels = (
        ("wind_speed_10m", "serve_error", "Wind speed 10 m (m/s)", "Serve fault rate"),
        ("wind_speed_10m", "attack_eff", "Wind speed 10 m (m/s)", "Attack efficiency"),
        ("wbgt", "serve_error", weather.WBGT_LABEL, "Serve fault rate"),
        ("wbgt", "attack_eff", weather.WBGT_LABEL, "Attack efficiency"),
    )
    fig, axes = plt.subplots(2, 2, figsize=(12, 8))
    counts = {}
    for ax, (xname, yname, xlabel, ylabel) in zip(axes.ravel(), panels):
        usable = frame.dropna(subset=[xname, yname])
        if xname == "wbgt" and "wbgt_status" in frame.columns:
            usable = usable[usable["wbgt_status"] == "computed"]
        counts[f"{yname}_vs_{xname}"] = int(len(usable))
        ax.scatter(usable[xname], usable[yname], alpha=0.65, s=18)
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)
        ax.set_title(f"n = {len(usable)} team-matches")
    fig.suptitle(f"{NOTE}\n{rules.as_of_label(as_of)}")
    _credit(fig)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Plot match weather and an exploratory comparison")
    parser.add_argument("--today", type=date.fromisoformat, default=rules.utc_today())
    args = parser.parse_args()
    venues = weather.load_venues()
    for path in sorted(weather.WEATHER_DIR.glob("*.csv")):
        if not path.stem.isdigit():
            continue
        tournament = int(path.stem)
        matches = pd.read_csv(path)
        hours = hourly_series(tournament, args.today, venues)
        if hours.empty:
            print(f"{tournament}: no hourly weather")
            continue
        dest = OUTPUT / f"weather_timeline_{tournament}.png"
        plot_timeline(tournament, hours, matches, dest, args.today)
        print(f"timeline {tournament} -> {dest.name}")
    compared = explore_frame()
    if compared.empty:
        raise SystemExit("no matches with both stats and weather")
    explore_path = OUTPUT / "weather_explore.png"
    counts = plot_explore(compared, explore_path, args.today)
    print(f"explore -> {explore_path.name} {counts}")


if __name__ == "__main__":
    main()

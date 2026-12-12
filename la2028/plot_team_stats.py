"""Exploratory team-stat charts. Not part of the ranking race.

Usage (from the repo root):
    python la2028/plot_team_stats.py

Reads match_team_stats.csv from the archive and from output/live/ and writes
la2028/output/team_stats_event.png and team_stats_season.png.

Attack efficiency is (SpikePoint - SpikeFault) / SpikeTotal.
Serve error rate is ServeFault / ServeTotal.
NbRallies is not used. On the events checked it is not a plausible rally count.
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import archive
import rules
import stats

HERE = Path(__file__).parent
OUTPUT = HERE / "output"
EVENT_PLOT = OUTPUT / "team_stats_event.png"
SEASON_PLOT = OUTPUT / "team_stats_season.png"


def _scouted(frame: pd.DataFrame) -> pd.DataFrame:
    if "stats_available" not in frame.columns:
        return frame
    keep = frame["stats_available"].map(lambda value: str(value).strip().lower() == "true")
    return frame[keep]


def load_teams(root: Path | None = None) -> pd.DataFrame:
    roots = [root] if root is not None else [archive.configured_root(), archive.LIVE]
    frames = []
    for root in roots:
        if root is None or not root.exists():
            continue
        for path in sorted(root.glob("*/match_team_stats.csv")):
            frame = pd.read_csv(path)
            if frame.empty or "spikeTotal" not in frame.columns:
                continue
            frame = _scouted(frame)
            if frame.empty or frame["spikeTotal"].fillna(0).sum() == 0:
                continue
            points = path.parent / "teams.csv"
            if "event_points" not in frame.columns and points.is_file():
                stored = pd.read_csv(points)
                lookup = dict(zip(stored["team_key"].astype(str), stored["vis_points"]))
                frame["event_points"] = frame["team_key"].map(lookup)
            frames.append(frame)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def _rates(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    spike = out["spikeTotal"]
    serve = out["serveTotal"]
    out["attack_eff"] = (out["spikePoint"] - out["spikeFault"]) / spike.where(spike > 0)
    out["serve_error"] = out["serveFault"] / serve.where(serve > 0)
    return out


def _team_means(frame: pd.DataFrame) -> pd.DataFrame:
    rates = _rates(frame)
    grouped = rates.groupby("team_no", as_index=False).agg(
        attack_eff=("attack_eff", "mean"),
        serve_error=("serve_error", "mean"),
        event_points=("event_points", "max"),
        matches=("match_no", "nunique"),
    )
    return grouped.dropna(subset=["attack_eff"])


def plot_event(frame: pd.DataFrame, title: str, path: Path, as_of: date) -> plt.Figure:
    means = _team_means(frame).sort_values("attack_eff")
    fig, axes = plt.subplots(1, 2, figsize=(12, 6))
    axes[0].barh(means["team_no"].astype(str), means["attack_eff"], color="tab:blue")
    axes[0].set_xlabel("Attack efficiency")
    axes[0].set_ylabel("Team number")
    axes[1].barh(means["team_no"].astype(str), means["serve_error"], color="tab:orange")
    axes[1].set_xlabel("Serve error rate")
    fig.suptitle(f"{title}\n{rules.as_of_label(as_of)}")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return fig


def plot_season(frame: pd.DataFrame, path: Path, as_of: date) -> plt.Figure:
    means = _team_means(frame)
    scored = means.dropna(subset=["event_points"])
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    axes[0].scatter(scored["event_points"], scored["attack_eff"], alpha=0.75)
    axes[0].set_xlabel("Event points (EarnedPointsTeam)")
    axes[0].set_ylabel("Attack efficiency")
    axes[1].scatter(scored["event_points"], scored["serve_error"], alpha=0.75, color="tab:orange")
    axes[1].set_xlabel("Event points (EarnedPointsTeam)")
    axes[1].set_ylabel("Serve error rate")
    fig.suptitle(f"Season team means\n{rules.as_of_label(as_of)}")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return fig


def main() -> None:
    parser = argparse.ArgumentParser(description="Plot team stats for one event and the stored season")
    parser.add_argument("--today", type=date.fromisoformat, default=rules.utc_today())
    parser.add_argument("--tournament", type=int, default=9582, help="current event, men Itapema by default")
    args = parser.parse_args()
    season = load_teams()
    if season.empty:
        raise SystemExit("no team stats in the archive or the live folder")
    current = season[season["tournament_no"] == args.tournament]
    if current.empty:
        raise SystemExit(f"no stats for tournament {args.tournament}")
    plot_event(current, f"Tournament {args.tournament}: attack efficiency and serve errors",
               EVENT_PLOT, args.today)
    plot_season(season, SEASON_PLOT, args.today)
    print(f"event -> {EVENT_PLOT}")
    print(f"season -> {SEASON_PLOT}")


if __name__ == "__main__":
    main()

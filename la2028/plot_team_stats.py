"""Exploratory team-stat charts. Not part of the ranking race.

Usage (from the repo root):
    python la2028/plot_team_stats.py

Reads la2028/data/stats/<tournament>/match_team_stats.csv and writes
la2028/output/team_stats_event_<date>.png and team_stats_season_<date>.png.

Attack efficiency is (SpikePoint - SpikeFault) / SpikeTotal.
Serve error rate is ServeFault / ServeTotal.
Points per NbRallies uses the VIS field as stored. On the events checked so
far that field is far too large for the rallies in a 2- or 3-set match, so the
ratio is not a rally rate.
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import stats

HERE = Path(__file__).parent
OUTPUT = HERE / "output"


def load_teams(root: Path | None = None) -> pd.DataFrame:
    root = root or stats.STATS_DIR
    frames = []
    if not root.exists():
        return pd.DataFrame()
    for path in sorted(root.glob("*/match_team_stats.csv")):
        frame = pd.read_csv(path)
        if frame.empty or "spikeTotal" not in frame.columns:
            continue
        if frame["spikeTotal"].fillna(0).sum() == 0:
            continue
        frames.append(frame)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def _rates(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    spike = out["spikeTotal"]
    serve = out["serveTotal"]
    rallies = out["nbRallies"]
    out["attack_eff"] = (out["spikePoint"] - out["spikeFault"]) / spike.where(spike > 0)
    out["serve_error"] = out["serveFault"] / serve.where(serve > 0)
    out["points_per_nbrallies"] = out["pointTotal"] / rallies.where(rallies > 0)
    return out


def _team_means(frame: pd.DataFrame) -> pd.DataFrame:
    rates = _rates(frame)
    grouped = rates.groupby("team_no", as_index=False).agg(
        attack_eff=("attack_eff", "mean"),
        serve_error=("serve_error", "mean"),
        points_per_nbrallies=("points_per_nbrallies", "mean"),
        event_points=("event_points", "max"),
        matches=("match_no", "nunique"),
    )
    return grouped.dropna(subset=["attack_eff"])


def plot_event(frame: pd.DataFrame, title: str, path: Path) -> None:
    means = _team_means(frame).sort_values("attack_eff")
    fig, axes = plt.subplots(1, 2, figsize=(12, 6))
    axes[0].barh(means["team_no"].astype(str), means["attack_eff"], color="tab:blue")
    axes[0].set_xlabel("Attack efficiency")
    axes[0].set_ylabel("Team number")
    axes[1].barh(means["team_no"].astype(str), means["serve_error"], color="tab:orange")
    axes[1].set_xlabel("Serve error rate")
    fig.suptitle(title)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=120)
    plt.close(fig)


def plot_season(frame: pd.DataFrame, path: Path) -> None:
    means = _team_means(frame)
    scored = means.dropna(subset=["event_points"])
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    axes[0].scatter(scored["event_points"], scored["attack_eff"], alpha=0.75)
    axes[0].set_xlabel("Event points (EarnedPointsTeam)")
    axes[0].set_ylabel("Attack efficiency")
    axes[1].scatter(scored["event_points"], scored["points_per_nbrallies"], alpha=0.75, color="tab:green")
    axes[1].set_xlabel("Event points (EarnedPointsTeam)")
    axes[1].set_ylabel("PointTotal / NbRallies")
    fig.suptitle("Season team means. NbRallies is not a plausible per-match rally count.")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=120)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Plot team stats for one event and the stored season")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    parser.add_argument("--tournament", type=int, default=9582, help="current event, men Itapema by default")
    args = parser.parse_args()
    season = load_teams()
    if season.empty:
        raise SystemExit("no team stats under la2028/data/stats/")
    current = season[season["tournament_no"] == args.tournament]
    if current.empty:
        raise SystemExit(f"no stats for tournament {args.tournament}")
    event_path = OUTPUT / f"team_stats_event_{args.today}.png"
    season_path = OUTPUT / f"team_stats_season_{args.today}.png"
    plot_event(current, f"Tournament {args.tournament}: attack efficiency and serve errors", event_path)
    plot_season(season, season_path)
    print(f"event -> {event_path}")
    print(f"season -> {season_path}")


if __name__ == "__main__":
    main()

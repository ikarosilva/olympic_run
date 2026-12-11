"""Refresh the LA28 race from FIVB VIS and redraw the figures.

Usage (from the repo root):
    python la2028/update.py

Respects the VIS cache: finished draws stay on disk, anything else is refetched
only after the cache TTL (5 minutes). One run rebuilds the timeline, both race
plots, and appends today's projection if that date is not already stored.
"""
from __future__ import annotations

import argparse
from datetime import date

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import estimates
import plot_race
import plot_timeline
import ranking
import rules


def run(today: date) -> None:
    ev = plot_timeline.load_events(today)
    (plot_timeline.HERE / "data").mkdir(exist_ok=True)
    (plot_timeline.HERE / "output").mkdir(exist_ok=True)
    ev.drop(columns="key").to_csv(plot_timeline.HERE / "data" / f"calendar_{today}.csv", index=False)
    fig = plot_timeline.plot(ev, today, show_challenge=True)
    timeline = plot_timeline.HERE / "output" / f"timeline_{today}.png"
    fig.savefig(timeline, dpi=120)
    plt.close(fig)

    events = ranking.tournaments_in_window(rules.RANKING_POINTS_START, rules.RANKING_CUTOFF_WINDOW[1])
    history = ranking.tournaments_in_window(date(2026, 1, 1), today)
    catalogue = estimates.learn_catalogue(history, today)
    results = ranking.fetch_results(today, events)
    live_rows = estimates.running_estimates(events, today, catalogue)
    results = estimates.merge_results(results, live_rows)
    on_court = ranking.playing_now(today, events)
    quotas = ranking.load_continental_quotas() + ranking.worlds_quotas(results)
    table = ranking.standings(results, today, calendar=events)
    projections = {}

    print(f"timeline: {len(ev)} upcoming events -> {timeline}")
    for slug, code in (("men", "M"), ("women", "W")):
        proj = ranking.project(table, quotas, gender=code, as_of=today)
        projections[code] = proj
        fig = plot_race.plot_gender(
            gender=code, gender_name=slug, results=results, projection=proj,
            events=events, quotas=quotas, today=today, best_n=rules.BEST_N_RESULTS,
            show_challenge=True, playing=[team for team in on_court if team["gender"] == code],
        )
        out = plot_race.HERE / "output" / f"race_{slug}_{today}.png"
        fig.savefig(out, dpi=120)
        plt.close(fig)
        n_events = 0 if results.empty else int(results.loc[results["gender"] == code, "tournament_no"].nunique())
        on_track = 0
        if proj.table is not None and not proj.table.empty and "on_track_for_min" in proj.table.columns:
            flags = proj.table["on_track_for_min"]
            on_track = int(sum(bool(v) for v in flags if pd.notna(v)))
        rs = rules.la28_rules()
        finished_nos = set()
        if not results.empty:
            finished_nos = set(int(n) for n in results.loc[results["gender"] == code, "tournament_no"])
        playable = ranking.remaining_playable_events(
            events, gender=code, ruleset=rs, cutoff=rs.cutoff,
            finished_nos=finished_nos, played=[],
        )
        n_eligible = 0
        if proj.table is not None and not proj.table.empty and "eligible" in proj.table.columns:
            n_eligible = int(sum(bool(v) for v in proj.table["eligible"] if pd.notna(v)))
        cut_name = "provisional cut" if proj.mode == "provisional" else "strict cut"
        forced = ", strict forced by cut-off" if proj.cutoff_forced else ""
        print(f"{slug}: mode={proj.mode}{forced}, {n_events} counting events finished, "
              f"max reachable counting events: {playable}, "
              f"eligible: {n_eligible}/{rules.RANKING_PLACES} needed for strict, "
              f"{cut_name}={proj.cut_points}, on track for 8 events: {on_track} -> {out}")

    added = plot_race.append_projections(plot_race.PROJECTIONS, today, projections)
    print(f"projections: {added} {today} -> {plot_race.PROJECTIONS}")

    _print_estimates(live_rows)
    if not on_court:
        print("playing now: none")
        return
    by_event: dict[str, list[dict]] = {}
    for team in on_court:
        by_event.setdefault(team["event"], []).append(team)
    for event, teams in by_event.items():
        print(f"playing now ({event}): {len(teams)} main-draw teams")
        for team in teams:
            print(f"  {team['gender']} {team['team_name']} ({team['noc']})")


def _print_estimates(rows: list[dict]) -> None:
    if not rows:
        print("estimates: none")
        return
    grouped: dict[tuple, list[dict]] = {}
    for row in rows:
        grouped.setdefault((row["gender"], row["tournament"]), []).append(row)
    for (gender, tournament), teams in grouped.items():
        pending = sum(1 for team in teams if team.get("points_pending"))
        scored = len(teams) - pending
        places: dict[int, int] = {}
        for team in teams:
            places[int(team["rank"])] = places.get(int(team["rank"]), 0) + 1
        place_text = ", ".join(f"{place} x{n}" for place, n in sorted(places.items()))
        kind = "points pending" if pending == len(teams) else f"{scored} estimated, {pending} pending"
        print(f"out ({gender} {tournament}): {len(teams)} teams, places {place_text}, {kind}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh the LA28 ranking race from VIS")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()
    run(args.today)


if __name__ == "__main__":
    main()

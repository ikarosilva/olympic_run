"""Refresh the LA28 race from FIVB VIS and redraw the figures.

Usage (from the repo root):
    python la2028/update.py

Respects the VIS cache: finished draws stay on disk, anything else is refetched
only after the cache TTL (5 minutes). One run rebuilds the timeline, both race
plots, and appends today's projection if that date is not already stored.
Frozen events are read from the data branch when ARCHIVE_ROOT is set. This
command does not write that branch. A draw that is not frozen yet is fetched
from VIS into output/live/. The SQLite file is rebuilt each run.
The public page is written to output/site/ from site/index.html.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import date
from pathlib import Path

# `python la2028/update.py` from the repo root. The modules live in this directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import archive
import check_official
import colors
import estimates
import plot_race
import plot_timeline
import ranking
import rules
import weather


def run(today: date, *, reassign_colors: bool = False) -> None:
    colors.sync_stored(reassign=reassign_colors)
    ev = plot_timeline.load_events(today)
    (plot_timeline.HERE / "output").mkdir(exist_ok=True)
    plot_timeline.write_calendar(ev, today)
    fig = plot_timeline.plot(ev, today, show_challenge=True)
    timeline = plot_timeline.TIMELINE
    fig.savefig(timeline, dpi=120, bbox_inches="tight", pad_inches=0.15, facecolor=fig.get_facecolor())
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
    official = check_official.fetch(today)
    if official is None:
        official_note = ""
    else:
        official_note = check_official.summary(
            check_official.compare(check_official.rows_from_standings(table), official),
            today, published=True,
        )
    try:
        page = check_official.page_check(today)
    except Exception as exc:
        page = check_official._PageCheck(
            [f"FIVB page not checked: {type(exc).__name__}: {exc}"], False,
        )
    for line in page.lines:
        print(line)
    official_note = check_official.with_page_note(official_note, page)
    projections = {}

    print(f"timeline: {len(ev)} upcoming events -> {timeline}")
    for slug, code in (("men", "M"), ("women", "W")):
        proj = ranking.project(table, quotas, gender=code, as_of=today)
        projections[code] = proj
        fig = plot_race.plot_gender(
            gender=code, gender_name=slug, results=results, projection=proj,
            events=events, quotas=quotas, today=today, best_n=rules.BEST_N_RESULTS,
            show_challenge=True,             playing=[team for team in on_court if team["gender"] == code],
            live_ranges=[row for row in live_rows if row.get("gender") == code],
            official_note=official_note,
        )
        out = plot_race.HERE / "output" / f"race_{slug}.png"
        fig.savefig(out, dpi=120, bbox_inches="tight", pad_inches=0.15, facecolor=fig.get_facecolor())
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

    estimates_path = plot_race.HERE / "output" / "estimates.csv"
    estimates.write_estimates(live_rows, estimates_path, as_of=today)
    print(f"estimates: {len(live_rows)} rows -> {estimates_path.name}")
    _print_estimates(live_rows)
    _refresh_match_data(events, today)
    site = build_site(today)
    print(f"site -> {site}")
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
        ranked = [team for team in teams if pd.notna(team.get("rank"))]
        if not ranked:
            print(f"out ({gender} {tournament}): no teams out yet")
            continue
        pending = sum(1 for team in ranked if team.get("points_pending"))
        scored = len(ranked) - pending
        places: dict[int, int] = {}
        for team in ranked:
            places[int(team["rank"])] = places.get(int(team["rank"]), 0) + 1
        place_text = ", ".join(f"{place} x{n}" for place, n in sorted(places.items()))
        kind = "points pending" if pending == len(ranked) else f"{scored} estimated, {pending} pending"
        print(f"out ({gender} {tournament}): {len(ranked)} teams, places {place_text}, {kind}")


def _refresh_match_data(events, today: date) -> None:
    """Read frozen draws from the data branch. Anything else stays under output/live/."""
    venues = weather.load_venues()
    root = archive.configured_root()
    print("archive: data branch" if root != archive.ARCHIVE else "archive: local")
    if events is not None and not events.empty:
        for line in archive.update_events(
            events.itertuples(index=False), today, venues,
            archive_root=root, allow_freeze=False,
        ):
            print(line)
    for problem in archive.verify(root):
        print(f"warning: frozen archive mismatch: {problem}")
    print(f"sqlite -> {archive.build_sqlite(archive_root=root).name}")


SITE_PLOTS = ("race_men.png", "race_women.png", "timeline.png")
_DATE_TOKEN = "__AS_OF__"


def build_site(today: date, *, source: Path | None = None, dest: Path | None = None) -> Path:
    """Write output/site/ from site/index.html plus the three race plots.

    The date is in the figure titles. A leftover date token is still filled in.
    No weather figure is copied, so the Open-Meteo attribution is left off the page.
    """
    root = Path(__file__).resolve().parent
    source = source or (root / "output")
    dest = dest or (source / "site")
    template = (root / "site" / "index.html").read_text(encoding="utf-8")
    page = template.replace(_DATE_TOKEN, f"{rules.as_of_label(today)} (UTC)")
    dest.mkdir(parents=True, exist_ok=True)
    for child in dest.iterdir():
        if child.is_file():
            child.unlink()
        else:
            shutil.rmtree(child)
    for name in SITE_PLOTS:
        src = source / name
        if not src.is_file():
            raise FileNotFoundError(src)
        shutil.copyfile(src, dest / name)
    sand = root / "site" / "sand.png"
    if not sand.is_file():
        raise FileNotFoundError(sand)
    shutil.copyfile(sand, dest / "sand.png")
    (dest / "index.html").write_text(page, encoding="utf-8")
    return dest


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh the LA28 ranking race from VIS")
    parser.add_argument("--today", type=date.fromisoformat, default=rules.utc_today())
    parser.add_argument(
        "--reassign-colors", action="store_true",
        help="Recolour every country. This is the only way a stored country colour is replaced.",
    )
    args = parser.parse_args()
    run(args.today, reassign_colors=args.reassign_colors)


if __name__ == "__main__":
    main()

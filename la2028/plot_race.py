"""Olympic Ranking race for LA28, one figure per gender.

Usage (from the repo root):
    python la2028/plot_race.py [--today YYYY-MM-DD] [--best-n N] [--cutoff YYYY-MM-DD]

Writes la2028/output/race_men_<today>.png and race_women_<today>.png.
The cut line is the points of the last team the rules would qualify. It is not
a fixed number.
"""
import argparse
import re
from datetime import date, timedelta
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import pandas as pd

import colors
import estimates
import names
import ranking
import rules

HERE = Path(__file__).parent
SHOW = 20
# Itapema lines stay on this span until the draw is final.
ITAPEMA_LINE_START = date(2026, 12, 1)
ITAPEMA_LINE_END = date(2026, 12, 14)
PROJECTIONS = HERE / "output" / "projections.csv"
# below-cut and shared-athlete are real outcomes of the projection. They are
# not one of the four status names in the history file's brief.
PROJECTION_STATUS = {
    "qualifier": "qualified-ranking",
    "noc_cap": "over-NOC-cap",
    "qualified_other": "qualified-other-route",
    "ineligible": "not-eligible",
    "outside": "below-cut",
    "shared_athlete": "shared-athlete",
}
PROJECTION_COLUMNS = [
    "run_date", "gender", "rank", "team", "noc", "points",
    "n_events", "eligible", "status", "cut_points", "mode", "on_track_for_min",
]


def _label(name: str) -> str:
    name = re.sub(r"^(BPT |Beach )?Elite( -)? ", "", name or "").strip()
    name = name.replace("FIVB Beach Volleyball ", "").strip()
    if re.fullmatch(r"-?\s*Europe", name):
        return "Europe (venue TBC)"
    return name or "Event"


def _events(events: pd.DataFrame, gender: str) -> list[dict]:
    """Calendar rows for one gender, with real dates (pandas may store them as timestamps)."""
    if events is None or events.empty:
        return []
    rows = []
    for row in events.to_dict("records"):
        if row.get("gender") != gender or row.get("end") is None or pd.isna(row.get("end")):
            continue
        start = row.get("start")
        row["end"] = ranking._as_date(row["end"])
        row["start"] = None if start is None or pd.isna(start) else ranking._as_date(start)
        rows.append(row)
    return rows


def _draw_calendar(ax, events: pd.DataFrame, gender: str, today: date, show_challenge: bool,
                   published_through: date | None) -> None:
    ev = _events(events, gender)
    if not ev:
        return
    elite = [row for row in ev if row["type"] == ranking.vis.TYPE_BEACH_ELITE]
    # Several stops can finish on the same day; one line, one label.
    by_end: dict[date, list[dict]] = {}
    for row in elite:
        by_end.setdefault(row["end"], []).append(row)
    for i, end in enumerate(sorted(by_end)):
        grp = by_end[end]
        starts = [row["start"] for row in grp if row["start"] is not None]
        start = min(starts) if starts else None
        label = " + ".join(_label(row["name"]) for row in grp)
        live = start is not None and start <= today <= end
        ax.axvline(end, color="tab:blue", linestyle="-" if live else ":", linewidth=2, alpha=0.45, zorder=0)
        # A live label sits to the right of the event, as on the timeline, so it misses the today line.
        ax.text(end + timedelta(days=4 if live else 0), 0.02 + 0.12 * (i % 3),
                label + (" (this week)" if live else ""),
                rotation=90, transform=ax.get_xaxis_transform(), fontsize=8, color="tab:blue",
                ha="left" if live else "right", va="bottom", alpha=0.9)
    for row in ev:
        if row["type"] != ranking.vis.TYPE_WORLD_SERIES:
            continue
        start = row["start"] or row["end"]
        ax.axvspan(start, row["end"] + timedelta(days=1), color="tab:cyan", alpha=0.35, zorder=0)
        ax.text(start, 0.72, "World Series\n" + _label(row["name"]).replace("Beach World Series ", ""),
                transform=ax.get_xaxis_transform(), fontsize=8, color="tab:cyan", va="top", ha="left")
    for row in ev:
        if row["type"] != ranking.vis.TYPE_WORLD_CHAMPS:
            continue
        start = row["start"] or row["end"]
        ax.axvspan(start, row["end"] + timedelta(days=1), color="tab:orange", alpha=0.35, zorder=0)
        where = row["country"] + ", " if row.get("country") else ""
        when = f"{start:%d %b}–{row['end']:%d %b %Y}"
        ax.text(start, 0.98, f"World Championships\n{where}{when}",
                transform=ax.get_xaxis_transform(), fontsize=8, color="tab:orange", va="top", ha="right")
    if show_challenge:
        for row in ev:
            if row["type"] != ranking.vis.TYPE_CHALLENGE:
                continue
            end = row["end"]
            ax.plot([end, end], [0, 0.025], color="tab:green", linewidth=3,
                    transform=ax.get_xaxis_transform(), clip_on=False, zorder=0)
    last = published_through
    if last is not None and last < rules.RANKING_CUTOFF_WINDOW[0]:
        ax.axvspan(last + timedelta(days=3), rules.RANKING_CUTOFF_WINDOW[0], facecolor="none",
                   hatch="//", edgecolor="0.85", linewidth=0, zorder=0)
        ax.text(last + timedelta(days=8), 0.78, f"FIVB calendar not yet\npublished after {last:%d %b %Y}",
                transform=ax.get_xaxis_transform(), fontsize=8, color="0.45")


def _off_track(row: dict) -> bool:
    flag = row.get("on_track_for_min")
    if flag is None or (isinstance(flag, float) and pd.isna(flag)):
        return False
    return not bool(flag)


def _style(status: str, single_point: bool, *, faded: bool = False) -> dict:
    # Solid = a projected ranking place. Dashed = over the NOC cap.
    # A star = the team, or an athlete on it, already has a place by another route.
    # Faded = under the 8-event minimum in strict mode (PDF p3), or unable to
    # reach it before the cut-off in provisional mode.
    return {
        "linestyle": "--" if status == "noc_cap" else "-",
        "alpha": 0.28 if faded or status == "ineligible" else 0.95,
        "linewidth": 3.0 if status == "qualifier" else 1.8,
        "marker": "*" if status == "qualified_other" else ("o" if single_point else None),
        "markersize": 14 if status == "qualified_other" else 7,
    }


def _latest_estimated(results: pd.DataFrame, team_key: str) -> bool:
    """True when this team's most recent counting result is not official yet."""
    if results is None or results.empty or "estimated" not in results.columns:
        return False
    sub = results[results["team_key"] == team_key]
    if sub.empty:
        return False
    last = sub.sort_values("date").iloc[-1]
    value = last.get("estimated")
    return bool(value) if pd.notna(value) else False


def _end_label(row: dict, mapping: dict[str, str] | None = None) -> str:
    needed = int(row["min_events"]) if row.get("min_events") else rules.MIN_RANKING_EVENTS
    team = names.team_text(row, mapping)
    return (f"{team} ({row['noc']}) {int(row['points']):,} pts, "
            f"{int(row['n_events'])}/{needed} events")


def _team_label(row: dict, mapping: dict[str, str] | None = None) -> str:
    team = names.team_text(row, mapping)
    text = f"{team} {row['noc']}  {int(row['points'])} pts, {int(row['n_events'])} ev"
    if row["status"] == "qualifier":
        return f"{int(row['place'])}. {text}"
    if row["status"] == "noc_cap":
        return f"{text} (NOC cap)"
    if row["status"] == "ineligible":
        return f"{text} (<{rules.MIN_RANKING_EVENTS} events)"
    if row["status"] == "qualified_other":
        return f"{text} (qualified)"
    if row["status"] == "shared_athlete":
        return f"{text} (athlete already in)"
    return text


def _label_map(*groups) -> dict[str, str]:
    """One short name per player, shared by every label on this figure."""
    found = []
    for group in groups:
        for item in group or []:
            if isinstance(item, str):
                found.extend((part, "", "") for part in names.player_names(item))
            else:
                found.extend(names.records_of(item))
    return names.label_map(found)


def _team_dict(team_name: str, known: list[dict]) -> dict:
    """The playing-team row when this is the same team, so both boxes share one label."""
    parts = names.player_names(team_name)
    for team in known:
        if names.player_names(team.get("team_name", "")) == parts:
            return team
    return {"team_name": team_name}


def _ordinal(place: int) -> str:
    number = int(place)
    if 10 <= number % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def _missing(value) -> bool:
    return value is None or (isinstance(value, float) and pd.isna(value))


def _finished_place(team: dict, ranges: list[dict] | None) -> int | None:
    """Final place once floor and ceiling agree. An open range means the team is still in."""
    row = None
    for item in ranges or []:
        if item.get("team_key") != team.get("team_key"):
            continue
        if item.get("gender") not in (None, team.get("gender")):
            continue
        row = item
        break
    if row is None:
        return None
    floor = row.get("floor_place")
    ceiling = row.get("ceiling_place")
    if not _missing(floor) and not _missing(ceiling) and int(floor) == int(ceiling):
        return int(floor)
    if _missing(floor) and _missing(ceiling) and not _missing(row.get("rank")):
        return int(row["rank"])
    return None


def _paint(fig, text: str, x: float, y: float, color: str, fontsize: float):
    return fig.text(x, y, text, fontsize=fontsize, color=color, va="bottom", ha="left",
                    zorder=4)


def _widths(fig, artists) -> list[float]:
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    return [artist.get_window_extent(renderer).width / fig.bbox.width for artist in artists]


def _boxed(fig, rows: list[list[tuple[str, str]]], x_left: float, y0: float) -> tuple[float, float, float, float]:
    """Two-column block in a blue rounded box. Returns left, bottom, right, top."""
    fontsize = 6.5
    drafts: list[list] = []
    for row in rows:
        drafts.append([_paint(fig, text, 0, 0, color, fontsize) for text, color in row])
    flat = [artist for row in drafts for artist in row]
    for artist in flat:
        artist.set_alpha(0)
    spans = _widths(fig, flat)
    cursor = 0
    row_spans = []
    for row in drafts:
        row_spans.append(spans[cursor:cursor + len(row)])
        cursor += len(row)
    left_w = max((pair[0] for pair in row_spans if pair), default=0.0)
    gap = 0.02
    line = 0.0115
    x_right = x_left + left_w + gap
    n = len(rows)
    for row_i, row in enumerate(drafts):
        y = y0 + (n - 1 - row_i) * line
        xs = (x_left, x_right)
        for col, artist in enumerate(row):
            artist.set_position((xs[col], y))
            artist.set_alpha(1)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    extent = fig.bbox
    windows = [artist.get_window_extent(renderer) for artist in flat]
    pad_x, pad_y = 0.008, 0.006
    box_x = min(window.x0 for window in windows) / extent.width - pad_x
    box_y = min(window.y0 for window in windows) / extent.height - pad_y
    box_r = max(window.x1 for window in windows) / extent.width + pad_x
    box_t = max(window.y1 for window in windows) / extent.height + pad_y
    fig.add_artist(FancyBboxPatch(
        (box_x, box_y), box_r - box_x, box_t - box_y,
        boxstyle="round,pad=0.004,rounding_size=0.01",
        facecolor="white", edgecolor="tab:blue", linewidth=0.8,
        transform=fig.transFigure, zorder=2, clip_on=False,
    ))
    return box_x, box_y, box_r, box_t


def _draw_roster(fig, teams: list[dict], mapping: dict[str, str], palette: pd.DataFrame,
                 ranges: list[dict] | None, y0: float = 0.030) -> float:
    """Still-in and out lists. Returns the figure y just above the block."""
    if not teams:
        return 0.0
    sections: list[tuple[str, list[tuple[str, str]]]] = []
    by_event: dict[str, list[dict]] = {}
    for team in teams:
        by_event.setdefault(team["event"], []).append(team)
    for event, group in by_event.items():
        still, out = [], []
        for team in group:
            place = _finished_place(team, ranges)
            label = f"{names.team_text(team, mapping)} ({team['noc']})"
            colour = colors.hex_for(team.get("noc", ""), palette)
            if place is None:
                still.append((label, colour))
            else:
                out.append((f"{label} {_ordinal(place)}", colour))
        title = _label(event)
        if still:
            sections.append((f"Still in ({title})", still))
        if out:
            sections.append((f"Out ({title})", out))
    rows: list[list[tuple[str, str]]] = []
    for title, items in sections:
        rows.append([(title, "0.15")])
        for index in range(0, len(items), 2):
            rows.append(items[index:index + 2])
    return _boxed(fig, rows, 0.018, y0)


def total_with_live(existing: list[int], extra, best_n: int) -> int | None:
    """Best-N total after adding one live result. A blank extra stays blank."""
    if extra is None or (isinstance(extra, float) and pd.isna(extra)):
        return None
    return ranking._tiebreak_key([*existing, int(extra)], best_n)[0]


def _existing_points(results: pd.DataFrame, team_key: str, today: date,
                     tournament_no) -> list[int]:
    """Counting points already on the board, without this live event."""
    if results is None or results.empty or not team_key:
        return []
    sub = results[(results["team_key"] == team_key) & (results["date"].map(ranking._as_date) <= today)]
    if tournament_no is not None and "tournament_no" in sub.columns and not sub.empty:
        sub = sub[sub["tournament_no"].astype(int) != int(tournament_no)]
    if sub.empty:
        return []
    return [int(points) for points in sub["points"] if pd.notna(points)]


def _draw_live_ranges(ax, results: pd.DataFrame, live_ranges: list[dict], gender: str,
                      today: date, best_n: int, color_of: dict) -> list[int]:
    """Thin bar from the best-N floor to the best-N ceiling. Blank points are skipped."""
    ys = []
    drew = False
    for row in live_ranges or []:
        if row.get("gender") not in (None, gender):
            continue
        team = row.get("team_key")
        if not team:
            continue
        existing = _existing_points(results, team, today, row.get("tournament_no"))
        low = total_with_live(existing, row.get("floor_points"), best_n)
        high = total_with_live(existing, row.get("ceiling_points"), best_n)
        if low is None or high is None:
            continue
        colour = color_of.get(team, "0.35")
        ax.plot([today, today], [low, high], color=colour, linewidth=1.15,
                solid_capstyle="butt", zorder=4, label="_nolegend_")
        ys.extend((low, high))
        drew = True
    if drew:
        ax.plot([], [], color="0.2", linewidth=1.15, label="range during live event")
    return ys


def _finished_teams(live_ranges: list[dict] | None, gender: str, on_court: list[dict]) -> list[dict]:
    """Teams whose place is already decided. Points come from the regulations table.

    The table can still be unverified. These points are for the chart only.
    """
    by_key = {team.get("team_key"): team for team in on_court}
    table = estimates.team_points()
    found = []
    for row in live_ranges or []:
        if row.get("gender") not in (None, gender):
            continue
        floor, ceiling = row.get("floor_place"), row.get("ceiling_place")
        if floor is None or ceiling is None or pd.isna(floor) or pd.isna(ceiling):
            continue
        if int(floor) != int(ceiling):
            continue
        points = table.get(int(floor))
        if points is None:
            continue
        source = by_key.get(row.get("team_key"), row)
        found.append({
            "team": source,
            "place": int(floor),
            "points": int(points),
            "key": row.get("team_key") or names.team_text(source),
        })
    found.sort(key=lambda item: (-item["points"], names.team_text(item["team"])))
    return found


def _draw_finished(ax, finished: list[dict], mapping: dict[str, str],
                   palette: pd.DataFrame, used_styles: dict[str, set[str]]) -> list[int]:
    """Flat line for each team already out, in that team's legend colour.

    The line runs from 1 Dec 2026 to 14 Dec 2026. The colour is the same
    country colour as the roster.
    """
    if not finished:
        return []
    grouped: dict[int, list[dict]] = {}
    for item in finished:
        grouped.setdefault(item["points"], []).append(item)
    ys = []
    for points, items in sorted(grouped.items()):
        ys.append(points)
        x = ITAPEMA_LINE_END + timedelta(days=4)
        for item in items:
            team = item["team"]
            noc = str(team.get("noc") or "")
            colour = colors.hex_for(noc, palette)
            style = colors.linestyle_for(noc, "-", used_styles)
            ax.plot(
                [ITAPEMA_LINE_START, ITAPEMA_LINE_END], [points, points],
                color=colour, linestyle=style, linewidth=1.6, marker="o",
                markevery=[0], markersize=3.5, zorder=3, label="_nolegend_",
            )
            label = f"{names.team_text(team, mapping)} {_ordinal(item['place'])} est."
            ax.text(x, points, label, color=colour, fontsize=6.5, va="center",
                    ha="left", zorder=5, clip_on=False)
            x = x + timedelta(days=len(label) + 3)
    return ys


def plot_gender(*, gender: str, gender_name: str, results: pd.DataFrame, projection: ranking.Projection,
                events: pd.DataFrame, quotas: list[ranking.Quota], today: date, best_n: int,
                show_challenge: bool, playing: list[dict] | None = None,
                live_ranges: list[dict] | None = None) -> plt.Figure:
    fig, ax = plt.subplots(figsize=(22, 10))
    ax.set_axisbelow(True)
    ax.grid(True, color="0.9")
    x0 = rules.RANKING_POINTS_START - timedelta(days=4)
    x1 = rules.RANKING_CUTOFF_WINDOW[1] + timedelta(days=6)
    ax.axvspan(rules.RANKING_CUTOFF_WINDOW[0], rules.RANKING_CUTOFF_WINDOW[1],
               color="0.5", alpha=0.15, zorder=0)
    ax.text(rules.RANKING_CUTOFF_WINDOW[0], 0.99, "Olympic Ranking\ncut-off window (TBC)",
            transform=ax.get_xaxis_transform(), fontsize=9, color="0.35", va="top")
    published_through = ranking.last_published_counting_end(events)
    _draw_calendar(ax, events, gender, today, show_challenge, published_through)

    table = projection.table
    show = []
    if table is not None and not table.empty:
        for i, row in enumerate(table.to_dict("records")):
            if i < SHOW or row["status"] in ("qualifier", "qualified_other"):
                show.append(row)

    dates = [d for d in ranking.window_dates(results, gender) if d <= today]
    on_court = [team for team in (playing or []) if team.get("gender") == gender]
    quota_rows = [
        _team_dict(quota.team_name, on_court)
        for quota in quotas
        if quota.gender == gender and quota.awarded_on <= today
    ]
    label_map = _label_map(show, on_court, quota_rows, live_ranges)
    palette = colors.load_assigned()
    ys_all = []
    color_of: dict[str, object] = {}
    used_styles: dict[str, set[str]] = {}
    single = len(dates) < 2
    for row in show:
        if not dates:
            break
        first = None
        xs, ys = [], []
        for day in dates:
            # Flat between events: the best-N total as of that day, from this team's own results.
            y = ranking.points_through(results, row["team_key"], day, best_n)
            if y == 0 and first is None:
                continue
            first = first or day
            xs.append(day)
            ys.append(y)
        if not xs:
            continue
        ys_all.extend(ys)
        faded = projection.mode == "provisional" and _off_track(row)
        style = _style(row["status"], single, faded=faded)
        colour = colors.hex_for(row["noc"], palette)
        style["linestyle"] = colors.linestyle_for(row["noc"], style["linestyle"], used_styles)
        color_of[row["team_key"]] = colour
        estimated = _latest_estimated(results, row["team_key"])
        if estimated and single:
            # The only point is not FIVB's official result yet.
            style = dict(style)
            style["marker"] = "o"
            style["markerfacecolor"] = "none"
            style["markeredgewidth"] = 1.6
        ax.plot(xs, ys, color=colour, label=_team_label(row, label_map), zorder=3, **style)
        if estimated and not single:
            ax.plot([xs[-1]], [ys[-1]], linestyle="None", marker="o", color=colour,
                    markerfacecolor="none", markeredgewidth=1.6, markersize=8, zorder=4)
        label = _end_label(row, label_map) + (" est." if estimated else "")
        ax.annotate(label, xy=(xs[-1], ys[-1]), xytext=(6, 0),
                    textcoords="offset points", fontsize=7, color=colour, va="center",
                    ha="left", annotation_clip=False)

    ys_all.extend(_draw_live_ranges(
        ax, results, live_ranges or [], gender, today, best_n, color_of,
    ))
    finished = _finished_teams(live_ranges, gender, on_court)
    ys_all.extend(_draw_finished(ax, finished, label_map, palette, used_styles))

    drawn = {row["team_key"] for row in show}
    fresh = [team for team in on_court if team["team_key"] not in drawn]
    if fresh:
        event_names = ", ".join(_label(name) for name in dict.fromkeys(team["event"] for team in fresh))
        ax.plot([today], [0], marker="o", color="tab:blue", markersize=9, linestyle="None",
                label=f"playing now ({event_names})", zorder=4)

    provisional = projection.mode == "provisional"
    if projection.cut_points is not None:
        note = " (tie — drawing of lots, PDF p4)" if projection.unbroken_tie else ""
        cut_name = "provisional cut" if provisional else "Projected cut"
        ax.axhline(projection.cut_points, color="black", linewidth=2, zorder=2,
                   linestyle="--" if provisional else "-")
        ax.text(x0 + timedelta(days=6), projection.cut_points,
                f"  {cut_name}  {projection.cut_points}{note}", va="bottom", ha="left", fontsize=11)
    elif show:
        ax.text(0.5, 0.08, f"No cut line yet: fewer than {projection.places} teams clear the rules",
                transform=ax.transAxes, ha="center", fontsize=11, color="0.3")
    elif finished:
        fig.text(0.012, 0.955,
                 "Teams already out of Itapema. Height is the unverified Beach Elite table (est.), not official VIS points.",
                 fontsize=9, color="0.25", va="top")
    else:
        upcoming = ""
        later = [row for row in _events(events, gender)
                 if row["type"] == ranking.vis.TYPE_BEACH_ELITE and row["end"] >= today]
        if later:
            nxt = min(later, key=lambda row: row["end"])
            upcoming = f"\nNext Beach Elite: {_label(nxt['name'])} (ends {nxt['end']:%d %b %Y})."
        ax.text(0.5, 0.62,
                "No finished counting events in the window yet." + upcoming,
                transform=ax.transAxes, ha="center", va="center", fontsize=12, color="0.25",
                bbox=dict(boxstyle="round", facecolor="white", edgecolor="0.85", alpha=0.94))

    if rules.RANKING_POINTS_START <= today <= x1:
        ax.axvline(today, color="black", linewidth=1.5, zorder=1)

    if ys_all:
        hi = max(ys_all)
        if projection.cut_points is not None:
            hi = max(hi, projection.cut_points)
        ax.set_ylim(0, hi * 1.12 + 50)
    else:
        ax.set_ylim(0, 1)
        ax.set_yticks([])

    ax.set_xlim(x0, x1)
    ax.set_ylabel(f"Ranking points (best {best_n})")
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y"))
    fig.text(0.012, 0.985, f"LA28 Olympic ranking race — {gender_name}", fontsize=15, va="top")
    top = 0.94
    if show or fresh:
        ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.02), fontsize=8, frameon=False)
    qualified = [
        (f"{names.team_text(_team_dict(quota.team_name, on_court), label_map)} ({quota.noc})",
         colors.hex_for(quota.noc, palette))
        for quota in quotas if quota.gender == gender and quota.awarded_on <= today
    ]
    qualified.append((f"{rules.HOST_NOC} host place", colors.hex_for(rules.HOST_NOC, palette)))
    qual_rows = [[("Already qualified", "0.15")]]
    for index in range(0, len(qualified), 2):
        qual_rows.append(qualified[index:index + 2])
    y0 = 0.02
    roster_box = _draw_roster(fig, on_court, label_map, palette, live_ranges, y0=y0) if on_court else None
    qual_x = roster_box[2] + 0.03 if roster_box else 0.018
    qual_box = _boxed(fig, qual_rows, qual_x, y0)
    bottom = max(roster_box[3] if roster_box else 0.0, qual_box[3]) + 0.03
    fig.tight_layout(rect=(0, bottom, 1, top))
    return fig


def append_projections(path: Path, run_date: date,
                       projections: dict[str, ranking.Projection]) -> str:
    """Append one row per team. A second run on the same date writes nothing.

    Returns "appended", "duplicate", or "empty". An empty ranking does not
    stamp the date, so a later run the same day can still record one.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        existing = pd.read_csv(path, dtype=str)
    else:
        existing = pd.DataFrame(columns=PROJECTION_COLUMNS)
    if not existing.empty and (existing["run_date"] == run_date.isoformat()).any():
        return "duplicate"
    rows = []
    for gender, proj in projections.items():
        table = proj.table
        if table is None or table.empty:
            continue
        cut = "" if proj.cut_points is None else str(int(proj.cut_points))
        for rank, row in enumerate(table.to_dict("records"), start=1):
            flag = row.get("on_track_for_min")
            if flag is None or (isinstance(flag, float) and pd.isna(flag)):
                on_track = ""
            else:
                on_track = "yes" if bool(flag) else "no"
            rows.append({
                "run_date": run_date.isoformat(),
                "gender": gender,
                "rank": rank,
                "team": row["team_name"],
                "noc": row["noc"],
                "points": int(row["points"]),
                "n_events": int(row["n_events"]),
                "eligible": "yes" if row["eligible"] else "no",
                "status": PROJECTION_STATUS.get(row["status"], row["status"]),
                "cut_points": cut,
                "mode": proj.mode,
                "on_track_for_min": on_track,
            })
    if not rows:
        if not path.exists() or list(existing.columns) != PROJECTION_COLUMNS:
            pd.DataFrame(columns=PROJECTION_COLUMNS).to_csv(path, index=False)
        return "empty"
    out = pd.concat([existing, pd.DataFrame(rows, columns=PROJECTION_COLUMNS)], ignore_index=True)
    out = out.reindex(columns=PROJECTION_COLUMNS)
    out.to_csv(path, index=False)
    return "appended"


def main():
    parser = argparse.ArgumentParser(description="Plot the LA28 Olympic ranking race")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    parser.add_argument("--best-n", type=int, default=rules.BEST_N_RESULTS,
                        help="how many results count (default %(default)s; the LA28 PDF does not say)")
    parser.add_argument("--cutoff", type=date.fromisoformat, default=rules.RANKING_CUTOFF,
                        help="events ending on or after this date do not count (default %(default)s, TBC)")
    parser.add_argument("--no-challenge", action="store_true", help="hide Challenge events")
    args = parser.parse_args()
    if args.best_n < 1:
        parser.error("--best-n must be at least 1")

    import estimates

    events = ranking.tournaments_in_window(rules.RANKING_POINTS_START, rules.RANKING_CUTOFF_WINDOW[1])
    history = ranking.tournaments_in_window(date(2026, 1, 1), args.today)
    catalogue = estimates.learn_catalogue(history, args.today)
    results = ranking.fetch_results(args.today, events, cutoff=args.cutoff)
    live_rows = estimates.running_estimates(events, args.today, catalogue)
    results = estimates.merge_results(results, live_rows)
    on_court = ranking.playing_now(args.today, events)
    quotas = ranking.load_continental_quotas() + ranking.worlds_quotas(results)
    table = ranking.standings(results, args.today, best_n=args.best_n, cutoff=args.cutoff,
                              calendar=events)
    (HERE / "output").mkdir(exist_ok=True)
    projections = {}

    for slug, code in (("men", "M"), ("women", "W")):
        proj = ranking.project(table, quotas, gender=code, as_of=args.today)
        projections[code] = proj
        fig = plot_gender(gender=code, gender_name=slug, results=results, projection=proj,
                          events=events, quotas=quotas, today=args.today, best_n=args.best_n,
                          show_challenge=not args.no_challenge,
                          playing=[team for team in on_court if team["gender"] == code],
                          live_ranges=[row for row in live_rows if row.get("gender") == code])
        out = HERE / "output" / f"race_{slug}_{args.today}.png"
        fig.savefig(out, dpi=120)
        plt.close(fig)
        n_events = 0 if results.empty else int(results.loc[results["gender"] == code, "tournament_no"].nunique())
        n_places = 0 if proj.qualifiers.empty else len(proj.qualifiers)
        print(f"{slug}: {n_events} counting events, {n_places} ranking places, cut={proj.cut_points} -> {out}")
        if n_places:
            print(proj.qualifiers[["place", "team_name", "noc", "points", "n_events"]].to_string(index=False))
    added = append_projections(PROJECTIONS, args.today, projections)
    print(f"projections: {added} {args.today} -> {PROJECTIONS}")


if __name__ == "__main__":
    main()

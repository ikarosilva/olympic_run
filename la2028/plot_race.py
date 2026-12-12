"""Olympic Ranking race for LA28, one figure per gender.

Usage (from the repo root):
    python la2028/plot_race.py [--today YYYY-MM-DD] [--best-n N] [--cutoff YYYY-MM-DD]

Writes la2028/output/race_men.png and race_women.png.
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
import pandas as pd

import colors
import estimates
import names
import ranking
import rules

HERE = Path(__file__).parent
TABLE_LIMIT = 30
TOP_LINES = 10
# 1600 px wide at the 120 dpi used when the plots are saved.
FIGURE_SIZE = (1600 / 120, 8.0)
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
    "as_of", "gender", "rank", "team", "noc", "points",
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



def _table_is_estimated() -> bool:
    """Hollow markers and the est. suffix while the Beach Elite table is unverified."""
    return estimates.BEACH_ELITE_2026_V1.get("status") != "verified"


def _rank_text(rank: int | None, tied: bool) -> str:
    if rank is None:
        return "—"
    return f"T{rank}" if tied else str(rank)


def _points_text(points, estimated: bool, *, minimum: bool = False) -> str:
    if points is None:
        return "—"
    body = f"≥{int(points)}" if minimum else str(int(points))
    return f"{body} est." if estimated else body


def _range_for(team: dict, ranges: list[dict] | None) -> dict | None:
    for item in ranges or []:
        if item.get("team_key") != team.get("team_key"):
            continue
        if item.get("gender") not in (None, team.get("gender")):
            continue
        return item
    return None


def _open_floor(item: dict | None) -> int | None:
    """Lowest place a team still in can finish. A decided place is not a floor."""
    if item is None:
        return None
    floor, ceiling = item.get("floor_place"), item.get("ceiling_place")
    if _missing(floor) or _missing(ceiling) or int(floor) == int(ceiling):
        return None
    return int(floor)


def _blank_row(team: dict, mapping: dict[str, str]) -> dict:
    return {
        "key": team.get("team_key") or names.team_text(team, mapping),
        "name": names.team_text(team, mapping),
        "noc": str(team.get("noc") or ""),
        "points": None,
        "estimated": False,
        "minimum": False,
        "events": 0,
        "status": "",
        "place": None,
        "tournament_no": None,
        "team": team,
    }


def _apply_live(row: dict, team: dict, ranges: list[dict] | None, points_for: dict[int, int],
                estimated_table: bool) -> None:
    """A running event counts. A team still in is guaranteed its floor points."""
    item = _range_for(team, ranges)
    if item is None:
        return
    if item.get("tournament_no") is not None:
        row["tournament_no"] = int(item["tournament_no"])
    row["events"] = int(row["events"]) + 1
    place = _finished_place(team, ranges)
    floor = _open_floor(item)
    if place is not None:
        row["status"] = f"out {_ordinal(place)}"
        row["place"] = place
        if row["points"] is None:
            points = points_for.get(place)
            if points is not None:
                row["points"] = int(points)
                row["estimated"] = estimated_table
        return
    if floor is not None:
        points = points_for.get(floor)
        if points is not None and (row["points"] is None or int(points) > int(row["points"])):
            row["points"] = int(points)
            row["estimated"] = estimated_table
            row["minimum"] = True


def _race_rows(projection: ranking.Projection, playing: list[dict], live_ranges: list[dict] | None,
               quotas: list[ranking.Quota], gender: str, today: date,
               mapping: dict[str, str]) -> tuple[list[dict], list[str]]:
    """One row per team. Points from the ranking, or the regulations table when a place is decided.

    The regulations points are marked estimated until that table is verified.
    They are not written back into the ranking.
    """
    estimated_table = _table_is_estimated()
    points_for = estimates.team_points()
    by_key: dict[str, dict] = {}
    table = projection.table
    if table is not None and not table.empty:
        for raw in table.to_dict("records"):
            team = {
                "team_key": raw["team_key"], "team_name": raw["team_name"], "noc": raw["noc"],
                "player1": raw.get("player1"), "player2": raw.get("player2"),
            }
            row = _blank_row(team, mapping)
            row["points"] = int(raw["points"])
            row["events"] = int(raw["n_events"])
            row["projection_status"] = raw.get("status")
            by_key[row["key"]] = row
    qualified_ids = {
        quota.players for quota in quotas
        if quota.gender == gender and quota.awarded_on <= today
    }
    for team in playing:
        if team.get("gender") not in (None, gender):
            continue
        row = by_key.get(team.get("team_key"))
        if row is None:
            row = _blank_row(team, mapping)
            by_key[row["key"]] = row
        else:
            row["team"] = team
            row["name"] = names.team_text(team, mapping)
            row["noc"] = str(team.get("noc") or row["noc"])
        _apply_live(row, team, live_ranges, points_for, estimated_table)
        if _range_for(team, live_ranges) is None:
            row["events"] = int(row["events"]) + 1
            number = team.get("tournament_no")
            if number is not None:
                row["tournament_no"] = int(number)
        players = frozenset(int(n) for n in (team.get("player1"), team.get("player2")) if n is not None)
        if not row["status"]:
            row["status"] = "already qualified" if players and players in qualified_ids else "still in"
    qualified_names = []
    for quota in quotas:
        if quota.gender != gender or quota.awarded_on > today:
            continue
        team = _team_dict(quota.team_name, playing)
        team["noc"] = quota.noc
        label = f"{names.team_text(team, mapping)} ({quota.noc})"
        qualified_names.append(label)
        existing = by_key.get(team.get("team_key"))
        if existing is None:
            for row in by_key.values():
                ids = frozenset(
                    int(n) for n in (row["team"].get("player1"), row["team"].get("player2")) if n is not None
                )
                if ids and ids == quota.players:
                    existing = row
                    break
        if existing is None:
            row = _blank_row(team, mapping)
            row["status"] = "already qualified"
            by_key[row["key"]] = row
        elif not existing["status"]:
            existing["status"] = "already qualified"
    for item in live_ranges or []:
        if item.get("gender") not in (None, gender):
            continue
        key = item.get("team_key")
        if not key or key in by_key:
            continue
        team = {
            "team_key": key,
            "team_name": item.get("team_name") or "",
            "noc": item.get("noc") or "",
            "player1": item.get("player1"),
            "player2": item.get("player2"),
            "gender": item.get("gender"),
        }
        row = _blank_row(team, mapping)
        _apply_live(row, team, [item], points_for, estimated_table)
        if not row["status"]:
            row["status"] = "still in"
        by_key[row["key"]] = row
    rows = list(by_key.values())
    rows.sort(key=lambda row: (
        row["points"] is None, -(row["points"] or 0), row["name"],
    ))
    counts: dict[int, int] = {}
    for row in rows:
        if row["points"] is not None:
            counts[row["points"]] = counts.get(row["points"], 0) + 1
    seen = 0
    current = None
    rank = 0
    for row in rows:
        if row["points"] is None:
            row["rank"] = None
            row["tied"] = False
            continue
        seen += 1
        if row["points"] != current:
            rank = seen
            current = row["points"]
        row["rank"] = rank
        row["tied"] = counts[row["points"]] > 1
    return rows, qualified_names


def _draw_side_table(ax, rows: list[dict], qualified: list[str], palette: pd.DataFrame) -> None:
    """Top 30. Ties share a rank, written T9. Names live here, not on the timeline."""
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    shown = rows[:TABLE_LIMIT]
    extra = len(rows) - len(shown)
    step = 0.027
    y = 0.98
    cols = (0.00, 0.08, 0.50, 0.64, 0.76, 0.84)
    headers = ("#", "Team", "NOC", "Pts", "Ev", "Status")
    for x, header in zip(cols, headers):
        ax.text(x, y, header, fontsize=6.5, fontweight="bold", color="0.25", va="top", ha="left")
    y -= step
    for row in shown:
        values = (
            _rank_text(row["rank"], row["tied"]),
            row["name"],
            row["noc"],
            _points_text(row["points"], row["estimated"], minimum=row["minimum"]),
            str(row["events"]),
            row["status"],
        )
        colours = ("0.15", "0.1", colors.hex_for(row["noc"], palette), "0.15", "0.15", "0.2")
        for x, value, colour in zip(cols, values, colours):
            ax.text(x, y, value, fontsize=6.3, color=colour, va="top", ha="left", clip_on=False)
        y -= step
    if extra > 0:
        ax.text(0.0, y, f"+{extra} more", fontsize=6.5, color="0.35", va="top")
        y -= step
    y -= step * 0.2
    if qualified:
        pending = "Already qualified: " + ", ".join(qualified)
        while pending:
            cut = pending[:72]
            if len(pending) > 72:
                comma = cut.rfind(",")
                if comma > 20:
                    cut = pending[:comma + 1]
            ax.text(0.0, y, cut, fontsize=6.0, color="0.2", va="top", clip_on=False)
            pending = pending[len(cut):].lstrip()
            y -= step * 0.85
    ax.text(0.0, y, f"{rules.HOST_NOC} host place", fontsize=6.3,
            color=colors.hex_for(rules.HOST_NOC, palette), va="top")


def _event_end(events: pd.DataFrame, gender: str, tournament_no) -> date | None:
    """Main-draw end of this event. One elite on the calendar is enough when the number is missing."""
    rows = _events(events, gender)
    if tournament_no is not None:
        for row in rows:
            if int(row["no"]) == int(tournament_no) and row.get("end") is not None:
                return row["end"]
    elites = [row["end"] for row in rows if row.get("type") == ranking.vis.TYPE_BEACH_ELITE and row.get("end")]
    if len(elites) == 1:
        return elites[0]
    return None


def _cumulative(results: pd.DataFrame, team_key: str, dates: list[date], best_n: int):
    xs, ys = [], []
    started = False
    for day in dates:
        y = ranking.points_through(results, team_key, day, best_n)
        if y == 0 and not started:
            continue
        started = True
        xs.append(day)
        ys.append(y)
    return xs, ys


def _mark_estimated(style: dict, estimated: bool) -> dict:
    if not estimated:
        return style
    marked = dict(style)
    marked["linestyle"] = "--"
    marked["marker"] = "o"
    marked["markerfacecolor"] = "none"
    marked["markeredgewidth"] = 1.3
    marked["markersize"] = 5
    return marked


def plot_gender(*, gender: str, gender_name: str, results: pd.DataFrame, projection: ranking.Projection,
                events: pd.DataFrame, quotas: list[ranking.Quota], today: date, best_n: int,
                show_challenge: bool, playing: list[dict] | None = None,
                live_ranges: list[dict] | None = None, official_note: str = "") -> plt.Figure:
    fig, (ax, side) = plt.subplots(
        1, 2, figsize=FIGURE_SIZE, gridspec_kw={"width_ratios": [1.45, 1.05], "wspace": 0.08},
    )
    ax.set_axisbelow(True)
    ax.grid(True, color="0.9")
    x0 = rules.RANKING_POINTS_START - timedelta(days=4)
    x1 = rules.RANKING_CUTOFF_WINDOW[1] + timedelta(days=6)
    ax.axvspan(rules.RANKING_CUTOFF_WINDOW[0], rules.RANKING_CUTOFF_WINDOW[1],
               color="0.5", alpha=0.15, zorder=0)
    ax.text(rules.RANKING_CUTOFF_WINDOW[1], 0.96, "Olympic Ranking\ncut-off window (TBC)",
            transform=ax.get_xaxis_transform(), fontsize=8, color="0.35",
            va="top", ha="right", clip_on=True)
    published_through = ranking.last_published_counting_end(events)
    _draw_calendar(ax, events, gender, today, show_challenge, published_through)

    on_court = [team for team in (playing or []) if team.get("gender") == gender]
    quota_rows = [
        _team_dict(quota.team_name, on_court)
        for quota in quotas
        if quota.gender == gender and quota.awarded_on <= today
    ]
    label_map = _label_map(on_court, quota_rows, live_ranges)
    palette = colors.load_assigned()
    rows, qualified_names = _race_rows(
        projection, on_court, live_ranges, quotas, gender, today, label_map,
    )
    dates = [d for d in ranking.window_dates(results, gender) if d <= today]
    for row in rows:
        if row["points"] is None:
            row["xs"], row["ys"], row["end"] = [], [], None
            continue
        if row["estimated"]:
            end = _event_end(events, gender, row.get("tournament_no"))
            row["end"] = end
            row["xs"], row["ys"] = ([end], [row["points"]]) if end is not None else ([], [])
            continue
        xs, ys = _cumulative(results, row["key"], dates, best_n)
        row["xs"], row["ys"] = xs, ys
        row["end"] = xs[-1] if xs else None

    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        if row["points"] is None or not row["ys"]:
            continue
        groups.setdefault((row["points"], row["end"], row["estimated"]), []).append(row)
    bundles = [group for group in groups.values() if len(group) > 1]
    singles = [group[0] for group in groups.values() if len(group) == 1]
    singles.sort(key=lambda row: (-row["points"], row["name"]))
    singles = singles[:TOP_LINES]

    ys_all: list[int] = []
    color_of: dict[str, object] = {}
    used_styles: dict[str, set[str]] = {}
    single_day = len(dates) < 2
    for group in bundles:
        sample = group[0]
        xs, ys = sample["xs"], sample["ys"]
        ys_all.extend(ys)
        estimated = sample["estimated"]
        colour = "0.35"
        style = _mark_estimated(
            {"linestyle": "-", "linewidth": 1.6, "marker": "o", "markersize": 5}, estimated,
        )
        ax.plot(xs, ys, color=colour, zorder=3, label="_nolegend_", markevery=[0], **style)
        places = {row.get("place") for row in group}
        if len(places) == 1 and None not in places:
            label = f"{_ordinal(next(iter(places)))} x{len(group)} - {int(sample['points'])}"
        else:
            shown = f"≥{int(sample['points'])}" if any(row.get("minimum") for row in group) else str(int(sample["points"]))
            label = f"{_rank_text(sample['rank'], True)} x{len(group)} - {shown}"
        if estimated:
            label += " est."
        ax.text(xs[-1] + timedelta(days=3), ys[-1], label, color=colour, fontsize=8,
                va="center", ha="left", clip_on=False, zorder=5)
    for row in singles:
        xs, ys = row["xs"], row["ys"]
        if not xs:
            continue
        ys_all.extend(ys)
        raw_status = row.get("projection_status") or "outside"
        faded = False
        table = projection.table
        if table is not None and not table.empty and "team_key" in table.columns:
            match = table[table["team_key"] == row["key"]]
            if not match.empty:
                raw_status = match.iloc[0].get("status") or raw_status
                faded = projection.mode == "provisional" and _off_track(match.iloc[0].to_dict())
        style = _style(str(raw_status), single_day or len(xs) < 2, faded=faded)
        colour = colors.hex_for(row["noc"], palette)
        style["linestyle"] = colors.linestyle_for(row["noc"], style["linestyle"], used_styles)
        style = _mark_estimated(style, row["estimated"] or _latest_estimated(results, row["key"]))
        color_of[row["key"]] = colour
        drawn = dict(style)
        if row["estimated"]:
            drawn["markevery"] = [0]
        ax.plot(xs, ys, color=colour, zorder=3, label="_nolegend_", **drawn)
        ax.annotate(_rank_text(row["rank"], row["tied"]), xy=(xs[-1], ys[-1]),
                    xytext=(4, 0), textcoords="offset points", fontsize=8, color=colour,
                    va="center", ha="left", annotation_clip=False)

    ys_all.extend(_draw_live_ranges(
        ax, results, live_ranges or [], gender, today, best_n, color_of,
    ))

    provisional = projection.mode == "provisional"
    ranked = [row for row in rows if row["points"] is not None]
    if projection.cut_points is not None:
        note = " (tie — drawing of lots, PDF p4)" if projection.unbroken_tie else ""
        cut_name = "provisional cut" if provisional else "Projected cut"
        ax.axhline(projection.cut_points, color="black", linewidth=2, zorder=2,
                   linestyle="--" if provisional else "-")
        ax.text(x0 + timedelta(days=6), projection.cut_points,
                f"  {cut_name}  {projection.cut_points}{note}", va="bottom", ha="left", fontsize=9)
    elif not ranked:
        upcoming = ""
        later = [row for row in _events(events, gender)
                 if row["type"] == ranking.vis.TYPE_BEACH_ELITE and row["end"] >= today]
        if later:
            nxt = min(later, key=lambda row: row["end"])
            upcoming = f"\nNext Beach Elite: {_label(nxt['name'])} (ends {nxt['end']:%d %b %Y})."
        ax.text(0.5, 0.62,
                "No finished counting events in the window yet." + upcoming,
                transform=ax.transAxes, ha="center", va="center", fontsize=11, color="0.25",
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
    _draw_side_table(side, rows, qualified_names, palette)
    fig.text(0.01, 0.985, f"LA28 Olympic ranking race — {gender_name}", fontsize=13, va="top")
    notes = [rules.as_of_label(today)]
    if any(row["estimated"] for row in rows):
        notes.append("est. = unverified Beach Elite table, not official VIS points")
    if official_note:
        notes.append(official_note)
    fig.text(0.01, 0.955, " · ".join(notes), fontsize=8, color="0.3", va="top")
    fig.subplots_adjust(left=0.055, right=0.985, bottom=0.08, top=0.90, wspace=0.14)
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
        stored = list(existing.columns)
        if "as_of" not in existing.columns and "run_date" in existing.columns:
            existing = existing.rename(columns={"run_date": "as_of"})
    else:
        existing = pd.DataFrame(columns=PROJECTION_COLUMNS)
        stored = list(PROJECTION_COLUMNS)
    if not existing.empty and (existing["as_of"] == run_date.isoformat()).any():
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
                "as_of": run_date.isoformat(),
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
        if stored != PROJECTION_COLUMNS:
            existing.reindex(columns=PROJECTION_COLUMNS).to_csv(path, index=False)
        elif not path.exists():
            pd.DataFrame(columns=PROJECTION_COLUMNS).to_csv(path, index=False)
        return "empty"
    out = pd.concat([existing, pd.DataFrame(rows, columns=PROJECTION_COLUMNS)], ignore_index=True)
    out = out.reindex(columns=PROJECTION_COLUMNS)
    out.to_csv(path, index=False)
    return "appended"


def main():
    parser = argparse.ArgumentParser(description="Plot the LA28 Olympic ranking race")
    parser.add_argument("--today", type=date.fromisoformat, default=rules.utc_today())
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
    import check_official
    official = check_official.fetch(args.today)
    if official is None:
        official_note = ""
    else:
        official_note = check_official.summary(
            check_official.compare(check_official.rows_from_standings(table), official),
            args.today, published=True,
        )
    try:
        page = check_official.page_check(args.today)
    except Exception as exc:
        page = check_official._PageCheck(
            [f"FIVB page not checked: {type(exc).__name__}: {exc}"], False,
        )
    for line in page.lines:
        print(line)
    official_note = check_official.with_page_note(official_note, page)
    (HERE / "output").mkdir(exist_ok=True)
    projections = {}

    for slug, code in (("men", "M"), ("women", "W")):
        proj = ranking.project(table, quotas, gender=code, as_of=args.today)
        projections[code] = proj
        fig = plot_gender(gender=code, gender_name=slug, results=results, projection=proj,
                          events=events, quotas=quotas, today=args.today, best_n=args.best_n,
                          show_challenge=not args.no_challenge,
                          playing=[team for team in on_court if team["gender"] == code],
                          live_ranges=[row for row in live_rows if row.get("gender") == code],
                          official_note=official_note)
        out = HERE / "output" / f"race_{slug}.png"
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

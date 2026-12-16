"""Olympic Ranking race for LA28, one figure per gender.

Usage (from the repo root):
    python la2028/plot_race.py [--today YYYY-MM-DD] [--best-n N] [--cutoff YYYY-MM-DD]

Writes la2028/output/race_men.png and race_women.png.
The cut line is the points of the last team the rules would qualify. It is not
a fixed number.
"""
import argparse
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

import colors
import estimates
import flags
import names
import ranking
import rules

HERE = Path(__file__).parent
TOP_LINES = 10
# The drawn series starts here. Points stay flat until a result changes them.
SERIES_START = date(2026, 12, 1)
# 2400 px wide at the 120 dpi used when the plots are saved.
SAVE_DPI = 120
FIGURE_WIDTH = 2400 / SAVE_DPI
# 22 pt collided. 18 pt is the largest size that keeps labels apart.
# The title is a step larger.
MIN_FONT = 18
LABEL_FONT = 18
TITLE_FONT = 20
# Matplotlib ships DejaVu Sans, which draws both ★ and ✗.
TABLE_FONT = "DejaVu Sans"
_EVENT_HEADER = {
    ranking.vis.TYPE_BEACH_ELITE: "Beach Elite",
    ranking.vis.TYPE_WORLD_SERIES: "World Series",
    ranking.vis.TYPE_WORLD_CHAMPS: "Worlds",
    ranking.vis.TYPE_CHALLENGE: "Challenge",
}
_LEGEND = (
    "★ already qualified · ✗ out on country limit "
    "(max 2 per country; USA 1, host place counts as one)"
)
# Figure matches the page. The axes interior is a lighter cream. No texture.
PAGE = "#F3E7CF"
CREAM = "#FBF6EC"
INK = "#222222"
# Navy page and table panel, orange headings (the plot itself stays on cream).
NAVY = "#0D1B3E"
PANEL = "#15295A"
ORANGE = "#F5A623"
LIGHT = "#F2F4F8"
NOC_INK = "#B8C2DA"
MUTED = "#7D88A6"
FLAG_PT = MIN_FONT * 0.85  # flag height in points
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
        return "Europe (TBC)"
    return name or "Event"


HEADER_MAX = 15


def _fit(text: str, limit: int = HEADER_MAX) -> str:
    """Initials for leading city words first ("Joao Pessoa" -> "J. Pessoa"), then a hard cut."""
    words = text.split()
    i = 1
    while len(" ".join(words)) > limit and i < len(words) - 1:
        if len(words[i]) > 2:
            words[i] = words[i][0] + "."
        i += 1
    text = " ".join(words)
    if len(text) > limit:
        text = text[:limit - 1].rstrip() + "."
    return text


def short_event_name(name: str | None, kind: int | None, country: str | None = None) -> str:
    """At most 15 characters: event type plus city, as on the timeline."""
    raw = re.sub(r"\s+", " ", str(name or "")).strip()
    if kind == ranking.vis.TYPE_WORLD_CHAMPS:
        where = (country or "").strip()
        return _fit(f"Worlds {where}".strip())
    if kind == ranking.vis.TYPE_WORLD_SERIES:
        city = re.sub(r"^(FIVB )?Beach World Series( -)?\s*", "", raw).strip()
        return _fit(f"WS {city}".strip())
    if kind == ranking.vis.TYPE_CHALLENGE:
        city = re.sub(r"^(BPT |Beach )?Challenge( -)?\s*", "", raw).strip()
        return _fit(f"Challenge {city}".strip())
    if kind == ranking.vis.TYPE_BEACH_ELITE:
        city = re.sub(r"^(BPT |Beach )?Elite( -)?\s*", "", raw).strip()
        return _fit(f"Elite {city}".strip())
    return _fit(raw or "Event")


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
        # Sit clear of the event line: live labels to the right, the rest to the left.
        if live:
            lx, ha = end + timedelta(days=3), "left"
        else:
            lx, ha = end - timedelta(days=3), "right"
        ax.text(lx, 0.02 + 0.16 * (i % 3), label, rotation=90, transform=ax.get_xaxis_transform(),
                fontsize=LABEL_FONT, color="tab:blue", ha=ha, va="bottom", alpha=0.9)
    for row in ev:
        if row["type"] != ranking.vis.TYPE_WORLD_SERIES:
            continue
        start = row["start"] or row["end"]
        ax.axvspan(start, row["end"] + timedelta(days=1), color="tab:cyan", alpha=0.35, zorder=0)
        city = _label(row["name"]).replace("Beach World Series ", "")
        ax.text(row["end"] + timedelta(days=3), 0.78, f"WS {city}", transform=ax.get_xaxis_transform(),
                fontsize=LABEL_FONT, color="tab:cyan", va="center", ha="left")
    for row in ev:
        if row["type"] != ranking.vis.TYPE_WORLD_CHAMPS:
            continue
        start = row["start"] or row["end"]
        ax.axvspan(start, row["end"] + timedelta(days=1), color="tab:orange", alpha=0.35, zorder=0)
        where = (row.get("country") or "").strip()
        prefix = f"Worlds {where} " if where else "Worlds "
        when = f"{start.day}-{row['end'].day} {row['end']:%b %Y}"
        ax.text(row["end"] + timedelta(days=3), 0.90, f"{prefix}{when}",
                transform=ax.get_xaxis_transform(), fontsize=LABEL_FONT, color="tab:orange",
                va="top", ha="left")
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
                   hatch="//", edgecolor="#C9BBA4", linewidth=0, zorder=0)
        ax.text(rules.RANKING_CUTOFF_WINDOW[0] - timedelta(days=6), 0.48,
                f"FIVB calendar not yet\npublished after {last:%d %b %Y}",
                transform=ax.get_xaxis_transform(), fontsize=LABEL_FONT, color="0.45",
                ha="right", va="center")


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
    capped = status == "noc_cap"
    return {
        "linestyle": "--" if capped else "-",
        "alpha": 0.28 if faded or status == "ineligible" else (0.35 if capped else 0.95),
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
        "event_cell": "",
        "event_points": None,
        "event_minimum": False,
        "qualified": False,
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
        row["event_cell"] = _ordinal(place)
        row["place"] = place
        row["event_points"] = points_for.get(place)
        if row["points"] is None:
            points = points_for.get(place)
            if points is not None:
                row["points"] = int(points)
                row["estimated"] = estimated_table
        return
    if floor is not None:
        points = points_for.get(floor)
        if points is not None:
            row["event_points"] = int(points)
            row["event_minimum"] = True
        if points is not None and (row["points"] is None or int(points) > int(row["points"])):
            row["points"] = int(points)
            row["estimated"] = estimated_table
            row["minimum"] = True
    row["event_cell"] = "in"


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
        if players and players in qualified_ids:
            row["qualified"] = True
        if not row.get("event_cell"):
            row["event_cell"] = "in"
        if not row["status"]:
            row["status"] = "qualified" if row.get("qualified") else "still in"
    # Teams estimated from a live or not-yet-official event, before the quota
    # match below, so an already-qualified team is one row, not two.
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
            row["status"] = "qualified"
            row["qualified"] = True
            by_key[row["key"]] = row
        else:
            existing["qualified"] = True
            if not existing["status"]:
                existing["status"] = "qualified"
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
    _mark_country_limits(rows)
    return rows, qualified_names


def _starred(row: dict) -> bool:
    return bool(row.get("qualified") or row.get("projection_status") == "qualified_other")


def _noc_limit(noc: str) -> int:
    """Ranking places left for this country. The USA host place uses one of its two."""
    if noc == rules.HOST_NOC:
        return 1
    return rules.MAX_TEAMS_PER_NOC


def _mark_country_limits(rows: list[dict]) -> None:
    """✗ when this rank is certainly outside the country limit.

    A team is out when at least that many teammates have a strictly better rank.
    ★ teams do not count and are never marked. A tie leaves every tied team unmarked.
    """
    for row in rows:
        row["country_out"] = False
    for row in rows:
        if _starred(row) or row.get("rank") is None:
            continue
        noc = row.get("noc") or ""
        if not noc:
            continue
        better = sum(
            1 for other in rows
            if other is not row
            and other.get("noc") == noc
            and other.get("rank") is not None
            and other["rank"] < row["rank"]
            and not _starred(other)
        )
        if better >= _noc_limit(noc):
            row["country_out"] = True


def _olympic_mark(row: dict) -> str:
    """★ already qualified by another route. ✗ out on the country limit. ★ wins."""
    if _starred(row):
        return "★"
    if row.get("country_out"):
        return "✗"
    return ""


def _display_name(row: dict) -> str:
    mark = _olympic_mark(row)
    return f"{mark} {row['name']}" if mark else row["name"]


def _event_cell(row: dict) -> str:
    """Place, then that event's points: "9th · 480", "in · ≥660". Unknown points: place only."""
    cell = str(row.get("event_cell") or "")
    points = row.get("event_points")
    if not cell or points is None or (isinstance(points, float) and pd.isna(points)):
        return cell
    body = f"≥{int(points)}" if row.get("event_minimum") else str(int(points))
    return f"{cell} · {body}"


def _points_cell(row: dict) -> str:
    """The total drawn on the plot. Missing stays an em dash, never zero."""
    points = row.get("points")
    if points is None or (isinstance(points, float) and pd.isna(points)):
        return "—"
    return _points_text(points, bool(row.get("estimated")), minimum=bool(row.get("minimum")))


def _takes_ranking_place(row: dict) -> bool:
    """A ranking place, not a team the rules skip (country limit, already qualified, shared athlete)."""
    if row.get("rank") is None:
        return False
    if _olympic_mark(row) in ("★", "✗"):
        return False
    if row.get("projection_status") in ("shared_athlete", "ineligible", "qualified_other"):
        return False
    return True


def _day(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if hasattr(value, "date"):
        try:
            return value.date()
        except (TypeError, ValueError):
            return None
    return None


def _counting_events(events: pd.DataFrame | None, gender: str) -> list[dict]:
    if events is None or getattr(events, "empty", True):
        return []
    counting = set(rules.la28_rules().counting_types)
    rows = []
    for raw in events.to_dict("records"):
        if raw.get("gender") not in (None, gender):
            continue
        try:
            kind = int(raw.get("type"))
        except (TypeError, ValueError):
            continue
        if kind not in counting:
            continue
        rows.append({
            "no": raw.get("no"),
            "type": kind,
            "name": raw.get("name"),
            "country": raw.get("country"),
            "start": _day(raw.get("start")),
            "end": _day(raw.get("end")),
            "status": raw.get("status"),
        })
    return rows


def _event_running(row: dict, today: date) -> bool:
    try:
        if int(row.get("status")) != ranking.vis.TOURNAMENT_RUNNING:
            return False
    except (TypeError, ValueError):
        return False
    start, end = row.get("start"), row.get("end")
    if start is not None and start > today:
        return False
    if end is not None and end < today:
        return False
    return True


def _event_finished(row: dict, today: date) -> bool:
    if _event_running(row, today):
        return False
    try:
        if int(row.get("status")) == ranking.vis.TOURNAMENT_FINISHED:
            return True
    except (TypeError, ValueError):
        pass
    end = row.get("end")
    return end is not None and end <= today


def _focus_from_results(results: pd.DataFrame | None, gender: str, today: date) -> dict | None:
    if results is None or getattr(results, "empty", True):
        return None
    sub = results
    if "gender" in sub.columns:
        sub = sub[sub["gender"] == gender]
    if sub.empty:
        return None
    counting = set(rules.la28_rules().counting_types)
    chosen = None
    for raw in sub.to_dict("records"):
        try:
            kind = int(raw.get("type"))
        except (TypeError, ValueError):
            continue
        if kind not in counting:
            continue
        day = _day(raw.get("date"))
        if day is None or day > today:
            continue
        number = raw.get("tournament_no")
        if chosen is None or day >= chosen[0]:
            chosen = (day, kind, number, raw.get("tournament"))
    if chosen is None:
        return None
    return {"type": chosen[1], "no": chosen[2], "running": False, "name": chosen[3]}


def _focus_event(events: pd.DataFrame | None, gender: str, today: date,
                 results: pd.DataFrame | None = None) -> dict | None:
    """The running counting event, or the last one that has finished."""
    rows = _counting_events(events, gender)
    running = [row for row in rows if _event_running(row, today)]
    if running:
        running.sort(key=lambda row: (row.get("start") or date.min, row.get("end") or date.min))
        chosen = running[-1]
        return {"type": chosen["type"], "no": chosen.get("no"), "running": True,
                "name": chosen.get("name"), "country": chosen.get("country")}
    finished = [row for row in rows if _event_finished(row, today)]
    if finished:
        finished.sort(key=lambda row: row.get("end") or date.min)
        chosen = finished[-1]
        return {"type": chosen["type"], "no": chosen.get("no"), "running": False,
                "name": chosen.get("name"), "country": chosen.get("country")}
    return _focus_from_results(results, gender, today)


def event_column_header(focus: dict | None) -> str:
    """Short name of the event the column shows, at most 15 characters."""
    if focus is None:
        return "Event"
    kind = int(focus["type"])
    if focus.get("name"):
        return short_event_name(focus["name"], kind, focus.get("country"))
    return _EVENT_HEADER.get(kind, "Event")


def _apply_finished_places(rows: list[dict], results: pd.DataFrame | None,
                           focus: dict, gender: str) -> None:
    """Place at the last finished event. A team that skipped it stays blank."""
    for row in rows:
        row["event_cell"] = ""
        row["event_points"] = None
        row["event_minimum"] = False
    if results is None or getattr(results, "empty", True) or focus.get("no") is None:
        return
    sub = results
    if "gender" in sub.columns:
        sub = sub[sub["gender"] == gender]
    if "tournament_no" in sub.columns:
        sub = sub[pd.to_numeric(sub["tournament_no"], errors="coerce") == int(focus["no"])]
    for raw in sub.to_dict("records"):
        rank = raw.get("rank")
        if rank is None or (isinstance(rank, float) and pd.isna(rank)):
            continue
        key = raw.get("team_key")
        for row in rows:
            if row.get("key") == key:
                row["event_cell"] = _ordinal(int(rank))
                points = raw.get("points")
                if points is not None and not (isinstance(points, float) and pd.isna(points)):
                    row["event_points"] = int(points)


def _rank_label(row: dict) -> str:
    return _rank_text(row["rank"], row["tied"])


def _cut_is_estimated(results: pd.DataFrame, projection: ranking.Projection) -> bool:
    """True when a point that filled a ranking place came from an estimate."""
    if results is None or results.empty or "estimated" not in results.columns:
        return False
    qualifiers = projection.qualifiers
    if qualifiers is None or qualifiers.empty or "team_key" not in qualifiers.columns:
        return False
    keys = set(qualifiers["team_key"])
    sub = results[results["team_key"].isin(keys)]
    if sub.empty:
        return False
    return any(bool(value) if pd.notna(value) else False for value in sub["estimated"])


def _cut_caption(projection: ranking.Projection, *, estimated: bool) -> str:
    """Provisional until the 8-event minimum can apply. (est.) while a counted point is estimated."""
    tail = f": {projection.cut_points}"
    if estimated:
        tail += " (est.)"
    if projection.mode == "provisional":
        return "provisional cut" + tail
    note = " (tie — drawing of lots, PDF p4)" if projection.unbroken_tie else ""
    return "projected cut" + tail + note


def _text_right(ax, artist) -> float:
    """Data-x just past this text, so the NOC can sit against the team name."""
    ax.figure.canvas.draw()
    edge = artist.get_window_extent().x1
    return ax.transData.inverted().transform((edge, 0))[0]


def _with_cut_row(rows: list[dict], projection: ranking.Projection) -> list[dict]:
    """Divider after the 14th team that takes a place, including a tie that straddles it.

    Teams skipped above that place (country limit, already qualified, shared athlete)
    sit above the line too. No line when the ranking has no counted points.
    """
    if projection.cut_points is None:
        return rows
    if not any(row.get("points") is not None for row in rows):
        return rows
    places = projection.places or rules.RANKING_PLACES
    taken = 0
    cut_after = None
    for index, row in enumerate(rows):
        if not _takes_ranking_place(row):
            continue
        taken += 1
        if taken == places:
            cut_after = index
            break
    if cut_after is None:
        return rows
    points = rows[cut_after].get("points")
    while cut_after + 1 < len(rows) and rows[cut_after + 1].get("points") == points:
        cut_after += 1
    marked = list(rows)
    marked.insert(cut_after + 1, {"cut": True})
    return marked


def _wrap_line(text: str, limit: int) -> list[str]:
    """Break a long footer on commas so it stays inside the figure."""
    if len(text) <= limit:
        return [text]
    lines = []
    pending = text
    while pending:
        if len(pending) <= limit:
            lines.append(pending)
            break
        cut = pending[:limit]
        comma = cut.rfind(",")
        if comma < 12:
            comma = limit
        lines.append(pending[:comma + 1].rstrip())
        pending = pending[comma + 1:].lstrip()
    return lines


def _table_blocks(n_items: int, max_blocks: int = 3) -> int:
    """Side-by-side columns of the ranking, so the timeline can stay tall."""
    if n_items > 30:
        wanted = 3
    elif n_items > 12:
        wanted = 2
    else:
        wanted = 1
    return max(1, min(wanted, max_blocks))


class TableTooWide(Exception):
    """The table blocks do not fit the figure width at the table font size."""


# The table may widen left of the plot when its columns need it, down to this edge.
TABLE_MIN_LEFT = 0.012


def _footer_notes(rows: list[dict], official_note: str) -> list[str]:
    """Lines under the table. The estimate note is shown only when a row is estimated."""
    notes = []
    if any(row.get("estimated") for row in rows):
        notes.append("est. = unverified Beach Elite table, not official VIS points")
    if official_note:
        notes.append(" ".join(official_note.split()))
    return notes


def _data_widths(ax, items: list[tuple[str, str]]) -> list[float]:
    """Width of each (text, weight) as a fraction of the axes width."""
    if not items:
        return []
    artists = [
        ax.text(0, -1, text, fontsize=MIN_FONT, fontweight=weight, fontfamily=TABLE_FONT,
                alpha=0, clip_on=False)
        for text, weight in items
    ]
    ax.figure.canvas.draw()
    renderer = ax.figure.canvas.get_renderer()
    axes_px = ax.get_window_extent(renderer).width
    widths = [artist.get_window_extent(renderer).width / axes_px for artist in artists]
    for artist in artists:
        artist.remove()
    return widths


def _draw_flag(ax, noc: str, x: float, y: float, *, faded: bool) -> None:
    """The NOC's flag, top-left at (x, y). No flag when the NOC is not mapped."""
    image = flags.flag_image(noc)
    if image is None:
        return
    from matplotlib.offsetbox import AnnotationBbox, OffsetImage

    box = AnnotationBbox(
        OffsetImage(image, zoom=FLAG_PT / image.shape[0], alpha=0.45 if faded else 1.0),
        (x, y), xycoords="data", box_alignment=(0, 1.08), frameon=True, pad=0,
        # A thin light edge, so a dark stripe (France's blue) does not vanish into the panel.
        bboxprops=dict(edgecolor=MUTED, facecolor="none", linewidth=0.8),
        annotation_clip=False,
    )
    box.set_gid("flag")
    ax.add_artist(box)


def _draw_table(ax, rows: list[dict], qualified: list[str], palette: pd.DataFrame,
                projection: ranking.Projection, notes: list[str],
                event_header: str | None, max_blocks: int = 3) -> None:
    """Every team: #, Team (NOC), Points, and the event while one is in focus.

    Raises TableTooWide, before drawing anything, when the blocks cannot fit.
    """
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    # A rounded panel a little larger than the axes, so the text has a margin.
    ax.patch.set_visible(False)
    from matplotlib.patches import FancyBboxPatch

    pad_x = 0.012
    pad_y = pad_x * ax.get_window_extent().width / max(ax.get_window_extent().height, 1)
    ax.add_patch(FancyBboxPatch(
        (-pad_x, -pad_y), 1 + 2 * pad_x, 1 + 2 * pad_y,
        boxstyle=f"round,pad=0,rounding_size={pad_x}", transform=ax.transAxes,
        facecolor=PANEL, edgecolor="none", zorder=-5, clip_on=False, gid="panel",
    ))
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_visible(False)
    shown = _with_cut_row(rows, projection)
    blocks = _table_blocks(len(shown), max_blocks)
    per = max(1, (len(shown) + blocks - 1) // blocks)
    starred = {f"{row['name']} ({row['noc']})" for row in rows if _olympic_mark(row) == "★"}
    missing = [label for label in qualified if label not in starred]
    qualified_lines = _wrap_line("Qualified: " + ", ".join(missing), 90) if missing else []
    note_lines = []
    for note in notes:
        note_lines.extend(_wrap_line(note, 90))
    footer = len(qualified_lines) + 1 + len(note_lines)
    slots = per + 1 + footer
    step = 0.98 / slots
    gutter = 0.016
    columns = [shown[i * per:(i + 1) * per] for i in range(blocks)]
    # Widths are the longest entry in each column, so the name, NOC, points and event never meet.
    show_event = bool(event_header)
    measured: list[tuple[str, str]] = [("#  Team (NOC)", "bold"), ("Points", "bold")]
    if show_event:
        measured.append((event_header, "bold"))
    measured.append(("— projected cut —", "normal"))
    groups_meta: list[list[tuple]] = []
    for group in columns:
        meta = []
        for row in group:
            if row.get("cut"):
                meta.append(None)
                continue
            rank, name, noc = _rank_label(row), _display_name(row), f"({row['noc']})"
            points, event = _points_cell(row), _event_cell(row) if show_event else ""
            measured.extend([
                (rank, "normal"), (name, "normal"), (noc, "normal"), (points, "normal"),
            ])
            if show_event:
                measured.append((event or " ", "normal"))
            meta.append((rank, name, noc, points, event, _olympic_mark(row) == "✗", row["noc"]))
        groups_meta.append(meta)
    widths = _data_widths(ax, measured)
    cursor = 0
    header_w, points_header_w = widths[cursor], widths[cursor + 1]
    cursor += 2
    event_header_w = 0.0
    if show_event:
        event_header_w = widths[cursor]
        cursor += 1
    cut_w = widths[cursor]
    cursor += 1
    gap = MIN_FONT * (ax.figure.dpi / 72) * 0.55 / ax.get_window_extent().width
    flag_w = FLAG_PT * 4 / 3 * (ax.figure.dpi / 72) / ax.get_window_extent().width
    specs = []
    step_cells = 5 if show_event else 4
    for meta in groups_meta:
        rank_w = name_w = noc_w = points_w = event_w = 0.0
        for item in meta:
            if item is None:
                continue
            rank_w = max(rank_w, widths[cursor])
            name_w = max(name_w, widths[cursor + 1])
            noc_w = max(noc_w, widths[cursor + 2])
            points_w = max(points_w, widths[cursor + 3])
            if show_event:
                event_w = max(event_w, widths[cursor + 4])
            cursor += step_cells
        points_w = max(points_w, points_header_w)
        event_w = max(event_w, event_header_w)
        left = max(header_w, rank_w + gap + flag_w + gap * 0.6 + name_w + gap + noc_w)
        span = left + gap + points_w
        if show_event:
            span += gap + event_w
        specs.append({
            "meta": meta, "rank_w": rank_w, "name_w": name_w, "noc_w": noc_w,
            "left": left, "points_w": points_w, "span": max(span, cut_w),
        })
    block_gutter = max(gap * 2, gutter)
    content = sum(spec["span"] for spec in specs) + block_gutter * (len(specs) - 1)
    box = ax.get_position()
    if content > 0.995:
        if box.x0 > TABLE_MIN_LEFT + 1e-6:
            # Too wide for the plot's width: widen the table to the left (never past the
            # figure edge), then measure again. Nothing has been drawn yet.
            needed = box.width * content / 0.995
            left = max(TABLE_MIN_LEFT, box.x1 - needed)
            ax.set_position([left, box.y0, box.x1 - left, box.height])
            return _draw_table(ax, rows, qualified, palette, projection, notes, event_header,
                               max_blocks)
        if blocks > 1:
            raise TableTooWide(blocks)
    extra = max(0.0, 0.995 - content) / max(1, len(specs) - 1) if len(specs) > 1 else 0.0
    origin = 0.0
    for spec in specs:
        rank_x = origin
        flag_x = rank_x + spec["rank_w"] + gap
        name_x = flag_x + flag_w + gap * 0.6
        noc_x = name_x + spec["name_w"] + gap
        points_x = origin + spec["left"] + gap
        event_x = points_x + spec["points_w"] + gap
        y = 0.99
        ax.text(origin, y, "#  Team (NOC)", fontsize=MIN_FONT, fontweight="bold",
                fontfamily=TABLE_FONT, color=ORANGE, va="top")
        ax.text(points_x, y, "Points", fontsize=MIN_FONT, fontweight="bold",
                fontfamily=TABLE_FONT, color=ORANGE, va="top")
        if show_event:
            ax.text(event_x, y, event_header, fontsize=MIN_FONT, fontweight="bold",
                    fontfamily=TABLE_FONT, color=ORANGE, va="top")
        rule_y = y - step * 0.92
        ax.plot([origin, origin + spec["span"]], [rule_y, rule_y], color=ORANGE, linewidth=1.6,
                solid_capstyle="butt")
        y -= step * 1.08
        for item in spec["meta"]:
            if item is None:
                ax.text(origin, y, "— projected cut —", fontsize=MIN_FONT, fontfamily=TABLE_FONT,
                        color=ORANGE, va="top")
                y -= step
                continue
            rank, name, noc, points, event, capped, noc_code = item
            ink = MUTED if capped else LIGHT
            ax.text(rank_x, y, rank, fontsize=MIN_FONT, fontfamily=TABLE_FONT, color=ink, va="top")
            _draw_flag(ax, noc_code, flag_x, y, faded=capped)
            ax.text(name_x, y, name, fontsize=MIN_FONT, fontfamily=TABLE_FONT, color=ink, va="top")
            noc_colour = MUTED if capped else NOC_INK
            ax.text(noc_x, y, noc, fontsize=MIN_FONT, fontfamily=TABLE_FONT, color=noc_colour, va="top")
            ax.text(points_x, y, points, fontsize=MIN_FONT, fontfamily=TABLE_FONT, color=ink, va="top")
            if show_event and event:
                ax.text(event_x, y, event, fontsize=MIN_FONT, fontfamily=TABLE_FONT, color=ink, va="top")
            y -= step
        origin += spec["span"] + block_gutter + extra
    y = 0.99 - step * (1 + per)
    for line in qualified_lines:
        ax.text(0.0, y, line, fontsize=MIN_FONT, fontfamily=TABLE_FONT, color=LIGHT,
                va="top", clip_on=False)
        y -= step
    ax.text(0.0, y, _LEGEND, fontsize=MIN_FONT, fontfamily=TABLE_FONT, color=NOC_INK,
            va="top", clip_on=False)
    y -= step
    for line in note_lines:
        ax.text(0.0, y, line, fontsize=MIN_FONT, fontfamily=TABLE_FONT, color=NOC_INK,
                va="top", clip_on=False)
        y -= step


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


def _hold_to_today(points, today: date) -> tuple[list[date], list]:
    """One flat segment from 1 Dec through the as-of day."""
    if today < SERIES_START:
        return [], []
    return [SERIES_START, today], [points, points]


def _cumulative(results: pd.DataFrame, team_key: str, dates: list[date], best_n: int, today: date):
    xs, ys = [], []
    started = False
    for day in dates:
        if day < SERIES_START:
            continue
        y = ranking.points_through(results, team_key, day, best_n)
        if y == 0 and not started:
            continue
        started = True
        xs.append(day)
        ys.append(y)
    if today < SERIES_START:
        return xs, ys
    opening = ranking.points_through(results, team_key, SERIES_START, best_n)
    if not xs:
        xs, ys = [SERIES_START], [opening]
    elif xs[0] > SERIES_START and opening:
        # Points carried in from before 1 Dec. A team with none starts at its
        # first result: no climb from zero, so the first segment is flat.
        xs.insert(0, SERIES_START)
        ys.insert(0, opening)
    if xs[-1] < today:
        xs.append(today)
        ys.append(ys[-1])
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


def _bundle_caption(group: list[dict]) -> str:
    """Tier or place, and how many teams share the marker. Points stay on the axis."""
    sample = group[0]
    places = {row.get("place") for row in group}
    count = len(group)
    if len(places) == 1 and None not in places:
        return f"{_ordinal(next(iter(places)))} x{count}"
    return f"{_rank_text(sample['rank'], True)} x{count}"


def _tie_guides(events: pd.DataFrame, gender: str) -> tuple[tuple[date, date] | None, date | None]:
    dubai = None
    itapema = None
    for row in _events(events, gender):
        name = str(row.get("name") or "").lower()
        if row["type"] == ranking.vis.TYPE_WORLD_SERIES and "dubai" in name and row.get("end"):
            dubai = (row["start"] or row["end"], row["end"])
        if row["type"] == ranking.vis.TYPE_BEACH_ELITE and "itapema" in name and row.get("end"):
            itapema = row["end"]
    return dubai, itapema


def _crosses_span(ax, artist, span: tuple[date, date]) -> bool:
    renderer = ax.figure.canvas.get_renderer()
    box = artist.get_window_extent(renderer)
    left, _ = ax.transData.transform((mdates.date2num(span[0]), 0))
    right, _ = ax.transData.transform((mdates.date2num(span[1] + timedelta(days=1)), 0))
    return box.x1 > left and box.x0 < right


def _place_tie_label(ax, x, y, text, colour, dubai, itapema):
    """To the right of the marker. Clear of the Dubai band, else left of Itapema or on a cream box."""
    spot = x + timedelta(days=4)
    artist = ax.text(spot, y, text, color=colour, fontsize=LABEL_FONT,
                     va="center", ha="left", clip_on=False, zorder=5)
    if dubai is None:
        return artist
    ax.figure.canvas.draw()
    if not _crosses_span(ax, artist, dubai):
        return artist
    if itapema is not None:
        artist.set_ha("right")
        artist.set_position((mdates.date2num(itapema - timedelta(days=3)), y))
        ax.figure.canvas.draw()
        renderer = ax.figure.canvas.get_renderer()
        inside = artist.get_window_extent(renderer).x0 >= ax.get_window_extent(renderer).x0
        if inside and not _crosses_span(ax, artist, dubai):
            return artist
    artist.set_ha("left")
    artist.set_position((mdates.date2num(spot), y))
    artist.set_bbox(dict(boxstyle="round,pad=0.12", facecolor=CREAM, edgecolor="none", alpha=0.94))
    return artist


def overlapping_texts(fig) -> list[tuple[str, str]]:
    """Pairs of text boxes that overlap in the figure as it is saved."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    boxes = []
    for artist in fig.findobj(match=lambda item: hasattr(item, "get_text") and hasattr(item, "get_window_extent")):
        text = str(artist.get_text()).strip()
        if not text or not artist.get_visible():
            continue
        try:
            box = artist.get_window_extent(renderer).expanded(-1, -1)
        except (ValueError, RuntimeError):
            continue
        if box.width <= 1 or box.height <= 1:
            continue
        boxes.append((text.replace("\n", " "), box))
    hits = []
    for index, (left, box) in enumerate(boxes):
        for right, other in boxes[index + 1:]:
            if box.overlaps(other):
                hits.append((left[:80], right[:80]))
    return hits


def plot_gender(*, gender: str, gender_name: str, results: pd.DataFrame, projection: ranking.Projection,
                events: pd.DataFrame, quotas: list[ranking.Quota], today: date, best_n: int,
                show_challenge: bool, playing: list[dict] | None = None,
                live_ranges: list[dict] | None = None, official_note: str = "",
                max_blocks: int = 3) -> plt.Figure:
    """One race figure. If the table does not fit in its blocks at 18 pt, use one block fewer."""
    try:
        return _plot_gender(
            gender=gender, gender_name=gender_name, results=results, projection=projection,
            events=events, quotas=quotas, today=today, best_n=best_n,
            show_challenge=show_challenge, playing=playing, live_ranges=live_ranges,
            official_note=official_note, max_blocks=max_blocks,
        )
    except TableTooWide as error:
        blocks = int(error.args[0])
        return plot_gender(
            gender=gender, gender_name=gender_name, results=results, projection=projection,
            events=events, quotas=quotas, today=today, best_n=best_n,
            show_challenge=show_challenge, playing=playing, live_ranges=live_ranges,
            official_note=official_note, max_blocks=blocks - 1,
        )


def _plot_gender(*, gender: str, gender_name: str, results: pd.DataFrame,
                 projection: ranking.Projection, events: pd.DataFrame,
                 quotas: list[ranking.Quota], today: date, best_n: int, show_challenge: bool,
                 playing: list[dict] | None, live_ranges: list[dict] | None,
                 official_note: str, max_blocks: int) -> plt.Figure:
    on_court = [team for team in (playing or []) if team.get("gender") == gender]
    quota_rows = [
        _team_dict(quota.team_name, on_court)
        for quota in quotas
        if quota.gender == gender and quota.awarded_on <= today
    ]
    table_teams = []
    if projection.table is not None and not getattr(projection.table, "empty", True):
        table_teams = projection.table.to_dict("records")
    label_map = _label_map(on_court, quota_rows, live_ranges, table_teams)
    palette = colors.load_assigned()
    rows, qualified_names = _race_rows(
        projection, on_court, live_ranges, quotas, gender, today, label_map,
    )
    focus = _focus_event(events, gender, today, results)
    # A finished event still awaiting official points keeps its estimated cells.
    estimated_focus = focus is not None and any(
        item.get("tournament_no") is not None and focus.get("no") is not None
        and int(item["tournament_no"]) == int(focus["no"])
        for item in live_ranges or []
    )
    if focus is not None and not focus["running"] and not estimated_focus:
        _apply_finished_places(rows, results, focus, gender)
    event_header = event_column_header(focus) if focus is not None else None
    has_cut = projection.cut_points is not None and projection.qualifiers is not None and not projection.qualifiers.empty
    shown_count = len(rows) + (1 if has_cut else 0)
    blocks = _table_blocks(max(shown_count, 1), max_blocks)
    per = max(1, (shown_count + blocks - 1) // blocks)
    notes = _footer_notes(rows, official_note)
    row_in = MIN_FONT * 1.35 / 72
    # One header row, the ranking, and the notes under the table.
    table_h = row_in * (per + 6 + len(notes))
    # Shorter than the table: the series is a few flat lines, not a filled chart.
    timeline_h = 7.5
    fig = plt.figure(figsize=(FIGURE_WIDTH, timeline_h + table_h))
    fig.patch.set_facecolor(NAVY)
    grid = fig.add_gridspec(2, 1, height_ratios=[timeline_h, table_h])
    ax = fig.add_subplot(grid[0])
    side = fig.add_subplot(grid[1])
    ax.set_facecolor(CREAM)
    ax.set_axisbelow(True)
    ax.grid(True, color="#E4D7BC")
    x0 = SERIES_START
    x1 = rules.RANKING_CUTOFF_WINDOW[1] + timedelta(days=6)
    ax.axvspan(rules.RANKING_CUTOFF_WINDOW[0], rules.RANKING_CUTOFF_WINDOW[1],
               color="#C4B79A", alpha=0.45, zorder=0)
    ax.text(rules.RANKING_CUTOFF_WINDOW[1], 0.96, "Olympic Ranking\ncut-off window (TBC)",
            transform=ax.get_xaxis_transform(), fontsize=LABEL_FONT, color="0.35",
            va="top", ha="right", clip_on=True)
    published_through = ranking.last_published_counting_end(events)
    _draw_calendar(ax, events, gender, today, show_challenge, published_through)

    dates = [d for d in ranking.window_dates(results, gender) if d <= today]
    for row in rows:
        if row["points"] is None:
            row["xs"], row["ys"], row["end"] = [], [], None
            continue
        if row["estimated"]:
            xs, ys = _hold_to_today(row["points"], today)
            row["xs"], row["ys"] = xs, ys
            row["end"] = xs[-1] if xs else None
            continue
        xs, ys = _cumulative(results, row["key"], dates, best_n, today)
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

    dubai, itapema = _tie_guides(events, gender)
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
        _place_tie_label(ax, xs[-1], ys[-1], _bundle_caption(group), colour, dubai, itapema)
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
        rank_colour = "0.45" if str(raw_status) == "noc_cap" else colour
        ax.annotate(_rank_label(row), xy=(xs[-1], ys[-1]),
                    xytext=(4, 0), textcoords="offset points", fontsize=LABEL_FONT, color=rank_colour,
                    va="center", ha="left", annotation_clip=False)

    ys_all.extend(_draw_live_ranges(
        ax, results, live_ranges or [], gender, today, best_n, color_of,
    ))

    ranked = [row for row in rows if row["points"] is not None]
    if projection.cut_points is not None:
        ax.axhline(projection.cut_points, color="black", linewidth=2, linestyle="--", zorder=2)
        # Right end of the line: the left edge holds the team and place labels.
        ax.text(0.99, projection.cut_points,
                _cut_caption(projection, estimated=_cut_is_estimated(results, projection)),
                transform=ax.get_yaxis_transform(), va="bottom", ha="right", fontsize=MIN_FONT)
    elif not ranked:
        upcoming = ""
        later = [row for row in _events(events, gender)
                 if row["type"] == ranking.vis.TYPE_BEACH_ELITE and row["end"] >= today]
        if later:
            nxt = min(later, key=lambda row: row["end"])
            upcoming = f"\nNext Beach Elite: {_label(nxt['name'])} (ends {nxt['end']:%d %b %Y})."
        ax.text(0.5, 0.62,
                "No finished counting events in the window yet." + upcoming,
                transform=ax.transAxes, ha="center", va="center", fontsize=LABEL_FONT, color="0.25",
                bbox=dict(boxstyle="round", facecolor=CREAM, edgecolor="#C9BBA4", alpha=0.94))

    if SERIES_START <= today <= x1:
        ax.axvline(today, color="black", linewidth=1.5, zorder=1)

    if ys_all:
        hi = max(ys_all)
        if projection.cut_points is not None:
            hi = max(hi, projection.cut_points)
        ax.set_ylim(0, hi + max(hi * 0.06, 24))
    else:
        ax.set_ylim(0, 1)
        ax.set_yticks([])

    ax.set_xlim(x0, x1)
    ax.set_ylabel(f"Ranking points (best {best_n})", fontsize=LABEL_FONT, color=LIGHT)
    ax.tick_params(labelsize=LABEL_FONT, colors=LIGHT)
    for spine in ax.spines.values():
        spine.set_color("#C4B89A")
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y"))
    fig.subplots_adjust(left=0.11, right=0.985, bottom=0.01, top=0.96, hspace=0.2)
    try:
        _draw_table(side, rows, qualified_names, palette, projection, notes, event_header,
                    max_blocks)
    except TableTooWide:
        plt.close(fig)
        raise
    day = rules.as_of_label(today).removeprefix("as of ")
    fig.suptitle(f"LA 2028 Race - {gender_name.title()} - {day}", fontsize=TITLE_FONT, color=ORANGE,
                 fontweight="bold", y=0.992)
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

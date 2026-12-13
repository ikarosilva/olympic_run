"""LA28 Olympic Ranking computed from FIVB event results.

The published Olympic Ranking (GetBeachOlympicSelectionRanking) is empty for
LA28, so this is our own total. Rule text is the 10 July 2026 qualification
system; page numbers refer to the IOC PDF (version 10 July 2026):
https://stillmed.olympics.com/media/Documents/Olympic-Games/LA28/VBV-LA28-Qualification-System.pdf

Not modelled, because the PDF leaves them to a later step or to FIVB:
- the individual 8-event / 6-event athlete eligibility on p2 (only the team
  minimum of 8 on p3 is applied)
- an NOC declining a place (p6 reallocation)
- a drawing of lots when a tie survives every tie-break (p4); that case is flagged
- Olympic Q-Series places (they are awarded after the ranking cut-off)
"""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

import rules
import vis

log = logging.getLogger(__name__)

HERE = Path(__file__).parent
CONTINENTAL_CSV = HERE / "data" / "continental_champions.csv"

RESULT_COLUMNS = [
    "date", "tournament", "tournament_no", "gender", "type",
    "team_key", "team_name", "noc", "rank", "points", "player1", "player2", "best_one",
]


def counting_types() -> tuple[int, ...]:
    """Worlds, Beach Elite, Challenge, plus Beach World Series when the setting is on."""
    return rules.la28_rules().counting_types


def team_key(player_a, player_b) -> str:
    """Identity of a pair. Sorted, so the order VIS lists the players does not matter.

    Surnames are not an identity: the Paris feed had two different teams with the
    same surnames.
    """
    a, b = sorted(int(x) for x in (player_a, player_b))
    return f"{a}-{b}"


def _as_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def empty_results() -> pd.DataFrame:
    return pd.DataFrame(columns=RESULT_COLUMNS)


def result_row(*, on: date, tournament: str, tournament_no: int, gender: str,
               event_type: int, name: str, noc: str, rank, points,
               player_a, player_b, best_one: bool = False) -> dict:
    a, b = sorted(int(x) for x in (player_a, player_b))
    return {
        "date": _as_date(on),
        "tournament": tournament,
        "tournament_no": int(tournament_no),
        "gender": gender,
        "type": int(event_type),
        "team_key": f"{a}-{b}",
        "team_name": name,
        "noc": (noc or "").upper(),
        "rank": None if rank is None or pd.isna(rank) else int(rank),
        "points": int(points),
        "player1": a,
        "player2": b,
        "best_one": bool(best_one),
    }


def _pick(row: dict, *names):
    lower = {str(k).lower(): v for k, v in row.items()}
    for name in names:
        if name in row and row[name] is not None:
            return row[name]
        value = lower.get(name.lower())
        if value is not None:
            return value
    return None


def _cancelled(row: dict) -> bool:
    # Status 10 showed up on events whose name says CANCELLED (Dec 2026 feed).
    # The code is not in the VIS documentation; the name check is the backstop.
    status = row.get("status")
    if status is not None and str(status) not in ("", "None") and int(status) == 10:
        return True
    return "CANCEL" in str(row.get("name") or "").upper()


def _gender(value) -> str | None:
    if value in (0, "0", "M"):
        return "M"
    if value in (1, "1", "W"):
        return "W"
    return None


def tournaments_in_window(first: date, last: date) -> pd.DataFrame:
    """One row per draw (men and women are separate tournaments) between two dates."""
    raw = vis.tournaments(str(first), str(last))
    rows = []
    for row in raw:
        if _cancelled(row):
            continue
        gender = _gender(row.get("gender"))
        if gender is None or row.get("endDateMainDraw") in (None, ""):
            continue
        rows.append({
            "no": int(row["no"]),
            "code": row.get("code") or "",
            "name": row.get("name") or "",
            "type": int(row["type"]),
            "gender": gender,
            "start": _as_date(row["startDateMainDraw"]) if row.get("startDateMainDraw") else None,
            "end": _as_date(row["endDateMainDraw"]),
            "country": row.get("countryCode") or "",
            "federation": row.get("federationCode") or "",
            "status": row.get("status"),
        })
    columns = ["no", "code", "name", "type", "gender", "start", "end", "country", "federation",
               "status"]
    return pd.DataFrame(rows, columns=columns)


def event_is_finished(status, teams: list[dict]) -> bool:
    """A draw counts only when VIS says it is finished, or the main draw is complete.

    Status 7 is BeachTournamentStatus.Finished. Status 8 is documented as
    PaymentPending but is how many completed 2023-24 events are stored, so a
    complete main draw (every IsInMainDraw team has rank and points) also counts.
    A running event with a few results already posted does not.
    """
    if status is not None and not (isinstance(status, float) and pd.isna(status)):
        try:
            if int(status) == vis.TOURNAMENT_FINISHED:
                return True
        except (TypeError, ValueError):
            pass
    dicts = [team for team in teams if isinstance(team, dict)]
    saw_field = any(_pick(team, "isInMainDraw", "IsInMainDraw") is not None for team in dicts)
    if not saw_field:
        # Payloads from before the field existed: any published result stands.
        return any(
            _pick(team, "rank", "Rank") is not None
            and _pick(team, "earnedPointsTeam", "EarnedPointsTeam") is not None
            for team in dicts
        )
    main = [
        team for team in dicts
        if _pick(team, "isInMainDraw", "IsInMainDraw") in (1, True, "1")
    ]
    if not main:
        return False
    return all(
        _pick(team, "rank", "Rank") is not None
        and _pick(team, "earnedPointsTeam", "EarnedPointsTeam") is not None
        for team in main
    )


def is_continental_tour_final(event_type: int, name: str) -> bool:
    """Paris continental result: only the best one counts.

    The qualification text says recognised Continental Tour Finals. The published
    10 Jun 2024 ranking also includes the continental championships stored as VIS
    type 7 (CEV European Championships, Asian Senior, NORCECA Continental Tour),
    including ones whose name does not say "final". Type 12 is the multi-stage
    continental tour and does not match that ranking, so it stays out. Only the
    best type 7 result per team is kept.
    """
    if int(event_type) != vis.TYPE_CONTINENTAL_CHAMP:
        return False
    return "cancel" not in (name or "").lower()


def fetch_results(today: date, tournaments: pd.DataFrame | None = None, *,
                  cutoff: date | None = None, ruleset: rules.RuleSet | None = None,
                  progress: bool = False) -> pd.DataFrame:
    """One row per main-draw team per finished counting event on or before `today`.

    Which events count comes from `ruleset` (LA28 unless another set is passed).
    An event whose end date is still today is requested, but its cache entry stays
    temporary. A draw that is not finished is left out entirely.
    """
    rs = ruleset or rules.la28_rules()
    cutoff = cutoff or rs.cutoff
    if tournaments is None:
        last = rules.RANKING_CUTOFF_WINDOW[1] if rs.name == "la28" else cutoff - timedelta(days=1)
        tournaments = tournaments_in_window(rs.window_start, last)
    if tournaments.empty:
        return empty_results()
    rows = []
    for event in tournaments.itertuples(index=False):
        final = rs.continental_finals and is_continental_tour_final(event.type, event.name)
        if event.type not in rs.counting_types and not final:
            continue
        end = _as_date(event.end)
        if end < rs.window_start or end >= cutoff or end > today:
            continue
        teams = vis.read_or_skip(
            f"results {event.gender} {event.no}", vis.team_results, event.no, finished=end < today,
        )
        if teams is None:
            continue
        finished = event_is_finished(getattr(event, "status", None), teams)
        if progress:
            print(f"  {event.gender} {event.no} {end} status={event.status} "
                  f"{'in' if finished else 'OUT'} {event.name}", flush=True)
        if not finished:
            continue
        for team in teams:
            # IsInMainDraw is not a filter on who earned points. Qualification
            # teams (IsInQualification, IsInMainDraw 0) still have EarnedPointsTeam
            # on the Paris 2024 feed, and those points are in the official ranking.
            points = _pick(team, "earnedPointsTeam", "EarnedPointsTeam")
            p1 = _pick(team, "noPlayer1", "NoPlayer1")
            p2 = _pick(team, "noPlayer2", "NoPlayer2")
            if points is None or p1 is None or p2 is None:
                continue
            rows.append(result_row(
                on=end, tournament=event.name, tournament_no=event.no,
                gender=event.gender, event_type=event.type,
                name=_pick(team, "name", "Name") or "",
                noc=_pick(team, "federationCode", "FederationCode") or "",
                rank=_pick(team, "rank", "Rank"), points=points, player_a=p1, player_b=p2,
                best_one=final,
            ))
    if not rows:
        return empty_results()
    return pd.DataFrame(rows, columns=RESULT_COLUMNS)


def _tiebreak_key(points: list[int], best_n: int) -> tuple:
    """PDF p4, best first: total points, number of events, then each result from best down.

    `points` is every counting result in the window. The total is the best `best_n`
    of them (see rules.BEST_N_RESULTS). The event count is all of them, including
    results that fell outside the best N.
    """
    ordered = tuple(sorted((int(p) for p in points), reverse=True))
    total = sum(ordered[:best_n])
    return (total, len(ordered), ordered)


def playing_now(today: date, tournaments: pd.DataFrame | None = None) -> list[dict]:
    """Main-draw teams in a counting event that is still running.

    Tournament status 6 is BeachTournamentStatus.Running. Once the draw is
    finished (status 7, or every main-draw team has a rank and points) the
    teams drop off this list and enter the ranking as normal results.
    """
    rs = rules.la28_rules()
    if tournaments is None:
        tournaments = tournaments_in_window(rs.window_start, rules.RANKING_CUTOFF_WINDOW[1])
    if tournaments is None or tournaments.empty:
        return []
    found = []
    for event in tournaments.itertuples(index=False):
        if event.type not in rs.counting_types:
            continue
        try:
            running = int(getattr(event, "status", None)) == vis.TOURNAMENT_RUNNING
        except (TypeError, ValueError):
            running = False
        if not running:
            continue
        end = _as_date(event.end)
        start = getattr(event, "start", None)
        if start is not None and not (isinstance(start, float) and pd.isna(start)):
            if _as_date(start) > today:
                continue
        if end < rs.window_start or end >= rs.cutoff:
            continue
        teams = vis.read_or_skip(
            f"playing {event.gender} {event.no}", vis.team_results, int(event.no), finished=False,
        )
        if teams is None or event_is_finished(getattr(event, "status", None), teams):
            continue
        for team in teams:
            if _pick(team, "isInMainDraw", "IsInMainDraw") not in (1, True, "1"):
                continue
            p1 = _pick(team, "noPlayer1", "NoPlayer1")
            p2 = _pick(team, "noPlayer2", "NoPlayer2")
            if p1 is None or p2 is None:
                continue
            found.append({
                "gender": event.gender,
                "event": event.name,
                "event_end": end,
                "tournament_no": int(event.no),
                "team_key": team_key(p1, p2),
                "team_name": _pick(team, "name", "Name") or "",
                "noc": (_pick(team, "federationCode", "FederationCode") or "").upper(),
                "player1": min(int(p1), int(p2)),
                "player2": max(int(p1), int(p2)),
                "player1_first": _pick(team, "player1FirstName", "Player1FirstName") or "",
                "player1_last": _pick(team, "player1LastName", "Player1LastName") or "",
                "player2_first": _pick(team, "player2FirstName", "Player2FirstName") or "",
                "player2_last": _pick(team, "player2LastName", "Player2LastName") or "",
            })
    _fill_player_names(found)
    return found


def _fill_player_names(teams: list[dict]) -> None:
    """Copy Player1/2 first and last names onto teams that do not have them yet.

    The results request does not ask for those fields, so a running draw is
    read a second time. A failure leaves the names blank and the plot falls
    back to the stored team name.
    """
    pending = [team for team in teams if not (team.get("player1_last") or team.get("player1_first"))]
    if not pending:
        return
    by_event: dict[int, list[dict]] = {}
    for team in pending:
        number = team.get("tournament_no")
        if number is None:
            continue
        by_event.setdefault(int(number), []).append(team)
    for number, group in by_event.items():
        try:
            rows = vis.player_name_list(number)
        except Exception as exc:
            logging.getLogger(__name__).warning("player names %s: %s", number, exc)
            continue
        by_key = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            p1 = _pick(row, "noPlayer1", "NoPlayer1")
            p2 = _pick(row, "noPlayer2", "NoPlayer2")
            if p1 is None or p2 is None:
                continue
            by_key[team_key(p1, p2)] = row
        for team in group:
            row = by_key.get(team["team_key"])
            if not row:
                continue
            team["player1_first"] = _pick(row, "player1FirstName", "Player1FirstName") or ""
            team["player1_last"] = _pick(row, "player1LastName", "Player1LastName") or ""
            team["player2_first"] = _pick(row, "player2FirstName", "Player2FirstName") or ""
            team["player2_last"] = _pick(row, "player2LastName", "Player2LastName") or ""


def _points_for_tiebreak(grp: pd.DataFrame) -> list[int]:
    """Every counting result, except a best-of-one group keeps only its best.

    Paris counts only a team's best Continental Tour Final, for the total, the
    event count, and the single-result tie-break.
    """
    if "best_one" in grp.columns:
        special = grp[grp["best_one"].astype(bool)]
        normal = grp[~grp["best_one"].astype(bool)]
    else:
        special = grp.iloc[0:0]
        normal = grp
    pts = [int(p) for p in normal["points"]]
    if len(special):
        pts.append(int(special["points"].max()))
    return pts


def _start_missing(start) -> bool:
    if start is None or start == "":
        return True
    try:
        return bool(pd.isna(start))
    except TypeError:
        return False


def _span(start, end) -> tuple[date, date]:
    """Main-draw date range. A missing start is the end date (one day)."""
    end_d = _as_date(end)
    if _start_missing(start):
        return end_d, end_d
    start_d = _as_date(start)
    if start_d > end_d:
        return end_d, end_d
    return start_d, end_d


def _span_from_event(row: dict, end) -> tuple[date, date]:
    """Same as _span, and warn when the calendar row has no main-draw start."""
    start = row.get("start")
    if _start_missing(start):
        log.warning(
            "main-draw start date missing; treating as a one-day event on the end date: "
            "no=%s code=%s name=%s",
            row.get("no", row.get("tournament_no", "")),
            row.get("code", "") or "",
            row.get("name") or row.get("tournament") or "",
        )
    return _span(start, end)


def _intersects(left: tuple[date, date], right: tuple[date, date]) -> bool:
    return left[0] <= right[1] and right[0] <= left[1]


def _greedy_nonoverlapping(spans: list[tuple[date, date]]) -> int:
    """Most intervals that do not intersect, picking the earliest end each time."""
    chosen_end = None
    count = 0
    for start, end in sorted(spans, key=lambda span: (span[1], span[0])):
        if chosen_end is not None and start <= chosen_end:
            continue
        count += 1
        chosen_end = end
    return count


def _resolve_mode(mode: str, n_eligible: int, min_events: int, *,
                  as_of: date | None = None, cutoff: date | None = None) -> tuple[str, bool]:
    """strict applies the PDF p3 minimum. provisional ranks on points without it.

    auto stays provisional until at least RANKING_PLACES teams of that gender
    have played the minimum (8 for LA28), or until the ranking cut-off, whichever
    comes first. From the cut-off date the official minimum applies even if fewer
    than 14 teams have reached it. "strict" and "provisional" are overrides.
    A ruleset with no minimum is already strict.

    The second value is True only when auto chose strict because `as_of` is on
    or after the cut-off and fewer than RANKING_PLACES teams meet the minimum.
    """
    if mode not in ("strict", "provisional", "auto"):
        raise ValueError("min_events_mode must be strict, provisional, or auto")
    if mode != "auto":
        return mode, False
    if min_events <= 0 or n_eligible >= rules.RANKING_PLACES:
        return "strict", False
    if as_of is not None and cutoff is not None and as_of >= cutoff:
        return "strict", True
    return "provisional", False


def remaining_playable_events(calendar: pd.DataFrame | None, *, gender: str,
                              ruleset: rules.RuleSet, cutoff: date,
                              finished_nos: set[int],
                              played: list[tuple[date, date]] | None = None) -> int | None:
    """Most counting events one team can still play before the cut-off.

    A team cannot enter two tournaments whose main draws overlap, so this is
    the size of a non-overlapping subset (greedy by earliest end date), not a
    raw count. An event this team already played blocks the other half of an
    overlapping pair. Finished tournaments are not still playable. None when
    no calendar was passed.
    """
    if calendar is None:
        return None
    if calendar.empty:
        return 0
    blocked = list(played or [])
    spans: list[tuple[date, date]] = []
    for row in calendar.to_dict("records"):
        if row.get("gender") != gender or row.get("end") is None or pd.isna(row.get("end")):
            continue
        try:
            event_type = int(row["type"])
        except (TypeError, ValueError, KeyError):
            continue
        if event_type not in ruleset.counting_types:
            continue
        span = _span_from_event(row, row["end"])
        if span[1] < ruleset.window_start or span[1] >= cutoff:
            continue
        try:
            number = int(row["no"])
        except (TypeError, ValueError, KeyError):
            continue
        if number in finished_nos:
            continue
        if any(_intersects(span, done) for done in blocked):
            continue
        spans.append(span)
    return _greedy_nonoverlapping(spans)


def last_published_counting_end(events: pd.DataFrame | None,
                                ruleset: rules.RuleSet | None = None) -> date | None:
    """End date of the latest published event whose type is in the active ruleset.

    The timeline and the race plot both use this, so the "calendar published
    through" note cannot drift. Non-counting events (youth worlds, national
    tours) do not extend it.
    """
    rs = ruleset or rules.la28_rules()
    if events is None or events.empty or "end" not in getattr(events, "columns", []):
        return None
    if "type" not in events.columns:
        return None
    sub = events[events["type"].isin(rs.counting_types)]
    if sub.empty:
        return None
    ends = [_as_date(value) for value in sub["end"] if value is not None and not pd.isna(value)]
    return max(ends) if ends else None


def standings(results: pd.DataFrame, as_of: date, *, best_n: int | None = None,
              min_events: int | None = None, cutoff: date | None = None,
              ruleset: rules.RuleSet | None = None,
              min_events_mode: str = "auto",
              calendar: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per team, best team first, with points as of `as_of`.

    `min_events_mode` does not change the points. It is recorded so project()
    can ignore the PDF p3 minimum until enough teams have played it.
    `on_track_for_min` is n_events plus the most non-overlapping counting
    events this team can still play before the cut-off.
    """
    rs = ruleset or rules.la28_rules()
    best_n = rs.best_n if best_n is None else int(best_n)
    min_events = rs.min_events if min_events is None else int(min_events)
    cutoff = cutoff or rs.cutoff
    if best_n < 1:
        raise ValueError("best_n must be at least 1")
    columns = ["team_key", "team_name", "noc", "gender", "points", "n_events",
               "n_counted", "results_desc", "eligible", "on_track_for_min",
               "finished_events", "min_events", "player1", "player2", "tie_key"]
    if results is None or results.empty:
        return pd.DataFrame(columns=columns)

    df = results.copy()
    df["date"] = df["date"].map(_as_date)
    mask = df["type"].isin(rs.counting_types)
    if "best_one" in df.columns:
        mask = mask | df["best_one"].fillna(False).astype(bool)
    df = df[mask]
    df = df[(df["date"] >= rs.window_start) & (df["date"] < cutoff) & (df["date"] <= as_of)]
    # Estimated points are a display aid. From the cut-off onward only official
    # results count, which is also when auto mode becomes strict.
    if "estimated" in df.columns and as_of >= cutoff:
        keep = ~df["estimated"].map(lambda value: bool(value) if pd.notna(value) else False)
        df = df.loc[keep]
    if df.empty:
        return pd.DataFrame(columns=columns)

    finished_nos = {
        gender: set(int(n) for n in grp["tournament_no"])
        for gender, grp in df.groupby("gender")
    }
    finished_counts = {gender: len(nos) for gender, nos in finished_nos.items()}
    calendar_by_no: dict[int, dict] = {}
    if calendar is not None and not calendar.empty and "no" in calendar.columns:
        for row in calendar.to_dict("records"):
            try:
                calendar_by_no[int(row["no"])] = row
            except (TypeError, ValueError, KeyError):
                continue
    _resolve_mode(min_events_mode, 0, min_events)  # reject an unknown mode here

    built = []
    for (gender, key), grp in df.groupby(["gender", "team_key"], sort=False):
        grp = grp.sort_values("date")
        pts = _points_for_tiebreak(grp)
        total, n_events, ordered = _tiebreak_key(pts, best_n)
        last = grp.iloc[-1]
        played = []
        for rec in grp.to_dict("records"):
            info = calendar_by_no.get(int(rec["tournament_no"]))
            if info is not None and _start_missing(info.get("start")):
                played.append(_span_from_event(info, rec["date"]))
            else:
                start = None if info is None else info.get("start")
                played.append(_span(start, rec["date"]))
        remaining = remaining_playable_events(
            calendar, gender=gender, ruleset=rs, cutoff=cutoff,
            finished_nos=finished_nos.get(gender, set()), played=played,
        )
        on_track = None if remaining is None else n_events + remaining >= min_events
        built.append({
            "team_key": key,
            "team_name": last["team_name"],
            "noc": last["noc"],
            "gender": gender,
            "points": total,
            "n_events": n_events,
            "n_counted": min(n_events, best_n),
            "results_desc": ordered,
            "eligible": n_events >= min_events,  # PDF p3, whether or not it is applied
            "on_track_for_min": on_track,
            "finished_events": finished_counts.get(gender, 0),
            "min_events": min_events,
            "player1": int(last["player1"]),
            "player2": int(last["player2"]),
            "tie_key": (total, n_events, ordered),
        })
    built.sort(key=lambda row: (
        -row["tie_key"][0],
        -row["tie_key"][1],
        tuple(-p for p in row["tie_key"][2]),
        row["team_key"],
    ))
    return pd.DataFrame(built, columns=columns)


@dataclass(frozen=True)
class Quota:
    gender: str
    players: frozenset[int]
    noc: str
    route: str          # "continental" or "worlds"
    awarded_on: date
    team_name: str
    event: str


@dataclass
class Projection:
    table: pd.DataFrame
    qualifiers: pd.DataFrame
    cut_points: int | None
    places: int
    unbroken_tie: bool
    worlds_reallocated: int
    mode: str = "strict"   # resolved: "strict" or "provisional"
    cutoff_forced: bool = False  # auto became strict because as_of is on/after the cut-off


def _players(row) -> frozenset[int]:
    return frozenset((int(row["player1"]), int(row["player2"])))


def project(table: pd.DataFrame, quotas: list[Quota], *, gender: str,
            as_of: date | None = None, places: int | None = None,
            max_per_noc: int | None = None, host_noc: str | None = None,
            min_events_mode: str = "auto") -> Projection:
    """Who would take the Olympic Ranking places as of `as_of`.

    Walk the standings after removing athletes who already have a continental or
    Worlds place (PDF p3-4), stopping at two teams per NOC (p1). The host place
    already uses one USA slot, so US teams are racing for a second (p5).

    If the Worlds winner's athletes already have a place, that Worlds quota goes
    to the next eligible ranking team (PDF p3) and is not one of the 14 ranking
    places. The cut line is the points of the last ranking place actually filled.
    """
    places = rules.PLACES["Olympic Ranking"] if places is None else int(places)
    max_per_noc = rules.MAX_TEAMS_PER_NOC if max_per_noc is None else int(max_per_noc)
    host_noc = rules.HOST_NOC if host_noc is None else host_noc
    as_of = as_of or date.max

    other_players: set[int] = set()
    noc_counts: Counter = Counter()
    # The host place is the NOC's, not a named pair (p5). It still uses a slot.
    if host_noc:
        noc_counts[host_noc] += rules.PLACES["Host (USA)"]

    pending_worlds = 0
    for quota in sorted(quotas, key=lambda q: (q.awarded_on, q.route)):
        if quota.gender != gender or quota.awarded_on > as_of:
            continue
        blocked = bool(quota.players & other_players) or noc_counts[quota.noc] >= max_per_noc
        if blocked:
            # PDF p3: a Worlds title won by athletes who already have a place
            # is reallocated to the next eligible team on the Olympic Ranking.
            if quota.route == "worlds":
                pending_worlds += 1
            continue
        other_players |= set(quota.players)
        noc_counts[quota.noc] += 1

    ranking_players: set[int] = set()
    out_rows = []
    qualifiers = []
    view = table.iloc[0:0] if table is None else table
    if table is not None and not table.empty and "gender" in table.columns:
        view = table[table["gender"] == gender]
    elif table is not None and not table.empty:
        view = table
    if view.empty:
        n_eligible = 0
        threshold = rules.MIN_RANKING_EVENTS
    else:
        if "eligible" in view.columns:
            n_eligible = int(sum(bool(v) for v in view["eligible"] if pd.notna(v)))
        else:
            n_eligible = 0
        threshold = int(view["min_events"].iloc[0]) if "min_events" in view.columns else rules.MIN_RANKING_EVENTS
    mode, cutoff_forced = _resolve_mode(
        min_events_mode, n_eligible, threshold, as_of=as_of, cutoff=rules.RANKING_CUTOFF,
    )
    if table is not None and not table.empty:
        for record in view.to_dict("records"):
            players = _players(record)
            note = ""
            # Provisional ranks on points. The minimum (PDF p3) is not applied.
            if mode == "strict" and not record["eligible"]:
                status, note = "ineligible", "not enough counting events"
            elif players & other_players:
                status, note = "qualified_other", "athlete already qualified"
            elif players & ranking_players:
                status, note = "shared_athlete", "athlete already in via the ranking"
            elif pending_worlds:
                pending_worlds -= 1
                status, note = "qualified_other", "Worlds place reallocated from the ranking"
                other_players |= players
                if record["noc"]:
                    noc_counts[record["noc"]] += 1
            elif len(qualifiers) >= places:
                # Below the cut on points. A full NOC does not change that.
                status = "outside"
            elif record["noc"] and noc_counts[record["noc"]] >= max_per_noc:
                # Points would take an open place, but the NOC already has two.
                status, note = "noc_cap", "over NOC cap"
            else:
                status = "qualifier"
                qualifiers.append(record)
                ranking_players |= players
                if record["noc"]:
                    noc_counts[record["noc"]] += 1
            row = dict(record)
            row["status"] = status
            row["note"] = note
            row["place"] = len(qualifiers) if status == "qualifier" else None
            out_rows.append(row)

    out = pd.DataFrame(out_rows)
    qualified = out[out["status"] == "qualifier"].copy() if not out.empty else out
    filled = 0 if qualified is None or qualified.empty else len(qualified)
    cut = int(qualified.iloc[-1]["points"]) if filled == places else None
    unbroken = False
    if cut is not None:
        last_key = qualified.iloc[-1]["tie_key"]
        for row in out_rows:
            if row["status"] == "outside" and row["tie_key"] == last_key:
                unbroken = True
                break
    return Projection(
        table=out,
        qualifiers=qualified,
        cut_points=cut,
        places=places,
        unbroken_tie=unbroken,
        worlds_reallocated=sum(1 for r in out_rows if r["note"].startswith("Worlds place reallocated")),
        mode=mode,
        cutoff_forced=cutoff_forced,
    )


def load_continental_quotas(path: Path | None = None) -> list[Quota]:
    """Hand-maintained continental winners. Rows without player ids are ignored."""
    path = path or CONTINENTAL_CSV
    if not path.exists():
        return []
    df = pd.read_csv(path, dtype=str)
    if df.empty:
        return []
    quotas = []
    for row in df.to_dict("records"):
        p1, p2 = row.get("no_player1"), row.get("no_player2")
        if p1 in (None, "") or p2 in (None, "") or pd.isna(p1) or pd.isna(p2):
            continue
        gender = str(row["gender"]).strip().upper()
        if gender in ("MEN", "MALE"):
            gender = "M"
        elif gender in ("WOMEN", "FEMALE"):
            gender = "W"
        name = f"{row['player1']}/{row['player2']}"
        quotas.append(Quota(
            gender=gender,
            players=frozenset((int(p1), int(p2))),
            noc=str(row["noc"]).upper(),
            route="continental",
            awarded_on=_as_date(row["date"]) if row.get("date") else date.min,
            team_name=name,
            event=str(row.get("event") or ""),
        ))
    return quotas


def worlds_quotas(results: pd.DataFrame) -> list[Quota]:
    """Rank 1 at the World Championships, once that event has a published result.

    A tie for first place is left unresolved: the PDF breaks that with a draw,
    and this code will not pick a winner.
    """
    if results is None or results.empty:
        return []
    worlds = results[results["type"] == vis.TYPE_WORLD_CHAMPS]
    quotas = []
    if worlds.empty:
        return quotas
    for (_, _), grp in worlds.groupby(["gender", "tournament_no"], sort=False):
        winners = grp[grp["rank"] == 1]
        if len(winners) != 1:
            continue
        row = winners.iloc[0]
        quotas.append(Quota(
            gender=row["gender"],
            players=frozenset((int(row["player1"]), int(row["player2"]))),
            noc=row["noc"],
            route="worlds",
            awarded_on=_as_date(row["date"]),
            team_name=row["team_name"],
            event=row["tournament"],
        ))
    return quotas


def points_through(results: pd.DataFrame, team: str, on: date, best_n: int) -> int:
    """Best-N points for one team from counting results ending on or before `on`."""
    if results is None or results.empty:
        return 0
    grp = results[(results["team_key"] == team) & (results["date"].map(_as_date) <= on)]
    if grp.empty:
        return 0
    return _tiebreak_key([int(p) for p in grp["points"]], best_n)[0]


def window_dates(results: pd.DataFrame, gender: str) -> list[date]:
    if results is None or results.empty:
        return []
    days = {_as_date(d) for d, g in zip(results["date"], results["gender"]) if g == gender}
    return sorted(days)

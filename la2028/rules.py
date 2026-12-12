"""LA28 beach volleyball qualification rules.

Source: IOC/FIVB "Qualification System - Games of the XXXIV Olympiad - LA28",
Beach Volleyball, version as of 10 July 2026 (page numbers in comments).

Paris 2024 is a second parameter set, from the 25 July 2023 qualification
system: best 12 results, 1 Jan 2023 through 9 Jun 2024.
"""
from dataclasses import dataclass
from datetime import date, datetime, timezone

import vis

TEAMS_PER_GENDER = 24          # p1: 23 quota + 1 host
MAX_TEAMS_PER_NOC = 2          # p1
HOST_NOC = "USA"               # p5: one host-country place per gender
PLACES = {                     # per gender, p3-5
    "Continental Championships / Tour Finals 2026": 5,
    "World Championships 2027": 1,
    "Olympic Ranking": 14,
    "Olympic Q-Series": 3,
    "Host (USA)": 1,
}
RANKING_PLACES = PLACES["Olympic Ranking"]  # p3
MIN_RANKING_EVENTS = 8         # p3: Worlds 2027 + Beach Pro Tour (Elite, Challenge)
# p4: "total FIVB Ranking Points accumulated as a team" in those events. The PDF
# does not say whether every result counts. Paris 2024 kept the best 12. This is
# a setting, not a stated LA28 rule — change it when FIVB publishes the ranking.
BEST_N_RESULTS = 12
# VIS type 3, Beach World Series. The LA28 PDF (p3-4) names Worlds, Elite and
# Challenge only, so whether type 3 counts is unconfirmed. Default on until FIVB
# says otherwise. See PLAN.md open questions.
COUNT_WORLD_SERIES = True

QUALIFICATION_PERIOD = (date(2026, 8, 1), date(2028, 6, 11))     # p2
CONTINENTAL_QUALIFIERS = (date(2026, 8, 1), date(2026, 11, 15))  # p3, p7
# p4 tie-break criteria count points "from 1 November 2026": taken here as the
# start of the ranking window (inference; the document does not say so directly).
RANKING_POINTS_START = date(2026, 11, 1)
RANKING_CUTOFF_WINDOW = (date(2028, 2, 29), date(2028, 3, 31))   # p2-4, "date TBC"

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def utc_today() -> date:
    """The date a run is for. UTC, so a late evening locally is the next day."""
    return datetime.now(timezone.utc).date()


def as_of_label(day: date) -> str:
    """Subtitle for a figure. Example: as of 12 Dec 2026."""
    return f"as of {day.day} {_MONTHS[day.month - 1]} {day.year}"


# Events count only when they end before the cut-off (p4: "until" that date).
# The day itself is TBC inside the window above. Until FIVB names it, use the
# first day of the window so an event inside the uncertain stretch is not counted.
RANKING_CUTOFF = RANKING_CUTOFF_WINDOW[0]
Q_SERIES = [                                                      # p5
    ("Q-Series Shanghai", date(2028, 5, 11), date(2028, 5, 14)),
    ("Q-Series Montreal", date(2028, 6, 1), date(2028, 6, 4)),
    ("Q-Series Orlando", date(2028, 6, 8), date(2028, 6, 11)),
]
REALLOCATION_DEADLINE = date(2028, 6, 24)                         # p8
SPORT_ENTRIES_DEADLINE = date(2028, 6, 26)                        # p8
GAMES = (date(2028, 7, 14), date(2028, 7, 30))                    # p8


@dataclass(frozen=True)
class RuleSet:
    """One qualification system's counting window and event list.

    LA28 and Paris share the ranking code. They do not share these numbers.
    """
    name: str
    window_start: date
    cutoff: date                 # an event ending on this day is excluded
    counting_types: tuple[int, ...]
    best_n: int
    min_events: int
    # Paris: a recognised Continental Tour Final counts, and only the best one.
    continental_finals: bool = False
    ranking_places: int = 14
    max_per_noc: int = 2
    host_noc: str | None = "USA"


def la28_rules() -> RuleSet:
    """The LA28 set. World Series follows COUNT_WORLD_SERIES at call time."""
    types = (vis.TYPE_WORLD_CHAMPS, vis.TYPE_BEACH_ELITE, vis.TYPE_CHALLENGE)
    if COUNT_WORLD_SERIES:
        types = types + (vis.TYPE_WORLD_SERIES,)
    return RuleSet(
        name="la28",
        window_start=RANKING_POINTS_START,
        cutoff=RANKING_CUTOFF,
        counting_types=types,
        best_n=BEST_N_RESULTS,
        min_events=MIN_RANKING_EVENTS,
        continental_finals=False,
        ranking_places=PLACES["Olympic Ranking"],
        max_per_noc=MAX_TEAMS_PER_NOC,
        host_noc=HOST_NOC,
    )


# Paris 2024 Olympic Ranking (qualification system, 25 July 2023).
# Best 12 team results from 1 Jan 2023 through 9 Jun 2024 in the 2023 World
# Championships, Beach Pro Tour Elite / Challenge / Futures / Finals, and one
# continental championship (VIS type 7; only the best one counts). The published
# list is the ranking itself: no host slot and no 8-event team minimum.
PARIS = RuleSet(
    name="paris2024",
    window_start=date(2023, 1, 1),
    cutoff=date(2024, 6, 10),
    counting_types=(
        vis.TYPE_WORLD_CHAMPS,
        vis.TYPE_BEACH_ELITE,
        vis.TYPE_CHALLENGE,
        vis.TYPE_FUTURES,
        vis.TYPE_BPT_FINALS,
    ),
    best_n=12,
    min_events=0,
    continental_finals=True,
    ranking_places=17,
    max_per_noc=2,
    host_noc=None,
)

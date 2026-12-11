"""LA28 beach volleyball qualification rules.

Source: IOC/FIVB "Qualification System - Games of the XXXIV Olympiad - LA28",
Beach Volleyball, version as of 10 July 2026 (page numbers in comments).
"""
from datetime import date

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

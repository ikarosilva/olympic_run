"""Minimal client for the FIVB VIS web service (the source behind fivb.com rankings).

VIS is public but undocumented; keep request volume low and cache results.
"""
import hashlib
import json
import re
import time
from pathlib import Path

import requests

VIS_URL = "https://www.fivb.org/Vis2009/XmlRequest.asmx"
USER_AGENT = "olympic_run-la28/0.1"

# VIS beach tournament type codes.
# The March 2024 SDK (BeachTournamentType) stops at 50. 51-54 are live-data values.
TYPE_WORLD_SERIES = 3   # SDK name WorldSeries. Live name "Beach World Series" (from 2027).
TYPE_WORLD_CHAMPS = 4   # SDK: WorldChamp
TYPE_BEACH_ELITE = 51   # Beach Pro Tour Elite (now "Beach Elite"); not in the 2024 SDK
TYPE_CHALLENGE = 52     # Beach Pro Tour Challenge; not in the 2024 SDK
TYPE_FUTURES = 53       # Beach Pro Tour Futures (does not count for LA28); not in the 2024 SDK
TYPE_BPT_FINALS = 54    # Beach Pro Tour Finals; not in the 2024 SDK
TYPE_CONTINENTAL_CHAMP = 7   # SDK: ContinentalChamp
TYPE_CONTINENTAL_TOUR = 12   # SDK: ContinentalTour

# BeachTournamentStatus in the SDK. Live feeds also use 10 for cancelled events.
TOURNAMENT_RUNNING = 6
TOURNAMENT_FINISHED = 7

# Refetch unfinished tournaments and the live calendar no more often than this.
CACHE_TTL = 300  # seconds
CACHE_DIR = Path(__file__).parent / "data" / "cache"

_TYPE_RE = re.compile(r'Type="([^"]+)"')
_TOURNAMENT_RE = re.compile(r'NoTournament="(\d+)"')


def _headers(accept: str | None = None) -> dict:
    headers = {"User-Agent": USER_AGENT}
    if accept:
        headers["Accept"] = accept
    return headers


def request_json(xml_request: str, timeout: int = 30) -> dict:
    r = requests.get(VIS_URL, params={"Request": xml_request},
                     headers=_headers("application/json"), timeout=timeout)
    r.raise_for_status()
    return r.json()


def read_or_skip(label: str, fn, *args, **kwargs):
    """One VIS read. A network or payload failure is printed and returned as None.

    An empty successful response is not a failure. The caller leaves that
    event missing. There is no retry.
    """
    try:
        return fn(*args, **kwargs)
    except (requests.RequestException, RuntimeError) as exc:
        print(f"{label}: {type(exc).__name__}: {exc}", flush=True)
        return None


def request_xml(xml_request: str, timeout: int = 60) -> str:
    """VIS request that must stay XML.

    GetBeachOlympicSelectionRanking answers NotInJson if Accept is application/json.
    This call sends no Accept header.
    """
    r = requests.get(VIS_URL, params={"Request": xml_request},
                     headers=_headers(), timeout=timeout)
    r.raise_for_status()
    return r.text


def _cache_path(xml_request: str) -> Path:
    digest = hashlib.sha256(xml_request.encode("utf-8")).hexdigest()[:20]
    kind = _TYPE_RE.search(xml_request)
    name = re.sub(r"[^A-Za-z0-9]+", "", kind.group(1)) if kind else "request"
    number = _TOURNAMENT_RE.search(xml_request)
    suffix = f"-{number.group(1)}" if number else ""
    return CACHE_DIR / f"{name}{suffix}-{digest}.json"


def _as_list(data) -> list:
    if data is None:
        return []
    if isinstance(data, dict):
        return [data]
    return list(data)


def cached_json(xml_request: str, *, permanent_if=None, timeout: int = 30) -> dict:
    """Return a VIS JSON payload, reading la2028/data/cache when it is still valid.

    The cache file is keyed by the exact request XML. `permanent_if(payload)` decides
    whether that response is final. Permanent entries are kept. Anything else is
    refetched once it is older than CACHE_TTL.
    """
    path = _cache_path(xml_request)
    now = time.time()
    if path.exists():
        blob = json.loads(path.read_text(encoding="utf-8"))
        if blob.get("permanent"):
            return blob["payload"]
        if now - float(blob.get("fetched_at", 0)) < CACHE_TTL:
            return blob["payload"]
    payload = request_json(xml_request, timeout=timeout)
    if not isinstance(payload, dict) or "data" not in payload:
        raise RuntimeError(f"Unexpected VIS payload for {xml_request[:120]}")
    permanent = bool(permanent_if and permanent_if(payload))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({
        "request": xml_request,
        "fetched_at": now,
        "permanent": permanent,
        "payload": payload,
    }, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return payload


def cached_xml(xml_request: str, *, permanent_if=None, timeout: int = 60) -> str:
    """Same cache as cached_json, but the payload is the raw XML text."""
    path = _cache_path(xml_request)
    now = time.time()
    if path.exists():
        blob = json.loads(path.read_text(encoding="utf-8"))
        if blob.get("format") == "xml" and (
            blob.get("permanent") or now - float(blob.get("fetched_at", 0)) < CACHE_TTL
        ):
            return blob["payload"]
    payload = request_xml(xml_request, timeout=timeout)
    permanent = bool(permanent_if and permanent_if(payload))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({
        "request": xml_request,
        "fetched_at": now,
        "permanent": permanent,
        "format": "xml",
        "payload": payload,
    }, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return payload


def results_published(payload: dict) -> bool:
    """True once VIS has filled rank and points for at least one team.

    Finished events still leave rank null for entries that did not play the main
    draw (seen on Elite Hamburg 2026). Nulls on every row mean the event is not
    final yet, so the caller must not keep that response forever.
    """
    for row in _as_list(payload.get("data")):
        if not isinstance(row, dict):
            continue
        if row.get("rank") is not None and row.get("earnedPointsTeam") is not None:
            return True
    return False


def main_draw_complete(payload: dict) -> bool:
    """True when every IsInMainDraw team has a rank and points.

    Responses that predate the IsInMainDraw field fall back to results_published,
    so a cache written before that field existed is still treated as final once
    any team has points.
    """
    teams = [t for t in _as_list(payload.get("data")) if isinstance(t, dict)]
    saw = False
    main = []
    for team in teams:
        if "isInMainDraw" in team or "IsInMainDraw" in team:
            saw = True
            flag = team.get("isInMainDraw", team.get("IsInMainDraw"))
            if flag in (1, True, "1"):
                main.append(team)
    if not saw:
        return results_published(payload)
    if not main:
        return False
    return all(
        team.get("rank") is not None and team.get("earnedPointsTeam") is not None
        for team in main
    )


def tournaments(first_date: str, last_date: str) -> list[dict]:
    """All beach tournaments whose dates fall in [first_date, last_date] (YYYY-MM-DD)."""
    req = ('<Request Type="GetBeachTournamentList" '
           'Fields="No Code Name Type StartDateMainDraw EndDateMainDraw Gender Status CountryCode '
           'FederationCode">'
           f'<Filter FirstDate="{first_date}" LastDate="{last_date}" /></Request>')
    # The calendar changes as FIVB adds events, so this is never permanent.
    payload = cached_json(req, permanent_if=None)
    return _as_list(payload.get("data"))


def team_list_request(tournament_no: int) -> str:
    return ('<Request Type="GetBeachTeamList" '
            'Fields="No Name Rank EarnedPointsTeam NoPlayer1 NoPlayer2 FederationCode '
            'IsInMainDraw IsInQualification IsInReserve Status">'
            f'<Filter NoTournament="{int(tournament_no)}"/></Request>')


def player_name_request(tournament_no: int) -> str:
    """One VIS name per player. Kept separate so the results cache is not refetched."""
    return ('<Request Type="GetBeachTeamList" '
            'Fields="No NoPlayer1 NoPlayer2 Player1FirstName Player1LastName '
            'Player2FirstName Player2LastName">'
            f'<Filter NoTournament="{int(tournament_no)}"/></Request>')


def player_name_list(tournament_no: int) -> list[dict]:
    """Player1FirstName/LastName and Player2FirstName/LastName for one draw."""
    payload = cached_json(player_name_request(tournament_no), permanent_if=None)
    return _as_list(payload.get("data"))


def entry_request(tournament_no: int) -> str:
    """Entry position and entry points (pre-event strength). Separate so the results cache stays."""
    return ('<Request Type="GetBeachTeamList" '
            'Fields="No NoPlayer1 NoPlayer2 PositionInEntry EntryPoints">'
            f'<Filter NoTournament="{int(tournament_no)}"/></Request>')


def entry_list(tournament_no: int) -> list[dict]:
    """Entry list as it stands. Not permanent: FIVB can still edit it before the event."""
    payload = cached_json(entry_request(tournament_no), permanent_if=None)
    return _as_list(payload.get("data"))


def player_request(player_no: int) -> str:
    return f'<Request Type="GetPlayer" No="{int(player_no)}" Fields="Height Birthdate"/>'


def player_profile(player_no: int) -> dict:
    """Height and birth date for one player, cached permanently (one request per player ever).

    The birth date is only used to compute an age. It is never written to the archive.
    """
    payload = cached_json(player_request(player_no), permanent_if=lambda _payload: True)
    data = payload.get("data")
    return data if isinstance(data, dict) else {}


def match_list_request(tournament_no: int) -> str:
    return ('<Request Type="GetBeachMatchList" '
            'Fields="No NoInTournament NoTournament NoTeamA NoTeamB TeamAName TeamBName '
            'PointsTeamA PointsTeamB MatchPointsA MatchPointsB Winner RoundName RoundPhase '
            'Status UtcDate UtcTime LocalDate LocalTime Court NoPool '
            'PointsTeamASet1 PointsTeamBSet1 PointsTeamASet2 PointsTeamBSet2 '
            'PointsTeamASet3 PointsTeamBSet3 DurationSet1 DurationSet2 DurationSet3">'
            f'<Filter NoTournament="{int(tournament_no)}"/></Request>')


def match_list(tournament_no: int, *, finished: bool = False) -> list[dict]:
    """Matches in one tournament. A finished event is cached permanently."""
    req = match_list_request(tournament_no)

    def permanent_if(payload: dict) -> bool:
        rows = [row for row in _as_list(payload.get("data")) if isinstance(row, dict)]
        if not rows:
            return False
        return finished and all(row.get("status") in (12, 13, 14, 15, "12", "13", "14", "15")
                                for row in rows)

    payload = cached_json(req, permanent_if=permanent_if)
    return _as_list(payload.get("data"))


STAT_FIELDS = (
    "NoItem ItemType NoMatch NoTournament SpikeTotal SpikePoint SpikeFault SpikeContinue "
    "BlockTotal BlockPoint BlockFault BlockContinue ServeTotal ServePoint ServeFault ServeContinue "
    "ReceptionTotal ReceptionFault ReceptionContinue DigTotal DigExcellent DigFault DigContinue "
    "SetTotal SetFault SetContinue PointTotal AttemptTotal FaultTotal NbRallies NbMatches NbSets"
)


def statistic_request(tournament_no: int) -> str:
    return ('<Request Type="GetBeachStatisticList" SumBy="Match" '
            f'Fields="{STAT_FIELDS}">'
            f'<Filter NoTournaments="{int(tournament_no)}"/></Request>')


def statistics(tournament_no: int, *, finished: bool = False) -> list[dict]:
    """Per-player match stats for one tournament.

    An HTTP error is raised and nothing is cached. An empty string in a field
    means the value is missing, and is kept as an empty string rather than 0.
    """
    req = statistic_request(tournament_no)

    def permanent_if(payload: dict) -> bool:
        rows = [row for row in _as_list(payload.get("data")) if isinstance(row, dict)]
        return finished and any(row.get("itemType") in (30, "30") for row in rows)

    payload = cached_json(req, permanent_if=permanent_if)
    return _as_list(payload.get("data"))


def team_results(tournament_no: int, *, finished: bool = False) -> list[dict]:
    """Teams in one draw. Rank and EarnedPointsTeam stay null until the event is over.

    Pass finished=True only when the tournament end date is already in the past.
    A past event is cached permanently once results are published. A live event
    (or a past event whose points are still empty) is refetched after CACHE_TTL.
    """
    req = team_list_request(tournament_no)

    def permanent_if(payload: dict) -> bool:
        # A past end date is not enough: keep refetching until the main draw is complete.
        return finished and main_draw_complete(payload)

    payload = cached_json(req, permanent_if=permanent_if)
    return _as_list(payload.get("data"))

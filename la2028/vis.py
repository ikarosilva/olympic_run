"""Minimal client for the FIVB VIS web service (the source behind fivb.com rankings).

VIS is public but undocumented; keep request volume low and cache results.
"""
import requests

VIS_URL = "https://www.fivb.org/Vis2009/XmlRequest.asmx"

# VIS beach tournament type codes observed in GetBeachTournamentList (Dec 2026)
TYPE_WORLD_CHAMPS = 4
TYPE_BEACH_ELITE = 51   # Beach Pro Tour Elite (now "Beach Elite")
TYPE_CHALLENGE = 52     # Beach Pro Tour Challenge
TYPE_FUTURES = 53       # Beach Pro Tour Futures (does not count for LA28 ranking)


def request_json(xml_request: str, timeout: int = 30) -> dict:
    r = requests.get(VIS_URL, params={"Request": xml_request},
                     headers={"Accept": "application/json"}, timeout=timeout)
    r.raise_for_status()
    return r.json()


def tournaments(first_date: str, last_date: str) -> list[dict]:
    """All beach tournaments whose dates fall in [first_date, last_date] (YYYY-MM-DD)."""
    req = ('<Request Type="GetBeachTournamentList" '
           'Fields="No Code Name Type StartDateMainDraw EndDateMainDraw Gender Status CountryCode">'
           f'<Filter FirstDate="{first_date}" LastDate="{last_date}" /></Request>')
    return request_json(req)["data"]

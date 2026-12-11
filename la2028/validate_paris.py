"""Compare our Paris 2024 points with FIVB's published Olympic ranking.

The official list is GetBeachOlympicSelectionRanking for 10 Jun 2024. That
request is XML only. Paris2024.csv is not used.

Run from the repo root: python la2028/validate_paris.py
"""
from __future__ import annotations

import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import ranking
import rules
import vis

HERE = Path(__file__).parent
OUT = HERE / "output" / "validate_paris.md"
REFERENCE = "2024-06-10"
AS_OF = date(2024, 6, 9)

# Official TeamCountryCode is 2 letters. VIS federation codes are 3. Used only
# when two of our teams collapse to the same display name.
COUNTRY2_TO_NOC = {
    "AR": "ARG", "AU": "AUS", "AT": "AUT", "BE": "BEL", "BR": "BRA", "CA": "CAN",
    "CH": "SUI", "CL": "CHI", "CN": "CHN", "CO": "COL", "CZ": "CZE", "DE": "GER",
    "DK": "DEN", "ES": "ESP", "FI": "FIN", "FR": "FRA", "GB": "GBR", "HU": "HUN",
    "IT": "ITA", "JP": "JPN", "LV": "LAT", "MX": "MEX", "NL": "NED", "NO": "NOR",
    "NZ": "NZL", "PL": "POL", "PT": "POR", "QA": "QAT", "SE": "SWE", "US": "USA",
    "UY": "URU", "ZA": "RSA",
}


def _norm_token(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def name_key(team_name: str) -> tuple[str, ...]:
    """Sorted display-name tokens. Player order in the VIS name does not matter."""
    parts = re.split(r"[/|]", team_name or "")
    return tuple(sorted(token for token in (_norm_token(p) for p in parts) if token))


def official_ranking(gender: str) -> list[dict]:
    """gender is M or W, as the ranking request documents it (not 0/1)."""
    req = (
        "<Requests><Request Type=\"GetBeachOlympicSelectionRanking\" "
        f"ReferenceDate=\"{REFERENCE}\" Gender=\"{gender}\" "
        "Fields=\"Position Points Status SelectionRank Rank TeamName "
        "TeamCountryCode NbParticipations\"/></Requests>"
    )
    xml = vis.cached_xml(
        req, permanent_if=lambda text: "BeachOlympicSelectionRankingEntry" in text,
    )
    rows = []
    for node in ET.fromstring(xml).iter("BeachOlympicSelectionRankingEntry"):
        rows.append({
            "position": int(node.attrib["Position"]),
            "points": int(node.attrib["Points"]),
            "status": node.attrib.get("Status", ""),
            "name": node.attrib.get("TeamName", ""),
            "country": node.attrib.get("TeamCountryCode", ""),
            "events": int(node.attrib.get("NbParticipations") or 0),
            "key": name_key(node.attrib.get("TeamName", "")),
        })
    rows.sort(key=lambda row: row["position"])
    return rows


def _index_ours(table) -> dict[tuple, list[dict]]:
    grouped: dict[tuple, list[dict]] = {}
    for i, row in enumerate(table.itertuples(index=False), start=1):
        item = {
            "position": i,
            "points": int(row.points),
            "events": int(row.n_events),
            "name": row.team_name,
            "noc": row.noc,
            "key": name_key(row.team_name),
        }
        grouped.setdefault(item["key"], []).append(item)
    return grouped


def _match(official: dict, grouped: dict[tuple, list[dict]]) -> dict | None:
    cands = grouped.get(official["key"]) or []
    if len(cands) == 1:
        return cands[0]
    if len(cands) > 1:
        want = COUNTRY2_TO_NOC.get(official["country"], official["country"])
        same = [c for c in cands if c["noc"] == want]
        if len(same) == 1:
            return same[0]
    return None


def _cause(official: dict, ours: dict | None) -> str:
    if ours is None:
        return "no team in the counting events has this display name (name match failed, or they played no counting event)"
    bits = []
    delta = ours["points"] - official["points"]
    if delta > 0:
        bits.append(f"{delta} points above the official total (an event we count may be outside FIVB's list)")
    elif delta < 0:
        bits.append(f"{-delta} points below the official total (a counting event is missing or was dropped)")
    if ours["events"] != official["events"]:
        bits.append(
            f"event count {ours['events']} vs official NbParticipations {official['events']}"
        )
    if delta == 0 and ours["position"] != official["position"]:
        bits.append("same points, different place: tie-break, or a team above them did not match")
    if not bits:
        bits.append("position differs")
    return "; ".join(bits)


def _section(gender_label: str, gender_code: str, results) -> tuple[str, dict]:
    official = [row for row in official_ranking(gender_code) if row["position"] <= 30]
    ours = ranking.standings(results, AS_OF, ruleset=rules.PARIS)
    ours = ours[ours["gender"] == gender_code].reset_index(drop=True)
    grouped = _index_ours(ours)
    points_ok = position_ok = 0
    mismatches = []
    for row in official:
        hit = _match(row, grouped)
        same_points = hit is not None and hit["points"] == row["points"]
        same_pos = hit is not None and hit["position"] == row["position"]
        points_ok += int(same_points)
        position_ok += int(same_pos)
        if same_points and same_pos:
            continue
        mismatches.append((row, hit))
    lines = [
        f"## {gender_label}",
        "",
        f"- Points match: {points_ok} / 30",
        f"- Position match: {position_ok} / 30",
        "",
    ]
    if mismatches:
        lines.append("| Official pos | Team | Country | Official pts | Our pos | Our pts | Our events | Likely cause |")
        lines.append("| ---: | --- | --- | ---: | ---: | ---: | ---: | --- |")
        for row, hit in mismatches:
            if hit is None:
                ours_pos = ours_pts = ours_n = "—"
            else:
                ours_pos, ours_pts, ours_n = hit["position"], hit["points"], hit["events"]
            lines.append(
                f"| {row['position']} | {row['name']} | {row['country']} | {row['points']} "
                f"| {ours_pos} | {ours_pts} | {ours_n} | {_cause(row, hit)} |"
            )
        lines.append("")
    else:
        lines.append("No mismatches in the top 30.")
        lines.append("")
    stats = {"points": points_ok, "position": position_ok, "mismatches": len(mismatches)}
    return "\n".join(lines), stats


def main() -> None:
    events = ranking.tournaments_in_window(rules.PARIS.window_start, AS_OF)
    results = ranking.fetch_results(date(2024, 6, 10), events, ruleset=rules.PARIS, progress=True)
    counted = events[events["type"].isin(rules.PARIS.counting_types)]
    finals = events[events.apply(
        lambda row: ranking.is_continental_tour_final(row["type"], row["name"]), axis=1
    )]
    header = [
        "# Paris 2024 Olympic ranking check",
        "",
        f"Official list: GetBeachOlympicSelectionRanking, ReferenceDate {REFERENCE}.",
        "Our list: best 12 results from 1 Jan 2023 through 9 Jun 2024.",
        "Counting events: 2023 World Championships, Beach Pro Tour Elite, Challenge,",
        "Futures and Finals, plus recognised Continental Tour Finals (best one only).",
        "The 8-event minimum, the NOC cap and the host place are not applied here:",
        "this compares the points list, not who would have taken a quota.",
        "",
        "Assumption: VIS has no flag for a recognised Continental Tour Final.",
        "Every VIS type 7 event (continental championship) is treated as that result,",
        "and only a team's best one counts. Checked against the published ranking:",
        "this includes the CEV European Championships, the Asian Senior Championship",
        "and the NORCECA Continental Tour, not only events whose name says \"final\".",
        "Type 12 continental-tour stages do not match the published list, so they",
        "are left out. Beach Pro Tour Finals (VIS type 54) count as normal results,",
        "because the Paris qualification system names them separately.",
        "",
        f"Draws considered: {len(counted)} Beach Pro Tour / Worlds, {len(finals)} continental finals.",
        "",
        "Continental finals included:",
        "",
    ]
    if finals.empty:
        header.append("- none")
    else:
        for row in finals.sort_values(["end", "gender"]).itertuples(index=False):
            header.append(f"- {row.end} {row.gender} {row.no} {row.name}")
    header.append("")
    parts = ["\n".join(header)]
    for label, code in (("Women", "W"), ("Men", "M")):
        text, stats = _section(label, code, results)
        print(f"{label}: points {stats['points']}/30, position {stats['position']}/30, "
              f"mismatches {stats['mismatches']}")
        parts.append(text)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(parts), encoding="utf-8")
    print(f"wrote {OUT}")
    print(f"result rows: {len(results)}")


if __name__ == "__main__":
    main()

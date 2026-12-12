"""The official-ranking check uses a made-up payload. It is not FIVB data."""
import json
from datetime import date

import check_official

# FIXTURE. Invented for this test. Not a published ranking and not written as output.
FIXTURE_WOMEN = """
<BeachOlympicSelectionRanking>
  <BeachOlympicSelectionRankingEntry Position="1" Points="1000"
    TeamName="Alpha/Beta" TeamCountryCode="BR" NbParticipations="3"/>
  <BeachOlympicSelectionRankingEntry Position="2" Points="800"
    TeamName="Gamma/Delta" TeamCountryCode="US" NbParticipations="2"/>
</BeachOlympicSelectionRanking>
"""


def test_an_empty_document_is_unpublished():
    assert check_official.parse_entries("", "W") == []
    assert check_official.parse_entries("<Response>nothing</Response>", "W") == []
    assert check_official.summary([], date(2026, 12, 12), published=False) == ""


def test_a_fixture_payload_is_compared_and_does_not_raise(tmp_path):
    official = check_official.parse_entries(FIXTURE_WOMEN, "W")
    assert [row["team"] for row in official] == ["Alpha/Beta", "Gamma/Delta"]
    ours = [
        {"gender": "W", "rank": 1, "points": 1000, "team": "Beta/Alpha",
         "key": ("W", check_official.name_key("Beta/Alpha"))},
        {"gender": "W", "rank": 2, "points": 700, "team": "Gamma/Delta",
         "key": ("W", check_official.name_key("Gamma/Delta"))},
        {"gender": "W", "rank": 3, "points": 50, "team": "Only/Us",
         "key": ("W", check_official.name_key("Only/Us"))},
    ]
    compared = check_official.compare(ours, official)
    by_name = {row["team"]: row for row in compared}
    # Player order does not matter, and equal rank and points are not a difference.
    assert by_name["Beta/Alpha"]["differs"] is False
    assert by_name["Beta/Alpha"]["difference"] == 0
    assert by_name["Gamma/Delta"]["our points"] == 700
    assert by_name["Gamma/Delta"]["FIVB points"] == 800
    assert by_name["Gamma/Delta"]["difference"] == -100
    assert by_name["Gamma/Delta"]["differs"] is True
    assert by_name["Only/Us"]["FIVB rank"] == ""
    assert by_name["Only/Us"]["differs"] is True
    line = check_official.summary(compared, date(2026, 12, 12), published=True)
    assert line == "2 differences vs FIVB (see check)"
    path = tmp_path / "official_check.csv"
    check_official.write_csv(path, compared, as_of=date(2026, 12, 12))
    text = path.read_text(encoding="utf-8")
    assert text.startswith("team,our rank,FIVB rank,our points,FIVB points,difference,as_of")
    assert "2026-12-12" in text
    assert "Alpha" not in text or "Beta/Alpha" in text
    assert "FIXTURE" not in text


# FIXTURE. A short stand-in for the description attribute. Not a page download.
_FIXTURE_TEXT = "The Olympic Ranking is established based on the 2023 World Championships."
_FIXTURE_SAME = f'<div data-heading="{_FIXTURE_TEXT}"></div>'
_FIXTURE_CHANGED = (
    '<div data-heading="The Olympic Ranking is established based on a later list."></div>'
)
_FIXTURE_NO_HEADING = "<table><tr><td>1</td><td>Example</td></tr></table>"


def _baseline(tmp_path, text=_FIXTURE_TEXT):
    path = tmp_path / "baseline.json"
    pages = [{"url": url, "text": text} for url in check_official.PAGE_URLS]
    path.write_text(
        json.dumps({"checked": "2026-12-12", "pages": pages}),
        encoding="utf-8",
    )
    return path


def test_the_same_description_does_not_flag(tmp_path):
    page = check_official.page_check(
        get=lambda url: (200, _FIXTURE_SAME),
        baseline_path=_baseline(tmp_path),
        use_cache=False,
    )
    assert page.changed is False
    assert page.lines == []
    assert page.subtitle == ""


def test_a_changed_description_flags(tmp_path):
    page = check_official.page_check(
        get=lambda url: (200, _FIXTURE_CHANGED),
        baseline_path=_baseline(tmp_path),
        use_cache=False,
    )
    assert page.changed is True
    assert check_official.PAGE_CHANGED in page.lines
    assert page.subtitle == "FIVB page changed - check"


def test_a_description_that_drops_2023_flags(tmp_path):
    text = "The Olympic Ranking is established based on a later cycle."
    page = check_official.page_check(
        get=lambda url: (200, f'<div data-heading="{text}"></div>'),
        baseline_path=_baseline(tmp_path, text),
        use_cache=False,
    )
    assert page.changed is True
    assert check_official.PAGE_CHANGED in page.lines


def test_a_missing_heading_warns(tmp_path):
    page = check_official.page_check(
        get=lambda url: (200, _FIXTURE_NO_HEADING),
        baseline_path=_baseline(tmp_path),
        use_cache=False,
    )
    assert page.changed is False
    assert page.lines
    assert all(line.startswith("FIVB page not checked:") for line in page.lines)
    assert any("not found" in line for line in page.lines)


def test_a_fetch_error_warns(tmp_path):
    def get(url):
        raise TimeoutError("timed out")

    page = check_official.page_check(
        get=get, baseline_path=_baseline(tmp_path), use_cache=False,
    )
    assert page.changed is False
    assert page.lines
    assert all(line.startswith("FIVB page not checked:") for line in page.lines)


def test_a_matching_fixture_says_it_matches():
    official = check_official.parse_entries(FIXTURE_WOMEN, "W")
    ours = [
        {"gender": "W", "rank": row["rank"], "points": row["points"], "team": row["team"],
         "key": row["key"]}
        for row in official
    ]
    compared = check_official.compare(ours, official)
    assert check_official.summary(compared, date(2026, 12, 12), published=True) == (
        "matches FIVB as of 2026-12-12"
    )

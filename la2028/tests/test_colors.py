"""Flag colours: deterministic, stable, and readable on a white plot."""
import pandas as pd

import colors


def _flags():
    return pd.DataFrame([
        {"country_code": "AAA", "color_name": "white", "hex": "#FFFFFF", "source": "fixture"},
        {"country_code": "AAA", "color_name": "red", "hex": "#C8102E", "source": "fixture"},
        {"country_code": "AAA", "color_name": "blue", "hex": "#00205B", "source": "fixture"},
        {"country_code": "BBB", "color_name": "green", "hex": "#008000", "source": "fixture"},
        {"country_code": "CCC", "color_name": "orange", "hex": "#E87722", "source": "fixture"},
    ])


def test_assignment_is_deterministic():
    flags = _flags()
    one = colors.assign(flags, required=["BBB", "AAA"])
    two = colors.assign(flags, required=["BBB", "AAA"])
    assert one.to_dict("list") == two.to_dict("list")
    assert list(one["country_code"]) == ["AAA", "BBB"]


def test_adding_a_country_does_not_recolour_the_others():
    flags = _flags()
    first = colors.assign(flags, required=["AAA", "BBB"])
    again = colors.assign(flags, required=["CCC", "AAA", "BBB"], existing=first)
    for code in ("AAA", "BBB"):
        assert again.loc[again["country_code"] == code, "hex"].item() == (
            first.loc[first["country_code"] == code, "hex"].item()
        )
    assert set(again["country_code"]) == {"AAA", "BBB", "CCC"}


def test_white_and_near_white_are_excluded():
    flags = pd.DataFrame([
        {"country_code": "ZZZ", "color_name": "white", "hex": "#FFFFFF", "source": "fixture"},
        {"country_code": "ZZZ", "color_name": "navy", "hex": "#001040", "source": "fixture"},
        {"country_code": "YYY", "color_name": "near white", "hex": "#F7F7F7", "source": "fixture"},
    ])
    assert not colors.acceptable("#FFFFFF")
    assert not colors.acceptable("#F7F7F7")
    out = colors.assign(flags, required=["ZZZ", "YYY"])
    chosen = out.loc[out["country_code"] == "ZZZ"].iloc[0]
    assert chosen["hex"] == "#001040"
    assert chosen["chosen_from_flag"] == "yes"
    pale = out.loc[out["country_code"] == "YYY"].iloc[0]
    assert pale["hex"] != "#F7F7F7"
    assert pale["chosen_from_flag"] == "no"
    assert colors.acceptable(pale["hex"])


def test_same_country_teams_share_a_colour_and_not_a_line():
    assigned = colors.assign(
        pd.DataFrame([{"country_code": "USA", "color_name": "blue", "hex": "#00205B", "source": "t"}]),
        required=["USA"],
    )
    assert colors.hex_for("USA", assigned) == colors.hex_for("usa", assigned)
    used: dict[str, set[str]] = {}
    first = colors.linestyle_for("USA", "-", used)
    second = colors.linestyle_for("USA", "-", used)
    assert first == "-"
    assert second != first


def test_shipped_colours_match_a_fresh_run_and_clear_the_background():
    stored = colors.load_assigned()
    fresh = colors.assign(colors.load_flags(), required=list(stored["country_code"]))
    assert list(fresh["country_code"]) == list(stored["country_code"])
    assert list(fresh["hex"]) == list(stored["hex"])
    assert list(fresh["chosen_from_flag"]) == list(stored["chosen_from_flag"])
    for hex_color in stored["hex"]:
        assert colors.acceptable(hex_color)
        assert hex_color.upper() != "#FFFFFF"

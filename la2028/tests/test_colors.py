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


def test_optimizer_beats_greedy_and_separates_colours_the_flags_allow():
    flags = pd.DataFrame([
        {"country_code": "AAA", "color_name": "red", "hex": "#FF0000", "source": "t"},
        {"country_code": "AAA", "color_name": "blue", "hex": "#000080", "source": "t"},
        {"country_code": "BBB", "color_name": "red", "hex": "#FF0000", "source": "t"},
        {"country_code": "CCC", "color_name": "green", "hex": "#008000", "source": "t"},
    ])
    required = ["AAA", "BBB", "CCC"]
    greedy = colors.greedy_assign(flags, required=required)
    best = colors.assign(flags, required=required)
    again = colors.assign(flags, required=required)
    assert best.to_dict("list") == again.to_dict("list")
    assert colors.quality(best) > colors.quality(greedy)
    assert colors.duplicates(best) == []


def test_reassign_is_the_only_way_to_replace_a_stored_colour(tmp_path, monkeypatch):
    flags = _flags()
    flag_path = tmp_path / "flag_colors.csv"
    color_path = tmp_path / "country_colors.csv"
    flags.to_csv(flag_path, index=False)
    monkeypatch.setattr(colors, "FLAG_COLORS", flag_path)
    first = colors.sync_stored(["AAA", "BBB"], path=color_path)
    original = first.loc[first["country_code"] == "AAA", "hex"].item()
    color_path.write_text(color_path.read_text().replace(original, "#111111"))
    kept = colors.sync_stored(["AAA", "BBB"], path=color_path)
    assert kept.loc[kept["country_code"] == "AAA", "hex"].item() == "#111111"
    replaced = colors.sync_stored(["AAA", "BBB"], reassign=True, path=color_path)
    assert replaced.loc[replaced["country_code"] == "AAA", "hex"].item() == original
    assert list(replaced["hex"]) == list(first["hex"])


def test_shipped_colours_match_a_fresh_run_and_clear_the_background():
    stored = colors.load_assigned()
    flags = colors.load_flags()
    required = list(stored["country_code"])
    fresh = colors.assign(flags, required=required)
    assert fresh.to_dict("list") == colors.assign(flags, required=required).to_dict("list")
    greedy = colors.greedy_assign(flags, required=required)
    assert list(fresh["country_code"]) == list(stored["country_code"])
    assert list(fresh["hex"]) == list(stored["hex"])
    assert list(fresh["chosen_from_flag"]) == list(stored["chosen_from_flag"])
    assert colors.quality(fresh) >= colors.quality(greedy)
    assert len(colors.duplicates(fresh)) <= 9
    # Netherlands and Lithuania have a blue and a green that cut the red cluster.
    # Norway's blue is the same hex as the United States, so the shortfall is
    # smaller when Norway keeps its red. See the pair list in duplicates().
    red_names = ("red", "vermilion", "scarlet")
    for code in ("NED", "LTU"):
        chosen = fresh.loc[fresh["country_code"] == code, "hex"].item().upper()
        reds = [
            row.hex.upper() for row in flags.itertuples(index=False)
            if row.country_code == code and any(word in row.color_name.lower() for word in red_names)
        ]
        assert reds
        assert chosen not in reds
    for hex_color in stored["hex"]:
        assert colors.acceptable(hex_color)
        assert hex_color.upper() != "#FFFFFF"
    assert set(flags["precision"]) <= {"official", "approximation"}

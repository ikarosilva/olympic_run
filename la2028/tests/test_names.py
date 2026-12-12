"""Plot labels shorten long player names. The stored name is not changed."""
import names


def test_a_long_name_keeps_six_characters_and_a_dot():
    assert names.short_name("Pfretzschner") == "Pfretz."
    assert len(names.short_name("Pfretzschner")) == 7


def test_a_name_of_seven_characters_stays_whole():
    assert names.short_name("ABCDEFG") == "ABCDEFG"


def test_a_short_name_stays_whole():
    assert names.short_name("Lee") == "Lee"


def test_an_accented_name_counts_characters_not_bytes():
    assert names.short_name("Mäder") == "Mäder"
    assert len("Mäder") == 5


def test_a_collision_lengthens_both_names_until_they_differ():
    first = names.short_map(["Pfretzschner", "Pfretzmeier"])
    second = names.short_map(["Pfretzmeier", "Pfretzschner"])
    assert first == second
    assert first["Pfretzschner"] == "Pfretzs."
    assert first["Pfretzmeier"] == "Pfretzm."
    assert first["Pfretzschner"] != first["Pfretzmeier"]


def test_a_team_label_joins_the_short_names():
    mapping = names.short_map(["Pfretzschner", "Mäder"])
    assert names.short_team("Pfretzschner/Mäder", mapping) == "Pfretz./Mäder"

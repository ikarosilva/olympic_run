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


def test_itapema_names_come_from_the_player_fields():
    """Values read from the cached GetBeachTeamList for tournament 9583.

    The team Name string is what the roster was splitting. The label uses
    Player1FirstName/Player1LastName and Player2FirstName/Player2LastName.
    """
    dumbauskaite = {
        "team_name": "Dumbauskaite/Grudzinskaite G.",
        "player1_first": "Ieva", "player1_last": "Dumbauskaite",
        "player2_first": "Gerda", "player2_last": "Grudzinskaite",
    }
    yan = {
        "team_name": "Yan  X./X. Y. Xia",
        "player1_first": "Xu", "player1_last": "Yan",
        "player2_first": "Xinyi", "player2_last": "Xia",
    }
    carol = {
        "team_name": "Carol /Rebecca",
        "player1_first": "Carolina", "player1_last": "Solberg Salgado",
        "player2_first": "Rebecca Cavalcante Barbosa", "player2_last": "Silva",
    }
    ana = {
        "team_name": "Ana Patrícia/Duda",
        "player1_first": "Ana Patricia", "player1_last": "Silva Ramos",
        "player2_first": "Eduarda", "player2_last": "Santos Lisboa",
    }
    taiana = {
        "team_name": "Taiana Lima/Talita",
        "player1_first": "Taiana", "player1_last": "Lima",
        "player2_first": "Talita Da Rocha", "player2_last": "Antunes",
    }
    assert names.team_text(dumbauskaite) == "Ieva D./Gerda."
    assert names.team_text(yan) == "Xu Yan/Xinyi."
    assert names.team_text(carol) == "Caroli./Rebecc."
    assert names.team_text(ana) == "Ana Pa./Eduard."
    assert names.team_text(taiana) == "Taiana./Talita."
    # The accented form and the continental-champion token, shortened on their own.
    assert names.short_name("Ana Patrícia") == "Ana Pa."
    assert names.short_name("Taiana Lima") == "Taiana."
    assert names.short_name("Esther M") == "Esther."
    assert names.short_name("Yan  X.") == "Yan X."

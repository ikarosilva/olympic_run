"""Plot labels shorten long player names. The stored name is not changed."""
import names


def test_a_long_name_keeps_six_characters_and_a_dot():
    assert names.short_name("Pfretzschner") == "Pfretz."
    assert len(names.short_name("Pfretzschner")) == 7


def test_a_name_of_seven_characters_stays_whole():
    assert names.short_name("ABCDEFG") == "ABCDEFG"


def test_a_short_name_stays_whole():
    assert names.short_name("Lee") == "Lee"


def test_a_comma_in_a_short_name_becomes_a_space():
    assert names.short_name("Mol, H.") == "Mol H."
    assert names.short_team("Mol, H./Berntsen") == "Mol H./Bernts."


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


def test_itapema_labels_use_the_team_name():
    """Values read from the cached GetBeachTeamList for tournament 9583.

    The team Name is the label. First and last names repair a garbled part
    and are not used when the team name is already the name FIVB displays.
    """
    muller = {
        "team_name": "Müller/Tillmann",
        "player1_first": "Svenja", "player1_last": "Müller",
        "player2_first": "Cinja", "player2_last": "Tillmann",
    }
    thamela = {
        "team_name": "Thamela/Victoria",
        "player1_first": "Thamela", "player1_last": "Coradello Galil",
        "player2_first": "Victoria", "player2_last": "Lopes Pereira Tosta",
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
    label = names.team_text(muller)
    assert label == "Müller/Tillma."
    assert "Svenja" not in label and "Cinja" not in label
    # Same team name with no player fields: the roster and the qualified box match.
    assert names.team_text({"team_name": "Müller/Tillmann"}) == label
    # Nicknames stay. Victoria is eight characters, so the usual cut applies.
    assert names.players_of(thamela) == ["Thamela", "Victoria"]
    assert names.team_text(thamela) == "Thamela/Victor."
    assert "Coradello" not in names.team_text(thamela)
    assert names.team_text(yan) == "Yan/Xia"
    assert names.team_text(carol) == "Carol/Rebecca"
    assert names.team_text(ana) == "Ana Pa./Duda"
    assert names.team_text(taiana) == "Taiana./Talita"
    assert names.short_name("Ana Patrícia") == "Ana Pa."
    assert names.short_name("Taiana Lima") == "Taiana."
    assert names.short_name("Esther M") == "Esther."
    assert names.short_name("Yan  X.") == "Yan X."


def test_a_hyphen_or_apostrophe_at_the_cut_is_dropped():
    # Marie-Sara Bercik is the given name of Bercik on team Svozilova/Bercik, tournament 9583.
    assert names.short_name("Marie-Sara") == "Marie."
    assert names.short_name("Abcde'fghij") == "Abcde."


def test_an_initial_is_added_only_when_two_players_would_share_a_label():
    # Pfretzschner, L. is the only Pfretzschner on the men's draw, so the L. is dropped.
    assert names.team_text({"team_name": "Pfretzschner, L./Wickler"}) == "Pfretz./Wickler"
    # Sagstetter, B. and Sagstetter, J. would both shorten to Sagste.
    both = names.label_map([
        ("Sagstetter, B.", "", ""),
        ("Sagstetter, J.", "", ""),
    ])
    assert both[names._player_key("Sagstetter, B.", "", "")] == "Sagst. B."
    assert both[names._player_key("Sagstetter, J.", "", "")] == "Sagst. J."


def test_capogrosso_brothers_keep_the_initial():
    """GetBeachTeamList 9582, team 3178215. The team Name is the label.

    Player 1 last name is stored as "Capogrosso N." and player 2 as "Capogrosso".
    The seven-character cut used to drop both initials, so the label was
    "Capogrosso./Capogrosso.".
    """
    team = {
        "team_name": "Capogrosso N./Capogrosso T.",
        "player1_first": "Nicolás", "player1_last": "Capogrosso N.",
        "player2_first": "Tomas", "player2_last": "Capogrosso",
    }
    assert names.team_text(team) == "Capog. N./Capog. T."
    assert names.team_text({"team_name": "Capogrosso N./Capogrosso T."}) == "Capog. N./Capog. T."


def test_a_shared_surname_grows_from_the_first_name():
    left = {
        "team_name": "A. Silva/B. Silva",
        "player1_first": "Ana", "player1_last": "Silva",
        "player2_first": "Maria", "player2_last": "Silva",
    }
    assert names.team_text(left) == "Silva A./Silva M."

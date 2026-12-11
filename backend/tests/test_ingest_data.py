from collections import Counter, defaultdict


def _game_lookup(games):
    return {(game["game_id"], game["session"]): game for game in games}


def test_series_count(processed_tables):
    series = processed_tables["series"]

    assert series.height == 857
    assert series["series_id"].n_unique() == 857


def test_round_integrity(processed_tables):
    games = processed_tables["games"].to_dicts()
    rounds = processed_tables["rounds"].to_dicts()
    rounds_by_game = defaultdict(list)
    for round_row in rounds:
        rounds_by_game[(round_row["game_id"], round_row["session"])].append(round_row)

    valid_games = [game for game in games if game["session_valid"]]
    assert valid_games
    for game in valid_games:
        game_rounds = rounds_by_game[(game["game_id"], game["session"])]
        round_numbers = sorted(row["round_number"] for row in game_rounds)
        assert round_numbers == list(range(1, len(round_numbers) + 1)), game["game_id"]
        assert all(
            row["winner"] in {game["team_a"], game["team_b"]} for row in game_rounds
        ), game["game_id"]
        score_a = sum(row["winner"] == game["team_a"] for row in game_rounds)
        score_b = sum(row["winner"] == game["team_b"] for row in game_rounds)
        assert (score_a, score_b) == (game["score_a"], game["score_b"]), game["game_id"]


def test_known_match(processed_tables):
    games = processed_tables["games"].to_dicts()
    rounds = processed_tables["rounds"].to_dicts()
    corrode = next(
        game
        for game in games
        if game["series_id"] == "2843069" and game["map"] == "corrode"
    )
    team_names = {
        corrode["team_a"]: corrode["team_a_name"],
        corrode["team_b"]: corrode["team_b_name"],
    }
    cloud9_team = next(team_id for team_id, name in team_names.items() if "cloud9" in name.lower())
    corrode_rounds = [
        row
        for row in rounds
        if row["game_id"] == corrode["game_id"] and row["session"] == corrode["session"]
    ]

    assert sum(row["winner"] == cloud9_team for row in corrode_rounds) == 2


def test_first_kills(processed_tables):
    games = processed_tables["games"].to_dicts()
    rounds = processed_tables["rounds"].to_dicts()
    kills = processed_tables["kills"].to_dicts()
    corrode = next(
        game
        for game in games
        if game["series_id"] == "2843069" and game["map"] == "corrode"
    )
    team_names = {
        corrode["team_a"]: corrode["team_a_name"],
        corrode["team_b"]: corrode["team_b_name"],
    }
    nrg_team = next(team_id for team_id, name in team_names.items() if name.lower() == "nrg")
    corrode_kills = [
        row
        for row in kills
        if row["game_id"] == corrode["game_id"] and row["session"] == corrode["session"]
    ]
    corrode_rounds = [
        row
        for row in rounds
        if row["game_id"] == corrode["game_id"] and row["session"] == corrode["session"]
    ]
    nrg_first_kill_rounds = {
        row["round_number"]
        for row in corrode_kills
        if row["first_kill"] and row["killer_team_id"] == nrg_team
    }

    assert len(corrode_rounds) == 15
    assert len(nrg_first_kill_rounds) == 14


def test_snapshots(processed_tables):
    rounds = processed_tables["rounds"].to_dicts()
    snapshots = processed_tables["plant_snapshots"].to_dicts()
    snapshot_counts = Counter(
        (row["game_id"], row["session"], row["round_number"]) for row in snapshots
    )
    planted_rounds = [row for row in rounds if row["planted"]]
    missing = [
        row
        for row in planted_rounds
        if snapshot_counts[(row["game_id"], row["session"], row["round_number"])] != 10
    ]
    print(f"Plant snapshots missing/non-10: {len(missing)}/{len(planted_rounds)}")

    assert planted_rounds
    assert len(missing) / len(planted_rounds) <= 0.01


def test_plant_site_null_rates(processed_tables):
    games = _game_lookup(processed_tables["games"].to_dicts())
    planted_rounds = [row for row in processed_tables["rounds"].to_dicts() if row["planted"]]
    by_map = defaultdict(list)
    for row in planted_rounds:
        game = games.get((row["game_id"], row["session"]))
        if game and game["map"]:
            by_map[game["map"]].append(row)

    assert by_map
    for map_name, rows in sorted(by_map.items()):
        missing = sum(row["plant_site"] is None for row in rows)
        rate = missing / len(rows)
        print(f"{map_name}: inferred site nulls {missing}/{len(rows)} ({rate:.2%})")
        assert rate < 0.02, map_name
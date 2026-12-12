import hashlib
from collections import Counter, defaultdict

import pytest

from counterplay.maps import inside_named_site_region


pytestmark = pytest.mark.requires_data

KNOWN_EXCEPTIONS = {
    "Ascent": {
        "reason": (
            "owner-approved cleaned-plant exception: A-site misses are 30–57 game "
            "units outside the circles, consistent with non-circular site edges; "
            "B-site misses are 100–285 units out near entrances. Coordinates are "
            "planter positions, not exact spike positions. The 1.062362 training-only "
            "experiment was rejected; no per-map hand tuning was done."
        ),
        "minimum_all_data_rate": 0.97,
        "minimum_heldout_contained": 337,
        "expected_heldout_positioned": 356,
    },
}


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


def test_first_kill_is_unique_and_earliest_per_round(processed_tables):
    kills_by_round = defaultdict(list)
    for row in processed_tables["kills"].to_dicts():
        if row["round_number"] is not None:
            key = (row["game_id"], row["session"], row["round_number"])
            kills_by_round[key].append(row)

    assert kills_by_round
    for key, kills in kills_by_round.items():
        first_kills = [row for row in kills if row["first_kill"]]
        assert len(first_kills) == 1, key
        earliest = min(
            enumerate(kills),
            key=lambda item: (
                not bool(item[1]["occurred_at"]),
                item[1]["occurred_at"] or "",
                item[0],
            ),
        )[1]
        assert first_kills[0]["grid_event_id"] == earliest["grid_event_id"], key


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
    planted_rounds = [row for row in rounds if row["planted_before_outcome"]]
    missing = [
        row
        for row in planted_rounds
        if snapshot_counts[(row["game_id"], row["session"], row["round_number"])] != 10
    ]
    print(f"Plant snapshots missing/non-10: {len(missing)}/{len(planted_rounds)}")

    assert planted_rounds
    assert len(missing) / len(planted_rounds) <= 0.01


def test_bomb_outcomes_and_defuses_are_planted(processed_tables):
    unplanted = [
        row
        for row in processed_tables["rounds"].to_dicts()
        if (row["defused"] or row["win_condition"] in {"bombDefused", "bombExploded"})
        and not row["planted"]
    ]
    print(f"Bomb-outcome or defused rounds missing plant flag: {len(unplanted)}")

    assert not unplanted


def _plant_position_report(processed_tables):
    games = _game_lookup(processed_tables["games"].to_dicts())
    by_map = defaultdict(
        lambda: {
            "plants": 0,
            "positioned": 0,
            "missing_position": 0,
            "tie_or_missing_null": 0,
            "contained": 0,
            "centroid_rejected": 0,
            "nearest_outside_region": 0,
            "heldout_positioned": 0,
            "heldout_contained": 0,
            "sources": Counter(),
        }
    )
    for row in processed_tables["rounds"].to_dicts():
        if not row["planted_before_outcome"]:
            continue
        game = games.get((row["game_id"], row["session"]))
        if not game or not game["map"]:
            continue
        stats = by_map[game["map"]]
        stats["plants"] += 1
        has_position = row["plant_x"] is not None and row["plant_y"] is not None
        source = row["plant_position_source"] if has_position else "unresolved"
        stats["sources"][source or "unresolved"] += 1
        stats["centroid_rejected"] += row["plant_site_source"] == "centroid_rejected"
        if not has_position:
            assert row["plant_site_in_region"] is None
            stats["missing_position"] += 1
            continue
        stats["positioned"] += 1
        stats["tie_or_missing_null"] += row["plant_site"] is None
        contained = inside_named_site_region(row["plant_x"], row["plant_y"], game["map"])
        assert row["plant_site_in_region"] is contained
        if not contained and row["plant_site_source"] != "centroid_rejected":
            assert row["plant_site_source"] == "nearest_outside_region"
        if contained:
            assert row["plant_site_source"] != "nearest_outside_region"
        stats["nearest_outside_region"] += (
            row["plant_site_source"] == "nearest_outside_region"
        )
        stats["contained"] += contained
        held_out = (
            game["session_valid"]
            and int(hashlib.sha256(str(row["series_id"]).encode()).hexdigest()[:8], 16) % 5 == 0
        )
        if held_out:
            stats["heldout_positioned"] += 1
            stats["heldout_contained"] += contained
    return by_map


def test_plant_site_tie_or_missing_null_rates(processed_tables):
    by_map = _plant_position_report(processed_tables)
    assert by_map
    missed_targets = []
    for map_name, stats in sorted(by_map.items()):
        plants = stats["plants"]
        positioned = stats["positioned"]
        tie_or_missing_null = stats["tie_or_missing_null"]
        missing_position = stats["missing_position"]
        tie_or_missing_null_rate = (
            tie_or_missing_null / positioned if positioned else 0.0
        )
        missing_position_rate = missing_position / plants if plants else 0.0
        containment_rate = stats["contained"] / positioned if positioned else 0.0
        sources = ", ".join(
            f"{source}={count}" for source, count in sorted(stats["sources"].items())
        )
        print(
            f"{map_name}: plants={plants}; sources[{sources}]; "
            f"centroid_rejected={stats['centroid_rejected']}; "
            f"nearest_outside_region={stats['nearest_outside_region']}; "
            f"tie_or_missing_null_rate={tie_or_missing_null}/{positioned} "
            f"({tie_or_missing_null_rate:.2%}); "
            f"missing_position={missing_position}/{plants} ({missing_position_rate:.2%}); "
            f"containment={stats['contained']}/{positioned} ({containment_rate:.2%})"
        )
        if plants < 100:
            print(f"{map_name}: fewer than 100 plants; reported but not gated")
        elif tie_or_missing_null_rate >= 0.02:
            missed_targets.append(
                f"{map_name}: {tie_or_missing_null}/{positioned} "
                f"({tie_or_missing_null_rate:.2%})"
            )
    assert not missed_targets, "Plant tie-or-missing null target missed: " + "; ".join(
        missed_targets
    )


def test_plant_site_region_containment(processed_tables):
    games = _game_lookup(processed_tables["games"].to_dicts())
    by_map = defaultdict(Counter)
    for row in processed_tables["rounds"].to_dicts():
        if not row["planted_before_outcome"]:
            continue
        game = games.get((row["game_id"], row["session"]))
        if not game or not game["map"]:
            continue
        stats = by_map[game["map"]]
        stats["plants"] += 1
        has_position = row["plant_x"] is not None and row["plant_y"] is not None
        if not has_position:
            continue
        contained = inside_named_site_region(row["plant_x"], row["plant_y"], game["map"])
        assert row["plant_site_in_region"] is contained
        stats["positioned"] += 1
        stats["contained"] += contained
        held_out = (
            game["session_valid"]
            and int(hashlib.sha256(str(row["series_id"]).encode()).hexdigest()[:8], 16) % 5 == 0
        )
        if held_out:
            stats["heldout_positioned"] += 1
            stats["heldout_contained"] += contained

    assert by_map
    missed_targets = []
    for map_name, stats in sorted(by_map.items()):
        positioned = stats["positioned"]
        contained = stats["contained"]
        rate = contained / positioned if positioned else 0.0
        heldout_positioned = stats["heldout_positioned"]
        heldout_contained = stats["heldout_contained"]
        heldout_rate = (
            heldout_contained / heldout_positioned if heldout_positioned else None
        )
        if heldout_rate is None:
            print(
                f"{map_name}: site containment {contained}/{positioned} ({rate:.2%}); "
                "held-out series have no positioned plants"
            )
        else:
            print(
                f"{map_name}: site containment {contained}/{positioned} ({rate:.2%}); "
                f"held-out {heldout_contained}/{heldout_positioned} ({heldout_rate:.2%})"
            )
        if stats["plants"] < 100:
            print(f"{map_name}: fewer than 100 plants; reported but not gated")
            continue
        if rate < 0.95:
            missed_targets.append(f"{map_name}: all-data containment {rate:.2%}")
        exception = KNOWN_EXCEPTIONS.get(map_name.title())
        if exception:
            print(f"{map_name}: known exception — {exception['reason']}")
            if rate < exception["minimum_all_data_rate"]:
                missed_targets.append(
                    f"{map_name}: exception all-data containment {rate:.2%} "
                    f"< {exception['minimum_all_data_rate']:.2%}"
                )
            if (
                heldout_positioned != exception["expected_heldout_positioned"]
                or heldout_contained < exception["minimum_heldout_contained"]
            ):
                missed_targets.append(
                    f"{map_name}: exception held-out containment "
                    f"{heldout_contained}/{heldout_positioned}; expected at least "
                    f"{exception['minimum_heldout_contained']}/"
                    f"{exception['expected_heldout_positioned']}"
                )
        elif heldout_rate is None or heldout_rate < 0.95:
            missed_targets.append(f"{map_name}: held-out containment {heldout_rate}")
    assert not missed_targets, "Plant site-region containment target missed: " + "; ".join(missed_targets)


def test_ingest_data_quality_report(processed_tables):
    series = processed_tables["series"].to_dicts()
    games = processed_tables["games"].to_dicts()
    rounds = processed_tables["rounds"].to_dicts()
    kills = processed_tables["kills"].to_dicts()
    casts = processed_tables["casts"].to_dicts()
    game_lookup = _game_lookup(games)
    game_series = {game["series_id"] for game in games}
    series_without_games = sorted(
        row["series_id"] for row in series if row["series_id"] not in game_series
    )
    dropped_rounds = sum(
        game["unscored_rounds_dropped"] or 0
        for game in games
        if game["session_valid"]
    )
    renumbered_rounds = sum(
        row["round_number"] != row["source_round_number"]
        and (game := game_lookup.get((row["game_id"], row["session"]))) is not None
        and game["session_valid"]
        for row in rounds
    )
    raw_first_kills_by_round = defaultdict(int)
    for row in kills:
        game = game_lookup.get((row["game_id"], row["session"]))
        if game and game["session_valid"] and row["round_number"] is not None:
            key = (row["game_id"], row["session"], row["round_number"])
            raw_first_kills_by_round[key] += bool(row["grid_first_kill"])
    duplicate_grid_first_kill_rounds = sum(
        count > 1 for count in raw_first_kills_by_round.values()
    )
    missing_grid_first_kill_rounds = sum(
        count == 0 for count in raw_first_kills_by_round.values()
    )
    valid_round_keys = {
        (row["game_id"], row["session"], row["round_number"])
        for row in rounds
        if (game := game_lookup.get((row["game_id"], row["session"]))) is not None
        and game["session_valid"]
    }
    valid_rounds_without_kills = len(valid_round_keys - set(raw_first_kills_by_round))
    missing_win_conditions = sum(row["win_condition"] is None for row in rounds)

    print(f"Series without game rows: {series_without_games}")
    print(f"Valid-session unscored rounds dropped: {dropped_rounds}")
    print(f"Valid-session rounds renumbered: {renumbered_rounds}")
    print(
        "Valid rounds with duplicate/missing GRID firstKill flags: "
        f"{duplicate_grid_first_kill_rounds}/{missing_grid_first_kill_rounds}"
    )
    print(f"Valid rounds without any kill event: {valid_rounds_without_kills}")
    print(f"Kills without weapon: {sum(row['weapon'] is None for row in kills)}")
    print(f"Casts without round number: {sum(row['round_number'] is None for row in casts)}")
    print(f"Casts not matched to GRID events: {sum(not row['in_grid'] for row in casts)}")
    print(f"Rounds without win condition: {missing_win_conditions}")

    assert dropped_rounds >= 0
    assert all(game["unscored_rounds_dropped"] >= 0 for game in games)
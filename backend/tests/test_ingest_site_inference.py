import pytest

from counterplay.ingest.parse import (
    SiteCluster,
    assign_plant_site,
    fit_site_clusters,
    infer_plant_position,
    _nearest_planter_snapshot,
    _normalize_completed_rounds,
    _spike_position,
)


def test_infer_plant_position_prefers_event_position():
    actor = {"id": "planter", "state": {"game": {"position": {"x": 12, "y": 34}}}}

    position, source, confidence = infer_plant_position(actor, game_state=None)

    assert position == (12.0, 34.0)
    assert source == "planter_event"
    assert confidence == 1.0


def test_infer_plant_position_prefers_snapshot_planter_before_centroid():
    actor = {"id": "planter", "state": {"game": {"position": None}}}
    game_state = {
        "teams": [
            {
                "side": "attacker",
                "players": [
                    {"id": "planter", "position": {"x": 0, "y": 0}, "alive": True},
                    {"id": "near", "position": {"x": 1000, "y": 0}, "alive": True},
                    {"id": "far", "position": {"x": 1800, "y": 0}, "alive": True},
                    {
                        "id": "inactive",
                        "position": {"x": 50, "y": 0},
                        "alive": True,
                        "participationStatus": "inactive",
                    },
                ],
            },
            {"side": "defender", "players": [{"id": "defender", "position": {"x": 1, "y": 1}}]},
        ]
    }

    position, source, confidence = infer_plant_position(
        actor, game_state, snapshot_planter_position=(250.0, 10.0)
    )

    assert position == (250.0, 10.0)
    assert source == "snapshot_planter"
    assert confidence == 0.95


def test_infer_plant_position_uses_defuser_then_spike_before_centroid():
    actor = {"id": "team-a", "type": "team", "state": {}}
    game_state = {
        "teams": [
            {
                "side": "attacker",
                "players": [
                    {"id": "a", "position": {"x": 0, "y": 0}, "alive": True},
                    {"id": "b", "position": {"x": 1000, "y": 0}, "alive": True},
                ],
            }
        ]
    }

    defuser = infer_plant_position(
        actor,
        game_state,
        defuser_position=(120.0, 240.0),
        defuser_source="defuser_start",
        spike_position=(300.0, 400.0),
    )
    defuse_event = infer_plant_position(
        actor, game_state, defuser_position=(120.0, 240.0)
    )
    spike = infer_plant_position(actor, game_state, spike_position=(300.0, 400.0))

    assert defuser == ((120.0, 240.0), "defuser_start", 0.75)
    assert defuse_event == ((120.0, 240.0), "defuser_event", 0.65)
    assert spike == ((300.0, 400.0), "spike_event", 0.9)


def test_nearest_planter_snapshot_matches_id_and_five_second_window():
    actor = {"id": "planter", "type": "player"}
    snapshots = [
        (104.0, "planter", (10.0, 20.0)),
        (101.0, "other", (30.0, 40.0)),
        (94.0, "planter", (50.0, 60.0)),
        (105.1, "planter", (70.0, 80.0)),
    ]

    assert _nearest_planter_snapshot(actor, 100.0, snapshots) == (10.0, 20.0)
    assert _nearest_planter_snapshot({"id": "team-a", "type": "team"}, 100.0, snapshots) is None
    assert _nearest_planter_snapshot(actor, 200.0, snapshots) is None


def test_spike_position_requires_explicit_objective_coordinate():
    event = {
        "seriesState": {
            "games": [
                {"objectives": [{"type": "spike", "location": {"x": 321, "y": 654}}]}
            ]
        }
    }

    assert _spike_position(event) == (321.0, 654.0)
    assert _spike_position({"actor": {"state": {"game": {"position": {"x": 1, "y": 2}}}}}) is None


def test_infer_plant_position_uses_cohesive_alive_attackers_if_planter_is_missing():
    actor = {"id": "missing-planter", "state": {"game": {"position": None}}}
    game_state = {
        "teams": [
            {
                "side": "attacker",
                "players": [
                    {"id": "a", "position": {"x": 0, "y": 0}, "alive": True},
                    {"id": "b", "position": {"x": 1000, "y": 0}, "alive": True},
                    {"id": "dead", "position": {"x": 9000, "y": 9000}, "alive": False},
                ],
            }
        ]
    }

    position, source, confidence = infer_plant_position(actor, game_state)

    assert position == (500.0, 0.0)
    assert source == "alive_attacker_centroid"
    assert confidence == 0.75


def test_infer_plant_position_rejects_dispersed_or_incomplete_alive_attackers():
    actor = {"id": "missing-planter", "state": {"game": {"position": None}}}
    dispersed = {
        "teams": [
            {
                "side": "attacker",
                "players": [
                    {"id": "a", "position": {"x": 0, "y": 0}, "alive": True},
                    {"id": "b", "position": {"x": 5000, "y": 0}, "alive": True},
                ],
            }
        ]
    }
    incomplete = {
        "teams": [
            {
                "side": "attacker",
                "players": [
                    {"id": "a", "position": {"x": 0, "y": 0}, "alive": True},
                    {"id": "b", "position": None, "alive": True},
                ],
            }
        ]
    }

    assert infer_plant_position(actor, dispersed) == (None, None, None)
    assert infer_plant_position(actor, incomplete) == (None, None, None)


def test_assign_plant_site_rejects_near_ties_and_reports_distance_margin():
    clusters = [SiteCluster("cluster_1", 0, 0), SiteCluster("cluster_2", 100, 0)]

    tied_site, tied_confidence = assign_plant_site((50, 0), clusters)
    nearest_site, confidence = assign_plant_site((5, 0), clusters)

    assert tied_site is None
    assert tied_confidence == 0.0
    assert nearest_site == "cluster_1"
    assert confidence == pytest.approx(90 / 95)


def test_fit_site_clusters_is_deterministic_and_map_specific():
    clusters = fit_site_clusters(
        {
            "ascent": [(10000, 0), (10100, 0), (-10000, 0), (-10100, 0)],
            "haven": [(0, 0)],
        },
        epsilon=500,
    )

    assert [(cluster.site_id, cluster.x, cluster.y) for cluster in clusters["ascent"]] == [
        ("cluster_1", -10050.0, 0.0),
        ("cluster_2", 10050.0, 0.0),
    ]
    assert len(clusters["haven"]) == 1


def test_normalize_completed_rounds_drops_scoreless_round_and_reindexes():
    rounds = {
        (1, "game", 1): {"game_id": "game", "round_number": 1, "winner": "team-a"},
        (1, "game", 2): {"game_id": "game", "round_number": 2, "winner": None},
        (1, "game", 3): {"game_id": "game", "round_number": 3, "winner": "team-b"},
    }
    game_meta = {
        (1, "game"): {
            "session_valid": "true",
            "team1_id": "team-a",
            "team2_id": "team-b",
        }
    }

    normalized, number_map = _normalize_completed_rounds(rounds, game_meta)

    assert sorted(key[2] for key in normalized) == [1, 2]
    assert [row["winner"] for row in sorted(normalized.values(), key=lambda row: row["round_number"])] == [
        "team-a",
        "team-b",
    ]
    assert number_map[(1, "game", 1)] == 1
    assert (1, "game", 2) not in number_map
    assert number_map[(1, "game", 3)] == 2
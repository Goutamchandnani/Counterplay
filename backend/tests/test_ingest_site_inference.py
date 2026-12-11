import pytest

from counterplay.ingest.parse import (
    SiteCluster,
    assign_plant_site,
    fit_site_clusters,
    infer_plant_position,
    _normalize_completed_rounds,
)


def test_infer_plant_position_prefers_event_position():
    actor = {"id": "planter", "state": {"game": {"position": {"x": 12, "y": 34}}}}

    position, source = infer_plant_position(actor, game_state=None)

    assert position == (12.0, 34.0)
    assert source == "planter_event"


def test_infer_plant_position_uses_attackers_near_snapshot_planter():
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

    position, source = infer_plant_position(actor, game_state)

    assert position == (500.0, 0.0)
    assert source == "snapshot_attacker_centroid"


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

    position, source = infer_plant_position(actor, game_state)

    assert position == (500.0, 0.0)
    assert source == "alive_attacker_centroid"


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

    assert infer_plant_position(actor, dispersed) == (None, None)
    assert infer_plant_position(actor, incomplete) == (None, None)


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
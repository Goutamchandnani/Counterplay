"""Evidence-backed round-level adherence rule evaluation."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import math
from typing import Any

import polars as pl


ROUND_KEY_COLUMNS = ("game_id", "session", "round_number")
RULE_IDS = (
    "target_site_plant_window",
    "plant_before_outcome",
    "opening_duel_control",
    "early_survival",
    "trade_discipline",
    "post_plant_conversion",
    "plant_time_man_advantage",
)
STATUSES = {"met", "missed", "not_applicable"}


@dataclass(frozen=True)
class AdherencePlan:
    target_site: str
    plant_time_window: tuple[float, float]
    max_early_deaths: int = 1
    early_survival_window_s: float = 20.0
    trade_window_s: float = 3.0


def validate_plan(
    target_site: str,
    plant_time_window: Sequence[float],
    *,
    max_early_deaths: int = 1,
    early_survival_window_s: float = 20.0,
    trade_window_s: float = 3.0,
) -> AdherencePlan:
    """Validate plan parameters used by the seven rule evaluators."""
    if not isinstance(target_site, str) or not target_site.strip():
        raise ValueError("target_site must be a non-empty string")
    if (
        isinstance(plant_time_window, (str, bytes))
        or not isinstance(plant_time_window, Sequence)
        or len(plant_time_window) != 2
    ):
        raise ValueError("plant_time_window must contain two finite bounds")
    try:
        lower, upper = (float(value) for value in plant_time_window)
        early_window = float(early_survival_window_s)
        trade_window = float(trade_window_s)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("plan thresholds must be finite numbers") from exc
    if not math.isfinite(lower) or not math.isfinite(upper) or lower > upper:
        raise ValueError("plant_time_window bounds must be finite and ordered")
    if isinstance(max_early_deaths, bool) or not isinstance(max_early_deaths, int):
        raise ValueError("max_early_deaths must be a non-negative integer")
    if max_early_deaths < 0:
        raise ValueError("max_early_deaths must be a non-negative integer")
    if not math.isfinite(early_window) or early_window < 0:
        raise ValueError("early_survival_window_s must be finite and non-negative")
    if not math.isfinite(trade_window) or trade_window < 0:
        raise ValueError("trade_window_s must be finite and non-negative")
    return AdherencePlan(
        target_site=target_site.strip(),
        plant_time_window=(lower, upper),
        max_early_deaths=max_early_deaths,
        early_survival_window_s=early_window,
        trade_window_s=trade_window,
    )


def _validated_plan(plan: AdherencePlan | Mapping[str, Any]) -> AdherencePlan:
    if isinstance(plan, AdherencePlan):
        return validate_plan(
            plan.target_site,
            plan.plant_time_window,
            max_early_deaths=plan.max_early_deaths,
            early_survival_window_s=plan.early_survival_window_s,
            trade_window_s=plan.trade_window_s,
        )
    if not isinstance(plan, Mapping):
        raise TypeError("plan must be an AdherencePlan or mapping")
    return validate_plan(
        plan.get("target_site"),
        plan.get("plant_time_window"),
        max_early_deaths=plan.get("max_early_deaths", 1),
        early_survival_window_s=plan.get("early_survival_window_s", 20.0),
        trade_window_s=plan.get("trade_window_s", 3.0),
    )


def rule_catalog(plan: AdherencePlan | Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return stable rule definitions and their observed evidence sources."""
    selected_plan = _validated_plan(plan)
    lower, upper = selected_plan.plant_time_window
    return [
        {
            "rule_id": "target_site_plant_window",
            "label": f"Plant {selected_plan.target_site} between {lower:g}–{upper:g}s",
            "parameters": {
                "site": selected_plan.target_site,
                "plant_time_window_s": [lower, upper],
            },
            "evidence": "rounds.planted_before_outcome, plant_site, plant_site_in_region, plant_time_s",
        },
        {
            "rule_id": "plant_before_outcome",
            "label": "Plant before the round outcome",
            "parameters": {},
            "evidence": "rounds.planted_before_outcome",
        },
        {
            "rule_id": "opening_duel_control",
            "label": "Win the opening duel",
            "parameters": {},
            "evidence": "kills.first_kill and kills.killer_team_id",
        },
        {
            "rule_id": "early_survival",
            "label": f"No more than {selected_plan.max_early_deaths} deaths by {selected_plan.early_survival_window_s:g}s",
            "parameters": {
                "maximum_deaths": selected_plan.max_early_deaths,
                "window_s": selected_plan.early_survival_window_s,
            },
            "evidence": "player_events.transition, team_id, and t_s; rounds.round_end_s",
        },
        {
            "rule_id": "trade_discipline",
            "label": f"Trade selected-team deaths within {selected_plan.trade_window_s:g}s",
            "parameters": {"trade_window_s": selected_plan.trade_window_s},
            "evidence": "kills killer/victim IDs, team IDs, t_s; rounds.round_end_s",
        },
        {
            "rule_id": "post_plant_conversion",
            "label": "Convert a qualifying plant into a round win",
            "parameters": {},
            "evidence": "rounds.planted_before_outcome, attacking_team, winner",
        },
        {
            "rule_id": "plant_time_man_advantage",
            "label": "Convert a plant-time attacker man advantage",
            "parameters": {},
            "evidence": "plant_snapshots team_id, player_id, alive; rounds outcome fields",
        },
    ]


def _finite_number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _round_key(row: Mapping[str, Any]) -> tuple[str, int, int] | None:
    try:
        game_id = row.get("game_id")
        session = int(row.get("session"))
        round_number = int(row.get("round_number"))
    except (TypeError, ValueError, OverflowError):
        return None
    if game_id is None:
        return None
    return str(game_id), session, round_number


def round_identifier(row: Mapping[str, Any]) -> dict[str, Any]:
    """Return the stable game/session/round identity used in scorecard details."""
    key = _round_key(row)
    if key is None:
        raise ValueError("round row is missing a stable game/session/round key")
    return {
        "game_id": key[0],
        "session": key[1],
        "round_number": key[2],
    }


def _identity_matches(identity: str, team_id: Any, team_name: Any) -> bool:
    requested = identity.strip().casefold()
    return any(
        isinstance(value, str) and value.strip().casefold() == requested
        for value in (team_id, team_name)
    )


def _select_valid_rounds(
    games: pl.DataFrame,
    rounds: pl.DataFrame,
    team: str,
    *,
    series_id: str | None = None,
    map_name: str | None = None,
) -> list[dict[str, Any]]:
    """Select scored rounds for a team from valid sessions and an optional scope."""
    if not isinstance(team, str) or not team.strip():
        raise ValueError("team must be a non-empty name or ID")
    if series_id is not None and (not isinstance(series_id, str) or not series_id.strip()):
        raise ValueError("series_id must be a non-empty string when supplied")
    if map_name is not None and (not isinstance(map_name, str) or not map_name.strip()):
        raise ValueError("map_name must be a non-empty string when supplied")

    valid_games = [
        row for row in games.to_dicts() if row.get("session_valid") is True
    ]
    game_by_key: dict[tuple[str, int], dict[str, Any]] = {}
    for game in valid_games:
        key = (str(game.get("game_id")), int(game.get("session")))
        if key in game_by_key:
            raise ValueError(f"duplicate valid game/session identity: {key}")
        game_by_key[key] = game

    if not any(
        _identity_matches(team, game.get("team_a"), game.get("team_a_name"))
        or _identity_matches(team, game.get("team_b"), game.get("team_b_name"))
        for game in valid_games
    ):
        raise ValueError(f"unknown team: {team}")

    scoped_games = valid_games
    if series_id is not None:
        scoped_games = [
            game for game in valid_games if str(game.get("series_id")) == series_id
        ]
        if not scoped_games:
            raise ValueError(f"series has no valid games: {series_id}")
        if not any(
            _identity_matches(team, game.get("team_a"), game.get("team_a_name"))
            or _identity_matches(team, game.get("team_b"), game.get("team_b_name"))
            for game in scoped_games
        ):
            raise ValueError(f"team {team!r} did not play in series {series_id}")

    selected_game_keys = {
        (str(game.get("game_id")), int(game.get("session")))
        for game in scoped_games
        if map_name is None
        or str(game.get("map") or "").strip().casefold() == map_name.strip().casefold()
    }
    selected = []
    seen_rounds = set()
    for round_row in rounds.to_dicts():
        key = _round_key(round_row)
        if key is None or key[:2] not in selected_game_keys:
            continue
        game = game_by_key[key[:2]]
        if str(round_row.get("series_id")) != str(game.get("series_id")):
            continue
        participants = [game.get("team_a"), game.get("team_b")]
        if (
            any(not isinstance(team_id, str) or not team_id for team_id in participants)
            or participants[0] == participants[1]
        ):
            continue
        matches = [
            team_id
            for team_id, team_name in (
                (game.get("team_a"), game.get("team_a_name")),
                (game.get("team_b"), game.get("team_b_name")),
            )
            if _identity_matches(team, team_id, team_name)
        ]
        if len(matches) > 1:
            raise ValueError(f"ambiguous team identity {team!r} in game {key[:2]}")
        if not matches:
            continue
        if round_row.get("winner") not in participants:
            continue
        if round_row.get("attacking_team") not in participants:
            continue
        if key in seen_rounds:
            raise ValueError(f"duplicate round identity: {key}")
        seen_rounds.add(key)
        selected.append(
            {
                "round": round_row,
                "game": game,
                "team_id": matches[0],
                "team_won": round_row["winner"] == matches[0],
            }
        )
    selected.sort(
        key=lambda item: (
            str(item["game"].get("series_id")),
            str(item["round"].get("game_id")),
            int(item["round"]["session"]),
            int(item["round"]["round_number"]),
        )
    )
    return selected


def _status(status: str, reason: str, **evidence: Any) -> dict[str, Any]:
    if status not in STATUSES:
        raise ValueError(f"unsupported adherence status: {status}")
    return {"status": status, "reason": reason, "evidence": evidence}


def _not_applicable(reason: str, **evidence: Any) -> dict[str, Any]:
    return _status("not_applicable", reason, **evidence)


def _attack_only(round_row: Mapping[str, Any], team_id: str) -> bool:
    return round_row.get("attacking_team") == team_id


def _valid_outcome(round_row: Mapping[str, Any], game_row: Mapping[str, Any]) -> bool:
    winner = round_row.get("winner")
    return winner is not None and winner in {game_row.get("team_a"), game_row.get("team_b")}


def _evaluate_target_site(
    round_row: Mapping[str, Any], team_id: str, plan: AdherencePlan
) -> dict[str, Any]:
    if not _attack_only(round_row, team_id):
        return _not_applicable("selected team was not attacking")
    planted = round_row.get("planted_before_outcome")
    if planted is None:
        return _not_applicable("before-outcome plant evidence is missing")
    if planted is False:
        return _status("missed", "no plant occurred before the round outcome")
    if planted is not True:
        return _not_applicable("before-outcome plant evidence is invalid")
    site = round_row.get("plant_site")
    plant_time = _finite_number(round_row.get("plant_time_s"))
    if not isinstance(site, str) or not site.strip() or plant_time is None:
        return _not_applicable("plant site or timestamp is unavailable")
    if (
        round_row.get("plant_site_in_region") is not True
        or round_row.get("plant_site_source") == "nearest_outside_region"
    ):
        return _not_applicable("inferred plant site lies outside every named region")
    lower, upper = plan.plant_time_window
    matched = site.casefold() == plan.target_site.casefold() and lower <= plant_time <= upper
    return _status(
        "met" if matched else "missed",
        "observed site and time match the plan"
        if matched
        else "observed site or time does not match the plan",
        observed_site=site,
        plant_time_s=plant_time,
        plant_site_in_region=round_row.get("plant_site_in_region"),
        expected_site=plan.target_site,
        plant_time_window_s=[lower, upper],
    )


def _evaluate_plant_before_outcome(
    round_row: Mapping[str, Any], team_id: str
) -> dict[str, Any]:
    if not _attack_only(round_row, team_id):
        return _not_applicable("selected team was not attacking")
    planted = round_row.get("planted_before_outcome")
    if planted is True:
        return _status("met", "plant is timestamped before the round outcome")
    if planted is False:
        return _status("missed", "no plant is timestamped before the round outcome")
    return _not_applicable("before-outcome plant evidence is missing")


def _evaluate_opening_duel(
    round_row: Mapping[str, Any],
    game_row: Mapping[str, Any],
    team_id: str,
    kills: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    first_kills = [kill for kill in kills if kill.get("first_kill") is True]
    if not first_kills:
        return _not_applicable("canonical first-kill evidence is missing")
    if len(first_kills) != 1:
        return _not_applicable("canonical first-kill evidence is ambiguous")
    killer_team = first_kills[0].get("killer_team_id")
    participants = {game_row.get("team_a"), game_row.get("team_b")}
    if killer_team not in participants:
        return _not_applicable("first-kill team identity is unavailable")
    won = killer_team == team_id
    return _status(
        "met" if won else "missed",
        "selected team secured the canonical first kill"
        if won
        else "opponent secured the canonical first kill",
        first_kill_team_id=killer_team,
    )


def _evaluate_early_survival(
    round_row: Mapping[str, Any],
    team_id: str,
    player_events: Sequence[Mapping[str, Any]],
    plan: AdherencePlan,
) -> dict[str, Any]:
    round_end = _finite_number(round_row.get("round_end_s"))
    if round_end is None or round_end < 0:
        return _not_applicable("finite round-end time is unavailable")
    selected_deaths = []
    for event in player_events:
        if event.get("transition") != "death":
            continue
        event_team = event.get("team_id")
        if event_team is None:
            return _not_applicable("death team identity is incomplete")
        if event_team != team_id:
            continue
        event_time = _finite_number(event.get("t_s"))
        if event_time is None or event_time < 0:
            return _not_applicable("selected-team death timestamp is unusable")
        if event_time <= round_end:
            selected_deaths.append(event_time)
    boundary = min(plan.early_survival_window_s, round_end)
    early_deaths = sum(event_time <= boundary for event_time in selected_deaths)
    met = early_deaths <= plan.max_early_deaths
    return _status(
        "met" if met else "missed",
        "selected-team early deaths are within the plan limit"
        if met
        else "selected-team early deaths exceed the plan limit",
        early_death_count=early_deaths,
        death_window_end_s=boundary,
        maximum_deaths=plan.max_early_deaths,
    )


def _evaluate_trade_discipline(
    round_row: Mapping[str, Any],
    game_row: Mapping[str, Any],
    team_id: str,
    kills: Sequence[Mapping[str, Any]],
    plan: AdherencePlan,
) -> dict[str, Any]:
    round_end = _finite_number(round_row.get("round_end_s"))
    if round_end is None or round_end < 0:
        return _not_applicable("finite round-end time is unavailable")
    participants = {game_row.get("team_a"), game_row.get("team_b")}
    in_round_kills = []
    for kill in kills:
        event_time = _finite_number(kill.get("t_s"))
        if event_time is None or event_time < 0:
            return _not_applicable("kill timestamp is incomplete or unusable")
        if event_time > round_end:
            continue
        killer_id = kill.get("killer_id")
        victim_id = kill.get("victim_id")
        killer_team = kill.get("killer_team_id")
        victim_team = kill.get("victim_team_id")
        if (
            not killer_id
            or not victim_id
            or killer_team not in participants
            or victim_team not in participants
        ):
            return _not_applicable("in-round kill identity is incomplete")
        in_round_kills.append(
            {
                "t_s": event_time,
                "killer_id": killer_id,
                "victim_id": victim_id,
                "killer_team_id": killer_team,
                "victim_team_id": victim_team,
            }
        )
    selected_deaths = [
        kill for kill in in_round_kills if kill["victim_team_id"] == team_id
    ]
    if not selected_deaths:
        return _not_applicable("round has no selected-team kill death to trade")
    outcomes = []
    for death in selected_deaths:
        traded = any(
            kill["killer_team_id"] == team_id
            and kill["killer_id"] != death["victim_id"]
            and kill["victim_id"] == death["killer_id"]
            and death["t_s"] <= kill["t_s"] <= death["t_s"] + plan.trade_window_s
            and kill["t_s"] <= round_end
            for kill in in_round_kills
        )
        outcomes.append(
            {
                "player_id": death["victim_id"],
                "death_time_s": death["t_s"],
                "traded": traded,
            }
        )
    met = all(outcome["traded"] for outcome in outcomes)
    return _status(
        "met" if met else "missed",
        "every selected-team kill death was traded in time"
        if met
        else "at least one selected-team kill death was not traded in time",
        trade_window_s=plan.trade_window_s,
        deaths=outcomes,
    )


def _evaluate_post_plant_conversion(
    round_row: Mapping[str, Any], game_row: Mapping[str, Any], team_id: str
) -> dict[str, Any]:
    if not _attack_only(round_row, team_id):
        return _not_applicable("selected team was not attacking")
    planted = round_row.get("planted_before_outcome")
    if planted is not True:
        return _not_applicable("no qualifying before-outcome plant")
    if not _valid_outcome(round_row, game_row):
        return _not_applicable("round winner is unavailable or invalid")
    won = round_row.get("winner") == team_id
    return _status(
        "met" if won else "missed",
        "attacking team won after a qualifying plant"
        if won
        else "attacking team lost after a qualifying plant",
        attacker_won=won,
    )


def _evaluate_plant_time_advantage(
    round_row: Mapping[str, Any],
    game_row: Mapping[str, Any],
    team_id: str,
    plant_snapshots: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    if not _attack_only(round_row, team_id):
        return _not_applicable("selected team was not attacking")
    if round_row.get("planted_before_outcome") is not True:
        return _not_applicable("no qualifying before-outcome plant")
    if not _valid_outcome(round_row, game_row):
        return _not_applicable("round winner is unavailable or invalid")
    participants = {game_row.get("team_a"), game_row.get("team_b")}
    if len(participants) != 2 or None in participants:
        return _not_applicable("game team identities are incomplete")
    defenders = participants - {team_id}
    if len(defenders) != 1:
        return _not_applicable("selected team identity is not a game participant")
    snapshot = list(plant_snapshots)
    player_ids = [row.get("player_id") for row in snapshot]
    if (
        len(snapshot) != 10
        or any(not isinstance(player_id, str) or not player_id for player_id in player_ids)
        or len(set(player_ids)) != 10
        or any(row.get("team_id") not in participants for row in snapshot)
        or any(not isinstance(row.get("alive"), bool) for row in snapshot)
        or any(sum(row.get("team_id") == team_id for row in snapshot) != 5 for team_id in participants)
    ):
        return _not_applicable("complete 10-player plant-time snapshot is unavailable")
    attacker_alive = sum(
        row["alive"] for row in snapshot if row["team_id"] == team_id
    )
    defender_id = next(iter(defenders))
    defender_alive = sum(
        row["alive"] for row in snapshot if row["team_id"] == defender_id
    )
    if attacker_alive <= defender_alive:
        return _not_applicable("attackers did not have a plant-time man advantage")
    won = round_row.get("winner") == team_id
    return _status(
        "met" if won else "missed",
        "attacker won with a plant-time man advantage"
        if won
        else "attacker lost despite a plant-time man advantage",
        attackers_alive=attacker_alive,
        defenders_alive=defender_alive,
    )


def evaluate_round_rules(
    round_row: Mapping[str, Any],
    game_row: Mapping[str, Any],
    team_id: str,
    *,
    plan: AdherencePlan | Mapping[str, Any],
    kills: Sequence[Mapping[str, Any]] = (),
    player_events: Sequence[Mapping[str, Any]] = (),
    plant_snapshots: Sequence[Mapping[str, Any]] = (),
) -> dict[str, dict[str, Any]]:
    """Score all seven rules for one selected-team perspective of a round."""
    if not isinstance(team_id, str) or not team_id:
        raise ValueError("team_id must be a non-empty game team ID")
    selected_plan = _validated_plan(plan)
    if team_id not in {game_row.get("team_a"), game_row.get("team_b")}:
        raise ValueError("selected team is not a participant in the game")
    return {
        "target_site_plant_window": _evaluate_target_site(
            round_row, team_id, selected_plan
        ),
        "plant_before_outcome": _evaluate_plant_before_outcome(round_row, team_id),
        "opening_duel_control": _evaluate_opening_duel(
            round_row, game_row, team_id, kills
        ),
        "early_survival": _evaluate_early_survival(
            round_row, team_id, player_events, selected_plan
        ),
        "trade_discipline": _evaluate_trade_discipline(
            round_row, game_row, team_id, kills, selected_plan
        ),
        "post_plant_conversion": _evaluate_post_plant_conversion(
            round_row, game_row, team_id
        ),
        "plant_time_man_advantage": _evaluate_plant_time_advantage(
            round_row, game_row, team_id, plant_snapshots
        ),
    }


def _index_round_evidence(frame: pl.DataFrame, selected_keys: set[tuple]) -> dict:
    indexed: dict[tuple, list[dict[str, Any]]] = {}
    for row in frame.to_dicts():
        key = _round_key(row)
        if key in selected_keys:
            indexed.setdefault(key, []).append(row)
    return indexed


def _conditional_win_rate(wins: int, denominator: int) -> dict[str, Any]:
    return {
        "wins": wins,
        "denominator": denominator,
        "rate": wins / denominator if denominator else None,
    }


def build_adherence_scorecard(
    games: pl.DataFrame,
    rounds: pl.DataFrame,
    kills: pl.DataFrame,
    player_events: pl.DataFrame,
    plant_snapshots: pl.DataFrame,
    *,
    team: str,
    plan: AdherencePlan | Mapping[str, Any],
    series_id: str | None = None,
    map_name: str | None = None,
) -> dict[str, Any]:
    """Build per-rule metrics and round details from observed processed tables."""
    selected_plan = _validated_plan(plan)
    selected_rounds = _select_valid_rounds(
        games,
        rounds,
        team,
        series_id=series_id,
        map_name=map_name,
    )
    selected_keys = {
        _round_key(item["round"]) for item in selected_rounds
    }
    kills_by_round = _index_round_evidence(kills, selected_keys)
    events_by_round = _index_round_evidence(player_events, selected_keys)
    snapshots_by_round = _index_round_evidence(plant_snapshots, selected_keys)
    rule_results: dict[str, list[dict[str, Any]]] = {
        rule_id: [] for rule_id in RULE_IDS
    }

    for item in selected_rounds:
        round_row = item["round"]
        game_row = item["game"]
        team_id = item["team_id"]
        round_key = _round_key(round_row)
        if round_key is None:
            raise AssertionError("selected round lost its stable key")
        evaluations = evaluate_round_rules(
            round_row,
            game_row,
            team_id,
            plan=selected_plan,
            kills=kills_by_round.get(round_key, ()),
            player_events=events_by_round.get(round_key, ()),
            plant_snapshots=snapshots_by_round.get(round_key, ()),
        )
        for rule_id in RULE_IDS:
            evaluation = evaluations[rule_id]
            rule_results[rule_id].append(
                {
                    **round_identifier(round_row),
                    "series_id": str(game_row.get("series_id")),
                    "map": game_row.get("map"),
                    "team_id": team_id,
                    "team_won": item["team_won"],
                    "status": evaluation["status"],
                    "reason": evaluation["reason"],
                    "evidence": evaluation["evidence"],
                }
            )

    catalog = {rule["rule_id"]: rule for rule in rule_catalog(selected_plan)}
    output_rules = []
    for rule_id in RULE_IDS:
        results = rule_results[rule_id]
        met_results = [row for row in results if row["status"] == "met"]
        missed_results = [row for row in results if row["status"] == "missed"]
        not_applicable_count = sum(
            row["status"] == "not_applicable" for row in results
        )
        met_count = len(met_results)
        missed_count = len(missed_results)
        applicable_n = met_count + missed_count
        output_rules.append(
            {
                **catalog[rule_id],
                "met_count": met_count,
                "missed_count": missed_count,
                "not_applicable_count": not_applicable_count,
                "applicable_n": applicable_n,
                "adherence_rate": met_count / applicable_n if applicable_n else None,
                "win_rate_when_met": _conditional_win_rate(
                    sum(row["team_won"] for row in met_results), met_count
                ),
                "win_rate_when_missed": _conditional_win_rate(
                    sum(row["team_won"] for row in missed_results), missed_count
                ),
                "round_results": results,
            }
        )

    team_ids = sorted({item["team_id"] for item in selected_rounds})
    return {
        "team": team.strip(),
        "team_ids": team_ids,
        "scope": {"series_id": series_id, "map_name": map_name},
        "rounds_scored": len(selected_rounds),
        "rules": output_rules,
    }
"""Typed HTTP contracts for the Counterplay API."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StrictInt, model_validator


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorResponse(BaseModel):
    code: str
    detail: str


class HealthResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    ready: bool
    processed_inputs_loaded: bool
    oof_artifacts_loaded: bool
    missing_inputs: list[str]
    load_errors: dict[str, str]


class TeamSummary(BaseModel):
    team_id: str
    name: str


class TeamsResponse(BaseModel):
    teams: list[TeamSummary]


class SeriesSummary(BaseModel):
    series_id: str
    date: str | None
    tournament: str | None
    teams: list[TeamSummary]
    opponent: str | None
    maps: list[str]


class SeriesResponse(BaseModel):
    series: list[SeriesSummary]


class MapTransform(BaseModel):
    x_multiplier: FiniteFloat
    y_multiplier: FiniteFloat
    x_scalar_to_add: FiniteFloat
    y_scalar_to_add: FiniteFloat
    axes_swapped: bool


class SiteRegionResponse(BaseModel):
    site: str
    center_x: FiniteFloat
    center_y: FiniteFloat
    radius: FiniteFloat
    callout_x: FiniteFloat
    callout_y: FiniteFloat


class MapResponse(BaseModel):
    map_name: str
    uuid: str | None
    transform: MapTransform
    site_regions: list[SiteRegionResponse]
    width: int
    height: int
    image_url: str


class MapBreakdown(BaseModel):
    map: str
    round_count: int
    actual_rounds: int
    expected_rounds: FiniteFloat


class CostliestRound(BaseModel):
    game_id: str
    map: str
    round_number: int
    actual_win: int
    pre_round_win_probability: FiniteFloat
    swing_against: FiniteFloat
    swing_from_probability: FiniteFloat | None
    swing_to_probability: FiniteFloat | None
    swing_time_s: FiniteFloat | None
    in_round_observations: int


class AnalyticsResponse(BaseModel):
    notes: str | None = None


class BreakdownResponse(AnalyticsResponse):
    series_id: str
    team_id: str
    team_name: str
    maps: list[MapBreakdown]
    actual_rounds: int
    expected_rounds: FiniteFloat
    first_kill_rate: FiniteFloat
    first_kill_rate_percentile: FiniteFloat
    league_team_series_count: int
    costliest_rounds: list[CostliestRound]


class PlanMarker(RequestModel):
    kind: Literal["route", "utility"]
    x: FiniteFloat
    y: FiniteFloat
    label: str | None = None


class StressTestRequest(RequestModel):
    map_name: str
    team: str
    opponent: str
    planned_side: Literal["attack", "defense"]
    site: str
    plant_time_window: tuple[FiniteFloat, FiniteFloat] | None = None
    markers: list[PlanMarker] = Field(default_factory=list)
    selected_series_id: str | None = None

    @model_validator(mode="after")
    def validate_plant_time_window(self):
        if (
            self.plant_time_window is not None
            and self.plant_time_window[0] > self.plant_time_window[1]
        ):
            raise ValueError("plant_time_window bounds must be ordered")
        return self


class WilsonInterval(BaseModel):
    lower: FiniteFloat | None
    upper: FiniteFloat | None


class LeagueBaseline(BaseModel):
    wins: int
    n: int
    win_rate: FiniteFloat | None


class StressFallback(BaseModel):
    source: str
    label: str
    win_rate: FiniteFloat | None
    n: int


class MatchedRound(BaseModel):
    game_id: str
    series_id: str
    session: int
    round_number: int
    plan_side_won: bool
    plant_time_s: FiniteFloat | None


class DefenderPosition(BaseModel):
    game_id: str
    series_id: str
    session: int
    round_number: int
    player_id: str | None
    team_id: str | None
    alive: bool
    plant_time_s: FiniteFloat | None
    source: str
    game_x: FiniteFloat
    game_y: FiniteFloat
    minimap_x: FiniteFloat
    minimap_y: FiniteFloat


class KillLocation(BaseModel):
    game_id: str
    series_id: str
    session: int
    round_number: int
    event_id: str | None
    occurred_at: str | None
    time_s: FiniteFloat
    player_id: str | None
    killer_team_id: str | None
    victim_team_id: str | None
    killer_side: Literal["attacker", "defender"] | None
    victim_side: Literal["attacker", "defender"] | None
    position_role: Literal["killer", "victim"]
    phase: Literal["pre_plant", "post_plant"] | None
    outcome_time_s: FiniteFloat
    source: str
    game_x: FiniteFloat
    game_y: FiniteFloat
    minimap_x: FiniteFloat
    minimap_y: FiniteFloat


class StressPlan(BaseModel):
    map: str
    team: str
    opponent: str
    side: str
    site: str
    plant_time_window: tuple[FiniteFloat, FiniteFloat] | None


class StressMetadata(BaseModel):
    matching_rule: str
    sample_caveats: list[str]
    markers_filter_rounds: bool
    marker_limitation: str


class StressTestResponse(AnalyticsResponse):
    wins: int
    n: int
    win_rate: FiniteFloat | None
    wilson_95_ci: WilsonInterval
    league_baseline: LeagueBaseline
    low_sample: bool
    fallback: StressFallback | None
    matched_rounds: list[MatchedRound]
    defender_positions: list[DefenderPosition]
    kill_locations: list[KillLocation]
    markers: list[PlanMarker]
    plan: StressPlan
    metadata: StressMetadata


class AdherencePlanRequest(RequestModel):
    target_site: str
    plant_time_window: tuple[FiniteFloat, FiniteFloat]
    max_early_deaths: StrictInt = 1
    early_survival_window_s: FiniteFloat = 20.0
    trade_window_s: FiniteFloat = 3.0

    @model_validator(mode="after")
    def validate_plan_parameters(self):
        if self.plant_time_window[0] > self.plant_time_window[1]:
            raise ValueError("plant_time_window bounds must be ordered")
        if self.max_early_deaths < 0:
            raise ValueError("max_early_deaths must be non-negative")
        if self.early_survival_window_s < 0 or self.trade_window_s < 0:
            raise ValueError("rule windows must be non-negative")
        return self


class AdherenceRequest(RequestModel):
    team: str
    plan: AdherencePlanRequest
    series_id: str | None = None
    map_name: str | None = None


class RuleRoundResult(BaseModel):
    game_id: str
    session: int
    round_number: int
    series_id: str
    map: str | None
    team_id: str
    team_won: bool
    status: Literal["met", "missed", "not_applicable"]
    reason: str
    evidence: dict[str, Any]


class ConditionalWinRate(BaseModel):
    wins: int
    denominator: int
    rate: FiniteFloat | None


class AdherenceRuleResponse(BaseModel):
    rule_id: str
    label: str
    parameters: dict[str, Any]
    evidence: str
    met_count: int
    missed_count: int
    not_applicable_count: int
    applicable_n: int
    adherence_rate: FiniteFloat | None
    win_rate_when_met: ConditionalWinRate
    win_rate_when_missed: ConditionalWinRate
    round_results: list[RuleRoundResult]


class AdherenceScope(BaseModel):
    series_id: str | None
    map_name: str | None


class AdherenceResponse(AnalyticsResponse):
    team: str
    team_ids: list[str]
    scope: AdherenceScope
    rounds_scored: int
    rules: list[AdherenceRuleResponse]
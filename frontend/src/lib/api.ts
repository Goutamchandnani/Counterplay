export interface HealthResponse {
  status: 'ready' | 'not_ready'
  ready: boolean
  processed_inputs_loaded: boolean
  oof_artifacts_loaded: boolean
  missing_inputs: string[]
  load_errors: Record<string, string>
}

export interface TeamSummary {
  team_id: string
  name: string
}

export interface SeriesSummary {
  series_id: string
  date: string | null
  tournament: string | null
  teams: TeamSummary[]
  opponent: string | null
  maps: string[]
}

export interface MapBreakdown {
  map: string
  round_count: number
  actual_rounds: number
  expected_rounds: number
}

export interface CostliestRound {
  game_id: string
  map: string
  round_number: number
  actual_win: number
  pre_round_win_probability: number
  swing_against: number
  swing_from_probability: number | null
  swing_to_probability: number | null
  swing_time_s: number | null
  in_round_observations: number
}

export interface BreakdownResponse {
  notes?: string | null
  series_id: string
  team_id: string
  team_name: string
  maps: MapBreakdown[]
  actual_rounds: number
  expected_rounds: number
  first_kill_rate: number
  first_kill_rate_percentile: number
  league_team_series_count: number
  costliest_rounds: CostliestRound[]
}

export interface MapMetadata {
  map_name: string
  uuid: string | null
  transform: {
    x_multiplier: number
    y_multiplier: number
    x_scalar_to_add: number
    y_scalar_to_add: number
    axes_swapped: boolean
  }
  site_regions: {
    site: string
    center_x: number
    center_y: number
    radius: number
    callout_x: number
    callout_y: number
  }[]
  width: number
  height: number
  image_url: string
}

export interface PlanMarker {
  kind: 'route' | 'utility'
  x: number
  y: number
  label?: string
}

export interface StressTestRequest {
  map_name: string
  team: string
  opponent: string
  planned_side: 'attack' | 'defense'
  site: string
  plant_time_window?: [number, number] | null
  markers?: PlanMarker[]
  selected_series_id?: string | null
}

export interface StressTestResponse {
  notes?: string | null
  wins: number
  n: number
  win_rate: number | null
  wilson_95_ci: { lower: number | null; upper: number | null }
  league_baseline: { wins: number; n: number; win_rate: number | null }
  low_sample: boolean
  fallback: {
    source: string
    label: string
    win_rate: number | null
    n: number
  } | null
  matched_rounds: {
    game_id: string
    series_id: string
    session: number
    round_number: number
    plan_side_won: boolean
    plant_time_s: number | null
  }[]
  defender_positions: {
    game_id: string
    series_id: string
    session: number
    round_number: number
    player_id: string | null
    team_id: string | null
    alive: boolean
    plant_time_s: number | null
    source: string
    game_x: number
    game_y: number
    minimap_x: number
    minimap_y: number
  }[]
  kill_locations: {
    game_id: string
    series_id: string
    session: number
    round_number: number
    event_id: string | null
    occurred_at: string | null
    time_s: number
    player_id: string | null
    killer_team_id: string | null
    victim_team_id: string | null
    killer_side: 'attacker' | 'defender' | null
    victim_side: 'attacker' | 'defender' | null
    position_role: 'killer' | 'victim'
    phase: 'pre_plant' | 'post_plant' | null
    outcome_time_s: number
    source: string
    game_x: number
    game_y: number
    minimap_x: number
    minimap_y: number
  }[]
  markers: PlanMarker[]
  plan: {
    map: string
    team: string
    opponent: string
    side: string
    site: string
    plant_time_window: [number, number] | null
  }
  metadata: {
    matching_rule: string
    sample_caveats: string[]
    markers_filter_rounds: boolean
    marker_limitation: string
  }
}

export interface AdherenceRequest {
  team: string
  series_id?: string | null
  map_name?: string | null
  plan: {
    target_site: string
    plant_time_window: [number, number]
    max_early_deaths?: number
    early_survival_window_s?: number
    trade_window_s?: number
  }
}

export interface ConditionalWinRate {
  wins: number
  denominator: number
  rate: number | null
}

export interface RuleRoundResult {
  game_id: string
  session: number
  round_number: number
  series_id: string
  map: string | null
  team_id: string
  team_won: boolean
  status: 'met' | 'missed' | 'not_applicable'
  reason: string
  evidence: Record<string, unknown>
}

export interface AdherenceRule {
  rule_id: string
  label: string
  parameters: Record<string, unknown>
  evidence: string
  met_count: number
  missed_count: number
  not_applicable_count: number
  applicable_n: number
  adherence_rate: number | null
  win_rate_when_met: ConditionalWinRate
  win_rate_when_missed: ConditionalWinRate
  round_results: RuleRoundResult[]
}

export interface AdherenceResponse {
  notes?: string | null
  team: string
  team_ids: string[]
  scope: { series_id: string | null; map_name: string | null }
  rounds_scored: number
  rules: AdherenceRule[]
}

interface ErrorBody {
  code?: unknown
  detail?: unknown
}

const configuredApiUrl = import.meta.env.VITE_API_BASE_URL?.trim()
export const API_BASE_URL = (configuredApiUrl || 'http://localhost:8000').replace(
  /\/+$/,
  '',
)

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(
    status: number,
    code: string,
    message: string,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, init)
  let payload: unknown
  try {
    payload = await response.json()
  } catch {
    payload = null
  }

  if (!response.ok) {
    const body = payload as ErrorBody | null
    const code = typeof body?.code === 'string' ? body.code : 'request_failed'
    const detail = typeof body?.detail === 'string' ? body.detail : response.statusText
    throw new ApiError(response.status, code, detail || 'The API request failed.')
  }

  return payload as T
}

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return request<HealthResponse>('/health', { signal })
}

export async function getTeams(signal?: AbortSignal): Promise<TeamSummary[]> {
  const response = await request<{ teams: TeamSummary[] }>('/teams', { signal })
  return response.teams
}

export async function getSeries(
  team?: string,
  signal?: AbortSignal,
): Promise<SeriesSummary[]> {
  const query = team ? `?team=${encodeURIComponent(team)}` : ''
  const response = await request<{ series: SeriesSummary[] }>(
    `/series${query}`,
    { signal },
  )
  return response.series
}

export function getBreakdown(
  seriesId: string,
  team: string,
  signal?: AbortSignal,
): Promise<BreakdownResponse> {
  const query = new URLSearchParams({ team })
  return request<BreakdownResponse>(
    `/series/${encodeURIComponent(seriesId)}/breakdown?${query.toString()}`,
    { signal },
  )
}

export function getMapMetadata(
  mapName: string,
  signal?: AbortSignal,
): Promise<MapMetadata> {
  return request<MapMetadata>(`/maps/${encodeURIComponent(mapName)}`, { signal })
}

export function postStressTest(
  body: StressTestRequest,
  signal?: AbortSignal,
): Promise<StressTestResponse> {
  return request<StressTestResponse>('/plan/stress-test', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
}

export function postAdherence(
  body: AdherenceRequest,
  signal?: AbortSignal,
): Promise<AdherenceResponse> {
  return request<AdherenceResponse>('/plan/adherence', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
}

export function getApiErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 503) return `Data is not ready: ${error.message}`
    return error.message
  }
  if (error instanceof Error) return error.message
  return 'Could not reach the Counterplay API.'
}
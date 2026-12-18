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

async function request<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, { signal })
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
  return request<HealthResponse>('/health', signal)
}

export async function getTeams(signal?: AbortSignal): Promise<TeamSummary[]> {
  const response = await request<{ teams: TeamSummary[] }>('/teams', signal)
  return response.teams
}

export async function getSeries(
  team?: string,
  signal?: AbortSignal,
): Promise<SeriesSummary[]> {
  const query = team ? `?team=${encodeURIComponent(team)}` : ''
  const response = await request<{ series: SeriesSummary[] }>(
    `/series${query}`,
    signal,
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
    signal,
  )
}

export function getApiErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 503) return `Data is not ready: ${error.message}`
    return error.message
  }
  if (error instanceof Error) return error.message
  return 'Could not reach the Counterplay API.'
}
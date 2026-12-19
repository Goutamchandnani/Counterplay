import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, getBreakdown, getSeries, getTeams } from '../lib/api'
import type { BreakdownResponse, SeriesSummary, TeamSummary } from '../lib/api'
import { BreakdownPage } from './BreakdownPage'

vi.mock('../lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../lib/api')>()
  return {
    ...actual,
    getTeams: vi.fn(),
    getSeries: vi.fn(),
    getBreakdown: vi.fn(),
  }
})

vi.mock('recharts', () => {
  const EmptyChartPart = () => null
  return {
    Bar: EmptyChartPart,
    BarChart: EmptyChartPart,
    CartesianGrid: EmptyChartPart,
    Legend: EmptyChartPart,
    ResponsiveContainer: EmptyChartPart,
    Tooltip: EmptyChartPart,
    XAxis: EmptyChartPart,
    YAxis: EmptyChartPart,
  }
})

const teams: TeamSummary[] = [
  { team_id: 'team-c9', name: 'Cloud9' },
  { team_id: 'team-sen', name: 'Sentinels' },
]

const cloud9Series: SeriesSummary[] = [
  {
    series_id: 'series-latest',
    date: '2026-10-01',
    tournament: 'Regional event',
    teams: [teams[0], { team_id: 'team-nrg', name: 'NRG' }],
    opponent: 'NRG',
    maps: ['Lotus'],
  },
  {
    series_id: '2843069',
    date: '2025-09-01',
    tournament: 'Regional event',
    teams: [teams[0], { team_id: 'team-nrg', name: 'NRG' }],
    opponent: 'NRG',
    maps: ['Corrode'],
  },
]

const sentinelsSeries: SeriesSummary[] = [
  {
    series_id: 'sentinels-series',
    date: '2026-09-01',
    tournament: 'Regional event',
    teams: [teams[1], { team_id: 'team-other', name: 'Other' }],
    opponent: 'Other',
    maps: ['Ascent'],
  },
]

function makeBreakdown(
  seriesId: string,
  teamName: string,
  notes?: string,
): BreakdownResponse {
  return {
    series_id: seriesId,
    team_id: teamName === 'Cloud9' ? 'team-c9' : 'team-sen',
    team_name: teamName,
    maps: [
      {
        map: 'Corrode',
        round_count: 4,
        actual_rounds: 2,
        expected_rounds: 1.75,
      },
    ],
    actual_rounds: 2,
    expected_rounds: 1.75,
    first_kill_rate: 0.5,
    first_kill_rate_percentile: 61.2,
    league_team_series_count: 120,
    costliest_rounds: [
      {
        game_id: 'game-a',
        map: 'Corrode',
        round_number: 4,
        actual_win: 0,
        pre_round_win_probability: 0.6,
        swing_against: 0.31,
        swing_from_probability: 0.6,
        swing_to_probability: 0.29,
        swing_time_s: 42,
        in_round_observations: 3,
      },
    ],
    notes,
  }
}

const mockGetTeams = vi.mocked(getTeams)
const mockGetSeries = vi.mocked(getSeries)
const mockGetBreakdown = vi.mocked(getBreakdown)

describe('Series Breakdown page', () => {
  beforeEach(() => {
    mockGetTeams.mockResolvedValue(teams)
    mockGetSeries.mockImplementation(async (team) =>
      team === 'team-sen' ? sentinelsSeries : cloud9Series,
    )
    mockGetBreakdown.mockImplementation(async (seriesId, team) =>
      makeBreakdown(seriesId, team === 'team-sen' ? 'Sentinels' : 'Cloud9'),
    )
  })

  it('defaults to an available demo series and renders computed response data', async () => {
    const user = userEvent.setup()
    render(<BreakdownPage />)

    expect(await screen.findByText('SERIES BREAKDOWN')).toBeInTheDocument()
    const teamSelect = await screen.findByRole('combobox', { name: 'Team' })
    const seriesSelect = screen.getByRole('combobox', { name: 'Series' })
    await waitFor(() => {
      expect(teamSelect).toHaveValue('team-c9')
      expect(seriesSelect).toHaveValue('2843069')
    })

    expect(await screen.findByText('Actual vs expected by map')).toBeInTheDocument()
    expect(await screen.findByText('Costliest rounds')).toBeInTheDocument()
    expect(screen.getByText('50.0%')).toBeInTheDocument()
    expect(screen.queryByText('AI notes')).not.toBeInTheDocument()
    expect(mockGetBreakdown).toHaveBeenCalledWith(
      '2843069',
      'team-c9',
      expect.any(AbortSignal),
    )

    await user.selectOptions(teamSelect, 'team-sen')
    await waitFor(() => expect(teamSelect).toHaveValue('team-sen'))
    expect(mockGetBreakdown).toHaveBeenLastCalledWith(
      'sentinels-series',
      'team-sen',
      expect.any(AbortSignal),
    )
  })

  it('supports another team and displays optional verified notes when returned', async () => {
    mockGetBreakdown.mockImplementation(async (seriesId, team) =>
      makeBreakdown(
        seriesId,
        team === 'team-sen' ? 'Sentinels' : 'Cloud9',
        team === 'team-sen' ? 'Use the observed series results.' : undefined,
      ),
    )
    render(<BreakdownPage />)

    const teamSelect = await screen.findByRole('combobox', { name: 'Team' })
    await userEvent.setup().selectOptions(teamSelect, 'team-sen')

    expect(await screen.findByText('Use the observed series results.')).toBeInTheDocument()
    expect(mockGetBreakdown).toHaveBeenLastCalledWith(
      'sentinels-series',
      'team-sen',
      expect.any(AbortSignal),
    )
  })

  it('shows a graceful unavailable-data error when the API returns 503', async () => {
    mockGetBreakdown.mockRejectedValue(
      new ApiError(503, 'data_unavailable', 'run ingest first'),
    )
    render(<BreakdownPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Data is not ready: run ingest first',
    )
  })
})
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  getMapMetadata,
  getSeries,
  getTeams,
  postAdherence,
} from '../lib/api'
import type {
  AdherenceResponse,
  MapMetadata,
  SeriesSummary,
  TeamSummary,
} from '../lib/api'
import { AdherencePage } from './AdherencePage'

vi.mock('../lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../lib/api')>()
  return {
    ...actual,
    getTeams: vi.fn(),
    getSeries: vi.fn(),
    getMapMetadata: vi.fn(),
    postAdherence: vi.fn(),
  }
})

const teams: TeamSummary[] = [
  { team_id: 'team-c9', name: 'Cloud9' },
  { team_id: 'team-nrg', name: 'NRG' },
  { team_id: 'team-sen', name: 'Sentinels' },
]

const series: SeriesSummary[] = [
  {
    series_id: '2843069',
    date: '2025-09-01',
    tournament: 'Regional event',
    teams: [teams[0], teams[1]],
    opponent: 'NRG',
    maps: ['Lotus', 'Corrode'],
  },
  {
    series_id: 'sentinels-series',
    date: '2026-09-01',
    tournament: 'Regional event',
    teams: [teams[2], { team_id: 'team-other', name: 'Other' }],
    opponent: 'Other',
    maps: ['Ascent'],
  },
]

function makeMapMetadata(mapName: string): MapMetadata {
  return {
    map_name: mapName,
    uuid: 'map-id',
    transform: {
      x_multiplier: 1,
      y_multiplier: 1,
      x_scalar_to_add: 0,
      y_scalar_to_add: 0,
      axes_swapped: true,
    },
    site_regions: [
      { site: 'A', center_x: 0, center_y: 0, radius: 1200, callout_x: 0, callout_y: 0 },
      { site: 'B', center_x: 1, center_y: 1, radius: 1200, callout_x: 1, callout_y: 1 },
    ],
    width: 1024,
    height: 1024,
    image_url: `/maps/${mapName}/image`,
  }
}

function makeScorecard(teamName = 'Cloud9'): AdherenceResponse {
  const teamId = teamName === 'Sentinels' ? 'team-sen' : 'team-c9'
  return {
    team: teamName,
    team_ids: [teamId],
    scope: { series_id: '2843069', map_name: 'Lotus' },
    rounds_scored: 3,
    rules: Array.from({ length: 7 }, (_, index) => ({
      rule_id: `rule_${index + 1}`,
      label: `Evidence rule ${index + 1}`,
      parameters: { threshold: index + 1 },
      evidence: 'Evaluated only from recorded match evidence.',
      met_count: 1,
      missed_count: 1,
      not_applicable_count: 1,
      applicable_n: 2,
      adherence_rate: 0.5,
      win_rate_when_met: { wins: 1, denominator: 1, rate: 1 },
      win_rate_when_missed: { wins: 0, denominator: 1, rate: 0 },
      round_results: (['met', 'missed', 'not_applicable'] as const).map(
        (status, roundIndex) => ({
          game_id: 'game-1',
          session: 0,
          round_number: roundIndex + 1,
          series_id: '2843069',
          map: 'Lotus',
          team_id: teamId,
          team_won: roundIndex === 0,
          status,
          reason: `Synthetic test evidence for ${status}.`,
          evidence: { observed: status === 'met', round: roundIndex + 1 },
        }),
      ),
    })),
  }
}

const mockGetTeams = vi.mocked(getTeams)
const mockGetSeries = vi.mocked(getSeries)
const mockGetMapMetadata = vi.mocked(getMapMetadata)
const mockPostAdherence = vi.mocked(postAdherence)

describe('Adherence Scorecard page', () => {
  beforeEach(() => {
    mockGetTeams.mockResolvedValue(teams)
    mockGetSeries.mockResolvedValue(series)
    mockGetMapMetadata.mockImplementation(async (mapName) =>
      makeMapMetadata(mapName),
    )
    mockPostAdherence.mockResolvedValue(makeScorecard())
  })

  it('submits the selected plan and renders each rule with all three states', async () => {
    const user = userEvent.setup()
    render(<AdherencePage />)

    const teamSelect = await screen.findByRole('combobox', { name: 'Team' })
    const seriesSelect = screen.getByRole('combobox', { name: 'Series' })
    await waitFor(() => {
      expect(teamSelect).toHaveValue('team-c9')
      expect(seriesSelect).toHaveValue('2843069')
    })
    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: 'Target site' })).toBeEnabled(),
    )

    await user.selectOptions(screen.getByRole('combobox', { name: 'Map scope' }), 'Lotus')
    await user.selectOptions(screen.getByRole('combobox', { name: 'Target site' }), 'B')
    await user.click(screen.getByRole('button', { name: 'Score adherence' }))

    expect(await screen.findByText('Cloud9 · adherence results')).toBeInTheDocument()
    expect(screen.getByText('Evidence rule 7')).toBeInTheDocument()
    expect(screen.getAllByText('Not applicable').length).toBeGreaterThan(0)
    expect(screen.getAllByText('1/1 wins')).toHaveLength(7)
    expect(screen.queryByText('AI notes')).not.toBeInTheDocument()
    expect(mockPostAdherence).toHaveBeenCalledWith({
      team: 'team-c9',
      series_id: '2843069',
      map_name: 'Lotus',
      plan: {
        target_site: 'B',
        plant_time_window: [40, 65],
        max_early_deaths: 1,
        early_survival_window_s: 20,
        trade_window_s: 3,
      },
    })

    const firstRule = screen.getByText('Evidence rule 1').closest('article')
    expect(firstRule).not.toBeNull()
    await user.click(within(firstRule as HTMLElement).getByText('Round-by-round evidence'))
    expect(within(firstRule as HTMLElement).getByText('Synthetic test evidence for missed.')).toBeInTheDocument()
  })

  it('supports selecting Sentinels and rejects inverted plan windows', async () => {
    const user = userEvent.setup()
    render(<AdherencePage />)

    const teamSelect = await screen.findByRole('combobox', { name: 'Team' })
    await user.selectOptions(teamSelect, 'team-sen')
    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: 'Series' })).toHaveValue(
        'sentinels-series',
      ),
    )
    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: 'Target site' })).toBeEnabled(),
    )
    await user.clear(screen.getByRole('spinbutton', { name: 'Plant window start (seconds)' }))
    await user.type(screen.getByRole('spinbutton', { name: 'Plant window start (seconds)' }), '70')
    await user.clear(screen.getByRole('spinbutton', { name: 'Plant window end (seconds)' }))
    await user.type(screen.getByRole('spinbutton', { name: 'Plant window end (seconds)' }), '40')
    await user.click(screen.getByRole('button', { name: 'Score adherence' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Use finite, ordered plan windows and non-negative rule limits.',
    )
    expect(mockPostAdherence).not.toHaveBeenCalled()
    expect(mockGetMapMetadata).toHaveBeenCalledWith('Ascent', expect.any(AbortSignal))
  })
})
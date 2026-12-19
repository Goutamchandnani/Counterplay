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

const ruleIds = [
  'target_site_plant_window',
  'plant_before_outcome',
  'opening_duel_control',
  'early_survival',
  'trade_discipline',
  'post_plant_conversion',
  'plant_time_man_advantage',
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
      rule_id: ruleIds[index],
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
    mockGetMapMetadata.mockImplementation(async (mapName) => {
      const metadata = makeMapMetadata(mapName)
      return mapName === 'Ascent'
        ? { ...metadata, site_regions: metadata.site_regions.filter((region) => region.site === 'A') }
        : metadata
    })
    mockPostAdherence.mockResolvedValue(makeScorecard())
  })

  it('submits the selected plan and renders each rule with all three states', async () => {
    const user = userEvent.setup()
    render(<AdherencePage />)

    expect(await screen.findByText('ADHERENCE SCORECARD')).toBeInTheDocument()
    const teamSelect = await screen.findByRole('combobox', { name: 'Team' })
    const seriesSelect = screen.getByRole('combobox', { name: 'Series' })
    const mapScopeSelect = screen.getByRole('combobox', { name: 'Map scope' })
    await waitFor(() => {
      expect(teamSelect).toHaveValue('team-c9')
      expect(seriesSelect).toHaveValue('2843069')
      expect(mapScopeSelect).toHaveValue('Lotus')
    })
    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: 'Target site' })).toBeEnabled(),
    )

    expect(screen.getByRole('combobox', { name: 'Target site' })).toHaveValue('B')
    await user.click(screen.getByRole('button', { name: 'Score adherence' }))

    expect(await screen.findByText('Cloud9 · adherence results')).toBeInTheDocument()
    expect(screen.getByText('Evidence rule 7')).toBeInTheDocument()
    for (const description of [
      'Execute a plant at the selected site within the planned timing window.',
      'Get the spike down before the round is decided.',
      'Secure the first elimination of the round.',
      'Limit deaths during the early-round survival window.',
      'Trade a teammate’s death within the configured time window.',
      'Win rounds after a qualifying plant.',
      'Convert an attacker numbers advantage at plant time into a round win.',
    ]) {
      expect(screen.getByText(description)).toBeInTheDocument()
    }
    expect(screen.queryByText(/rounds\.planted_before_outcome/)).not.toBeInTheDocument()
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
    expect(
      within(firstRule as HTMLElement).getAllByText('Synthetic test evidence for missed.'),
    ).toHaveLength(2)
    await user.click(within(firstRule as HTMLElement).getAllByText('View')[0])
    const evidenceDetails = within(firstRule as HTMLElement).getAllByRole('list', {
      name: 'Round evidence details',
    })[0]
    expect(within(evidenceDetails).getByText('Map')).toBeInTheDocument()
    expect(within(evidenceDetails).getByText('Round number')).toBeInTheDocument()
    expect(within(evidenceDetails).getByText('Status')).toBeInTheDocument()
    expect(within(evidenceDetails).getByText('Reason')).toBeInTheDocument()
    expect(within(evidenceDetails).getByText('Observed')).toBeInTheDocument()
    expect(within(evidenceDetails).getByText('true')).toBeInTheDocument()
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
    expect(screen.getByRole('combobox', { name: 'Map scope' })).toHaveValue('Ascent')
    expect(screen.getByRole('combobox', { name: 'Target site' })).toHaveValue('A')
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

  it('omits the evidence toggle when a round has no evidence values', async () => {
    const emptyEvidenceScorecard = makeScorecard()
    emptyEvidenceScorecard.rules[0].round_results[0].evidence = {}
    mockPostAdherence.mockResolvedValue(emptyEvidenceScorecard)
    const user = userEvent.setup()
    render(<AdherencePage />)

    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: 'Target site' })).toBeEnabled(),
    )
    await user.click(screen.getByRole('button', { name: 'Score adherence' }))
    const firstRule = await screen.findByText('Evidence rule 1').then((heading) =>
      heading.closest('article'),
    )
    expect(firstRule).not.toBeNull()
    await user.click(within(firstRule as HTMLElement).getByText('Round-by-round evidence'))
    const firstRound = within(firstRule as HTMLElement).getAllByRole('row')[1]
    expect(within(firstRound).queryByText('View')).not.toBeInTheDocument()
  })

  it('formats trade-death evidence with player labels, rounded seconds, and trade status', async () => {
    const scorecard = makeScorecard()
    const tradeRule = scorecard.rules.find((rule) => rule.rule_id === 'trade_discipline')
    expect(tradeRule).toBeDefined()
    tradeRule!.round_results[0].evidence = {
      deaths: [
        { player_id: '2343', death_time_s: 42.14, traded: false },
        { player_id: '987', player_name: 'Jett', death_time_s: 10.06, traded: true },
      ],
    }
    mockPostAdherence.mockResolvedValue(scorecard)

    const user = userEvent.setup()
    render(<AdherencePage />)
    await user.click(await screen.findByRole('button', { name: 'Score adherence' }))

    const tradeArticle = (await screen.findByText('Evidence rule 5')).closest('article')
    expect(tradeArticle).not.toBeNull()
    await user.click(within(tradeArticle as HTMLElement).getByText('Round-by-round evidence'))
    await user.click(within(tradeArticle as HTMLElement).getAllByText('View')[0])

    const evidenceDetails = within(tradeArticle as HTMLElement).getAllByRole('list', {
      name: 'Round evidence details',
    })[0]
    expect(
      within(evidenceDetails).getByText(
        'Player 2343 · 42.1s · Untraded; Jett · 10.1s · Traded',
      ),
    ).toBeInTheDocument()
    expect(within(evidenceDetails).queryByText(/player id:/i)).not.toBeInTheDocument()
  })
})
import { createElement, type ReactNode } from 'react'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  getMapMetadata,
  getSeries,
  getTeams,
  postStressTest,
} from '../lib/api'
import type {
  MapMetadata,
  SeriesSummary,
  StressTestResponse,
  TeamSummary,
} from '../lib/api'
import { StressTestPage } from './StressTestPage'

vi.mock('../lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../lib/api')>()
  return {
    ...actual,
    getTeams: vi.fn(),
    getSeries: vi.fn(),
    getMapMetadata: vi.fn(),
    postStressTest: vi.fn(),
  }
})

vi.mock('use-image', () => ({ default: () => [{}, 'loaded'] }))

vi.mock('react-konva', async () => {
  const React = await import('react')
  const Empty = () => null
  const StageMock = ({
    children,
    onClick,
  }: {
    children?: ReactNode
    onClick?: (event: unknown) => void
  }) =>
    createElement(
      'div',
      {
        'data-testid': 'map-stage',
        onClick: () =>
          onClick?.({
            target: {
              getStage: () => ({ getPointerPosition: () => ({ x: 100, y: 125 }) }),
            },
          }),
      },
      children,
    )
  return {
    Circle: Empty,
    Group: ({ children }: { children?: ReactNode }) =>
      createElement(React.Fragment, null, children),
    Image: Empty,
    Layer: ({ children }: { children?: ReactNode }) =>
      createElement(React.Fragment, null, children),
    Line: Empty,
    Stage: StageMock,
    Text: Empty,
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
    opponent: null,
    maps: ['Lotus', 'Corrode'],
  },
]

const mapMetadata: MapMetadata = {
  map_name: 'Lotus',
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
  image_url: '/maps/Lotus/image',
}

const response: StressTestResponse = {
  wins: 3,
  n: 7,
  win_rate: 3 / 7,
  wilson_95_ci: { lower: 0.15, upper: 0.75 },
  league_baseline: { wins: 60, n: 100, win_rate: 0.6 },
  low_sample: true,
  fallback: {
    source: 'league_baseline',
    label: 'Use league baseline',
    win_rate: 0.6,
    n: 100,
  },
  matched_rounds: [],
  defender_positions: [
    {
      game_id: 'game-1',
      series_id: 'series-1',
      session: 0,
      round_number: 1,
      player_id: 'player-1',
      team_id: 'team-nrg',
      alive: true,
      plant_time_s: 55,
      source: 'plant_snapshot',
      game_x: 100,
      game_y: 200,
      minimap_x: 400,
      minimap_y: 300,
    },
  ],
  kill_locations: [],
  markers: [],
  plan: {
    map: 'Lotus',
    team: 'Cloud9',
    opponent: 'NRG',
    side: 'attack',
    site: 'B',
    plant_time_window: [40, 65],
  },
  metadata: {
    matching_rule: 'Same map, side, site, and inclusive plant window.',
    sample_caveats: ['Only planted-before-outcome rounds are counted.'],
    markers_filter_rounds: false,
    marker_limitation: 'Markers are display-only context.',
  },
  notes: 'The sample is small; use the league baseline as context.',
}

const mockGetTeams = vi.mocked(getTeams)
const mockGetSeries = vi.mocked(getSeries)
const mockGetMapMetadata = vi.mocked(getMapMetadata)
const mockPostStressTest = vi.mocked(postStressTest)

describe('Plan Stress-Test page', () => {
  beforeEach(() => {
    mockGetTeams.mockResolvedValue(teams)
    mockGetSeries.mockResolvedValue(series)
    mockGetMapMetadata.mockResolvedValue(mapMetadata)
    mockPostStressTest.mockResolvedValue(response)
  })

  it('builds a documented request, draws display-only markers, and renders sample results', async () => {
    const user = userEvent.setup()
    render(<StressTestPage />)

    expect(await screen.findByText('PLAN STRESS-TEST')).toBeInTheDocument()
    const opponentSelect = screen.getByRole('combobox', { name: 'Opponent' })
    const mapSelect = screen.getByRole('combobox', { name: 'Map' })
    const sideSelect = screen.getByRole('combobox', { name: 'Plan side' })
    const siteSelect = screen.getByRole('combobox', { name: 'Target site' })
    await waitFor(() => expect(mockGetMapMetadata).toHaveBeenCalledWith('Lotus', expect.any(AbortSignal)))
    await waitFor(() =>
      expect(siteSelect).toBeEnabled(),
    )
    expect(opponentSelect).toHaveValue('team-nrg')
    expect(mapSelect).toHaveValue('Lotus')
    expect(sideSelect).toHaveValue('attack')
    expect(siteSelect).toHaveValue('B')
    expect(screen.getByRole('button', { name: 'Run stress-test' })).toBeEnabled()
    await user.selectOptions(screen.getByRole('combobox', { name: 'History cutoff series' }), '2843069')
    await user.type(screen.getByRole('spinbutton', { name: 'Plant window start (seconds)' }), '40')
    await user.type(screen.getByRole('spinbutton', { name: 'Plant window end (seconds)' }), '65')
    await user.click(screen.getByRole('button', { name: 'Draw route' }))
    fireEvent.click(screen.getByTestId('map-stage'))

    await user.click(screen.getByRole('button', { name: 'Run stress-test' }))

    await screen.findByText('Plan readout')
    expect(screen.getByText('Not enough opponent rounds')).toBeInTheDocument()
    expect(screen.getByText('Use league baseline')).toBeInTheDocument()
    expect(screen.getByText('The sample is small; use the league baseline as context.')).toBeInTheDocument()

    fireEvent.click(screen.getByTestId('map-stage'))
    expect(screen.getByText('Plan readout')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Utility marker' }))
    fireEvent.click(screen.getByTestId('map-stage'))
    expect(screen.getByText('Plan readout')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Clear' }))
    expect(screen.getByText('Plan readout')).toBeInTheDocument()

    expect(mockPostStressTest).toHaveBeenCalledWith(
      expect.objectContaining({
        map_name: 'Lotus',
        team: 'team-c9',
        opponent: 'team-nrg',
        planned_side: 'attack',
        site: 'B',
        plant_time_window: [40, 65],
        selected_series_id: '2843069',
        markers: [
          { kind: 'route', x: 160, y: 200, label: 'R1' },
        ],
      }),
    )
  })

  it('falls back to available opponent, map, and site options when demo options are missing', async () => {
    mockGetTeams.mockResolvedValue([teams[0], teams[2]])
    mockGetSeries.mockResolvedValue([
      { ...series[0], maps: ['Ascent'] },
    ])
    mockGetMapMetadata.mockResolvedValue({
      ...mapMetadata,
      map_name: 'Ascent',
      site_regions: [mapMetadata.site_regions[0]],
      image_url: '/maps/Ascent/image',
    })
    render(<StressTestPage />)

    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: 'Target site' })).toBeEnabled(),
    )
    expect(screen.getByRole('combobox', { name: 'Opponent' })).toHaveValue('team-sen')
    expect(screen.getByRole('combobox', { name: 'Map' })).toHaveValue('Ascent')
    expect(screen.getByRole('combobox', { name: 'Plan side' })).toHaveValue('attack')
    expect(screen.getByRole('combobox', { name: 'Target site' })).toHaveValue('A')
  })

  it('rejects incomplete or inverted plant windows before submitting', async () => {
    const user = userEvent.setup()
    render(<StressTestPage />)

    await screen.findByRole('combobox', { name: 'Target site' })
    await user.type(screen.getByRole('spinbutton', { name: 'Plant window start (seconds)' }), '70')
    await user.type(screen.getByRole('spinbutton', { name: 'Plant window end (seconds)' }), '40')
    await user.click(screen.getByRole('button', { name: 'Run stress-test' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Plant-window bounds must be finite and ordered.',
    )
    expect(mockPostStressTest).not.toHaveBeenCalled()
  })
})
import { useEffect, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { ApiErrorBanner } from '../components/ApiErrorBanner'
import { LoadingState } from '../components/LoadingState'
import { NotesPanel } from '../components/NotesPanel'
import {
  getApiErrorMessage,
  getBreakdown,
  getSeries,
  getTeams,
  type BreakdownResponse,
  type SeriesSummary,
  type TeamSummary,
} from '../lib/api'

function describeSeries(series: SeriesSummary): string {
  return [
    series.date,
    series.opponent ? `vs ${series.opponent}` : null,
    series.maps.length ? series.maps.join(', ') : null,
    `#${series.series_id}`,
  ]
    .filter(Boolean)
    .join(' · ')
}

function StatCard({
  label,
  value,
  detail,
}: {
  label: string
  value: string
  detail: string
}) {
  return (
    <article className="stat-card">
      <span className="stat-label">{label}</span>
      <strong className="stat-value">{value}</strong>
      <span className="stat-detail">{detail}</span>
    </article>
  )
}

interface SeriesResult {
  teamId: string
  retry: number
  items: SeriesSummary[]
}

interface BreakdownResult {
  teamId: string
  seriesId: string
  retry: number
  value: BreakdownResponse
}

export function BreakdownPage() {
  const [teams, setTeams] = useState<TeamSummary[]>([])
  const [seriesResult, setSeriesResult] = useState<SeriesResult | null>(null)
  const [teamId, setTeamId] = useState('')
  const [seriesId, setSeriesId] = useState('')
  const [breakdownResult, setBreakdownResult] =
    useState<BreakdownResult | null>(null)
  const [loadingTeams, setLoadingTeams] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [retry, setRetry] = useState(0)

  const selectedTeam = teams.find((team) => team.team_id === teamId)
  const series =
    seriesResult?.teamId === teamId && seriesResult.retry === retry
      ? seriesResult.items
      : []
  const breakdown =
    breakdownResult?.teamId === teamId &&
    breakdownResult.seriesId === seriesId &&
    breakdownResult.retry === retry
      ? breakdownResult.value
      : null
  const loadingSeries =
    Boolean(teamId) &&
    (seriesResult?.teamId !== teamId || seriesResult.retry !== retry) &&
    !error
  const loadingBreakdown =
    Boolean(teamId && seriesId) &&
    (breakdownResult?.teamId !== teamId ||
      breakdownResult.seriesId !== seriesId ||
      breakdownResult.retry !== retry) &&
    !error

  useEffect(() => {
    const controller = new AbortController()
    getTeams(controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return
        setTeams(response)
        setTeamId((current) => {
          if (response.some((team) => team.team_id === current)) return current
          return (
            response.find((team) => team.name.toLowerCase() === 'cloud9')
              ?.team_id ??
            response[0]?.team_id ??
            ''
          )
        })
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) setError(getApiErrorMessage(cause))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingTeams(false)
      })
    return () => controller.abort()
  }, [retry])

  useEffect(() => {
    if (!teamId) return

    const controller = new AbortController()
    getSeries(teamId, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return
        setSeriesResult({ teamId, retry, items: response })
        setSeriesId((current) => {
          if (response.some((item) => item.series_id === current)) return current
          return (
            response.find((item) => item.series_id === '2843069')?.series_id ??
            response[0]?.series_id ??
            ''
          )
        })
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) setError(getApiErrorMessage(cause))
      })
    return () => controller.abort()
  }, [teamId, retry])

  useEffect(() => {
    if (!teamId || !seriesId) return

    const controller = new AbortController()
    getBreakdown(seriesId, teamId, controller.signal)
      .then((response) => {
        if (!controller.signal.aborted) {
          setBreakdownResult({ teamId, seriesId, retry, value: response })
        }
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) setError(getApiErrorMessage(cause))
      })
    return () => controller.abort()
  }, [teamId, seriesId, retry])

  const onRetry = () => {
    setError(null)
    setLoadingTeams(true)
    setRetry((current) => current + 1)
  }
  const loadingOptions = loadingTeams || loadingSeries

  return (
    <div className="page-stack">
      <section className="page-heading">
        <div>
          <span className="eyebrow">PHASE 03 / SERIES BREAKDOWN</span>
          <h1>Read the rounds behind the result.</h1>
          <p>Separate the scoreboard from the win probability that shaped it.</p>
        </div>
        <div className="heading-mark" aria-hidden="true">
          01 <span>/</span> 03
        </div>
      </section>

      <section className="panel selector-panel" aria-label="Series selection">
        <label className="field">
          <span>TEAM</span>
          <select
            aria-label="Team"
            disabled={loadingTeams || teams.length === 0}
            onChange={(event) => {
              setError(null)
              setSeriesId('')
              setTeamId(event.target.value)
            }}
            value={teamId}
          >
            {teams.length === 0 && <option value="">No teams available</option>}
            {teams.map((team) => (
              <option key={team.team_id} value={team.team_id}>
                {team.name}
              </option>
            ))}
          </select>
        </label>
        <label className="field series-field">
          <span>SERIES</span>
          <select
            aria-label="Series"
            disabled={loadingOptions || series.length === 0}
            onChange={(event) => {
              setError(null)
              setSeriesId(event.target.value)
            }}
            value={seriesId}
          >
            {series.length === 0 && (
              <option value="">
                {loadingSeries ? 'Loading series…' : 'No series available'}
              </option>
            )}
            {series.map((item) => (
              <option key={item.series_id} value={item.series_id}>
                {describeSeries(item)}
              </option>
            ))}
          </select>
        </label>
        <div className="selection-meta">
          <span className="status-dot" />
          <span>{selectedTeam?.name ?? 'Select a team'}</span>
        </div>
      </section>

      {error && <ApiErrorBanner message={error} onRetry={onRetry} />}
      {loadingOptions && <LoadingState label="Loading teams and series" />}
      {loadingBreakdown && <LoadingState label="Building round breakdown" />}

      {!loadingOptions && !loadingBreakdown && !error && !breakdown && (
        <div className="empty-state">
          <div className="empty-mark">—</div>
          <h2>No series to analyze</h2>
          <p>Select a team with processed series data to begin scouting.</p>
        </div>
      )}

      {breakdown && (
        <>
          <section className="stats-grid" aria-label="Series summary statistics">
            <StatCard
              label="ACTUAL ROUNDS"
              value={breakdown.actual_rounds.toLocaleString()}
              detail="won in this series"
            />
            <StatCard
              label="EXPECTED ROUNDS"
              value={breakdown.expected_rounds.toFixed(1)}
              detail="out-of-fold win chance"
            />
            <StatCard
              label="FIRST-KILL RATE"
              value={`${(breakdown.first_kill_rate * 100).toFixed(1)}%`}
              detail="when your team secured first blood"
            />
            <StatCard
              label="LEAGUE PERCENTILE"
              value={`${breakdown.first_kill_rate_percentile.toFixed(1)}`}
              detail={`of ${breakdown.league_team_series_count.toLocaleString()} team-series`}
            />
          </section>

          <section className="panel chart-panel" aria-labelledby="map-results-title">
            <div className="panel-heading">
              <div>
                <span className="eyebrow">ROUND PERFORMANCE</span>
                <h2 id="map-results-title">Actual vs expected by map</h2>
              </div>
              <span className="chart-caption">Rounds won</span>
            </div>
            {breakdown.maps.length > 0 ? (
              <div className="chart-wrap" role="img" aria-label="Actual and expected rounds won by map">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={breakdown.maps}
                    margin={{ top: 12, right: 12, left: -16, bottom: 0 }}
                    barGap={8}
                  >
                    <CartesianGrid stroke="#242b37" vertical={false} />
                    <XAxis
                      dataKey="map"
                      axisLine={false}
                      tickLine={false}
                      tick={{ fill: '#9aa5b5', fontSize: 12 }}
                      dy={8}
                    />
                    <YAxis
                      allowDecimals={false}
                      axisLine={false}
                      tickLine={false}
                      tick={{ fill: '#778294', fontSize: 11 }}
                    />
                    <Tooltip
                      contentStyle={{
                        background: '#111821',
                        border: '1px solid #293546',
                        borderRadius: 8,
                        color: '#edf2f7',
                      }}
                    />
                    <Legend verticalAlign="top" align="right" height={32} />
                    <Bar
                      dataKey="actual_rounds"
                      name="Actual"
                      fill="#40d9b2"
                      radius={[4, 4, 0, 0]}
                      maxBarSize={38}
                    />
                    <Bar
                      dataKey="expected_rounds"
                      name="Expected"
                      fill="#e6b45c"
                      radius={[4, 4, 0, 0]}
                      maxBarSize={38}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <p className="empty-inline">No map-level round values are available.</p>
            )}
          </section>

          <section className="panel table-panel" aria-labelledby="costliest-title">
            <div className="panel-heading">
              <div>
                <span className="eyebrow">SWING MOMENTS</span>
                <h2 id="costliest-title">Costliest rounds</h2>
              </div>
              <span className="table-count">
                {breakdown.costliest_rounds.length} rounds
              </span>
            </div>
            {breakdown.costliest_rounds.length > 0 ? (
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>MAP / ROUND</th>
                      <th>OUTCOME</th>
                      <th>SWING AGAINST</th>
                      <th>CHANGE AT</th>
                      <th>OBSERVATIONS</th>
                    </tr>
                  </thead>
                  <tbody>
                    {breakdown.costliest_rounds.map((round) => (
                      <tr key={`${round.game_id}-${round.round_number}`}>
                        <td>
                          <strong>{round.map}</strong>
                          <span className="table-subtext">Round {round.round_number}</span>
                        </td>
                        <td>
                          <span
                            className={`outcome-pill ${round.actual_win ? 'outcome-win' : 'outcome-loss'}`}
                          >
                            {round.actual_win ? 'Won' : 'Lost'}
                          </span>
                        </td>
                        <td className="swing-value">
                          {(round.swing_against * 100).toFixed(1)} pts
                        </td>
                        <td>
                          {round.swing_time_s === null
                            ? '—'
                            : `${round.swing_time_s.toFixed(1)}s`}
                        </td>
                        <td>{round.in_round_observations}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="empty-inline">No observed in-round swings for this series.</p>
            )}
          </section>

          <NotesPanel notes={breakdown.notes} />
        </>
      )}
    </div>
  )
}
import { useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { ChevronDown, ClipboardCheck } from 'lucide-react'
import { ApiErrorBanner } from '../components/ApiErrorBanner'
import { LoadingState } from '../components/LoadingState'
import { NotesPanel } from '../components/NotesPanel'
import { Button } from '../components/ui/Button'
import {
  getApiErrorMessage,
  getMapMetadata,
  getSeries,
  getTeams,
  postAdherence,
  type AdherenceRequest,
  type AdherenceResponse,
  type AdherenceRule,
  type MapMetadata,
  type RuleRoundResult,
  type SeriesSummary,
  type TeamSummary,
} from '../lib/api'

interface SiteData {
  seriesId: string
  retry: number
  maps: MapMetadata[]
}

interface ScoreResult {
  teamId: string
  seriesId: string
  retry: number
  value: AdherenceResponse
}

const EMPTY_MAP_METADATA: MapMetadata[] = []

function displayRate(rate: number | null): string {
  return rate === null ? '—' : `${(rate * 100).toFixed(1)}%`
}

function roundLabel(series: SeriesSummary): string {
  return [
    series.date,
    series.opponent ?? series.teams.map((team) => team.name).join(' vs '),
    `#${series.series_id}`,
  ]
    .filter(Boolean)
    .join(' · ')
}

const RULE_DESCRIPTIONS: Record<string, string> = {
  target_site_plant_window:
    'Execute a plant at the selected site within the planned timing window.',
  plant_before_outcome: 'Get the spike down before the round is decided.',
  opening_duel_control: 'Secure the first elimination of the round.',
  early_survival: 'Limit deaths during the early-round survival window.',
  trade_discipline: 'Trade a teammate’s death within the configured time window.',
  post_plant_conversion: 'Win rounds after a qualifying plant.',
  plant_time_man_advantage:
    'Convert an attacker numbers advantage at plant time into a round win.',
}

function preferredMapName(maps: string[]): string {
  return maps.find((map) => map.toLowerCase() === 'lotus') ?? maps[0] ?? ''
}

function formatEvidenceValue(value: unknown): string | null {
  if (typeof value === 'string') return value.trim() || null
  if (typeof value === 'number') return Number.isFinite(value) ? String(value) : null
  if (typeof value === 'boolean') return String(value)
  if (Array.isArray(value)) {
    const values = value
      .map(formatEvidenceValue)
      .filter((item): item is string => item !== null)
    return values.length ? values.join(', ') : null
  }
  if (value && typeof value === 'object') {
    const values = Object.entries(value)
      .map(([key, item]) => {
        const formatted = formatEvidenceValue(item)
        return formatted ? `${key.replaceAll('_', ' ')}: ${formatted}` : null
      })
      .filter((item): item is string => item !== null)
    return values.length ? values.join('; ') : null
  }
  return null
}

function formatDeaths(value: unknown): string | null {
  if (!Array.isArray(value)) return null

  const formatted = value
    .map((death: unknown) => {
      if (!death || typeof death !== 'object' || Array.isArray(death)) return null

      const record = death as Record<string, unknown>
      const name = [record.player_name, record.name].find(
        (candidate): candidate is string =>
          typeof candidate === 'string' && candidate.trim().length > 0,
      )
      const playerId = record.player_id ?? record.victim_id
      const player = name?.trim() ?? (playerId != null ? `Player ${String(playerId)}` : null)
      const deathTime =
        typeof record.death_time_s === 'number' && Number.isFinite(record.death_time_s)
          ? `${record.death_time_s.toFixed(1)}s`
          : null
      const tradeStatus =
        typeof record.traded === 'boolean'
          ? record.traded
            ? 'Traded'
            : 'Untraded'
          : null

      const details = [player, deathTime, tradeStatus].filter(
        (detail): detail is string => detail !== null,
      )
      return details.length ? details.join(' · ') : null
    })
    .filter((entry): entry is string => entry !== null)

  return formatted.length ? formatted.join('; ') : null
}

function formatEvidenceEntry(key: string, value: unknown): string | null {
  return key === 'deaths' ? formatDeaths(value) : formatEvidenceValue(value)
}

function evidenceLabel(key: string): string {
  return key
    .split('_')
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')
}

function roundEvidenceEntries(
  round: RuleRoundResult,
): { label: string; value: string }[] {
  const context = [
    { label: 'Map', value: formatEvidenceValue(round.map) },
    { label: 'Round number', value: formatEvidenceValue(round.round_number) },
    { label: 'Status', value: round.status.replaceAll('_', ' ') },
    { label: 'Reason', value: formatEvidenceValue(round.reason) },
  ]
  const evidence = Object.entries(round.evidence).map(([key, value]) => ({
    label: evidenceLabel(key),
    value: formatEvidenceEntry(key, value),
  }))
  return [...context, ...evidence].filter(
    (entry): entry is { label: string; value: string } => entry.value !== null,
  )
}

function hasEvidenceValues(round: RuleRoundResult): boolean {
  return Object.entries(round.evidence).some(
    ([key, value]) => formatEvidenceEntry(key, value) !== null,
  )
}

function ConditionalRate({
  label,
  value,
}: {
  label: string
  value: AdherenceRule['win_rate_when_met']
}) {
  return (
    <div className="conditional-rate">
      <span>{label}</span>
      <strong>{displayRate(value.rate)}</strong>
      <small>
        {value.wins}/{value.denominator} wins
      </small>
    </div>
  )
}

function StatusCount({
  status,
  count,
}: {
  status: 'met' | 'missed' | 'not_applicable'
  count: number
}) {
  const label = status === 'not_applicable' ? 'Not applicable' : status
  return (
    <span className={`rule-status-count rule-status-${status}`}>
      <i /> {label} <strong>{count}</strong>
    </span>
  )
}

function RuleCard({ rule }: { rule: AdherenceRule }) {
  return (
    <article className="panel rule-card">
      <header className="rule-heading">
        <div>
          <span className="eyebrow">{rule.rule_id.replaceAll('_', ' ')}</span>
          <h2>{rule.label}</h2>
          <p>
            {RULE_DESCRIPTIONS[rule.rule_id] ??
              'Evaluates whether the team followed this tactical rule.'}
          </p>
        </div>
        <div className="rule-adherence">
          <span>ADHERENCE</span>
          <strong>{displayRate(rule.adherence_rate)}</strong>
        </div>
      </header>

      <div className="rule-denominators" aria-label={`${rule.label} status counts`}>
        <div className="applicable-count">
          <strong>{rule.applicable_n}</strong>
          <span>applicable rounds</span>
        </div>
        <StatusCount status="met" count={rule.met_count} />
        <StatusCount status="missed" count={rule.missed_count} />
        <StatusCount
          status="not_applicable"
          count={rule.not_applicable_count}
        />
      </div>

      <div className="conditional-rates">
        <ConditionalRate label="WIN RATE · MET" value={rule.win_rate_when_met} />
        <ConditionalRate label="WIN RATE · MISSED" value={rule.win_rate_when_missed} />
      </div>

      <details className="round-drilldown">
        <summary>
          <span>Round-by-round evidence</span>
          <span>{rule.round_results.length} rounds</span>
          <ChevronDown size={16} aria-hidden="true" />
        </summary>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>MAP / ROUND</th>
                <th>RESULT</th>
                <th>STATUS</th>
                <th>WHY</th>
                <th>EVIDENCE</th>
              </tr>
            </thead>
            <tbody>
              {rule.round_results.map((round) => {
                const evidenceEntries = roundEvidenceEntries(round)
                return (
                  <tr key={`${round.game_id}-${round.session}-${round.round_number}`}>
                    <td>
                      <strong>{round.map ?? 'Unknown map'}</strong>
                      <span className="table-subtext">
                        Round {round.round_number} · {round.series_id}
                      </span>
                    </td>
                    <td>
                      <span className={round.team_won ? 'round-win' : 'round-loss'}>
                        {round.team_won ? 'Win' : 'Loss'}
                      </span>
                    </td>
                    <td>
                      <span className={`status-pill status-pill-${round.status}`}>
                        {round.status === 'not_applicable'
                          ? 'Not applicable'
                          : round.status}
                      </span>
                    </td>
                    <td className="round-reason">{round.reason}</td>
                    <td>
                      {hasEvidenceValues(round) ? (
                        <details className="evidence-details">
                          <summary>View</summary>
                          <div
                            className="evidence-chips"
                            role="list"
                            aria-label="Round evidence details"
                          >
                            {evidenceEntries.map((entry, index) => (
                              <span
                                className="evidence-chip"
                                role="listitem"
                                key={`${entry.label}-${index}`}
                              >
                                <strong>{entry.label}</strong>
                                <span>{entry.value}</span>
                              </span>
                            ))}
                          </div>
                        </details>
                      ) : (
                        <span className="evidence-empty">—</span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </details>
    </article>
  )
}

export function AdherencePage() {
  const [teams, setTeams] = useState<TeamSummary[]>([])
  const [allSeries, setAllSeries] = useState<SeriesSummary[]>([])
  const [teamId, setTeamId] = useState('')
  const [seriesId, setSeriesId] = useState('')
  const [mapScope, setMapScope] = useState('')
  const [targetSite, setTargetSite] = useState('')
  const [windowStart, setWindowStart] = useState('40')
  const [windowEnd, setWindowEnd] = useState('65')
  const [maxEarlyDeaths, setMaxEarlyDeaths] = useState('1')
  const [survivalWindow, setSurvivalWindow] = useState('20')
  const [tradeWindow, setTradeWindow] = useState('3')
  const [siteData, setSiteData] = useState<SiteData | null>(null)
  const [scoreResult, setScoreResult] = useState<ScoreResult | null>(null)
  const [lastRequest, setLastRequest] = useState<AdherenceRequest | null>(null)
  const [loadingOptions, setLoadingOptions] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [retry, setRetry] = useState(0)

  const teamSeries = useMemo(
    () =>
      allSeries.filter((series) =>
        series.teams.some((participant) => participant.team_id === teamId),
      ),
    [allSeries, teamId],
  )
  const selectedSeries = teamSeries.find((series) => series.series_id === seriesId)
  const mapsKey = selectedSeries?.maps.join('\u0000') ?? ''
  const mapRecords =
    siteData?.seriesId === seriesId && siteData.retry === retry
      ? siteData.maps
      : EMPTY_MAP_METADATA
  const loadingSites = Boolean(selectedSeries && mapsKey) && !mapRecords.length && !loadError
  const siteOptions = useMemo(() => {
    const activeMapRecords = mapScope
      ? mapRecords.filter(
          (map) => map.map_name.toLowerCase() === mapScope.toLowerCase(),
        )
      : mapRecords
    return Array.from(
      new Set(activeMapRecords.flatMap((map) => map.site_regions.map((region) => region.site))),
    ).sort((left, right) => left.localeCompare(right))
  }, [mapRecords, mapScope])
  const selectedSite = siteOptions.includes(targetSite)
    ? targetSite
    : siteOptions.find((site) => site.toUpperCase() === 'B') ?? siteOptions[0] ?? ''
  const scorecard =
    scoreResult?.teamId === teamId &&
    scoreResult.seriesId === seriesId &&
    scoreResult.retry === retry
      ? scoreResult.value
      : null
  const selectedTeamName = teams.find((team) => team.team_id === teamId)?.name

  useEffect(() => {
    const controller = new AbortController()
    Promise.all([getTeams(controller.signal), getSeries(undefined, controller.signal)])
      .then(([teamRecords, seriesRecords]) => {
        if (controller.signal.aborted) return
        setTeams(teamRecords)
        setAllSeries(seriesRecords)
        const defaultTeam =
          teamRecords.find((team) => team.name.toLowerCase() === 'cloud9') ??
          teamRecords[0]
        const defaultSeriesList = seriesRecords.filter((series) =>
          series.teams.some((team) => team.team_id === defaultTeam?.team_id),
        )
        const defaultSeries =
          defaultSeriesList.find((series) => series.series_id === '2843069') ??
          defaultSeriesList[0]
        setTeamId(defaultTeam?.team_id ?? '')
        setSeriesId(defaultSeries?.series_id ?? '')
        setMapScope(preferredMapName(defaultSeries?.maps ?? []))
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) setLoadError(getApiErrorMessage(cause))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingOptions(false)
      })
    return () => controller.abort()
  }, [retry])

  useEffect(() => {
    if (!seriesId || !mapsKey) return
    const controller = new AbortController()
    const mapNames = mapsKey.split('\u0000')
    Promise.all(mapNames.map((name) => getMapMetadata(name, controller.signal)))
      .then((maps) => {
        if (!controller.signal.aborted) setSiteData({ seriesId, retry, maps })
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) setLoadError(getApiErrorMessage(cause))
      })
    return () => controller.abort()
  }, [seriesId, mapsKey, retry])

  const runScorecard = async (request: AdherenceRequest) => {
    setLastRequest(request)
    setSubmitError(null)
    setFormError(null)
    setScoreResult(null)
    setSubmitting(true)
    try {
      const value = await postAdherence(request)
      setScoreResult({
        teamId,
        seriesId,
        retry,
        value,
      })
    } catch (cause) {
      setSubmitError(getApiErrorMessage(cause))
    } finally {
      setSubmitting(false)
    }
  }

  const createRequest = (): AdherenceRequest | null => {
    const lower = Number(windowStart)
    const upper = Number(windowEnd)
    const maxDeaths = Number(maxEarlyDeaths)
    const survival = Number(survivalWindow)
    const trade = Number(tradeWindow)
    if (
      ![lower, upper, maxDeaths, survival, trade].every(Number.isFinite) ||
      lower > upper ||
      !Number.isInteger(maxDeaths) ||
      maxDeaths < 0 ||
      survival < 0 ||
      trade < 0
    ) {
      setFormError('Use finite, ordered plan windows and non-negative rule limits.')
      return null
    }
    if (!teamId || !seriesId || !selectedSite) {
      setFormError('Choose a team, series, and target site before scoring.')
      return null
    }
    return {
      team: teamId,
      series_id: seriesId,
      map_name: mapScope || undefined,
      plan: {
        target_site: selectedSite,
        plant_time_window: [lower, upper],
        max_early_deaths: maxDeaths,
        early_survival_window_s: survival,
        trade_window_s: trade,
      },
    }
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const request = createRequest()
    if (request) void runScorecard(request)
  }

  const retryLoad = () => {
    setLoadError(null)
    setLoadingOptions(true)
    setRetry((current) => current + 1)
  }

  const clearResultsForEdit = () => {
    setLoadError(null)
    setSubmitError(null)
    setFormError(null)
    setScoreResult(null)
  }

  const validForm = Boolean(teamId && seriesId && selectedSite)

  return (
    <div className="page-stack adherence-page">
      <section className="page-heading">
        <div>
          <span className="eyebrow">ADHERENCE SCORECARD</span>
          <h1>Did the team run the plan?</h1>
          <p>Score the observable rules, keep the unknowns visible, and inspect each round.</p>
        </div>
        <div className="heading-mark" aria-hidden="true">
          03 <span>/</span> 03
        </div>
      </section>

      {loadError && <ApiErrorBanner message={loadError} onRetry={retryLoad} />}
      {loadingOptions && <LoadingState label="Loading teams and series" />}
      {!loadingOptions && (
        <>
          <section className="panel adherence-plan-panel" aria-labelledby="adherence-plan-title">
            <div className="panel-heading">
              <div>
                <span className="eyebrow">PLAN AND SERIES</span>
                <h2 id="adherence-plan-title">Set the reference plan</h2>
              </div>
              <ClipboardCheck size={18} aria-hidden="true" />
            </div>

            <form className="adherence-form" onSubmit={handleSubmit}>
              <div className="form-grid form-grid-three">
                <label className="field">
                  <span>TEAM</span>
                  <select
                    aria-label="Team"
                    value={teamId}
                    onChange={(event) => {
                      const nextTeamId = event.target.value
                      const options = allSeries.filter((series) =>
                        series.teams.some((team) => team.team_id === nextTeamId),
                      )
                      setTeamId(nextTeamId)
                      const nextSeries =
                        options.find((series) => series.series_id === '2843069') ??
                        options[0]
                      setSeriesId(nextSeries?.series_id ?? '')
                      setMapScope(preferredMapName(nextSeries?.maps ?? []))
                      setTargetSite('')
                      clearResultsForEdit()
                    }}
                  >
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
                    value={seriesId}
                    onChange={(event) => {
                      const nextSeries = teamSeries.find(
                        (series) => series.series_id === event.target.value,
                      )
                      setSeriesId(event.target.value)
                      setMapScope(preferredMapName(nextSeries?.maps ?? []))
                      setTargetSite('')
                      clearResultsForEdit()
                    }}
                  >
                    {teamSeries.map((series) => (
                      <option key={series.series_id} value={series.series_id}>
                        {roundLabel(series)}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>MAP SCOPE</span>
                  <select
                    aria-label="Map scope"
                    value={mapScope}
                    onChange={(event) => {
                      setMapScope(event.target.value)
                      setTargetSite('')
                      clearResultsForEdit()
                    }}
                  >
                    <option value="">All maps in series</option>
                    {(selectedSeries?.maps ?? []).map((map) => (
                      <option key={map} value={map}>
                        {map}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>TARGET SITE</span>
                  <select
                    aria-label="Target site"
                    disabled={siteOptions.length === 0}
                    value={selectedSite}
                    onChange={(event) => {
                      setTargetSite(event.target.value)
                      clearResultsForEdit()
                    }}
                  >
                    {siteOptions.map((site) => (
                      <option key={site} value={site}>
                        Site {site}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              {loadingSites && <LoadingState label="Loading cached map sites" />}
              <div className="adherence-thresholds">
                <label className="field">
                  <span>PLANT WINDOW START (S)</span>
                  <input
                    aria-label="Plant window start (seconds)"
                    min="0"
                    step="any"
                    type="number"
                    value={windowStart}
                    onChange={(event) => {
                      setWindowStart(event.target.value)
                      clearResultsForEdit()
                    }}
                  />
                </label>
                <label className="field">
                  <span>PLANT WINDOW END (S)</span>
                  <input
                    aria-label="Plant window end (seconds)"
                    min="0"
                    step="any"
                    type="number"
                    value={windowEnd}
                    onChange={(event) => {
                      setWindowEnd(event.target.value)
                      clearResultsForEdit()
                    }}
                  />
                </label>
                <label className="field">
                  <span>MAX EARLY DEATHS</span>
                  <input
                    aria-label="Maximum early deaths"
                    min="0"
                    step="1"
                    type="number"
                    value={maxEarlyDeaths}
                    onChange={(event) => {
                      setMaxEarlyDeaths(event.target.value)
                      clearResultsForEdit()
                    }}
                  />
                </label>
                <label className="field">
                  <span>EARLY SURVIVAL WINDOW (S)</span>
                  <input
                    aria-label="Early survival window (seconds)"
                    min="0"
                    step="any"
                    type="number"
                    value={survivalWindow}
                    onChange={(event) => {
                      setSurvivalWindow(event.target.value)
                      clearResultsForEdit()
                    }}
                  />
                </label>
                <label className="field">
                  <span>TRADE WINDOW (S)</span>
                  <input
                    aria-label="Trade window (seconds)"
                    min="0"
                    step="any"
                    type="number"
                    value={tradeWindow}
                    onChange={(event) => {
                      setTradeWindow(event.target.value)
                      clearResultsForEdit()
                    }}
                  />
                </label>
              </div>

              {formError && <p className="form-error" role="alert">{formError}</p>}
              <Button
                className="scorecard-submit"
                disabled={!validForm || loadingSites || submitting}
                size="default"
                type="submit"
                variant="primary"
              >
                {submitting ? 'Scoring rounds…' : 'Score adherence'}
              </Button>
            </form>
          </section>

          {submitError && (
            <ApiErrorBanner
              message={submitError}
              onRetry={() => {
                if (lastRequest) void runScorecard(lastRequest)
              }}
            />
          )}
          {submitting && <LoadingState label="Scoring applicable round evidence" />}
          {scorecard && (
            <section className="scorecard-results" aria-labelledby="scorecard-results-title">
              <div className="scorecard-summary">
                <div>
                  <span className="eyebrow">COMPUTED SCORECARD</span>
                  <h2 id="scorecard-results-title">
                    {selectedTeamName ?? scorecard.team} · adherence results
                  </h2>
                </div>
                <div className="rounds-scored">
                  <strong>{scorecard.rounds_scored}</strong>
                  <span>rounds scored</span>
                </div>
              </div>
              <div className="scope-line">
                <span>Series {scorecard.scope.series_id ?? 'all available'}</span>
                <span>Map {scorecard.scope.map_name ?? 'all maps'}</span>
                <span>{scorecard.team_ids.length} resolved team ID(s)</span>
              </div>
              <div className="rule-list">
                {scorecard.rules.map((rule) => (
                  <RuleCard key={rule.rule_id} rule={rule} />
                ))}
              </div>
              <NotesPanel notes={scorecard.notes} />
            </section>
          )}
          {!scorecard && !submitting && !submitError && (
            <section className="panel result-empty">
              <span className="result-empty-mark">✓</span>
              <span className="eyebrow">ROUND-BY-ROUND ACCOUNTABILITY</span>
              <h2>Score the plan against observed rounds.</h2>
              <p>Met, missed, and not-applicable evidence stays separate; zero denominators remain visible.</p>
            </section>
          )}
        </>
      )}
    </div>
  )
}
import { useEffect, useMemo, useRef, useState } from 'react'
import type { ComponentProps, FormEvent } from 'react'
import { Crosshair, Flame, Route, Trash2 } from 'lucide-react'
import { Circle, Group, Image as KonvaImage, Layer, Line, Stage, Text } from 'react-konva'
import useImage from 'use-image'
import { ApiErrorBanner } from '../components/ApiErrorBanner'
import { LoadingState } from '../components/LoadingState'
import { NotesPanel } from '../components/NotesPanel'
import {
  API_BASE_URL,
  getApiErrorMessage,
  getMapMetadata,
  getSeries,
  getTeams,
  postStressTest,
  type MapMetadata,
  type PlanMarker,
  type SeriesSummary,
  type StressTestRequest,
  type StressTestResponse,
  type TeamSummary,
} from '../lib/api'
import { Button } from '../components/ui/Button'

type MarkerTool = 'route' | 'utility' | null

interface MapResult {
  requestedName: string
  retry: number
  value: MapMetadata
}

function formatRate(rate: number | null): string {
  return rate === null ? '—' : `${(rate * 100).toFixed(1)}%`
}

function insideMap(x: number, y: number, map: MapMetadata): boolean {
  return (
    Number.isFinite(x) &&
    Number.isFinite(y) &&
    x >= 0 &&
    y >= 0 &&
    x <= map.width &&
    y <= map.height
  )
}

function mapImageUrl(map: MapMetadata): string {
  try {
    return new URL(map.image_url, API_BASE_URL).toString()
  } catch {
    return map.image_url
  }
}

function seriesOptionLabel(series: SeriesSummary): string {
  return [series.date, series.teams.map((team) => team.name).join(' vs '), `#${series.series_id}`]
    .filter(Boolean)
    .join(' · ')
}

function ResultMetric({
  label,
  value,
  detail,
}: {
  label: string
  value: string
  detail: string
}) {
  return (
    <article className="result-metric">
      <span className="stat-label">{label}</span>
      <strong>{value}</strong>
      <span>{detail}</span>
    </article>
  )
}

export function StressTestPage() {
  const [teams, setTeams] = useState<TeamSummary[]>([])
  const [allSeries, setAllSeries] = useState<SeriesSummary[]>([])
  const [teamId, setTeamId] = useState('')
  const [opponentId, setOpponentId] = useState('')
  const [mapName, setMapName] = useState('')
  const [site, setSite] = useState('')
  const [plannedSide, setPlannedSide] = useState<'attack' | 'defense'>('attack')
  const [startTime, setStartTime] = useState('')
  const [endTime, setEndTime] = useState('')
  const [selectedSeriesId, setSelectedSeriesId] = useState('')
  const [markers, setMarkers] = useState<PlanMarker[]>([])
  const [markerTool, setMarkerTool] = useState<MarkerTool>(null)
  const [showDensity, setShowDensity] = useState(false)
  const [mapResult, setMapResult] = useState<MapResult | null>(null)
  const [result, setResult] = useState<StressTestResponse | null>(null)
  const [lastRequest, setLastRequest] = useState<StressTestRequest | null>(null)
  const [loadingOptions, setLoadingOptions] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [retry, setRetry] = useState(0)
  const [frameWidth, setFrameWidth] = useState(640)
  const frameRef = useRef<HTMLDivElement>(null)

  const availableMaps = useMemo(
    () =>
      Array.from(new Set(allSeries.flatMap((series) => series.maps))).sort(
        (left, right) => left.localeCompare(right),
      ),
    [allSeries],
  )
  const mapMetadata =
    mapResult?.requestedName.toLowerCase() === mapName.toLowerCase() &&
    mapResult.retry === retry
      ? mapResult.value
      : null
  const loadingMap = Boolean(mapName) && !mapMetadata && !loadError
  const siteOptions = mapMetadata?.site_regions.map((region) => region.site) ?? []
  const selectedSite = siteOptions.includes(site)
    ? site
    : siteOptions.find((name) => name.toUpperCase() === 'B') ?? siteOptions[0] ?? ''
  const [mapImage, mapImageStatus] = useImage(
    mapMetadata ? mapImageUrl(mapMetadata) : '',
    'anonymous',
  )

  useEffect(() => {
    const controller = new AbortController()
    Promise.all([getTeams(controller.signal), getSeries(undefined, controller.signal)])
      .then(([teamRecords, seriesRecords]) => {
        if (controller.signal.aborted) return
        setTeams(teamRecords)
        setAllSeries(seriesRecords)
        const defaultTeam =
          teamRecords.find((item) => item.name.toLowerCase() === 'cloud9') ??
          teamRecords[0]
        const defaultOpponent =
          teamRecords.find(
            (item) =>
              item.team_id !== defaultTeam?.team_id &&
              item.name.toLowerCase() === 'nrg',
          ) ??
          teamRecords.find((item) => item.team_id !== defaultTeam?.team_id)
        const maps = Array.from(
          new Set(seriesRecords.flatMap((series) => series.maps)),
        )
        setTeamId(defaultTeam?.team_id ?? '')
        setOpponentId(defaultOpponent?.team_id ?? '')
        setMapName(
          maps.find((name) => name.toLowerCase() === 'lotus') ?? maps[0] ?? '',
        )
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
    if (!mapName) return
    const controller = new AbortController()
    getMapMetadata(mapName, controller.signal)
      .then((response) => {
        if (!controller.signal.aborted) {
          setMapResult({ requestedName: mapName, retry, value: response })
        }
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) setLoadError(getApiErrorMessage(cause))
      })
    return () => controller.abort()
  }, [mapName, retry])

  useEffect(() => {
    const element = frameRef.current
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver((entries) => {
      const nextWidth = entries[0]?.contentRect.width
      if (nextWidth && nextWidth > 0) setFrameWidth(nextWidth)
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  const mapScale = mapMetadata
    ? Math.min(1, frameWidth / mapMetadata.width)
    : 1
  const stageWidth = mapMetadata ? mapMetadata.width * mapScale : 0
  const stageHeight = mapMetadata ? mapMetadata.height * mapScale : 0
  const defenders = (result?.defender_positions ?? []).filter(
    (position) => mapMetadata && insideMap(position.minimap_x, position.minimap_y, mapMetadata),
  )
  const kills = (result?.kill_locations ?? []).filter(
    (location) => mapMetadata && insideMap(location.minimap_x, location.minimap_y, mapMetadata),
  )
  const routeMarkers = markers.filter((marker) => marker.kind === 'route')
  const validForm = Boolean(teamId && opponentId && mapName && selectedSite)

  const runStressTest = async (request: StressTestRequest) => {
    setLastRequest(request)
    setSubmitError(null)
    setFormError(null)
    setResult(null)
    setSubmitting(true)
    try {
      setResult(await postStressTest(request))
    } catch (cause) {
      setSubmitError(getApiErrorMessage(cause))
    } finally {
      setSubmitting(false)
    }
  }

  const makeRequest = (): StressTestRequest | null => {
    let plantTimeWindow: [number, number] | undefined
    if (startTime.trim() || endTime.trim()) {
      if (!startTime.trim() || !endTime.trim()) {
        setFormError('Enter both plant-window bounds, or leave both blank.')
        return null
      }
      const lower = Number(startTime)
      const upper = Number(endTime)
      if (!Number.isFinite(lower) || !Number.isFinite(upper) || lower > upper) {
        setFormError('Plant-window bounds must be finite and ordered.')
        return null
      }
      plantTimeWindow = [lower, upper]
    }
    if (!validForm) {
      setFormError('Choose a team, a different opponent, a map, and a site.')
      return null
    }
    return {
      map_name: mapName,
      team: teamId,
      opponent: opponentId,
      planned_side: plannedSide,
      site: selectedSite,
      plant_time_window: plantTimeWindow,
      markers,
      selected_series_id: selectedSeriesId || undefined,
    }
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const request = makeRequest()
    if (request) void runStressTest(request)
  }

  const retryLoad = () => {
    setLoadError(null)
    setLoadingOptions(true)
    setRetry((current) => current + 1)
  }

  const clearResultsForEdit = () => {
    setLoadError(null)
    setResult(null)
    setSubmitError(null)
    setFormError(null)
  }

  const addCanvasMarker = (
    event: Parameters<NonNullable<ComponentProps<typeof Stage>['onClick']>>[0],
  ) => {
    if (!markerTool || !mapMetadata) return
    const pointer = event.target.getStage()?.getPointerPosition()
    if (!pointer) return
    const nextIndex = markers.filter((marker) => marker.kind === markerTool).length + 1
    setMarkers((current) => [
      ...current,
      {
        kind: markerTool,
        x: pointer.x / mapScale,
        y: pointer.y / mapScale,
        label: markerTool === 'route' ? `R${nextIndex}` : `U${nextIndex}`,
      },
    ])
  }

  return (
    <div className="page-stack stress-page">
      <section className="page-heading">
        <div>
          <span className="eyebrow">PLAN STRESS-TEST</span>
          <h1>Pressure-test the next adjustment.</h1>
          <p>Compare a proposed execute with observed opponent rounds and positions.</p>
        </div>
        <div className="heading-mark" aria-hidden="true">
          02 <span>/</span> 03
        </div>
      </section>

      {loadError && <ApiErrorBanner message={loadError} onRetry={retryLoad} />}
      {loadingOptions && <LoadingState label="Loading teams and map options" />}

      {!loadingOptions && (
        <div className="stress-layout">
          <div className="stress-main-column">
            <section className="panel plan-panel" aria-labelledby="plan-controls-title">
              <div className="panel-heading">
                <div>
                  <span className="eyebrow">PLAN PARAMETERS</span>
                  <h2 id="plan-controls-title">Define the look</h2>
                </div>
                <span className="display-only-tag">HISTORICAL DATA</span>
              </div>

              <form className="plan-form" onSubmit={handleSubmit}>
                <div className="form-grid form-grid-two">
                  <label className="field">
                    <span>YOUR TEAM</span>
                    <select
                      aria-label="Team"
                      value={teamId}
                      onChange={(event) => {
                        const nextTeamId = event.target.value
                        setTeamId(nextTeamId)
                        if (nextTeamId === opponentId) {
                          setOpponentId(
                            teams.find((item) => item.team_id !== nextTeamId)
                              ?.team_id ?? '',
                          )
                        }
                        clearResultsForEdit()
                      }}
                    >
                      {teams.map((item) => (
                        <option key={item.team_id} value={item.team_id}>
                          {item.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>OPPONENT</span>
                    <select
                      aria-label="Opponent"
                      value={opponentId}
                      onChange={(event) => {
                        setOpponentId(event.target.value)
                        clearResultsForEdit()
                      }}
                    >
                      {teams
                        .filter((item) => item.team_id !== teamId)
                        .map((item) => (
                          <option key={item.team_id} value={item.team_id}>
                            {item.name}
                          </option>
                        ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>MAP</span>
                    <select
                      aria-label="Map"
                      value={mapName}
                      onChange={(event) => {
                        setMapName(event.target.value)
                        setSite('')
                        clearResultsForEdit()
                      }}
                    >
                      {availableMaps.map((name) => (
                        <option key={name} value={name}>
                          {name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>PLAN SIDE</span>
                    <select
                      aria-label="Plan side"
                      value={plannedSide}
                      onChange={(event) => {
                        setPlannedSide(event.target.value as 'attack' | 'defense')
                        clearResultsForEdit()
                      }}
                    >
                      <option value="attack">Attack</option>
                      <option value="defense">Defense</option>
                    </select>
                  </label>
                  <label className="field">
                    <span>TARGET SITE</span>
                    <select
                      aria-label="Target site"
                      disabled={siteOptions.length === 0}
                      value={selectedSite}
                      onChange={(event) => {
                        setSite(event.target.value)
                        clearResultsForEdit()
                      }}
                    >
                      {siteOptions.map((name) => (
                        <option key={name} value={name}>
                          Site {name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <div className="field cutoff-field">
                    <span>HISTORY CUTOFF</span>
                    <select
                      aria-label="History cutoff series"
                      value={selectedSeriesId}
                      onChange={(event) => {
                        setSelectedSeriesId(event.target.value)
                        clearResultsForEdit()
                      }}
                    >
                      <option value="">All eligible history</option>
                      {allSeries.map((series) => (
                        <option key={series.series_id} value={series.series_id}>
                          {seriesOptionLabel(series)}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="window-controls">
                  <div>
                    <span className="field-caption">PLANT-TIME WINDOW</span>
                    <p>Optional · inclusive seconds from round start</p>
                  </div>
                  <div className="window-inputs">
                    <label className="sr-only" htmlFor="plant-start">
                      Plant window start (seconds)
                    </label>
                    <input
                      id="plant-start"
                      aria-label="Plant window start (seconds)"
                      inputMode="decimal"
                      placeholder="From"
                      type="number"
                      value={startTime}
                      onChange={(event) => {
                        setStartTime(event.target.value)
                        clearResultsForEdit()
                      }}
                    />
                    <span aria-hidden="true">—</span>
                    <label className="sr-only" htmlFor="plant-end">
                      Plant window end (seconds)
                    </label>
                    <input
                      id="plant-end"
                      aria-label="Plant window end (seconds)"
                      inputMode="decimal"
                      placeholder="To"
                      type="number"
                      value={endTime}
                      onChange={(event) => {
                        setEndTime(event.target.value)
                        clearResultsForEdit()
                      }}
                    />
                  </div>
                </div>

                <div className="marker-toolbar" aria-label="Minimap drawing tools">
                  <span className="field-caption">OVERLAY TOOLS</span>
                  <div className="tool-buttons">
                    <Button
                      aria-pressed={markerTool === 'route'}
                      onClick={() => setMarkerTool((current) => current === 'route' ? null : 'route')}
                      size="sm"
                      type="button"
                      variant={markerTool === 'route' ? 'primary' : 'secondary'}
                    >
                      <Route size={15} aria-hidden="true" /> Draw route
                    </Button>
                    <Button
                      aria-pressed={markerTool === 'utility'}
                      onClick={() => setMarkerTool((current) => current === 'utility' ? null : 'utility')}
                      size="sm"
                      type="button"
                      variant={markerTool === 'utility' ? 'primary' : 'secondary'}
                    >
                      <Crosshair size={15} aria-hidden="true" /> Utility marker
                    </Button>
                    <Button
                      disabled={markers.length === 0}
                      onClick={() => {
                        setMarkers([])
                      }}
                      size="sm"
                      type="button"
                      variant="ghost"
                    >
                      <Trash2 size={14} aria-hidden="true" /> Clear
                    </Button>
                  </div>
                  <p className="marker-disclaimer">
                    Markers are display-only context. They do not filter historical rounds or represent utility landing spots.
                  </p>
                </div>

                {formError && <p className="form-error" role="alert">{formError}</p>}
                <Button
                  className="run-test-button"
                  disabled={!validForm || submitting || loadingMap || loadingOptions}
                  size="default"
                  type="submit"
                  variant="primary"
                >
                  {submitting ? 'Testing plan…' : 'Run stress-test'}
                </Button>
              </form>
            </section>

            <section className="panel minimap-panel" aria-labelledby="minimap-title">
              <div className="panel-heading">
                <div>
                  <span className="eyebrow">SPATIAL CONTEXT</span>
                  <h2 id="minimap-title">{(mapMetadata?.map_name ?? mapName) || 'Map'} minimap</h2>
                </div>
                <label className="density-toggle">
                  <input
                    checked={showDensity}
                    onChange={(event) => setShowDensity(event.target.checked)}
                    type="checkbox"
                  />
                  <Flame size={15} aria-hidden="true" />
                  <span>Observed density</span>
                </label>
              </div>

              <div className="map-frame" ref={frameRef}>
                {loadingMap && <LoadingState label={`Loading ${mapName} map cache`} />}
                {!loadingMap && !mapMetadata && !loadError && (
                  <div className="map-empty">No cached map metadata is available.</div>
                )}
                {mapMetadata && (
                  <div
                    className="map-canvas"
                    role="img"
                    aria-label={`${mapMetadata.map_name} minimap with display-only markers and observed positions`}
                  >
                    {mapImage ? (
                      <Stage
                        width={stageWidth}
                        height={stageHeight}
                        onClick={addCanvasMarker}
                      >
                        <Layer>
                          <KonvaImage
                            image={mapImage}
                            width={stageWidth}
                            height={stageHeight}
                            listening={false}
                          />
                          {showDensity &&
                            defenders.map((position, index) => (
                              <Circle
                                key={`defender-heat-${position.game_id}-${position.round_number}-${index}`}
                                x={position.minimap_x * mapScale}
                                y={position.minimap_y * mapScale}
                                radius={19}
                                fill="#40d9b2"
                                opacity={0.09}
                                listening={false}
                              />
                            ))}
                          {showDensity &&
                            kills.map((location, index) => (
                              <Circle
                                key={`kill-heat-${location.event_id ?? index}-${location.position_role}-${index}`}
                                x={location.minimap_x * mapScale}
                                y={location.minimap_y * mapScale}
                                radius={17}
                                fill="#f07878"
                                opacity={0.09}
                                listening={false}
                              />
                            ))}
                          {routeMarkers.length > 1 && (
                            <Line
                              points={routeMarkers.flatMap((marker) => [
                                marker.x * mapScale,
                                marker.y * mapScale,
                              ])}
                              stroke="#65e4c4"
                              strokeWidth={3}
                              dash={[7, 5]}
                              lineCap="round"
                              lineJoin="round"
                              listening={false}
                            />
                          )}
                          {defenders.map((position, index) => (
                            <Circle
                              key={`defender-${position.game_id}-${position.round_number}-${position.player_id ?? index}`}
                              x={position.minimap_x * mapScale}
                              y={position.minimap_y * mapScale}
                              radius={5}
                              fill="#40d9b2"
                              stroke="#0b1718"
                              strokeWidth={1.5}
                              listening={false}
                            />
                          ))}
                          {kills.map((location, index) => {
                            const side =
                              location.position_role === 'killer'
                                ? location.killer_side
                                : location.victim_side
                            return (
                              <Circle
                                key={`kill-${location.event_id ?? index}-${location.position_role}-${index}`}
                                x={location.minimap_x * mapScale}
                                y={location.minimap_y * mapScale}
                                radius={4.5}
                                fill={side === 'attacker' ? '#fa7886' : '#e8b458'}
                                stroke="#10151d"
                                strokeWidth={1}
                                listening={false}
                              />
                            )
                          })}
                          {markers.map((marker, index) => (
                            <Group key={`marker-${marker.kind}-${index}`} listening={false}>
                              <Circle
                                x={marker.x * mapScale}
                                y={marker.y * mapScale}
                                radius={marker.kind === 'route' ? 5 : 8}
                                fill={marker.kind === 'route' ? '#65e4c4' : '#b99cff'}
                                stroke="#0b1017"
                                strokeWidth={2}
                              />
                              <Text
                                x={marker.x * mapScale + 9}
                                y={marker.y * mapScale - 7}
                                text={marker.label ?? marker.kind}
                                fill="#f4f6fa"
                                fontSize={10}
                              />
                            </Group>
                          ))}
                        </Layer>
                      </Stage>
                    ) : mapImageStatus === 'failed' ? (
                      <div className="map-empty">The cached minimap image could not be loaded.</div>
                    ) : (
                      <LoadingState label="Loading cached minimap image" />
                    )}
                  </div>
                )}
              </div>

              <div className="map-legend" aria-label="Minimap legend">
                <span><i className="legend-dot legend-defender" /> Observed alive defender at plant</span>
                <span><i className="legend-dot legend-attacker-kill" /> Attacker kill location</span>
                <span><i className="legend-dot legend-defender-kill" /> Defender kill location</span>
                <span><i className="legend-dot legend-route" /> Route / utility marker</span>
              </div>
              {result && (
                <p className="observed-caption">
                  Positions are observed event samples only; no continuous paths or utility landing spots are inferred.
                </p>
              )}
            </section>
          </div>

          <aside className="stress-result-column" aria-label="Stress-test results">
            {submitError && (
              <ApiErrorBanner
                message={submitError}
                onRetry={() => {
                  if (lastRequest) void runStressTest(lastRequest)
                }}
              />
            )}
            {submitting && <LoadingState label="Matching historical rounds" />}
            {result ? (
              <section className="panel result-panel" aria-labelledby="result-title">
                <div className="panel-heading">
                  <div>
                    <span className="eyebrow">OBSERVED HISTORY</span>
                    <h2 id="result-title">Plan readout</h2>
                  </div>
                  <span className="sample-count">{result.n} MATCHED</span>
                </div>
                <div className="result-summary">
                  <span className="result-rate">{formatRate(result.win_rate)}</span>
                  <span className="result-record">{result.wins} wins / {result.n} rounds</span>
                </div>
                {result.low_sample && (
                  <div className="low-sample-callout" role="status">
                    <strong>Not enough opponent rounds</strong>
                    <span>
                      Fewer than 8 matches. Use the labelled league pattern as a guide, not a prediction.
                    </span>
                    {result.fallback && <em>{result.fallback.label}</em>}
                  </div>
                )}
                <div className="result-metrics">
                  <ResultMetric
                    label="95% WILSON INTERVAL"
                    value={
                      result.wilson_95_ci.lower === null || result.wilson_95_ci.upper === null
                        ? '—'
                        : `${formatRate(result.wilson_95_ci.lower)} – ${formatRate(result.wilson_95_ci.upper)}`
                    }
                    detail="uncertainty around opponent sample"
                  />
                  <ResultMetric
                    label="LEAGUE BASELINE"
                    value={formatRate(result.league_baseline.win_rate)}
                    detail={`${result.league_baseline.wins} / ${result.league_baseline.n} matched rounds`}
                  />
                </div>
                <div className="result-plan-line">
                  <span>{result.plan.map}</span>
                  <span>Site {result.plan.site}</span>
                  <span>{result.plan.side === 'attack' ? 'Attack' : 'Defense'}</span>
                </div>
                <NotesPanel notes={result.notes} />
                <details className="matching-details">
                  <summary>How these rounds were matched</summary>
                  <p>{result.metadata.matching_rule}</p>
                  {result.metadata.sample_caveats.map((caveat) => (
                    <p key={caveat}>{caveat}</p>
                  ))}
                  <p>{result.metadata.marker_limitation}</p>
                </details>
              </section>
            ) : (
              !submitting && (
                <section className="panel result-empty">
                  <span className="result-empty-mark">⌁</span>
                  <span className="eyebrow">LIVE RESULT PANEL</span>
                  <h2>Run a plan to see its sample.</h2>
                  <p>Wins, uncertainty, league context, and observed spatial data will appear here.</p>
                </section>
              )
            )}
          </aside>
        </div>
      )}
    </div>
  )
}
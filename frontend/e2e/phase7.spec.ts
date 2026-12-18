import { expect, test, type Page } from '@playwright/test'

const API_ORIGIN =
  process.env.COUNTERPLAY_E2E_API_URL ??
  `http://127.0.0.1:${process.env.COUNTERPLAY_E2E_API_PORT ?? '8000'}`

interface Team {
  team_id: string
  name: string
}

interface Series {
  series_id: string
  teams: Team[]
  maps: string[]
}

interface TeamsResponse {
  teams: Team[]
}

interface SeriesResponse {
  series: Series[]
}

interface HealthResponse {
  ready: boolean
  missing_inputs: string[]
  load_errors: Record<string, string>
}

async function requireProcessedData(page: Page): Promise<void> {
  const response = await page.request.get(`${API_ORIGIN}/health`)
  expect(response.ok()).toBeTruthy()
  const health = (await response.json()) as HealthResponse
  const diagnostics = [
    ...health.missing_inputs,
    ...Object.keys(health.load_errors),
  ].join(', ')
  test.skip(!health.ready, `run ingest first${diagnostics ? `: ${diagnostics}` : ''}`)
}

async function chooseTeam(page: Page): Promise<Team> {
  const response = await page.request.get(`${API_ORIGIN}/teams`)
  expect(response.ok()).toBeTruthy()
  const { teams } = (await response.json()) as TeamsResponse
  const selected =
    teams.find((team) => team.name.toLowerCase() === 'sentinels') ?? teams[0]
  test.skip(!selected, 'No processed teams are available; run ingest first.')
  return selected!
}

async function getTeamSeries(page: Page, teamId: string): Promise<Series[]> {
  const response = await page.request.get(
    `${API_ORIGIN}/series?team=${encodeURIComponent(teamId)}`,
  )
  expect(response.ok()).toBeTruthy()
  return ((await response.json()) as SeriesResponse).series
}

test.beforeEach(async ({ page }) => {
  await requireProcessedData(page)
})

test('Series Breakdown loads computed values for the selected team', async ({
  page,
}) => {
  const selectedTeam = await chooseTeam(page)
  const series = await getTeamSeries(page, selectedTeam.team_id)
  test.skip(series.length === 0, 'No series for the selected team; run ingest first.')

  await page.goto('/')
  await expect(page.getByRole('combobox', { name: 'Team' })).toBeVisible()
  await page.getByRole('combobox', { name: 'Team' }).selectOption(selectedTeam.team_id)

  const seriesSelect = page.getByRole('combobox', { name: 'Series' })
  await expect(seriesSelect).toBeEnabled()
  const breakdownResponse = page.waitForResponse(
    (response) =>
      response.url().includes(`/series/${series[0].series_id}/breakdown`) &&
      response.url().includes(encodeURIComponent(selectedTeam.team_id)) &&
      response.status() === 200,
  )
  await seriesSelect.selectOption(series[0].series_id)
  expect((await breakdownResponse).ok()).toBeTruthy()
  await expect(page.getByText('Actual vs expected by map')).toBeVisible()
  await expect(page.getByText('Costliest rounds')).toBeVisible()
  await expect(page.locator('.stats-grid .stat-value').first()).not.toHaveText('—')
})

test('Plan Stress-Test submits a team plan and shows live result counts', async ({
  page,
}) => {
  const selectedTeam = await chooseTeam(page)
  const allTeamsResponse = await page.request.get(`${API_ORIGIN}/teams`)
  const allTeams = ((await allTeamsResponse.json()) as TeamsResponse).teams
  const opponent = allTeams.find((team) => team.team_id !== selectedTeam.team_id)
  const allSeriesResponse = await page.request.get(`${API_ORIGIN}/series`)
  const allSeries = ((await allSeriesResponse.json()) as SeriesResponse).series
  const mapName =
    allSeries.flatMap((series) => series.maps).find((map) => map.toLowerCase() === 'lotus') ??
    allSeries.flatMap((series) => series.maps)[0]
  test.skip(!opponent || !mapName, 'Need two teams and a listed map; run ingest first.')

  await page.goto('/stress-test')
  await page.getByRole('combobox', { name: 'Team' }).selectOption(selectedTeam.team_id)
  await page.getByRole('combobox', { name: 'Opponent' }).selectOption(opponent!.team_id)
  await page.getByRole('combobox', { name: 'Map' }).selectOption(mapName!)
  await expect(page.getByRole('combobox', { name: 'Target site' })).toBeEnabled()

  const stressResponse = page.waitForResponse(
    (response) =>
      response.url().includes('/plan/stress-test') && response.status() === 200,
  )
  await page.getByRole('button', { name: 'Run stress-test' }).click()
  expect((await stressResponse).ok()).toBeTruthy()
  await expect(page.getByText('Plan readout')).toBeVisible()
  await expect(page.locator('.result-record')).toContainText(/\d+ wins \/ \d+ rounds/)
})

test('Adherence Scorecard scores a selected series for the selected team', async ({
  page,
}) => {
  const selectedTeam = await chooseTeam(page)
  const series = await getTeamSeries(page, selectedTeam.team_id)
  test.skip(series.length === 0, 'No series for the selected team; run ingest first.')

  await page.goto('/adherence')
  await page.getByRole('combobox', { name: 'Team' }).selectOption(selectedTeam.team_id)
  await page.getByRole('combobox', { name: 'Series' }).selectOption(series[0].series_id)
  await expect(page.getByRole('combobox', { name: 'Target site' })).toBeEnabled()

  const adherenceResponse = page.waitForResponse(
    (response) =>
      response.url().includes('/plan/adherence') && response.status() === 200,
  )
  await page.getByRole('button', { name: 'Score adherence' }).click()
  expect((await adherenceResponse).ok()).toBeTruthy()
  await expect(page.locator('.rule-card')).toHaveCount(7)
  await expect(page.locator('.rounds-scored strong')).not.toHaveText('0')
})
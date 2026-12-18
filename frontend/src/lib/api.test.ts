import { describe, expect, it, vi } from 'vitest'
import { API_BASE_URL, ApiError, getSeries, getTeams } from './api'

describe('Counterplay API client', () => {
  it('loads team records from the documented response envelope', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ teams: [{ team_id: 'team-a', name: 'Team A' }] }),
    })
    vi.stubGlobal('fetch', fetchMock)

    await expect(getTeams()).resolves.toEqual([
      { team_id: 'team-a', name: 'Team A' },
    ])
    expect(fetchMock).toHaveBeenCalledWith(`${API_BASE_URL}/teams`, {
      signal: undefined,
    })
  })

  it('URL-encodes a team filter and exposes stable API errors', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ series: [] }),
      })
      .mockResolvedValueOnce({
        ok: false,
        status: 503,
        statusText: 'Service Unavailable',
        json: async () => ({
          code: 'data_unavailable',
          detail: 'run ingest first',
        }),
      })
    vi.stubGlobal('fetch', fetchMock)

    await getSeries('Team with spaces')
    expect(fetchMock.mock.calls[0][0]).toBe(
      `${API_BASE_URL}/series?team=Team%20with%20spaces`,
    )
    await expect(getTeams()).rejects.toMatchObject<ApiError>({
      name: 'ApiError',
      status: 503,
      code: 'data_unavailable',
      message: 'run ingest first',
    })
  })
})
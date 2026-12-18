import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { getHealth } from '../lib/api'
import type { HealthResponse } from '../lib/api'
import { AppShell } from './AppShell'

vi.mock('../lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../lib/api')>()
  return { ...actual, getHealth: vi.fn() }
})

const mockGetHealth = vi.mocked(getHealth)

describe('AppShell readiness status', () => {
  it('exposes missing and unreadable input diagnostics when data is not ready', async () => {
    mockGetHealth.mockResolvedValue({
      status: 'not_ready',
      ready: false,
      processed_inputs_loaded: false,
      oof_artifacts_loaded: false,
      missing_inputs: ['rounds.parquet'],
      load_errors: { 'series.parquet': 'unable to read parquet file' },
    } satisfies HealthResponse)
    const user = userEvent.setup()

    render(
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<div>Breakdown content</div>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('Data unavailable')).toBeInTheDocument()
    await user.click(screen.getByText('Readiness diagnostics'))
    expect(screen.getByText('Missing: rounds.parquet')).toBeInTheDocument()
    expect(
      screen.getByText('series.parquet: unable to read parquet file'),
    ).toBeInTheDocument()
  })
})
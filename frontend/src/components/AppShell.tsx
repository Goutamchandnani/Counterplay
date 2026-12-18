import { useEffect, useState } from 'react'
import { Activity, ClipboardCheck, Map, ShieldAlert } from 'lucide-react'
import { Link, NavLink, Outlet } from 'react-router-dom'
import { getHealth, type HealthResponse } from '../lib/api'

type ApiStatus = 'checking' | 'offline' | HealthResponse

const navigation = [
  { to: '/', label: 'Breakdown', icon: Activity, end: true },
  { to: '/stress-test', label: 'Stress-test', icon: Map, end: false },
  { to: '/adherence', label: 'Adherence', icon: ClipboardCheck, end: false },
]

export function AppShell() {
  const [apiStatus, setApiStatus] = useState<ApiStatus>('checking')

  useEffect(() => {
    const controller = new AbortController()
    getHealth(controller.signal)
      .then(setApiStatus)
      .catch(() => {
        if (!controller.signal.aborted) setApiStatus('offline')
      })
    return () => controller.abort()
  }, [])

  const ready = typeof apiStatus === 'object' && apiStatus.ready
  const statusLabel =
    apiStatus === 'checking'
      ? 'Checking API'
      : apiStatus === 'offline'
        ? 'API offline'
        : ready
          ? 'Data ready'
          : 'Data unavailable'
  const statusDetails =
    apiStatus === 'offline'
      ? 'Could not reach the backend.'
      : typeof apiStatus === 'object'
        ? [
            ...apiStatus.missing_inputs,
            ...Object.entries(apiStatus.load_errors).map(
              ([path, detail]) => `${path}: ${detail}`,
            ),
          ].join('\n') || 'Readiness diagnostics unavailable.'
        : undefined

  return (
    <div className="app-frame">
      <aside className="sidebar">
        <Link className="brand" to="/" aria-label="Counterplay home">
          <span className="brand-mark">C</span>
          <span>
            <strong>COUNTERPLAY</strong>
            <small>TACTICAL INTELLIGENCE</small>
          </span>
        </Link>

        <div className="sidebar-label">SCOUTING WORKSPACE</div>
        <nav className="main-nav" aria-label="Main navigation">
          {navigation.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `nav-link${isActive ? ' nav-link-active' : ''}`
              }
            >
              <Icon size={18} aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-label">DATA CONNECTION</div>
          <div
            className={`api-status ${ready ? 'api-status-ready' : ''} ${apiStatus === 'offline' ? 'api-status-offline' : ''}`}
            title={statusDetails}
            aria-live="polite"
          >
            {ready ? (
              <span className="status-dot" />
            ) : (
              <ShieldAlert size={15} aria-hidden="true" />
            )}
            {statusLabel}
          </div>
          {typeof apiStatus === 'object' && !apiStatus.ready && (
            <details className="status-detail">
              <summary>Readiness diagnostics</summary>
              <ul>
                {apiStatus.missing_inputs.map((input) => (
                  <li key={`missing-${input}`}>Missing: {input}</li>
                ))}
                {Object.entries(apiStatus.load_errors).map(([path, detail]) => (
                  <li key={`error-${path}`}>
                    {path}: {detail}
                  </li>
                ))}
                {apiStatus.missing_inputs.length === 0 &&
                  Object.keys(apiStatus.load_errors).length === 0 && (
                    <li>Processed data is not ready.</li>
                  )}
              </ul>
            </details>
          )}
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <span className="topbar-kicker">COMPETITIVE ANALYSIS</span>
          <span className="topbar-event">VALORANT · PRO SCOUTING</span>
        </header>
        <div className="page-content">
          <Outlet />
        </div>
      </main>
    </div>
  )
}
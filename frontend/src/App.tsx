import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { LoadingState } from './components/LoadingState'

const BreakdownPage = lazy(() =>
  import('./pages/BreakdownPage').then((module) => ({
    default: module.BreakdownPage,
  })),
)
const StressTestPage = lazy(() =>
  import('./pages/StressTestPage').then((module) => ({
    default: module.StressTestPage,
  })),
)

function ComingSoon({ title, description }: { title: string; description: string }) {
  return (
    <section className="page-stack">
      <div className="page-heading">
        <div>
          <span className="eyebrow">SCOUTING WORKSPACE</span>
          <h1>{title}</h1>
          <p>{description}</p>
        </div>
      </div>
      <div className="panel placeholder-panel">
        <span className="eyebrow">NEXT CHECKPOINT</span>
        <h2>This view is being built</h2>
        <p>Its analytics will be connected to the Counterplay API.</p>
      </div>
    </section>
  )
}

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppShell />}>
          <Route
            index
            element={
              <Suspense fallback={<LoadingState label="Loading breakdown" />}>
                <BreakdownPage />
              </Suspense>
            }
          />
          <Route
            path="stress-test"
            element={
              <Suspense fallback={<LoadingState label="Loading stress-test" />}>
                <StressTestPage />
              </Suspense>
            }
          />
          <Route
            path="adherence"
            element={
              <ComingSoon
                title="Check the execution."
                description="Measure whether the team ran the plan, round by round."
              />
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}

export default App

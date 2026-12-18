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
const AdherencePage = lazy(() =>
  import('./pages/AdherencePage').then((module) => ({
    default: module.AdherencePage,
  })),
)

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
              <Suspense fallback={<LoadingState label="Loading adherence" />}>
                <AdherencePage />
              </Suspense>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}

export default App

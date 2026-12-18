import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { BreakdownPage } from './pages/BreakdownPage'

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
          <Route index element={<BreakdownPage />} />
          <Route
            path="stress-test"
            element={
              <ComingSoon
                title="Stress-test the plan."
                description="Test a tactical adjustment against observed opponent rounds."
              />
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

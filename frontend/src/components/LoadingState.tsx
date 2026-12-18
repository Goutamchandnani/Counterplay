interface LoadingStateProps {
  label?: string
}

export function LoadingState({ label = 'Loading analysis' }: LoadingStateProps) {
  return (
    <div className="loading-state" role="status" aria-live="polite">
      <span className="loading-spinner" />
      <span>{label}</span>
    </div>
  )
}
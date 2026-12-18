import { AlertCircle, RefreshCw } from 'lucide-react'
import { Button } from './ui/Button'

interface ApiErrorBannerProps {
  message: string
  onRetry: () => void
}

export function ApiErrorBanner({ message, onRetry }: ApiErrorBannerProps) {
  return (
    <div className="error-banner" role="alert">
      <AlertCircle size={19} aria-hidden="true" />
      <div className="error-copy">
        <strong>Could not load this analysis</strong>
        <span>{message}</span>
      </div>
      <Button onClick={onRetry} size="sm" variant="ghost" type="button">
        <RefreshCw size={15} aria-hidden="true" /> Retry
      </Button>
    </div>
  )
}
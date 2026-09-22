import { Component } from 'react'
import type { ErrorInfo, ReactNode } from 'react'
import { AlertTriangle } from 'lucide-react'

interface Props { children: ReactNode }
interface State { error: Error | null }

/**
 * Last line of defence for the demo. A render crash in one panel should show a
 * recoverable message, not a white screen in front of judges.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('[ui] render error', error, info.componentStack)
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children

    return (
      <div className="flex items-center justify-center p-8">
        <div className="card card-glow p-6 max-w-xl w-full" style={{ borderColor: 'var(--coral)' }}>
          <h2 className="font-display text-lg font-bold flex items-center gap-2">
            <AlertTriangle className="w-5 h-5" style={{ color: 'var(--coral)' }} />
            Dashboard error
          </h2>
          <p className="text-sm text-[var(--text-lo)] mt-2">
            A component failed to render. The pipeline itself is unaffected.
          </p>
          <pre
            className="font-mono rounded-lg p-3 text-[11px] overflow-x-auto mt-3"
            style={{
              background: 'var(--bg-0)',
              border: '1px solid var(--border)',
              color: 'var(--coral)',
            }}
          >
            {error.message}
          </pre>
          <button
            type="button"
            className="btn-action mt-4"
            onClick={() => this.setState({ error: null })}
          >
            Retry render
          </button>
        </div>
      </div>
    )
  }
}

import { Link } from 'react-router-dom'
import { Compass } from 'lucide-react'

export function NotFound() {
  return (
    <div className="min-h-screen flex items-center justify-center p-8">
      <div className="card card-glow p-8 max-w-md w-full text-center">
        <Compass className="w-8 h-8 mx-auto" style={{ color: 'var(--primary-2)' }} />
        <h1 className="font-display text-4xl font-bold mt-4">404</h1>
        <p className="text-sm text-[var(--text-lo)] mt-2">
          No such view in the Ops Console.
        </p>
        <Link className="btn-action mt-6" to="/">
          Back to the console
        </Link>
      </div>
    </div>
  )
}

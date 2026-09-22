import { useCallback, useEffect, useRef, useState } from 'react'

export interface AsyncState<T> {
  data: T | null
  loading: boolean
  error: Error | null
  /** Re-runs the loader. Safe to call from an event handler. */
  reload: () => void
}

/**
 * Runs an async loader on mount and exposes {data, loading, error, reload}.
 *
 * Guards against setting state after unmount and against a slow earlier request
 * overwriting a fresh one (last-call-wins via a generation counter).
 */
export function useAsync<T>(loader: () => Promise<T>, deps: unknown[] = []): AsyncState<T> {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<Error | null>(null)
  const [nonce, setNonce] = useState(0)

  const generation = useRef(0)
  const loaderRef = useRef(loader)
  loaderRef.current = loader

  useEffect(() => {
    const gen = ++generation.current
    let alive = true

    setLoading(true)
    setError(null)

    loaderRef
      .current()
      .then((result) => {
        if (!alive || gen !== generation.current) return
        setData(result)
      })
      .catch((err: unknown) => {
        if (!alive || gen !== generation.current) return
        setError(err instanceof Error ? err : new Error(String(err)))
      })
      .finally(() => {
        if (!alive || gen !== generation.current) return
        setLoading(false)
      })

    return () => {
      alive = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nonce, ...deps])

  const reload = useCallback(() => setNonce((n) => n + 1), [])

  return { data, loading, error, reload }
}

import { useCallback, useSyncExternalStore } from 'react'
import { emptyLiveState, liveConnection, liveControl } from '@/services/liveApi'
import type { LiveState } from '@/services/liveApi'
import { LIVE_PIPELINE } from '@/services/consoleApi'

/** Stable reference for the disabled case — a new object would loop forever. */
const OFFLINE: LiveState = emptyLiveState()
const subscribeNoop = () => () => {}
const getOffline = () => OFFLINE

/**
 * Subscribes to the live pipeline stream.
 *
 * When `VITE_LIVE_PIPELINE` is off this returns a frozen idle state and never
 * opens a connection, so the console behaves exactly as it did on fixtures.
 */
export function useLiveRun() {
  const state = useSyncExternalStore(
    LIVE_PIPELINE ? liveConnection.subscribe : subscribeNoop,
    LIVE_PIPELINE ? liveConnection.getSnapshot : getOffline,
    getOffline,
  )

  const start = useCallback(() => liveControl.startPipeline(), [])
  const reset = useCallback(() => liveControl.resetPipeline(), [])
  const resolveGate = useCallback((gateId: string, approved: boolean) => liveControl.resolveGate(gateId, approved), [])

  return { state, start, reset, resolveGate, enabled: LIVE_PIPELINE }
}

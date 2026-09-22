import { useMemo } from 'react'
import { useAsync } from './useAsync'
import { useLiveRun } from './useLiveRun'
import { consoleApi } from '@/services/consoleApi'
import { toLiveCveDetail, toLiveCveExtras } from '@/services/liveAdapters'
import type { LiveCveExtras } from '@/services/liveAdapters'
import type { CveDetail } from '@/types/domain'

/**
 * The full CVE list the console currently knows about: the four fixtures plus
 * — when live mode is on and a run has reported a finding — the one CVE the
 * backend is actually tracking, merged in additively.
 *
 * Every page that lists or counts CVEs (Overview, the sidebar badge, CVE
 * detail's lookup) reads through this hook rather than `consoleApi.getCves()`
 * directly, so the live CVE can never appear in one place and be missing from
 * another.
 */
export function useEffectiveCves() {
  const mock = useAsync<CveDetail[]>(() => consoleApi.getCves())
  const live = useLiveRun()

  const liveCve = live.enabled ? toLiveCveDetail(live.state) : null
  const liveExtras: LiveCveExtras | null = live.enabled ? toLiveCveExtras(live.state) : null

  const cves = useMemo(() => {
    if (!mock.data) return liveCve ? [liveCve] : null
    if (!liveCve) return mock.data
    // A re-run reports the same CVE id — replace rather than duplicate.
    return [liveCve, ...mock.data.filter((c) => c.id !== liveCve.id)]
  }, [mock.data, liveCve])

  return {
    cves,
    loading: mock.loading,
    liveEnabled: live.enabled,
    liveCveId: liveCve?.id ?? null,
    liveExtras,
    liveState: live.state,
    startRun: live.start,
    resetRun: live.reset,
    resolveGate: live.resolveGate,
  }
}

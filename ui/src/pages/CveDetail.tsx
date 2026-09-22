import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, BellRing, Radar, Radio, Rocket, Wrench } from 'lucide-react'
import { useEffectiveCves } from '@/hooks/useEffectiveCves'
import { LIVE_CVE_ID } from '@/services/consoleApi'
import { CveHeader } from '@/components/cve/CveHeader'
import { DiscoverTab } from '@/components/cve/tabs/DiscoverTab'
import { RemediateTab } from '@/components/cve/tabs/RemediateTab'
import { DeployTab } from '@/components/cve/tabs/DeployTab'
import { NotifyTab } from '@/components/cve/tabs/NotifyTab'
import type { StageId } from '@/types/domain'

const TABS: { id: StageId; label: string; Icon: typeof Radar }[] = [
  { id: 'discover', label: 'Discover', Icon: Radar },
  { id: 'remediate', label: 'Remediate', Icon: Wrench },
  { id: 'deploy', label: 'Deploy', Icon: Rocket },
  { id: 'notify', label: 'Notify', Icon: BellRing },
]

export function CveDetail() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const { cves, loading, liveEnabled, liveExtras } = useEffectiveCves()
  const [tab, setTab] = useState<StageId>('discover')

  const cve = cves?.find((c) => c.id === id) ?? null
  const isLiveSlot = liveEnabled && id === LIVE_CVE_ID
  const extras = isLiveSlot ? liveExtras : null

  // Reset to the first tab whenever the CVE identity changes (deep-linking a
  // different CVE while this page is already mounted).
  useEffect(() => setTab('discover'), [id])

  useEffect(() => {
    // The live CVE id is a real, deep-linkable destination even before a run
    // has reported anything — show a waiting state instead of bouncing the
    // user back to Overview. Every other unknown id really doesn't exist.
    if (!loading && cve === null && !isLiveSlot) navigate('/', { replace: true })
  }, [loading, cve, isLiveSlot, navigate])

  if (!loading && cve === null && isLiveSlot) {
    return (
      <div className="space-y-6">
        <div className="flex items-center gap-3 text-sm">
          <Link to="/" className="text-[var(--text-lo)] hover:text-[var(--text-hi)] flex items-center gap-1.5">
            <ArrowLeft className="w-4 h-4" /> Overview
          </Link>
          <span className="text-[var(--text-mute)]">/</span>
          <span className="text-[var(--text-hi)] font-medium">{id}</span>
        </div>
        <div className="card p-6 text-center">
          <Radio className="w-6 h-6 mx-auto mb-3" style={{ color: 'var(--primary-2)' }} />
          <p className="text-sm font-semibold">No live run has reported this CVE yet.</p>
          <p className="text-xs text-[var(--text-lo)] mt-1">
            Start a run from the <Link to="/" className="text-[var(--primary-2)] hover:underline">Overview</Link> page's Live Pipeline
            Run card — this page will populate once the scan phase completes.
          </p>
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3 text-sm">
        <Link to="/" className="text-[var(--text-lo)] hover:text-[var(--text-hi)] flex items-center gap-1.5">
          <ArrowLeft className="w-4 h-4" /> Overview
        </Link>
        <span className="text-[var(--text-mute)]">/</span>
        <span className="text-[var(--text-hi)] font-medium">{cve?.id ?? id}</span>
        {extras && (
          <span className="pill pill-ok ml-1">
            <Radio className="w-3 h-3" /> live
          </span>
        )}
      </div>

      {loading || !cve ? (
        <div className="card p-6">
          <div className="skeleton h-40 w-full rounded-xl" />
        </div>
      ) : (
        <>
          <CveHeader cve={cve} />

          <div className="border-b border-[var(--border)] flex items-center gap-1 overflow-x-auto">
            {TABS.map(({ id: tabId, label, Icon }) => (
              <button key={tabId} type="button" className={tab === tabId ? 'cve-tab-btn active' : 'cve-tab-btn'} onClick={() => setTab(tabId)}>
                <Icon className="w-4 h-4" /> {label}
              </button>
            ))}
          </div>

          {tab === 'discover' && <DiscoverTab cve={cve} live={extras} />}
          {tab === 'remediate' && <RemediateTab cve={cve} live={extras} />}
          {tab === 'deploy' && <DeployTab cve={cve} live={extras} />}
          {tab === 'notify' && <NotifyTab cve={cve} live={extras} />}
        </>
      )}
    </div>
  )
}

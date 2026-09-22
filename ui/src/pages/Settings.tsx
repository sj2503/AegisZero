import { useState } from 'react'
import { Calendar as CalendarIcon, Check, GitBranch, MessageCircle, PauseCircle, Plug2, RotateCcw, TerminalSquare, Webhook, Zap } from 'lucide-react'
import { Toggle } from '@/components/settings/Toggle'
import { useToast } from '@/features/toast/ToastContext'

interface PolicyState {
  autoDeployCritical: boolean
  rollbackOnAssertionFail: boolean
  scheduledWindow: string
  globalPause: boolean
}

const INTEGRATIONS = [
  { icon: TerminalSquare, iconBg: 'rgba(251,191,36,.10)', iconColor: 'var(--amber)', title: 'PAN-OS MCP', detail: 'mcp.aegis.paloalto/panorama', pill: 'healthy' },
  { icon: GitBranch, iconBg: 'rgba(139,92,246,.10)', iconColor: 'var(--primary-2)', title: 'Jenkins publish', detail: 'jenkins.internal/panos-patch', pill: 'connected' },
  { icon: MessageCircle, iconBg: 'rgba(74,222,128,.10)', iconColor: 'var(--state-ok)', title: 'Slack workspace', detail: 'paloaltonetworks.slack.com', pill: 'connected' },
  { icon: Webhook, iconBg: 'rgba(34,211,238,.10)', iconColor: 'var(--cyan)', title: 'Customer SIEM webhook', detail: 'Splunk HEC · 128 customers', pill: 'active' },
]

export function Settings() {
  const { toast } = useToast()
  const [policy, setPolicy] = useState<PolicyState>({
    autoDeployCritical: true,
    rollbackOnAssertionFail: true,
    scheduledWindow: 'Sat 02:00 UTC',
    globalPause: false,
  })

  const flip = (key: 'autoDeployCritical' | 'rollbackOnAssertionFail' | 'globalPause', label: string) => {
    setPolicy((p) => {
      const next = !p[key]
      if (key === 'globalPause' && next) {
        toast({ kind: 'crit', title: 'Global pause armed', message: 'All AegisZero automation is now paused pending manual review' })
      } else {
        toast({ kind: 'ok', title: `${label} ${next ? 'enabled' : 'disabled'}`, message: 'Change saved · effective immediately' })
      }
      return { ...p, [key]: next }
    })
  }

  return (
    <div className="space-y-6">
      <article className="card card-glow p-6">
        <header className="flex items-center gap-3 mb-4">
          <div className="w-10 h-10 rounded-xl flex items-center justify-center" style={{ background: 'rgba(139,92,246,.15)', border: '1px solid rgba(139,92,246,.35)' }}>
            <Zap className="w-5 h-5 text-[var(--primary-2)]" />
          </div>
          <div>
            <h3 className="font-display font-bold text-base">Automation Policies</h3>
            <p className="text-xs text-[var(--text-lo)] mt-0.5">The rules AegisZero follows when acting autonomously</p>
          </div>
        </header>

        <div className="space-y-3">
          <div className="setting-row">
            <div className="icon-wrap" style={{ background: 'rgba(244,63,94,.15)', color: 'var(--coral)' }}><Zap className="w-4 h-4" /></div>
            <div className="flex-1 min-w-0">
              <div className="text-sm font-semibold">Auto-deploy Critical + KEV without window</div>
              <div className="text-[11px] text-[var(--text-lo)] mt-0.5">Bypass maintenance windows for CVSS ≥ 9 patches on the CISA KEV list</div>
            </div>
            <Toggle on={policy.autoDeployCritical} onClick={() => flip('autoDeployCritical', 'Auto-deploy Critical + KEV without window')} />
          </div>

          <div className="setting-row">
            <div className="icon-wrap" style={{ background: 'rgba(163,113,247,.15)', color: 'var(--primary-2)' }}><RotateCcw className="w-4 h-4" /></div>
            <div className="flex-1 min-w-0">
              <div className="text-sm font-semibold">Auto-rollback on failed KG assertion</div>
              <div className="text-[11px] text-[var(--text-lo)] mt-0.5">
                Restore prior version if any Knowledge-Graph assertion fails post-install · <span className="text-[var(--coral)] font-semibold">safety-critical</span>
              </div>
            </div>
            <Toggle on={policy.rollbackOnAssertionFail} onClick={() => flip('rollbackOnAssertionFail', 'Auto-rollback on failed KG assertion')} />
          </div>

          <div className="setting-row">
            <div className="icon-wrap" style={{ background: 'rgba(34,211,238,.15)', color: 'var(--cyan)' }}><CalendarIcon className="w-4 h-4" /></div>
            <div className="flex-1 min-w-0">
              <div className="text-sm font-semibold">Scheduled tier window</div>
              <div className="text-[11px] text-[var(--text-lo)] mt-0.5">Weekly maintenance window for feature-inactive devices</div>
            </div>
            <select
              className="select"
              value={policy.scheduledWindow}
              onChange={(e) => {
                setPolicy((p) => ({ ...p, scheduledWindow: e.target.value }))
                toast({ kind: 'info', title: 'Scheduled tier window updated', message: `Set to: ${e.target.value}` })
              }}
            >
              <option>Sat 02:00 UTC</option>
              <option>Sun 02:00 UTC</option>
              <option>Daily 02:00 UTC</option>
            </select>
          </div>

          <div className="setting-row">
            <div className="icon-wrap" style={{ background: 'rgba(251,191,36,.15)', color: 'var(--amber)' }}><PauseCircle className="w-4 h-4" /></div>
            <div className="flex-1 min-w-0">
              <div className="text-sm font-semibold">Global pause · kill switch</div>
              <div className="text-[11px] text-[var(--text-lo)] mt-0.5">Stop all deploys, notifications, and rollbacks pending investigation</div>
            </div>
            <Toggle on={policy.globalPause} onClick={() => flip('globalPause', 'Global pause')} />
          </div>
        </div>
      </article>

      <article className="card card-glow p-6">
        <header className="flex items-center gap-3 mb-4">
          <div className="w-10 h-10 rounded-xl flex items-center justify-center" style={{ background: 'rgba(158,166,209,.15)', border: '1px solid var(--border-hi)' }}>
            <Plug2 className="w-5 h-5 text-[var(--text-lo)]" />
          </div>
          <div>
            <h3 className="font-display font-bold text-base">Integrations</h3>
            <p className="text-xs text-[var(--text-lo)] mt-0.5">Connected systems · health status</p>
          </div>
        </header>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {INTEGRATIONS.map(({ icon: Icon, iconBg, iconColor, title, detail, pill }) => (
            <div key={title} className="setting-row">
              <div className="icon-wrap" style={{ background: iconBg, color: iconColor }}><Icon className="w-4 h-4" /></div>
              <div className="flex-1 min-w-0">
                <div className="text-sm font-semibold">{title}</div>
                <div className="text-[11px] text-[var(--text-lo)] mt-0.5 font-mono truncate">{detail}</div>
              </div>
              <span className="pill pill-ok">
                <Check className="w-3 h-3" /> {pill}
              </span>
            </div>
          ))}
        </div>
      </article>

      <p className="text-[11px] text-[var(--text-mute)] text-center">
        Advanced settings (approval workflows, per-customer overrides, notification templates, isolate behavior, RBAC) are hidden in this
        iteration · available on request.
      </p>
    </div>
  )
}

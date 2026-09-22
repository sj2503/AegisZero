import { Mail, MessageCircle, ShieldCheck, Webhook } from 'lucide-react'
import { fmtInt, sevPillLabel } from '@/lib/format'
import type { CveDetail } from '@/types/domain'
import type { LiveCveExtras } from '@/services/liveAdapters'

const RECENT_DELIVERIES = [
  { time: '18:04', customer: 'Acme Corp', device: 'fw-nyc-edge-04', status: 'Delivered', cls: 'pill-ok' },
  { time: '18:03', customer: 'Globex', device: 'fw-lon-dc-02', status: 'Delivered', cls: 'pill-ok' },
  { time: '18:02', customer: 'Initech', device: 'fw-tyo-edge-01', status: 'Delivering', cls: 'pill-info' },
  { time: '17:59', customer: 'Umbrella', device: 'fw-syd-dc-11', status: 'Retry queued', cls: 'pill-crit' },
]

export function NotifyTab({ cve, live }: { cve: CveDetail; live?: LiveCveExtras | null }) {
  const notify = cve.stages.notify
  const reached = Math.round(cve.patched * (notify.status === 'done' ? 1 : notify.status === 'active' ? 0.85 : 0))
  const pending = Math.max(0, cve.patched - reached)

  return (
    <div className="grid grid-cols-12 gap-4">
      <article className="card card-glow col-span-12 xl:col-span-4 p-6">
        <div className="text-xs uppercase tracking-widest text-[var(--text-lo)]">Delivery summary</div>
        <div className="text-sm font-display font-bold mt-0.5 mb-4">Customer notifications</div>

        {live ? (
          <div className="p-4 rounded-xl bg-[var(--bg-2)]">
            <div className="text-[10px] uppercase text-[var(--text-lo)]">Slack notification</div>
            <div className={`font-display font-bold text-2xl mt-1 ${live.notified === true ? 'text-[var(--state-ok)]' : live.notified === false ? 'text-[var(--text-lo)]' : 'text-[var(--primary-2)]'}`}>
              {live.notified === true ? 'Sent' : live.notified === false ? 'Not sent' : 'Pending'}
            </div>
            <div className="text-[11px] text-[var(--text-lo)] mt-2 leading-relaxed">
              {live.notified === false
                ? 'ENABLE_SLACK is off on the backend — the send was logged, not delivered.'
                : live.notified === true
                  ? 'A real Slack message was posted by backend/slackbot.'
                  : 'Waiting for the notify phase to complete.'}
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-3">
            <div className="p-3 rounded-xl bg-[var(--bg-2)]">
              <div className="text-[10px] uppercase text-[var(--text-lo)]">Delivered</div>
              <div className="font-display font-bold text-2xl text-[var(--state-ok)] mt-1">{fmtInt(reached)}</div>
            </div>
            <div className="p-3 rounded-xl bg-[var(--bg-2)]">
              <div className="text-[10px] uppercase text-[var(--text-lo)]">Secured</div>
              <div className="font-display font-bold text-2xl mt-1">{fmtInt(cve.patched)}</div>
            </div>
            <div className="p-3 rounded-xl bg-[var(--bg-2)]">
              <div className="text-[10px] uppercase text-[var(--text-lo)]">Pending</div>
              <div className="font-display font-bold text-2xl text-[var(--primary-2)] mt-1">{fmtInt(pending)}</div>
            </div>
            <div className="p-3 rounded-xl bg-[var(--bg-2)]">
              <div className="text-[10px] uppercase text-[var(--text-lo)]">Failed</div>
              <div className="font-display font-bold text-2xl text-[var(--coral)] mt-1">0</div>
            </div>
          </div>
        )}

        <div className="mt-5 text-[10px] uppercase text-[var(--text-lo)] mb-2">Channels</div>
        <div className="space-y-2 text-xs">
          <div className="flex items-center gap-3 p-2 rounded-lg bg-[var(--bg-2)]">
            <MessageCircle className="w-4 h-4 text-[var(--primary-2)]" />
            <div className="flex-1">Slack · #aegis-customer-alerts</div>
            <span className="pill pill-ok">active</span>
          </div>
          <div className="flex items-center gap-3 p-2 rounded-lg bg-[var(--bg-2)]">
            <Mail className="w-4 h-4 text-[var(--text-lo)]" />
            <div className="flex-1">Email digest · TACs</div>
            <span className="pill pill-neutral">daily</span>
          </div>
          <div className="flex items-center gap-3 p-2 rounded-lg bg-[var(--bg-2)]">
            <Webhook className="w-4 h-4 text-[var(--cyan)]" />
            <div className="flex-1">Webhook · SIEM (Splunk)</div>
            <span className="pill pill-ok">active</span>
          </div>
        </div>
      </article>

      <article className="card card-glow col-span-12 xl:col-span-8 p-6">
        <div className="text-xs uppercase tracking-widest text-[var(--text-lo)]">Slack message preview</div>
        <div className="text-sm font-display font-bold mt-0.5 mb-4">
          {live ? 'Illustrative — real fields, template shape not guaranteed exact' : 'Outbound to customers'}
        </div>
        <div className="rounded-xl bg-[#1a1d21] border border-[#3d4147] p-4 text-sm">
          <div className="flex items-center gap-2 mb-2">
            <div className="w-8 h-8 rounded-lg flex items-center justify-center" style={{ background: 'linear-gradient(135deg,var(--primary),var(--cyan))' }}>
              <ShieldCheck className="w-4 h-4 text-white" />
            </div>
            <div>
              <div className="font-semibold text-[var(--text-hi)]">
                AegisZero <span className="text-[10px] text-[var(--text-lo)] font-normal ml-1">APP · just now</span>
              </div>
            </div>
          </div>
          <div className="text-[var(--text-hi)] leading-relaxed">
            🛡️ <span className="font-semibold">Perimeter secured — {cve.id}</span>
            <br />
            Your firewall was affected by a {cve.sev} vulnerability: <em>{cve.title}</em>. AegisZero automatically patched the device.
            <br />
            <br />
            <span className="text-[var(--text-lo)] text-xs">
              • CVSS: <span className="text-[var(--coral)] font-semibold">{cve.cvss} ({sevPillLabel(cve.sev)})</span>
              {cve.kev && (
                <>
                  {' '}· <span className="text-[var(--amber)] font-semibold">CISA KEV</span>
                </>
              )}
              {!live && (
                <>
                  <br />• Pre-check ✅ · Install ✅ · Post-check ✅
                </>
              )}
              <br />
              • Elapsed: {cve.elapsed}
            </span>
            <br />
            <span className="text-[var(--state-ok)]">Your device is now protected. No action required.</span>
          </div>
          <div className="mt-3 pt-3 border-t border-[#3d4147] flex gap-2">
            <button type="button" className="btn-action">View details</button>
            <button type="button" className="btn-action">Read CVE advisory</button>
          </div>
        </div>

        {!live && (
          <>
            <div className="mt-5 text-[10px] uppercase text-[var(--text-lo)] mb-2">Recent deliveries</div>
            <table className="data">
              <thead>
                <tr><th>Time</th><th>Customer</th><th>Device</th><th>Status</th></tr>
              </thead>
              <tbody>
                {RECENT_DELIVERIES.map((r) => (
                  <tr key={r.device}>
                    <td className="mono">{r.time}</td>
                    <td>{r.customer}</td>
                    <td className="mono">{r.device}</td>
                    <td><span className={`pill ${r.cls}`}>{r.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </article>
    </div>
  )
}

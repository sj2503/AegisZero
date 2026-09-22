import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, CheckCircle2, Clock, Loader, RotateCcw, TerminalSquare, XCircle } from 'lucide-react'
import { generateDeployRows } from '@/lib/deployRows'
import { fmtInt } from '@/lib/format'
import type { CveDetail } from '@/types/domain'
import type { DeployRow } from '@/lib/deployRows'
import type { LiveCveExtras } from '@/services/liveAdapters'

function StageCell({ pct, result }: { pct: number; result: DeployRow['result'] }) {
  if (result === 'rollback' && pct === 0) return <XCircle className="w-4 h-4 text-[var(--coral)]" />
  if (pct === 100) return <CheckCircle2 className="w-4 h-4 text-[var(--state-ok)]" />
  if (pct === 0) return <span className="text-[var(--text-mute)] font-mono text-xs">—</span>
  return (
    <div className="mprog">
      <span style={{ width: `${pct}%` }} />
    </div>
  )
}

const RESULT_PILL: Record<DeployRow['result'], { cls: string; icon: typeof CheckCircle2; label: string }> = {
  secured: { cls: 'pill-ok', icon: CheckCircle2, label: 'Secured' },
  rollback: { cls: 'pill-crit', icon: RotateCcw, label: 'Rolled back' },
  installing: { cls: 'pill-info', icon: Loader, label: 'Installing' },
  queued: { cls: 'pill-neutral', icon: Clock, label: 'Queued' },
}

/** Static demo log lines — the sequence a real MCP session would print for this CVE. */
function mcpLog(cve: CveDetail): { t: string; l: 'OK' | 'INFO'; line: string }[] {
  const v = cve.versions[0]
  return [
    { t: '18:04:12', l: 'OK', line: `op:show system info · fw-nyc-edge-04 → sw-version=${v}-h3` },
    { t: '18:03:47', l: 'OK', line: 'op:validate patch signature · sha256 match' },
    { t: '18:03:44', l: 'OK', line: 'kg:run-assertions · 42/42 pass' },
    { t: '18:02:11', l: 'OK', line: 'op:request restart system · fw-nyc-edge-04' },
    { t: '18:01:58', l: 'OK', line: `op:request system software install version=${v}-h3` },
    { t: '17:41:02', l: 'INFO', line: `panorama:query feature-active → ${fmtInt(cve.immediate)} rows` },
    { t: '17:41:00', l: 'INFO', line: `panorama:content-update-push ${cve.stages.remediate.buildId} → dispatched` },
  ]
}

export function DeployTab({ cve, live }: { cve: CveDetail; live?: LiveCveExtras | null }) {
  const rows = useMemo(() => generateDeployRows(cve), [cve.id])
  const log = useMemo(() => mcpLog(cve), [cve])
  const pctComplete = cve.impacted === 0 ? 0 : (cve.patched / cve.impacted) * 100

  return (
    <div className="grid grid-cols-12 gap-4">
      {cve.rollback > 0 && (
        <article
          className="card card-glow p-5 col-span-12"
          style={{ borderColor: 'rgba(244,63,94,.4)', background: 'linear-gradient(90deg, rgba(244,63,94,.10), rgba(20,25,53,.85))' }}
        >
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl flex items-center justify-center bg-[rgba(244,63,94,.15)]">
              <RotateCcw className="w-5 h-5 text-[var(--coral)]" />
            </div>
            <div className="flex-1">
              <div className="text-sm font-display font-bold text-[var(--coral)]">
                {cve.rollback} device{cve.rollback === 1 ? '' : 's'} auto-rolled back
              </div>
              <div className="text-xs text-[var(--text-lo)]">
                Post-install Knowledge-Graph assertions failed; devices restored to prior version before regression could reach customer.
              </div>
            </div>
            <Link to="/threats" className="btn-action btn-isolate">
              View in Threat Queue
            </Link>
          </div>
        </article>
      )}

      <article className="card card-glow col-span-12 p-6">
        <div className="flex items-center justify-between mb-4">
          <div>
            <div className="text-xs uppercase tracking-widest text-[var(--text-lo)]">Fleet Targeting via Panorama · MCP</div>
            <div className="text-lg font-display font-bold mt-0.5">Impacted scope resolution</div>
          </div>
          <span className="pill pill-mcp">
            <TerminalSquare className="w-3 h-3" /> {live ? 'MCP · real call' : 'MCP live'}
          </span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="p-4 rounded-xl border border-[var(--border)] bg-[var(--bg-2)]/40">
            <div className="text-[10px] uppercase text-[var(--text-lo)] mb-1">Scope · SW version</div>
            <div className="font-display font-bold text-2xl tabular-nums">{fmtInt(cve.impacted)}</div>
            <div className="text-[11px] text-[var(--text-lo)] mt-1">devices on {cve.versions.join(' / ') || '—'}</div>
          </div>
          <div className="p-4 rounded-xl border" style={{ borderColor: 'rgba(244,63,94,.4)', background: 'rgba(244,63,94,.06)' }}>
            <div className="text-[10px] uppercase text-[var(--coral)] mb-1 flex items-center gap-1">
              <AlertTriangle className="w-3 h-3" /> Immediate
            </div>
            <div className="font-display font-bold text-2xl tabular-nums text-[var(--coral)]">{fmtInt(cve.immediate)}</div>
            <div className="text-[11px] text-[var(--text-lo)] mt-1">feature active → exploitable now</div>
            {!live && (
              <div className="mt-3 text-[11px]">
                <div className="text-[var(--text-lo)]">XPath</div>
                <div className="font-mono text-[10px] text-[var(--text-hi)] break-all mt-1 p-2 bg-[var(--bg-1)] rounded-lg">{cve.xpath}</div>
              </div>
            )}
          </div>
          <div className="p-4 rounded-xl border" style={{ borderColor: 'rgba(251,191,36,.4)', background: 'rgba(251,191,36,.05)' }}>
            <div className="text-[10px] uppercase text-[var(--amber)] mb-1 flex items-center gap-1">
              <Clock className="w-3 h-3" /> Scheduled
            </div>
            <div className="font-display font-bold text-2xl tabular-nums text-[var(--amber)]">{fmtInt(cve.scheduled)}</div>
            <div className="text-[11px] text-[var(--text-lo)] mt-1">feature inactive → latent risk</div>
            {!live && (
              <div className="mt-3 text-[11px]">
                <div className="text-[var(--text-lo)]">Next window</div>
                <div className="font-mono text-[var(--text-hi)] mt-1">Sat 2026-09-15 · 02:00 UTC</div>
              </div>
            )}
          </div>
        </div>
      </article>

      <article className="card card-glow col-span-12 xl:col-span-8 overflow-hidden">
        <header className="flex items-center justify-between p-5 pb-3">
          <div>
            <div className="text-xs uppercase tracking-widest text-[var(--text-lo)]">{live ? 'Resolved Devices' : 'Per-device Queue'}</div>
            <div className="text-sm font-display font-bold mt-0.5">
              {live
                ? `${fmtInt(live.devices.length)} devices resolved via Panorama · ${fmtInt(cve.patched)} patched`
                : `Immediate tier · ${fmtInt(cve.immediate)} devices · ${pctComplete.toFixed(0)}% complete`}
            </div>
          </div>
        </header>
        {live ? (
          live.devices.length === 0 ? (
            <div className="p-6 text-center text-sm text-[var(--text-lo)]">Waiting for the resolve phase to report devices…</div>
          ) : (
            <>
              <div className="overflow-auto max-h-[480px]">
                <table className="data">
                  <thead>
                    <tr><th>Serial</th><th>Priority</th></tr>
                  </thead>
                  <tbody>
                    {live.devices.map((d) => (
                      <tr key={d.serial}>
                        <td className="mono">{d.serial}</td>
                        <td>
                          <span className={`pill ${d.priority === 'active' ? 'pill-crit' : 'pill-med'}`}>
                            {d.priority === 'active' ? 'exploitable' : 'latent'}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="px-5 py-3 text-[11px] text-[var(--text-mute)] border-t border-[var(--border)]">
                Per-device pre/install/post-check status isn't reported individually by the current orchestrator — only the aggregate
                patched count above.
              </div>
            </>
          )
        ) : (
          <div className="overflow-auto max-h-[520px]">
            <table className="data">
              <thead>
                <tr>
                  <th>Serial</th><th>Hostname</th><th>Model</th><th>Version</th>
                  <th>Pre-check</th><th>Install</th><th>Post-check</th><th>Result</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((d) => {
                  const res = RESULT_PILL[d.result]
                  const ResIcon = res.icon
                  return (
                    <tr key={d.sn}>
                      <td className="mono">{d.sn}</td>
                      <td>{d.host}</td>
                      <td className="mono text-[var(--text-lo)]">{d.model}</td>
                      <td className="mono">{d.ver}</td>
                      <td><StageCell pct={d.pre} result={d.result} /></td>
                      <td><StageCell pct={d.ins} result={d.result} /></td>
                      <td><StageCell pct={d.post} result={d.result} /></td>
                      <td>
                        <span className={`pill ${res.cls}`}>
                          <ResIcon className="w-3 h-3" /> {res.label}
                        </span>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </article>

      <article className="card card-glow col-span-12 xl:col-span-4 overflow-hidden">
        <header className="p-4 border-b border-[var(--border)] flex items-center justify-between">
          <div className="flex items-center gap-2">
            <TerminalSquare className="w-4 h-4 text-[var(--amber)]" />
            <div className="text-sm font-display font-bold">{live ? 'Live pipeline log' : 'MCP · XML API log'}</div>
          </div>
          <span className="pill pill-mcp">live</span>
        </header>
        <div className="font-mono text-[11px] p-3 space-y-1 max-h-[520px] overflow-y-auto bg-[#0a0e14]">
          {live ? (
            live.log.length === 0 ? (
              <div className="text-[var(--text-mute)] p-2">No events yet.</div>
            ) : (
              [...live.log].reverse().map((entry, i) => (
                <div key={i} className="flex gap-2">
                  <span className="text-[var(--text-mute)]">{new Date(entry.ts).toLocaleTimeString('en-GB', { hour12: false })}</span>
                  {entry.phase && <span style={{ color: 'var(--primary-2)', minWidth: '5.5rem' }}>[{entry.phase}]</span>}
                  <span className="text-[var(--text-hi)] break-all">{entry.detail}</span>
                </div>
              ))
            )
          ) : (
            log.map((entry, i) => (
              <div key={i} className="flex gap-2">
                <span className="text-[var(--text-mute)]">{entry.t}</span>
                <span style={{ color: entry.l === 'OK' ? 'var(--state-ok)' : 'var(--primary-2)', minWidth: '2.5rem' }}>[{entry.l}]</span>
                <span className="text-[var(--text-hi)] break-all">{entry.line}</span>
              </div>
            ))
          )}
        </div>
      </article>
    </div>
  )
}

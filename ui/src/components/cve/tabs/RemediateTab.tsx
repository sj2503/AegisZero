import { useMemo } from 'react'
import { Doughnut } from 'react-chartjs-2'
import type { ChartOptions } from 'chart.js'
import { CheckCircle2, Circle, Download, ExternalLink, GitBranch, Loader, Sparkles } from 'lucide-react'
import '@/components/charts/chartTheme'
import type { CveDetail } from '@/types/domain'
import type { LiveCveExtras } from '@/services/liveAdapters'

const JENKINS_STAGES = ['Compile 11.0.x', 'Compile 11.1.x', 'Unit tests', 'Package signing', 'Publish to update-server', 'Notify orchestrator']

function KgCoverageRing({ pct }: { pct: number }) {
  const data = useMemo(() => ({ datasets: [{ data: [pct, 100 - pct], backgroundColor: ['#4ade80', '#2b3266'], borderWidth: 0 }] }), [pct])
  const options = useMemo<ChartOptions<'doughnut'>>(
    () => ({ plugins: { legend: { display: false }, tooltip: { enabled: false } }, cutout: '75%', maintainAspectRatio: false, animation: false }),
    [],
  )
  return (
    <div className="relative w-24 h-24 flex-shrink-0">
      <div className="chart-box" style={{ height: '100%' }}>
        <Doughnut data={data} options={options} />
      </div>
      <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
        <div className="font-display font-bold text-xl text-[var(--state-ok)]">{pct}%</div>
        <div className="text-[9px] text-[var(--text-lo)]">coverage</div>
      </div>
    </div>
  )
}

export function RemediateTab({ cve, live }: { cve: CveDetail; live?: LiveCveExtras | null }) {
  const rm = cve.stages.remediate
  const jenkinsDone = rm.jenkins === 'done'
  const doneCount = jenkinsDone ? JENKINS_STAGES.length : rm.jenkins === 'building' ? 3 : 0
  const kgPct = rm.kgPct ?? 0

  return (
    <div className="grid grid-cols-12 gap-4">
      <article className="card card-glow col-span-12 xl:col-span-8 p-0 overflow-hidden">
        {live ? (
          <>
            <header className="flex items-center justify-between p-5 border-b border-[var(--border)]">
              <div>
                <div className="text-xs uppercase tracking-widest text-[var(--text-lo)]">Patch — live run</div>
                <div className="text-sm font-display font-bold mt-0.5">
                  {live.patchType ? `${live.patchType} patch` : 'Awaiting patch generation'}
                </div>
              </div>
              {live.commitUrl && (
                <a href={live.commitUrl} target="_blank" rel="noreferrer" className="btn-action">
                  <GitBranch className="w-3 h-3" /> View commit <ExternalLink className="w-3 h-3" />
                </a>
              )}
            </header>
            <div className="p-5">
              <div className="grid grid-cols-2 gap-3 mb-4">
                <div className="p-3 rounded-xl bg-[var(--bg-2)]">
                  <div className="text-[10px] uppercase text-[var(--text-lo)]">Commit</div>
                  <div className="text-sm font-mono mt-1 truncate">{live.commitId ?? '—'}</div>
                </div>
                <div className="p-3 rounded-xl bg-[var(--bg-2)]">
                  <div className="text-[10px] uppercase text-[var(--text-lo)]">Patch type</div>
                  <div className="text-sm mt-1">{live.patchType ?? '—'}</div>
                </div>
              </div>
              <div className="p-4 rounded-xl bg-[var(--bg-2)]" style={{ borderLeft: '4px solid var(--primary)' }}>
                <div className="text-[10px] uppercase text-[var(--primary-2)] font-semibold mb-1">Note</div>
                <div className="text-sm text-[var(--text-hi)] leading-relaxed">{cve.aiReasoning}</div>
              </div>
            </div>
          </>
        ) : (
          <>
            <header className="flex items-center justify-between p-5 border-b border-[var(--border)]">
              <div>
                <div className="text-xs uppercase tracking-widest text-[var(--text-lo)]">AI-Generated Patch</div>
                <div className="text-sm font-display font-bold font-mono mt-0.5">{cve.file}</div>
              </div>
              <div className="flex items-center gap-3 text-[11px]">
                <span className="text-[var(--state-ok)]">+8</span>
                <span className="text-[var(--coral)]">−4</span>
                <span className="text-[var(--text-lo)]">4 files</span>
                <button type="button" className="btn-action">
                  <Download className="w-3 h-3" /> .diff
                </button>
              </div>
            </header>
            <div className="bg-[#0a0e14] py-1 max-h-[420px] overflow-y-auto">
              <div className="diff-hunk">@@ -{cve.line - 4},10 +{cve.line - 4},14 @@ {cve.file}</div>
              <div className="diff-line diff-ctx"><div className="ln">{cve.line - 1}</div><div className="sign"> </div><div className="code">{'// context line…'}</div></div>
              <div className="diff-line diff-del"><div className="ln">{cve.line}</div><div className="sign">-</div><div className="code">{'// vulnerable path — see AI Reasoning'}</div></div>
              <div className="diff-line diff-del"><div className="ln">{cve.line + 1}</div><div className="sign">-</div><div className="code">{'// (branch executed without safety check)'}</div></div>
              <div className="diff-line diff-add"><div className="ln">{cve.line}</div><div className="sign">+</div><div className="code">{`/* ${cve.id}: safety check inserted */`}</div></div>
              <div className="diff-line diff-add"><div className="ln">{cve.line + 1}</div><div className="sign">+</div><div className="code">{'// (guard verifies invariant before branch)'}</div></div>
              <div className="diff-line diff-ctx"><div className="ln">{cve.line + 3}</div><div className="sign"> </div><div className="code">{'// context line…'}</div></div>
            </div>
            <div className="p-4 border-t border-[var(--border)] bg-[var(--bg-2)]/40">
              <div className="text-[10px] uppercase text-[var(--primary-2)] font-semibold mb-1 flex items-center gap-1">
                <Sparkles className="w-3 h-3" /> AI Reasoning
              </div>
              <div className="text-sm text-[var(--text-hi)] leading-relaxed">{cve.aiReasoning}</div>
            </div>
          </>
        )}
      </article>

      <div className="col-span-12 xl:col-span-4 flex flex-col gap-4">
        <article className="card card-glow p-5">
          <div className="flex items-center justify-between mb-3">
            <div>
              <div className="text-xs uppercase tracking-widest text-[var(--text-lo)]">Knowledge Graph</div>
              <div className="text-sm font-display font-bold mt-0.5">Blast radius via AST</div>
            </div>
            <span className="pill pill-ok">
              <CheckCircle2 className="w-3 h-3" /> Built
            </span>
          </div>

          {live ? (
            <>
              {live.impactedSurfaces && live.impactedSurfaces.length > 0 ? (
                <div className="flex flex-wrap gap-1.5">
                  {live.impactedSurfaces.map((s) => (
                    <span key={s} style={{ display: 'inline-flex', padding: '.2rem .55rem', borderRadius: 8, background: 'var(--bg-2)', fontSize: 11, fontFamily: 'IBM Plex Mono, monospace', color: 'var(--primary-2)' }}>
                      {s}
                    </span>
                  ))}
                </div>
              ) : (
                <div className="text-xs text-[var(--text-lo)]">Waiting for the knowledge-graph phase to report impacted surfaces…</div>
              )}
              {live.graphUrl && (
                <a
                  href={live.graphUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-4 w-full btn-action justify-center"
                  style={{ background: 'rgba(139,92,246,.15)', color: 'var(--primary-2)', borderColor: 'rgba(139,92,246,.35)' }}
                >
                  <GitBranch className="w-3.5 h-3.5" /> Open full graph <ExternalLink className="w-3 h-3" />
                </a>
              )}
            </>
          ) : (
            <>
              <div className="flex items-center gap-4">
                <KgCoverageRing pct={kgPct} />
                <div className="flex-1 text-xs space-y-1.5">
                  <div className="flex justify-between"><span className="text-[var(--text-lo)]">Nodes touched</span><span className="font-mono font-semibold">{Math.round(kgPct * 0.53)}</span></div>
                  <div className="flex justify-between"><span className="text-[var(--text-lo)]">Edges traversed</span><span className="font-mono font-semibold">{Math.round(kgPct * 1.44)}</span></div>
                  <div className="flex justify-between"><span className="text-[var(--text-lo)]">Assertions written</span><span className="font-mono font-semibold text-[var(--state-ok)]">{Math.round(kgPct * 0.47)}</span></div>
                </div>
              </div>
              <button
                type="button"
                className="mt-4 w-full btn-action justify-center"
                style={{ background: 'rgba(139,92,246,.15)', color: 'var(--primary-2)', borderColor: 'rgba(139,92,246,.35)' }}
              >
                <GitBranch className="w-3.5 h-3.5" /> Open full graph <ExternalLink className="w-3 h-3" />
              </button>
            </>
          )}
        </article>

        <article className="card card-glow p-5 flex-1">
          <div className="flex items-center justify-between mb-3">
            <div>
              <div className="text-xs uppercase tracking-widest text-[var(--text-lo)]">Jenkins Publish</div>
              <div className="text-sm font-display font-bold mt-0.5">
                Build <span className="font-mono text-[var(--primary-2)]">{rm.buildId ?? '—'}</span>
              </div>
            </div>
            <span className={`pill ${jenkinsDone ? 'pill-ok' : rm.jenkins === 'building' ? 'pill-info' : 'pill-neutral'}`}>
              {jenkinsDone ? <CheckCircle2 className="w-3 h-3" /> : rm.jenkins === 'building' ? <Loader className="w-3 h-3" /> : <Circle className="w-3 h-3" />}
              {jenkinsDone ? 'Published' : rm.jenkins === 'building' ? 'Building' : 'Queued'}
            </span>
          </div>

          {live ? (
            <div className="text-xs space-y-2">
              <div className="flex justify-between p-2 rounded-lg bg-[var(--bg-2)]">
                <span className="text-[var(--text-lo)]">Patch version</span>
                <span className="font-mono">{live.patchVersion ?? '—'}</span>
              </div>
              {live.jenkinsStages && live.jenkinsStages.length > 0 ? (
                <div className="space-y-2 pt-1">
                  {live.jenkinsStages.map((stage) => {
                    const s = stage.status.toUpperCase()
                    const done = s === 'SUCCESS'
                    const active = s === 'IN_PROGRESS'
                    const failed = s === 'FAILED' || s === 'ABORTED' || s === 'UNSTABLE'
                    return (
                      <div
                        key={stage.id || stage.name}
                        className={`flex items-center gap-3 p-2 rounded-lg ${active ? 'bg-[rgba(139,92,246,.10)] border border-[rgba(139,92,246,.30)]' : 'bg-[var(--bg-2)]'} ${!done && !active && !failed ? 'opacity-60' : ''}`}
                      >
                        {done ? (
                          <CheckCircle2 className="w-4 h-4 text-[var(--state-ok)]" />
                        ) : active ? (
                          <div className="w-4 h-4 rounded-full border-2 border-[var(--primary-2)] border-t-transparent spin" />
                        ) : failed ? (
                          <Circle className="w-4 h-4 text-[var(--coral)]" />
                        ) : (
                          <Circle className="w-4 h-4 text-[var(--text-mute)]" />
                        )}
                        <div className="flex-1 min-w-0">
                          <div className="text-[var(--text-hi)] truncate">{stage.name}</div>
                        </div>
                      </div>
                    )
                  })}
                </div>
              ) : (
                <div className="text-[var(--text-mute)]">Waiting for Jenkins pipeline stages…</div>
              )}
            </div>
          ) : (
            <div className="space-y-2 text-xs">
              {JENKINS_STAGES.map((s, i) => {
                const done = i < doneCount
                const active = i === doneCount && rm.jenkins === 'building'
                return (
                  <div
                    key={s}
                    className={`flex items-center gap-3 p-2 rounded-lg ${active ? 'bg-[rgba(139,92,246,.10)] border border-[rgba(139,92,246,.30)]' : 'bg-[var(--bg-2)]'} ${!done && !active ? 'opacity-60' : ''}`}
                  >
                    {done ? (
                      <CheckCircle2 className="w-4 h-4 text-[var(--state-ok)]" />
                    ) : active ? (
                      <div className="w-4 h-4 rounded-full border-2 border-[var(--primary-2)] border-t-transparent spin" />
                    ) : (
                      <Circle className="w-4 h-4 text-[var(--text-mute)]" />
                    )}
                    <div className="flex-1">
                      <div className="text-[var(--text-hi)]">{s}</div>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </article>
      </div>
    </div>
  )
}

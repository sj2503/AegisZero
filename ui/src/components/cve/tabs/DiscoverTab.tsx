import { Info, Sparkles } from 'lucide-react'
import type { CveDetail } from '@/types/domain'
import type { LiveCveExtras } from '@/services/liveAdapters'

/** Fixed decorative scan-context numbers — flavor around the real per-CVE data. */
const SCAN_META = {
  scanId: '#4,182',
  repoRef: 'panos-main @ a4f218e',
  filesScanned: '29,610',
  scannerFpr: '12.7%',
}

export function DiscoverTab({ cve, live }: { cve: CveDetail; live?: LiveCveExtras | null }) {
  return (
    <div className="grid grid-cols-12 gap-4">
      <article className="card card-glow col-span-12 xl:col-span-5 p-6">
        <div className="text-xs uppercase tracking-widest text-[var(--text-lo)]">{live ? 'Nightly Scanner · live run' : 'Nightly Scanner'}</div>
        <div className="text-lg font-display font-bold mt-1">
          {live ? (
            <>
              Backend run · <span className="font-mono text-[var(--primary-2)]">backend/vuln-scanner</span>
            </>
          ) : (
            <>
              Scan {SCAN_META.scanId} · <span className="font-mono text-[var(--primary-2)]">{SCAN_META.repoRef}</span>
            </>
          )}
        </div>
        <div className="grid grid-cols-2 gap-3 mt-4">
          <div className="p-3 rounded-xl bg-[var(--bg-2)]">
            <div className="text-[10px] uppercase text-[var(--text-lo)]">Detected</div>
            <div className="text-sm font-mono mt-1">{cve.detectedAt}</div>
          </div>
          <div className="p-3 rounded-xl bg-[var(--bg-2)]">
            <div className="text-[10px] uppercase text-[var(--text-lo)]">{live ? 'Connection' : 'Findings this scan'}</div>
            <div className="text-sm mt-1">{live ? live.connection : '2 (this + 1 other)'}</div>
          </div>
          <div className="p-3 rounded-xl bg-[var(--bg-2)]">
            <div className="text-[10px] uppercase text-[var(--text-lo)]">{live ? 'Severity' : 'Files scanned'}</div>
            <div className="text-sm font-mono mt-1">{live ? cve.sev : SCAN_META.filesScanned}</div>
          </div>
          <div className="p-3 rounded-xl bg-[var(--bg-2)]">
            <div className="text-[10px] uppercase text-[var(--text-lo)]">{live ? 'CVSS' : 'Scanner FPR'}</div>
            <div className="text-sm font-mono mt-1 text-[var(--state-ok)]">{live ? cve.cvss.toFixed(1) : SCAN_META.scannerFpr}</div>
          </div>
        </div>

        {!live && (
          <div className="mt-5">
            <div className="text-[10px] uppercase text-[var(--text-lo)] mb-2">CVSS · attack characteristics</div>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div className="p-2.5 rounded-lg bg-[var(--bg-2)]"><span className="text-[var(--text-lo)]">Attack vector</span><div className="font-mono mt-0.5">Network</div></div>
              <div className="p-2.5 rounded-lg bg-[var(--bg-2)]"><span className="text-[var(--text-lo)]">Complexity</span><div className="font-mono mt-0.5">Low</div></div>
              <div className="p-2.5 rounded-lg bg-[var(--bg-2)]"><span className="text-[var(--text-lo)]">Auth required</span><div className="font-mono mt-0.5 text-[var(--coral)]">None</div></div>
              <div className="p-2.5 rounded-lg bg-[var(--bg-2)]"><span className="text-[var(--text-lo)]">C / I / A impact</span><div className="font-mono mt-0.5">H / H / H</div></div>
            </div>
          </div>
        )}

        {live && (
          <div className="mt-5 text-[11px] text-[var(--text-lo)]">
            Feature XPath: <span className="font-mono text-[var(--text-hi)] break-all">{cve.xpath || '—'}</span>
          </div>
        )}
      </article>

      <article className="card card-glow col-span-12 xl:col-span-7 p-6">
        {live ? (
          <>
            <div className="flex items-center justify-between mb-3">
              <div className="text-xs uppercase tracking-widest text-[var(--text-lo)]">Affected code</div>
              <span className="pill pill-neutral">not exposed by a live run</span>
            </div>
            <div className="p-4 rounded-xl bg-[var(--bg-2)] flex items-start gap-3">
              <Info className="w-4 h-4 shrink-0 mt-0.5" style={{ color: 'var(--primary-2)' }} />
              <div className="text-sm text-[var(--text-hi)] leading-relaxed">{cve.aiAnalysis}</div>
            </div>
            <div className="mt-3 text-[11px] text-[var(--text-lo)]">
              Feature XPath: <span className="font-mono text-[var(--text-hi)] break-all">{cve.xpath || '—'}</span>
            </div>
          </>
        ) : (
          <>
            <div className="flex items-center justify-between mb-3">
              <div>
                <div className="text-xs uppercase tracking-widest text-[var(--text-lo)]">Affected code</div>
                <div className="text-lg font-display font-bold mt-1 font-mono">{cve.file}</div>
              </div>
              <span className="pill pill-crit">line {cve.line}</span>
            </div>
            <div className="bg-[#0a0e14] border border-[var(--border)] rounded-xl py-2 overflow-hidden">
              <div className="code-line"><div className="ln">{cve.line - 4}</div><div className="code">{'// context…'}</div></div>
              <div className="code-line"><div className="ln">{cve.line - 3}</div><div className="code">{'// …'}</div></div>
              <div className="code-line hit"><div className="ln">{cve.line}</div><div className="code">{'// ← vulnerable path (see AI Analysis)'}</div></div>
              <div className="code-line hit"><div className="ln">{cve.line + 1}</div><div className="code">{'// affected branch'}</div></div>
              <div className="code-line"><div className="ln">{cve.line + 3}</div><div className="code">{'// context…'}</div></div>
            </div>

            <div className="mt-4 p-4 rounded-xl bg-[var(--bg-2)]" style={{ borderLeft: '4px solid var(--primary)' }}>
              <div className="text-[10px] uppercase text-[var(--primary-2)] font-semibold mb-1 flex items-center gap-1">
                <Sparkles className="w-3 h-3" /> AI Analysis
              </div>
              <div className="text-sm text-[var(--text-hi)] leading-relaxed">{cve.aiAnalysis}</div>
            </div>

            <div className="mt-3 text-[11px] text-[var(--text-lo)]">
              Feature XPath: <span className="font-mono text-[var(--text-hi)] break-all">{cve.xpath}</span>
            </div>
          </>
        )}
      </article>
    </div>
  )
}

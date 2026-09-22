import { useEffect } from 'react'
import { X } from 'lucide-react'
import { useDrillModal } from './DrillModalContext'
import { getIcon } from '@/lib/icons'

/**
 * The one shared drill-down modal. Every "click a KPI / chart segment / heat
 * cell" interaction renders through here — see `DrillModalConfig` for the
 * body/footer/header contract each caller fills in.
 */
export function DrillModal() {
  const { config, close } = useDrillModal()

  useEffect(() => {
    if (!config) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [config, close])

  if (!config) return null
  const Icon = getIcon(config.icon)

  return (
    <div className="modal-backdrop" onClick={(e) => e.target === e.currentTarget && close()}>
      <div className="modal-panel">
        <header className="flex items-start justify-between p-5 border-b border-[var(--border)]">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl flex items-center justify-center" style={{ background: config.iconBg, color: config.iconColor }}>
              <Icon className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-display font-bold text-lg leading-tight">{config.title}</h3>
              <p className="text-xs text-[var(--text-lo)] mt-0.5">{config.subtitle}</p>
            </div>
          </div>
          <button type="button" className="modal-close" aria-label="Close" onClick={close}>
            <X className="w-4 h-4" />
          </button>
        </header>

        <div className="p-3 overflow-y-auto flex-1">
          {config.headerCols && (
            <div
              className="grid gap-2 mb-2 px-4 text-[10px] uppercase tracking-widest text-[var(--text-lo)] font-semibold"
              style={{ gridTemplateColumns: config.headerCols.template }}
            >
              {config.headerCols.cells.map((c, i) => (
                <div key={i} className={c.align === 'right' ? 'text-right' : undefined}>
                  {c.label}
                </div>
              ))}
            </div>
          )}
          <div id="modal-body">{config.body}</div>
        </div>

        <footer className="p-4 border-t border-[var(--border)] text-xs text-[var(--text-lo)] flex items-center justify-between">
          {config.footer}
        </footer>
      </div>
    </div>
  )
}

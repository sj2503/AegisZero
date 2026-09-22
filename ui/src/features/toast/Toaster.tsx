import { AlertTriangle, Check, Info, Loader2, X } from 'lucide-react'
import type { ToastPayload } from '@/types/console'
import { useToast } from './ToastContext'
import type { ActiveToast } from './ToastContext'

type ToastKind = ToastPayload['kind']

interface KindStyle {
  Icon: typeof Check
  bg: string
  color: string
  /** Only the info spinner animates. */
  iconClass?: string
}

const KIND_STYLES: Record<ToastKind, KindStyle> = {
  ok: { Icon: Check, bg: 'rgba(74,222,128,.15)', color: 'var(--state-ok)' },
  info: { Icon: Loader2, bg: 'rgba(139,92,246,.15)', color: 'var(--primary-2)', iconClass: 'spin' },
  neutral: { Icon: Info, bg: 'rgba(158,166,209,.10)', color: 'var(--text-lo)' },
  crit: { Icon: AlertTriangle, bg: 'rgba(244,63,94,.15)', color: 'var(--coral)' },
}

function ToastCard({ toast, onDismiss }: { toast: ActiveToast; onDismiss: (id: number) => void }) {
  const { Icon, bg, color, iconClass } = KIND_STYLES[toast.kind]

  return (
    <div
      className="card slide-in p-4 flex items-center gap-3 min-w-[280px]"
      style={{ boxShadow: '0 10px 40px rgba(0,0,0,.4)' }}
    >
      <div
        className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0"
        style={{ background: bg, color }}
      >
        <Icon className={iconClass ? `w-4 h-4 ${iconClass}` : 'w-4 h-4'} />
      </div>
      <div className="flex-1">
        <div className="text-sm font-semibold">{toast.title}</div>
        <div className="text-xs text-[var(--text-lo)]">{toast.message}</div>
      </div>
      <button
        type="button"
        aria-label="Dismiss notification"
        className="text-[var(--text-mute)] hover:text-[var(--text-hi)]"
        onClick={() => onDismiss(toast.id)}
      >
        <X className="w-3.5 h-3.5" />
      </button>
    </div>
  )
}

/**
 * Two stacked regions rather than one: critical toasts must interrupt screen
 * readers, everything else should wait its turn.
 */
export function Toaster() {
  const { toasts, dismiss } = useToast()

  // The regions stay mounted even when empty: a live region inserted into the
  // DOM together with its first message is frequently not announced at all.
  const critical = toasts.filter((t) => t.kind === 'crit')
  const polite = toasts.filter((t) => t.kind !== 'crit')

  return (
    <div className="fixed bottom-6 right-6 z-50 flex flex-col gap-2 items-end">
      <div role="status" aria-live="polite" className="flex flex-col gap-2 items-end">
        {polite.map((t) => (
          <ToastCard key={t.id} toast={t} onDismiss={dismiss} />
        ))}
      </div>
      <div role="alert" aria-live="assertive" className="flex flex-col gap-2 items-end">
        {critical.map((t) => (
          <ToastCard key={t.id} toast={t} onDismiss={dismiss} />
        ))}
      </div>
    </div>
  )
}

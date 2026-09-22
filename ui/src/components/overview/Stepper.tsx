import { Check, X } from 'lucide-react'
import { STAGE_META } from '@/lib/stages'
import { getIcon } from '@/lib/icons'
import type { CveStages } from '@/types/domain'

/** The 4-node Discover → Remediate → Deploy → Notify progress strip. */
export function Stepper({ stages }: { stages: CveStages }) {
  return (
    <div className="stepper">
      {STAGE_META.map(({ key, label, icon }) => {
        const s = stages[key]
        const Icon = getIcon(icon)
        const isActive = s.status === 'active'
        return (
          <div key={key} className={`step ${s.status}`}>
            <div className="step-line" />
            <div className="step-node">
              {isActive ? (
                <div className="w-4 h-4 rounded-full border-2 border-current border-t-transparent spin" />
              ) : s.status === 'done' ? (
                <Check className="w-4 h-4" />
              ) : s.status === 'fail' ? (
                <X className="w-4 h-4" />
              ) : s.status === 'warn' ? (
                (() => {
                  const Warn = getIcon('alert-triangle')
                  return <Warn className="w-4 h-4" />
                })()
              ) : (
                <Icon className="w-4 h-4" />
              )}
            </div>
            <div className="step-label">{label}</div>
            <div className="step-meta">{s.ts || ''}</div>
            {isActive && typeof s.progress === 'number' && (
              <div className="step-prog">
                <span style={{ width: `${s.progress}%` }} />
              </div>
            )}
            {s.detail && (
              <div className="step-meta" style={{ fontFamily: "'Manrope Variable', sans-serif", fontSize: '.62rem', marginTop: '.2rem', maxWidth: 120, lineHeight: 1.2 }}>
                {s.detail}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

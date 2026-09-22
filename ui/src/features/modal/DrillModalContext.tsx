import { createContext, useCallback, useContext, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import type { DrillHeaderCols } from '@/types/domain'

export interface DrillModalConfig {
  title: string
  subtitle: string
  icon: string
  iconColor: string
  iconBg: string
  /** null hides the column header row entirely (used by the firewall detail modal). */
  headerCols: DrillHeaderCols | null
  body: ReactNode
  footer: ReactNode
}

interface DrillModalContextValue {
  config: DrillModalConfig | null
  open: (config: DrillModalConfig) => void
  close: () => void
}

const DrillModalContext = createContext<DrillModalContextValue | null>(null)

export function DrillModalProvider({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<DrillModalConfig | null>(null)

  const open = useCallback((c: DrillModalConfig) => setConfig(c), [])
  const close = useCallback(() => setConfig(null), [])

  const value = useMemo(() => ({ config, open, close }), [config, open, close])
  return <DrillModalContext.Provider value={value}>{children}</DrillModalContext.Provider>
}

export function useDrillModal(): DrillModalContextValue {
  const ctx = useContext(DrillModalContext)
  if (!ctx) throw new Error('useDrillModal must be used inside <DrillModalProvider>')
  return ctx
}

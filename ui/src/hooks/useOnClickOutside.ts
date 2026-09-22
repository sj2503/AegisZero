import { useEffect } from 'react'
import type { RefObject } from 'react'

/**
 * Closes a popover/dropdown/panel when the user clicks (or taps) outside it.
 * Shared by the user menu, global search, notification bell and filter popover.
 */
export function useOnClickOutside(ref: RefObject<HTMLElement | null>, handler: () => void, active: boolean): void {
  useEffect(() => {
    if (!active) return
    const listener = (e: MouseEvent) => {
      const el = ref.current
      if (!el || el.contains(e.target as Node)) return
      handler()
    }
    document.addEventListener('mousedown', listener)
    return () => document.removeEventListener('mousedown', listener)
  }, [ref, handler, active])
}

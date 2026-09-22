/**
 * Top bar.
 *
 * Deliberately minimal — the reference gives every page its own heading (the
 * Overview hero, a CVE/customer breadcrumb, section headers), so the topbar
 * carries only what is global: search and notifications.
 */
import { GlobalSearch } from '@/components/search/GlobalSearch'
import { NotificationBell } from '@/components/notifications/NotificationBell'

export function Topbar() {
  return (
    <header className="sticky top-0 z-30 bg-[var(--bg-0)]/85 backdrop-blur border-b border-[var(--border)]">
      <div className="flex items-center gap-4 px-6 h-16">
        <div className="flex-1" />
        <GlobalSearch />
        <NotificationBell />
      </div>
    </header>
  )
}

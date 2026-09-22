import { useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Bell, BellOff, CheckCheck } from 'lucide-react'
import { useAsync } from '@/hooks/useAsync'
import { useOnClickOutside } from '@/hooks/useOnClickOutside'
import { consoleApi } from '@/services/consoleApi'
import { getIcon } from '@/lib/icons'
import type { NotifLevel, NotificationItem } from '@/types/domain'

type Tab = 'all' | NotifLevel

const TABS: { id: Tab; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'crit', label: 'Critical' },
  { id: 'notable', label: 'Notable' },
  { id: 'info', label: 'Info' },
]

function notifStyle(level: NotifLevel): { bg: string; c: string } {
  if (level === 'crit') return { bg: 'rgba(244,63,94,.15)', c: 'var(--coral)' }
  if (level === 'notable') return { bg: 'rgba(251,146,60,.15)', c: 'var(--sev-high)' }
  return { bg: 'rgba(139,92,246,.12)', c: 'var(--primary-2)' }
}

export function NotificationBell() {
  const navigate = useNavigate()
  const { data, loading } = useAsync<NotificationItem[]>(() => consoleApi.getNotifications())
  const [items, setItems] = useState<NotificationItem[] | null>(null)
  const [open, setOpen] = useState(false)
  const [tab, setTab] = useState<Tab>('all')
  const wrapRef = useRef<HTMLDivElement>(null)

  // Seed local (mutable, read/unread-tracking) state once the fetch resolves.
  const live = items ?? data
  if (data && items === null) setItems(data)

  useOnClickOutside(wrapRef, () => setOpen(false), open)

  const unreadCount = live?.filter((n) => n.unread).length ?? 0
  const counts = useMemo(() => {
    const list = live ?? []
    return {
      all: list.length,
      crit: list.filter((n) => n.level === 'crit').length,
      notable: list.filter((n) => n.level === 'notable').length,
      info: list.filter((n) => n.level === 'info').length,
    }
  }, [live])

  const filtered = (live ?? []).filter((n) => tab === 'all' || n.level === tab)

  const openItem = (n: NotificationItem) => {
    setItems((list) => (list ?? []).map((x) => (x.id === n.id ? { ...x, unread: false } : x)))
    setOpen(false)
    navigate(n.route)
  }

  const markAllRead = () => {
    setItems((list) => (list ?? []).map((x) => ({ ...x, unread: false })))
  }

  return (
    <div className="bell-wrap" ref={wrapRef}>
      <button type="button" className="bell-btn" aria-label="Notifications" onClick={() => setOpen((o) => !o)}>
        <Bell className="w-4 h-4 text-[var(--text-lo)]" />
        {unreadCount > 0 && <span className="bell-dot">{unreadCount > 99 ? '99+' : unreadCount}</span>}
      </button>

      {open && (
        <div className="bell-panel">
          <header>
            <div>
              <div className="font-display font-bold text-sm">Notifications</div>
              <div className="text-[10px] text-[var(--text-lo)]">
                <span>{unreadCount}</span> unread · streaming from AegisZero
              </div>
            </div>
            <button type="button" className="btn-action" onClick={markAllRead}>
              <CheckCheck className="w-3 h-3" /> Mark all read
            </button>
          </header>

          <div className="bell-tabs">
            {TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                className={tab === t.id ? 'bell-tab active' : 'bell-tab'}
                onClick={() => setTab(t.id)}
              >
                {t.label} <span className="n">{counts[t.id]}</span>
              </button>
            ))}
          </div>

          <div className="bell-list">
            {loading && !live ? (
              <div className="p-3 space-y-2">
                {[0, 1, 2].map((i) => (
                  <div key={i} className="skeleton h-12 rounded-lg" />
                ))}
              </div>
            ) : filtered.length === 0 ? (
              <div className="bell-empty">
                <BellOff className="w-6 h-6 inline mb-2" />
                <div>No {tab === 'all' ? '' : tab} notifications</div>
              </div>
            ) : (
              filtered.map((n) => {
                const Icon = getIcon(n.icon)
                const s = notifStyle(n.level)
                return (
                  <div key={n.id} className={n.unread ? 'bell-item unread' : 'bell-item'} onClick={() => openItem(n)}>
                    <div className="icon-box" style={{ background: s.bg, color: s.c }}>
                      <Icon className="w-4 h-4" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-start justify-between gap-2">
                        <div className="title">{n.title}</div>
                        <div className="time">{n.time}</div>
                      </div>
                      <div className="msg">{n.msg}</div>
                    </div>
                  </div>
                )
              })
            )}
          </div>

          <div style={{ padding: '.6rem 1rem', borderTop: '1px solid var(--border)', textAlign: 'center' }}>
            <button
              type="button"
              className="text-[11px] text-[var(--primary-2)] hover:underline bg-transparent border-0 cursor-pointer"
              onClick={() => {
                setOpen(false)
                navigate('/threats')
              }}
            >
              Open full Threat Queue →
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

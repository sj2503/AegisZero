import { useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { ChevronUp, LayoutDashboard, LogOut, Palette, Settings, ShieldCheck, Siren, User } from 'lucide-react'
import { useOnClickOutside } from '@/hooks/useOnClickOutside'
import { useToast } from '@/features/toast/ToastContext'

interface NavEntry {
  route: string
  label: string
  Icon: typeof LayoutDashboard
  count?: string
  countColor?: string
}

/** Which sidebar item stays lit while on a detail page the sidebar has no entry for. */
function activeRouteFor(pathname: string): string {
  if (pathname.startsWith('/cve/')) return '/'
  if (pathname.startsWith('/customer/')) return '/threats'
  if (pathname === '/threats' || pathname === '/settings') return pathname
  return '/'
}

export function Sidebar({ threatCount, activeCveCount }: { threatCount: number; activeCveCount: number }) {
  const location = useLocation()
  const active = activeRouteFor(location.pathname)
  const { toast } = useToast()

  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)
  useOnClickOutside(menuRef, () => setMenuOpen(false), menuOpen)

  const items: NavEntry[] = [
    { route: '/', label: 'Overview', Icon: LayoutDashboard, count: `${activeCveCount} CVE` },
    { route: '/threats', label: 'Threat Queue', Icon: Siren, count: String(threatCount), countColor: 'var(--coral)' },
  ]

  const userAct = (action: 'profile' | 'theme' | 'logout') => {
    setMenuOpen(false)
    if (action === 'logout') toast({ kind: 'crit', title: 'Logging out…', message: 'Session ended · redirecting to sign-in' })
    else if (action === 'profile') toast({ kind: 'info', title: 'Profile', message: 'Profile settings coming soon' })
    else toast({ kind: 'info', title: 'Appearance', message: 'Dark theme active · light mode coming soon' })
  }

  return (
    <aside className="sidebar hidden lg:flex flex-col shrink-0">
      <div className="p-5 border-b border-[var(--border)]">
        <Link to="/" className="flex items-center gap-3">
          <div
            className="w-10 h-10 rounded-xl flex items-center justify-center shrink-0"
            style={{ background: 'linear-gradient(135deg,var(--primary),var(--cyan))' }}
          >
            <ShieldCheck className="w-5 h-5 text-white" />
          </div>
          <div className="min-w-0">
            <div className="font-display font-bold text-lg leading-none">AegisZero</div>
            <div className="text-[10px] uppercase tracking-widest text-[var(--text-mute)] mt-1">Ops Console · v1.4</div>
          </div>
        </Link>
      </div>

      <nav className="nav-section" aria-label="Primary">
        <div className="flex flex-col gap-1">
          {items.map(({ route, label, Icon, count, countColor }) => {
            const isActive = active === route
            return (
              <Link
                key={route}
                to={route}
                className={isActive ? 'nav-item active' : 'nav-item'}
                aria-current={isActive ? 'page' : undefined}
              >
                <Icon className="w-4 h-4" />
                <span>{label}</span>
                {count !== undefined && (
                  <span className="count" style={countColor ? { color: countColor } : undefined}>
                    {count}
                  </span>
                )}
              </Link>
            )
          })}
          <Link
            to="/settings"
            className={active === '/settings' ? 'nav-item active' : 'nav-item'}
            aria-current={active === '/settings' ? 'page' : undefined}
          >
            <Settings className="w-4 h-4" />
            <span>Settings</span>
          </Link>
        </div>
      </nav>

      <div className="flex-1" />

      <div className="p-3 border-t border-[var(--border)] mt-4 relative" ref={menuRef}>
        <button
          type="button"
          className="w-full flex items-center gap-3 p-3 rounded-xl bg-[var(--bg-2)] hover:bg-[var(--bg-3)] transition text-left"
          aria-haspopup="true"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((o) => !o)}
        >
          <div
            className="w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold text-white shrink-0"
            style={{ background: 'linear-gradient(135deg,var(--cyan),var(--primary))' }}
          >
            RB
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-xs font-semibold truncate">R. Bhosale</div>
            <div className="text-[10px] text-[var(--text-lo)] truncate">Product Manager</div>
          </div>
          <ChevronUp className="w-3.5 h-3.5 text-[var(--text-lo)] shrink-0" />
        </button>

        {menuOpen && (
          <div
            className="absolute bottom-full left-3 right-3 mb-2 rounded-xl border border-[var(--border-hi)] backdrop-blur p-1.5 z-50"
            style={{ background: 'linear-gradient(180deg,rgba(28,33,68,.98),rgba(20,25,53,.98))', boxShadow: '0 10px 40px rgba(0,0,0,.5)' }}
          >
            <button type="button" className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg hover:bg-[var(--bg-2)] text-left" onClick={() => userAct('profile')}>
              <User className="w-4 h-4 text-[var(--text-lo)]" />
              <span className="text-xs text-[var(--text-hi)]">Profile</span>
            </button>
            <button type="button" className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg hover:bg-[var(--bg-2)] text-left" onClick={() => userAct('theme')}>
              <Palette className="w-4 h-4 text-[var(--text-lo)]" />
              <span className="text-xs text-[var(--text-hi)]">Appearance</span>
            </button>
            <div className="h-px bg-[var(--border)] my-1" />
            <button
              type="button"
              className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg hover:bg-[rgba(244,63,94,.10)] text-left"
              onClick={() => userAct('logout')}
            >
              <LogOut className="w-4 h-4 text-[var(--coral)]" />
              <span className="text-xs text-[var(--coral)] font-semibold">Log out</span>
            </button>
          </div>
        )}
      </div>
    </aside>
  )
}

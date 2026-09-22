import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Search } from 'lucide-react'
import { buildSearchIndex, search } from '@/lib/search'
import { getIcon } from '@/lib/icons'
import { Highlight } from './Highlight'
import { useOnClickOutside } from '@/hooks/useOnClickOutside'
import type { SearchItem, SearchItemType } from '@/types/domain'

const GROUP_ORDER: SearchItemType[] = ['CVE', 'Customer', 'Device', 'Patch']

function groupByType(items: SearchItem[]): [SearchItemType, SearchItem[]][] {
  const groups = new Map<SearchItemType, SearchItem[]>()
  for (const item of items) groups.set(item.type, [...(groups.get(item.type) ?? []), item])
  return GROUP_ORDER.filter((t) => groups.has(t)).map((t) => [t, groups.get(t)!])
}

function ResultRow({ item, query, focused }: { item: SearchItem; query: string; focused: boolean }) {
  const Icon = getIcon(item.icon)
  return (
    <div className={focused ? 'search-item focused' : 'search-item'} data-idx={item.id}>
      <div className="icon-box" style={{ background: item.sevBg, color: item.color }}>
        <Icon className="w-4 h-4" />
      </div>
      <div className="flex-1 min-w-0">
        <div className="title font-mono">
          <Highlight text={item.title} query={query} />
        </div>
        <div className="subtitle truncate">
          <Highlight text={item.subtitle} query={query} /> ·{' '}
          <span className="text-[var(--text-mute)]">
            <Highlight text={item.meta} query={query} />
          </span>
        </div>
      </div>
      <span className="badge">{item.type}</span>
    </div>
  )
}

export function GlobalSearch() {
  const navigate = useNavigate()
  const index = useMemo(() => buildSearchIndex(), [])
  const suggested = useMemo(() => index.filter((i) => i.type === 'CVE').slice(0, 4), [index])

  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [focused, setFocused] = useState(-1)
  const inputRef = useRef<HTMLInputElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  const isMac = typeof navigator !== 'undefined' && /Mac/i.test(navigator.platform)

  const results = query.trim() ? search(index, query) : suggested

  useOnClickOutside(wrapRef, () => setOpen(false), open)

  const go = useCallback(
    (item: SearchItem) => {
      navigate(item.route)
      setQuery('')
      setOpen(false)
      inputRef.current?.blur()
    },
    [navigate],
  )

  useEffect(() => {
    setFocused(query.trim() ? 0 : -1)
  }, [query])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault()
        inputRef.current?.focus()
        inputRef.current?.select()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setFocused((f) => Math.min(results.length - 1, f + 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setFocused((f) => Math.max(0, f - 1))
    } else if (e.key === 'Enter' && results[focused]) {
      e.preventDefault()
      go(results[focused])
    } else if (e.key === 'Escape') {
      setQuery('')
      setOpen(false)
      inputRef.current?.blur()
    }
  }

  const grouped = groupByType(results)

  return (
    <div className="hidden md:block search-wrap" ref={wrapRef}>
      <label className="search-input" htmlFor="global-search">
        <Search className="w-3.5 h-3.5 text-[var(--text-lo)]" />
        <input
          id="global-search"
          ref={inputRef}
          type="text"
          autoComplete="off"
          placeholder="Search CVE, device, customer, patch…"
          value={query}
          onFocus={() => setOpen(true)}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={onKeyDown}
        />
        <span className="search-kbd">{isMac ? '⌘K' : 'Ctrl K'}</span>
      </label>

      {open && (
        <div className="search-panel">
          {results.length === 0 ? (
            <div className="search-empty">
              <div className="em-icon">{(() => { const Icon = getIcon('search-x'); return <Icon className="w-5 h-5" /> })()}</div>
              <div>
                No matches for <span className="font-mono text-[var(--text-hi)]">{query}</span>
              </div>
              <div className="text-[11px] text-[var(--text-mute)] mt-1">Try a CVE ID, customer name, or device hostname</div>
            </div>
          ) : (
            <>
              {!query.trim() && <div className="search-heading">Suggested</div>}
              {query.trim() &&
                grouped.map(([type, items]) => (
                  <div key={type}>
                    <div className="search-heading">
                      {type}
                      {items.length > 1 ? 's' : ''} · {items.length}
                    </div>
                    {items.map((item) => (
                      <div key={item.id} onClick={() => go(item)}>
                        <ResultRow item={item} query={query} focused={results.indexOf(item) === focused} />
                      </div>
                    ))}
                  </div>
                ))}
              {!query.trim() &&
                results.map((item) => (
                  <div key={item.id} onClick={() => go(item)}>
                    <ResultRow item={item} query={query} focused={results.indexOf(item) === focused} />
                  </div>
                ))}
              {!query.trim() && (
                <div className="p-3 text-[10px] text-[var(--text-mute)] border-t border-[var(--border)] mt-1 flex items-center justify-between">
                  <span>
                    Try <span className="font-mono text-[var(--text-lo)]">CVE-2026</span>,{' '}
                    <span className="font-mono text-[var(--text-lo)]">acme</span>,{' '}
                    <span className="font-mono text-[var(--text-lo)]">gpsvc</span>,{' '}
                    <span className="font-mono text-[var(--text-lo)]">fw-nyc</span>
                  </span>
                  <span>↑↓ nav · Enter open · Esc close</span>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  )
}

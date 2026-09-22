/**
 * Global search: index construction, scoring, and match-highlighting.
 *
 * Pure and framework-free. The index is built once (memoized by the caller)
 * from the same mock data every other page reads — there is no separate
 * "search backend" to keep in sync.
 */
import { CUSTOMERS, DEVICE_SEED, MOCK_CVES } from '@/services/mockData'
import { custSlug, sevColor } from './format'
import type { SearchItem } from '@/types/domain'

export function buildSearchIndex(): SearchItem[] {
  const items: SearchItem[] = []

  for (const c of MOCK_CVES) {
    items.push({
      type: 'CVE',
      id: c.id,
      title: c.id,
      subtitle: c.title,
      meta: `CVSS ${c.cvss} · ${c.sev} · ${c.file}`,
      route: `/cve/${c.id}`,
      needle: `${c.id} ${c.title} ${c.file} ${c.sev} ${c.cvss}`.toLowerCase(),
      icon: 'shield-check',
      color: sevColor(c.sev),
      sevBg:
        c.sev === 'critical' ? 'rgba(244,63,94,.15)' : c.sev === 'high' ? 'rgba(251,146,60,.15)' : 'rgba(251,191,36,.15)',
    })

    const patchId = `PATCH-${c.id.slice(4)}-01`
    items.push({
      type: 'Patch',
      id: patchId,
      title: patchId,
      subtitle: `Fix for ${c.id}`,
      meta: `Jenkins ${c.stages.remediate.buildId ?? '—'} · ${c.stages.remediate.status}`,
      route: `/cve/${c.id}`,
      needle: `patch ${patchId} ${c.id} ${c.stages.remediate.buildId ?? ''}`.toLowerCase(),
      icon: 'wrench',
      color: 'var(--primary-2)',
      sevBg: 'rgba(139,92,246,.15)',
    })
  }

  for (const cust of CUSTOMERS) {
    items.push({
      type: 'Customer',
      id: cust.name,
      title: cust.name,
      subtitle: `${cust.region} · ${cust.tier}`,
      meta: `${cust.fws.toLocaleString()} firewalls · ${cust.threats} open threat${cust.threats === 1 ? '' : 's'}`,
      route: `/customer/${custSlug(cust.name)}`,
      needle: `${cust.name} ${cust.region} ${cust.tier}`.toLowerCase(),
      icon: 'building-2',
      color: 'var(--cyan)',
      sevBg: 'rgba(34,211,238,.15)',
    })
  }

  for (const q of DEVICE_SEED) {
    items.push({
      type: 'Device',
      id: q.sn,
      title: q.host,
      subtitle: q.sn,
      meta: `${q.model} · ${q.cve} · ${q.reason}`,
      route: `/cve/${q.cve}`,
      needle: `${q.sn} ${q.host} ${q.model} ${q.cve} ${q.site} ${q.ver} ${q.reason}`.toLowerCase(),
      icon: 'server',
      color: sevColor(q.sev),
      sevBg: 'rgba(158,166,209,.10)',
    })
  }

  return items
}

/** Higher wins. 0 means "does not match" and the caller should drop the item. */
export function scoreMatch(item: SearchItem, q: string): number {
  if (!q) return 0
  const needle = item.needle
  if (needle.startsWith(q)) return 100
  if (item.title.toLowerCase().startsWith(q)) return 90
  if (needle.includes(' ' + q)) return 60
  if (needle.includes(q)) return 40
  return 0
}

export function search(index: SearchItem[], rawQuery: string, limit = 20): SearchItem[] {
  const q = rawQuery.trim().toLowerCase()
  if (!q) return []
  return index
    .map((item) => ({ item, s: scoreMatch(item, q) }))
    .filter((r) => r.s > 0)
    .sort((a, b) => b.s - a.s)
    .slice(0, limit)
    .map((r) => r.item)
}

export interface HighlightPart {
  text: string
  match: boolean
}

/** Splits `text` around the first case-insensitive occurrence of `query`. */
export function splitHighlight(text: string, query: string): HighlightPart[] {
  if (!query) return [{ text, match: false }]
  const idx = text.toLowerCase().indexOf(query.toLowerCase())
  if (idx < 0) return [{ text, match: false }]
  const parts: HighlightPart[] = []
  if (idx > 0) parts.push({ text: text.slice(0, idx), match: false })
  parts.push({ text: text.slice(idx, idx + query.length), match: true })
  if (idx + query.length < text.length) parts.push({ text: text.slice(idx + query.length), match: false })
  return parts
}

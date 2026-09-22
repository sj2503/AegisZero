import { splitHighlight } from '@/lib/search'

/** Wraps the first match of `query` inside `text` in a `<mark>` — no dangerouslySetInnerHTML. */
export function Highlight({ text, query }: { text: string; query: string }) {
  const parts = splitHighlight(text, query)
  return (
    <>
      {parts.map((p, i) => (p.match ? <mark key={i}>{p.text}</mark> : <span key={i}>{p.text}</span>))}
    </>
  )
}

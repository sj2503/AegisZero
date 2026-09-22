export function Toggle({ on, onClick }: { on: boolean; onClick: () => void }) {
  return (
    <div
      className={on ? 'toggle on' : 'toggle'}
      role="switch"
      aria-checked={on}
      tabIndex={0}
      onClick={onClick}
      onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), onClick())}
    />
  )
}

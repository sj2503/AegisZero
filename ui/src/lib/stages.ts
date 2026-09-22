import type { StageId } from '@/types/domain'

/** Shared 4-stage metadata — used by the CVE flashcard stepper and the firewall detail modal. */
export const STAGE_META: { key: StageId; label: string; icon: string }[] = [
  { key: 'discover', label: 'Discover', icon: 'radar' },
  { key: 'remediate', label: 'Remediate', icon: 'wrench' },
  { key: 'deploy', label: 'Deploy', icon: 'rocket' },
  { key: 'notify', label: 'Notify', icon: 'bell-ring' },
]

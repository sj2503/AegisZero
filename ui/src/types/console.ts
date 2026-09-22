/**
 * Core shared types used across the console.
 *
 * The richer per-page domain model (CVEs, customers, firewalls, search,
 * notifications) lives in `types/domain.ts`. This file holds only the couple
 * of primitives genuinely shared everywhere: the severity vocabulary and the
 * toast payload shape.
 */

export type Severity = 'critical' | 'high' | 'medium' | 'low'

export interface ToastPayload {
  kind: 'ok' | 'info' | 'neutral' | 'crit'
  title: string
  message: string
}

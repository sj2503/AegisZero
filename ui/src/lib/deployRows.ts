import type { CveDetail } from '@/types/domain'

export interface DeployRow {
  sn: string
  host: string
  model: string
  ver: string
  pre: number
  ins: number
  post: number
  result: 'secured' | 'installing' | 'queued' | 'rollback'
}

const CITIES = ['nyc', 'lon', 'fra', 'lax', 'sfo', 'tyo', 'syd', 'sin', 'mad', 'yyz', 'dfw', 'bom', 'gru', 'cdg']
const MODELS = ['PA-3410', 'PA-5410', 'PA-1410']
const RESULTS: DeployRow['result'][] = ['secured', 'secured', 'secured', 'secured', 'installing', 'installing', 'queued', 'rollback']

/** Sample per-device deploy rows for the CVE's "Deploy" tab table. */
export function generateDeployRows(cve: CveDetail): DeployRow[] {
  const rows: DeployRow[] = []
  for (let i = 0; i < 12; i++) {
    const result = RESULTS[i % RESULTS.length]
    rows.push({
      sn: `0131010${7823 + i}`,
      host: `fw-${CITIES[i % CITIES.length]}-edge-0${(i % 9) + 1}`,
      model: MODELS[i % 3],
      ver: cve.versions[i % cve.versions.length],
      pre: 100,
      ins: result === 'queued' ? 0 : result === 'installing' ? Math.floor(30 + Math.random() * 60) : 100,
      post: result === 'secured' ? 100 : 0,
      result,
    })
  }
  return rows
}

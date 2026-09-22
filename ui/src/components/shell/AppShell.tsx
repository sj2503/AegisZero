import { Outlet } from 'react-router-dom'
import { useAsync } from '@/hooks/useAsync'
import { useEffectiveCves } from '@/hooks/useEffectiveCves'
import { consoleApi } from '@/services/consoleApi'
import { Sidebar } from './Sidebar'
import { Topbar } from './Topbar'
import type { Customer } from '@/types/domain'

export function AppShell() {
  // Sidebar badges are derived from the same merged (fixtures + live) CVE list
  // every page reads — never a separately-maintained count that could drift.
  const { cves } = useEffectiveCves()
  const { data: customers } = useAsync<Customer[]>(() => consoleApi.getCustomers())
  const threatCount = customers?.reduce((sum, c) => sum + c.threats, 0) ?? 0

  return (
    <div className="flex">
      <Sidebar threatCount={threatCount} activeCveCount={cves?.length ?? 0} />
      <div className="flex-1 min-w-0">
        <Topbar />
        <main className="p-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { ToastProvider } from '@/features/toast/ToastContext'
import { Toaster } from '@/features/toast/Toaster'
import { DrillModalProvider } from '@/features/modal/DrillModalContext'
import { DrillModal } from '@/features/modal/DrillModal'
import { AppShell } from '@/components/shell/AppShell'
import { Overview } from '@/pages/Overview'
import { CveDetail } from '@/pages/CveDetail'
import { ThreatQueuePage } from '@/pages/ThreatQueuePage'
import { CustomerDetail } from '@/pages/CustomerDetail'
import { Settings } from '@/pages/Settings'
import { NotFound } from '@/pages/NotFound'

export default function App() {
  return (
    <ErrorBoundary>
      <ToastProvider>
        <DrillModalProvider>
          <BrowserRouter>
            <Routes>
              <Route element={<AppShell />}>
                <Route index element={<Overview />} />
                <Route path="cve/:id" element={<CveDetail />} />
                <Route path="threats" element={<ThreatQueuePage />} />
                <Route path="customer/:slug" element={<CustomerDetail />} />
                <Route path="settings" element={<Settings />} />
                <Route path="*" element={<NotFound />} />
              </Route>
            </Routes>
          </BrowserRouter>
          {/* Outside the router so navigation never unmounts an in-flight modal/toast. */}
          <DrillModal />
          <Toaster />
        </DrillModalProvider>
      </ToastProvider>
    </ErrorBoundary>
  )
}

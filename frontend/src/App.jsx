import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { AppProvider } from './context/AppContext'
import { AnalyticsPage } from './pages/AnalyticsPage'
import { BenchmarkPage } from './pages/BenchmarkPage'
import { CallDetailPage } from './pages/CallDetailPage'
import { CallsPage } from './pages/CallsPage'
import { ConversationExplorerPage } from './pages/ConversationExplorerPage'
import { NewAuditPage } from './pages/NewAuditPage'
import { OverviewPage } from './pages/OverviewPage'
import { PoliciesPage } from './pages/PoliciesPage'
import { SettingsPage } from './pages/SettingsPage'
import { ViolationsPage } from './pages/ViolationsPage'

function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <Layout>
          <Routes>
            <Route path="/" element={<OverviewPage />} />
            <Route path="/audit/new" element={<NewAuditPage />} />
            <Route path="/calls" element={<CallsPage />} />
            <Route path="/calls/:callId" element={<CallDetailPage />} />
            <Route path="/conversations" element={<ConversationExplorerPage />} />
            <Route path="/violations" element={<ViolationsPage />} />
            <Route path="/policies" element={<PoliciesPage />} />
            <Route path="/analytics" element={<AnalyticsPage />} />
            <Route path="/benchmarks" element={<BenchmarkPage />} />
            <Route path="/ai-evaluation" element={<Navigate to="/benchmarks" replace />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Layout>
      </BrowserRouter>
    </AppProvider>
  )
}

export default App

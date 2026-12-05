import { useEffect, useState } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { useAppContext } from '../context/AppContext'
import { extractApiError, fetchHealthStatus } from '../services/api'
import { WebSocketStatusPill } from './Badges'
import {
  ActivityIcon,
  AlertTriangleIcon,
  BarChartIcon,
  CpuIcon,
  FilePolicyIcon,
  MessageSquareIcon,
  MoonIcon,
  OverviewIcon,
  PhoneCallIcon,
  PlusCircleIcon,
  SettingsIcon,
  ShieldIcon,
  SunIcon,
} from './Icons'

const NAV_ITEMS = [
  { to: '/', label: 'Overview', icon: OverviewIcon, end: true },
  { to: '/audit/new', label: 'New Call Audit', icon: PlusCircleIcon },
  { to: '/calls', label: 'Call Audits', icon: PhoneCallIcon },
  { to: '/conversations', label: 'Conversation Explorer', icon: MessageSquareIcon },
  { to: '/violations', label: 'Violations', icon: AlertTriangleIcon },
  { to: '/policies', label: 'Policies', icon: FilePolicyIcon },
  { to: '/analytics', label: 'Analytics', icon: BarChartIcon },
  { to: '/benchmarks', label: 'AI Evaluation', icon: CpuIcon },
  { to: '/settings', label: 'Settings', icon: SettingsIcon },
]

export function Layout({ children }) {
  const {
    theme,
    toggleTheme,
    wsStatus,
    wsLastError,
    reconnectWs,
    liveAlerts,
    realtimeSessions,
  } = useAppContext()

  const [health, setHealth] = useState(null)
  const [healthError, setHealthError] = useState(null)
  const [mobileOpen, setMobileOpen] = useState(false)

  useEffect(() => {
    let active = true
    async function loadHealth() {
      try {
        const res = await fetchHealthStatus()
        if (active) {
          setHealth(res)
          setHealthError(null)
        }
      } catch (err) {
        if (active) {
          setHealthError(extractApiError(err))
        }
      }
    }
    loadHealth()
    return () => {
      active = false
    }
  }, [])

  const activeLiveSessions = realtimeSessions.filter((s) => s.status === 'active').length

  return (
    <div className="min-h-screen flex bg-[var(--vg-bg)] text-[var(--vg-text)]">
      {mobileOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-950/70 backdrop-blur-xs lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-68 shrink-0 border-r border-[var(--vg-border)] bg-[var(--vg-surface)] transition-transform duration-200 lg:static lg:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-full flex-col justify-between p-4">
          <div>
            {/* Brand Header */}
            <Link
              to="/"
              onClick={() => setMobileOpen(false)}
              className="flex items-center gap-3 border-b border-[var(--vg-border)] pb-4 px-1"
            >
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-[#3B82F6]/40 bg-[#3B82F6]/15 text-[#3B82F6]">
                <ShieldIcon className="h-5 w-5" />
              </div>
              <div>
                <h1 className="text-base font-bold tracking-tight vg-text">
                  VoiceGuard AI
                </h1>
                <p className="text-[11px] font-semibold uppercase tracking-widest text-[#06B6D4]">
                  Agent Security Suite
                </p>
              </div>
            </Link>

            {/* Primary Nav */}
            <nav className="mt-5 space-y-1" aria-label="Primary navigation">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    onClick={() => setMobileOpen(false)}
                    className={({ isActive }) =>
                      `group flex items-center justify-between rounded-xl px-3 py-2.5 text-sm font-medium transition-colors ${
                        isActive
                          ? 'border border-[#3B82F6]/35 bg-[#3B82F6]/12 text-[#3B82F6]'
                          : 'border border-transparent vg-text-secondary hover:bg-[var(--vg-surface-hover)] hover:text-[var(--vg-text)]'
                      }`
                    }
                  >
                    {({ isActive }) => (
                      <>
                        <span className="flex items-center gap-2.5">
                          <Icon
                            className={`h-4 w-4 ${
                              isActive
                                ? 'text-[#3B82F6]'
                                : 'vg-text-muted group-hover:text-[var(--vg-text)]'
                            }`}
                          />
                          <span>{item.label}</span>
                        </span>
                        {item.to === '/conversations' && activeLiveSessions > 0 && (
                          <span className="rounded-full bg-[#06B6D4]/15 border border-[#06B6D4]/30 px-1.5 py-0.5 text-[10px] font-semibold text-[#06B6D4]">
                            {activeLiveSessions}
                          </span>
                        )}
                        {item.to === '/violations' && liveAlerts.length > 0 && (
                          <span className="rounded-full bg-red-500/15 border border-red-500/30 px-1.5 py-0.5 text-[10px] font-semibold text-red-500">
                            {liveAlerts.length}
                          </span>
                        )}
                      </>
                    )}
                  </NavLink>
                )
              })}
            </nav>
          </div>

          {/* Connectivity Footer */}
          <div className="vg-card-alt p-3.5 text-xs space-y-2">
            <div className="flex items-center justify-between">
              <span className="font-semibold uppercase tracking-wider vg-text-muted">
                Platform Telemetry
              </span>
              <ActivityIcon className="h-3.5 w-3.5 text-[#06B6D4]" />
            </div>

            {health && (
              <div className="space-y-1.5 pt-1">
                <div className="flex items-center justify-between">
                  <span className="vg-text-secondary">FastAPI</span>
                  <span className="font-semibold text-emerald-500">{health.status}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="vg-text-secondary">PostgreSQL</span>
                  <span className="font-semibold text-emerald-500">{health.database}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="vg-text-secondary">Live Sessions</span>
                  <span className="font-mono font-semibold text-[#06B6D4]">
                    {activeLiveSessions} active
                  </span>
                </div>
              </div>
            )}

            {healthError && (
              <p className="text-red-400">Backend offline: {healthError.message}</p>
            )}
            {!health && !healthError && (
              <p className="vg-text-muted">Checking backend status...</p>
            )}
          </div>
        </div>
      </aside>

      {/* Main Content Shell */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Global Top Header */}
        <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--vg-border)] bg-[var(--vg-surface)]/90 backdrop-blur px-4 py-3 lg:px-8">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="rounded-lg border border-[var(--vg-border)] px-3 py-1.5 text-xs font-medium vg-text lg:hidden cursor-pointer"
            >
              Menu
            </button>
            <div className="hidden sm:flex items-center gap-2 text-xs vg-text-secondary">
              <span className="font-semibold vg-text">Real-Time Guardrail Monitor</span>
              <span>•</span>
              <span>PostgreSQL Audit Persistence</span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <WebSocketStatusPill status={wsStatus} onReconnect={reconnectWs} />

            {activeLiveSessions > 0 && (
              <Link
                to="/conversations"
                className="inline-flex items-center gap-1.5 rounded-full border border-[#8B5CF6]/35 bg-[#8B5CF6]/12 px-2.5 py-1 text-xs font-medium text-[#8B5CF6] hover:bg-[#8B5CF6]/20"
              >
                <span className="h-1.5 w-1.5 rounded-full bg-[#8B5CF6]" />
                {activeLiveSessions} Live Session{activeLiveSessions === 1 ? '' : 's'}
              </Link>
            )}

            <button
              type="button"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--vg-border)] bg-[var(--vg-surface-alt)] px-3 py-1.5 text-xs font-medium vg-text hover:border-[#3B82F6]/50 transition-colors cursor-pointer"
            >
              {theme === 'dark' ? (
                <>
                  <SunIcon className="h-3.5 w-3.5 text-amber-400" />
                  <span>Light</span>
                </>
              ) : (
                <>
                  <MoonIcon className="h-3.5 w-3.5 text-[#3B82F6]" />
                  <span>Dark</span>
                </>
              )}
            </button>
          </div>
        </header>

        {wsStatus === 'auth_error' && wsLastError && (
          <div className="mx-4 mt-4 lg:mx-8 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-400">
            <span>{wsLastError}</span>
            <Link to="/settings" className="font-semibold underline hover:text-amber-300">
              Open Settings
            </Link>
          </div>
        )}

        <main className="flex-1 p-4 lg:p-8 max-w-7xl w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  )
}

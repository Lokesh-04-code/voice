import { useEffect, useState } from 'react'
import { NavLink } from 'react-router-dom'
import { extractApiError, fetchHealthStatus } from '../services/api'

const NAV_ITEMS = [
  { to: '/', label: 'Overview', end: true },
  { to: '/calls', label: 'Call Audits' },
  { to: '/audit/new', label: 'New Call Audit' },
  { to: '/analytics', label: 'Analytics' },
  { to: '/policies', label: 'Policies' },
  { to: '/benchmarks', label: 'Performance Benchmark' },
]

export function Layout({ children }) {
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

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex">
      {/* Mobile overlay */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-950/80 lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 shrink-0 border-r border-slate-800/80 bg-slate-900/95 backdrop-blur transition-transform duration-200 lg:static lg:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-full flex-col justify-between p-5">
          <div>
            <div className="flex items-center gap-3 border-b border-slate-800 pb-5">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-cyan-500/40 bg-cyan-500/15 text-cyan-400 font-bold">
                VG
              </div>
              <div>
                <h1 className="text-base font-bold tracking-tight text-white">
                  VoiceGuard AI
                </h1>
                <p className="text-[11px] uppercase tracking-widest text-cyan-400">
                  Safety Monitor
                </p>
              </div>
            </div>

            <nav className="mt-6 space-y-1.5" aria-label="Primary navigation">
              {NAV_ITEMS.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  onClick={() => setMobileOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center justify-between rounded-xl px-3.5 py-2.5 text-sm font-medium transition-colors ${
                      isActive
                        ? 'border border-cyan-500/30 bg-cyan-500/10 text-cyan-300'
                        : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-100'
                    }`
                  }
                >
                  <span>{item.label}</span>
                </NavLink>
              ))}
            </nav>
          </div>

          {/* Backend connectivity footer */}
          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5 text-xs">
            <p className="font-semibold uppercase tracking-wider text-slate-400">
              Engine Status
            </p>
            {health && (
              <div className="mt-2 space-y-1">
                <div className="flex items-center justify-between">
                  <span className="text-slate-400">API</span>
                  <span className="font-semibold text-emerald-400">
                    {health.status}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-400">SQLite</span>
                  <span className="font-semibold text-emerald-400">
                    {health.database}
                  </span>
                </div>
              </div>
            )}
            {healthError && (
              <p className="mt-2 text-rose-300">
                Unreachable: {healthError.message}
              </p>
            )}
            {!health && !healthError && (
              <p className="mt-2 text-slate-500">Connecting...</p>
            )}
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex items-center justify-between border-b border-slate-800/80 bg-slate-950/90 px-6 py-4 backdrop-blur">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="rounded-lg border border-slate-800 bg-slate-900 p-2 text-slate-300 hover:text-white lg:hidden cursor-pointer"
              aria-label="Open navigation menu"
            >
              <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 12h16M4 18h16" />
              </svg>
            </button>
            <div>
              <p className="text-xs font-medium uppercase tracking-widest text-cyan-400">
                AI Voice Agent Safety &amp; Invariant Platform
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <NavLink
              to="/audit/new"
              className="rounded-xl bg-cyan-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 transition-colors"
            >
              + New Call Audit
            </NavLink>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 p-6">{children}</main>
      </div>
    </div>
  )
}

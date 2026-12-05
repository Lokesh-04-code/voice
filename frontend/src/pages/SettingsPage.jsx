import { useCallback, useState } from 'react'
import { EmptyState, ErrorAlert, LoadingSkeleton, WebSocketStatusPill } from '../components/Badges'
import { LockIcon, MoonIcon, RefreshIcon, SunIcon } from '../components/Icons'
import { useAppContext } from '../context/AppContext'
import { useAsyncData } from '../hooks/useAsyncData'
import { API_BASE_URL, fetchHealthStatus, fetchInvariants } from '../services/api'

export function SettingsPage() {
  const {
    theme,
    setTheme,
    monitoringKey,
    updateMonitoringKey,
    wsStatus,
    wsLastError,
    reconnectWs,
    wsEnabled,
    setWsEnabled,
  } = useAppContext()

  const [draftKey, setDraftKey] = useState(monitoringKey)
  const [savedNotice, setSavedNotice] = useState(false)

  const invFetcher = useCallback(async () => {
    const [health, invariants] = await Promise.all([
      fetchHealthStatus(),
      fetchInvariants().catch(() => null),
    ])
    return { health, invariants }
  }, [monitoringKey])

  const { data, loading, error, reload } = useAsyncData(invFetcher, [monitoringKey])

  function handleSaveKey(e) {
    e.preventDefault()
    updateMonitoringKey(draftKey)
    setSavedNotice(true)
    setTimeout(() => setSavedNotice(false), 2500)
  }

  function handleClearKey() {
    setDraftKey('')
    updateMonitoringKey('')
    setSavedNotice(true)
    setTimeout(() => setSavedNotice(false), 2500)
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight vg-text">
          Platform Settings &amp; Security Diagnostics
        </h2>
        <p className="mt-1 text-sm vg-text-secondary">
          Configure appearance, real-time monitoring credentials, WebSocket telemetry, and inspect active invariants
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Appearance / Theme */}
        <section className="vg-card p-5 space-y-4">
          <h3 className="text-sm font-semibold vg-text">Appearance &amp; Theme</h3>
          <p className="text-xs vg-text-secondary">
            Switch between the Deep Navy cybersecurity theme (#0B1020) and High-Contrast Light mode.
          </p>

          <div className="grid grid-cols-2 gap-3">
            <button
              type="button"
              onClick={() => setTheme('dark')}
              className={`flex items-center justify-center gap-2 rounded-xl border p-4 text-xs font-semibold transition-colors cursor-pointer ${
                theme === 'dark'
                  ? 'border-[#3B82F6] bg-[#3B82F6]/15 text-[#3B82F6]'
                  : 'border-[var(--vg-border)] bg-[var(--vg-surface-alt)] vg-text-secondary'
              }`}
            >
              <MoonIcon className="h-4 w-4" />
              Dark Cybersecurity
            </button>

            <button
              type="button"
              onClick={() => setTheme('light')}
              className={`flex items-center justify-center gap-2 rounded-xl border p-4 text-xs font-semibold transition-colors cursor-pointer ${
                theme === 'light'
                  ? 'border-[#3B82F6] bg-[#3B82F6]/15 text-[#3B82F6]'
                  : 'border-[var(--vg-border)] bg-[var(--vg-surface-alt)] vg-text-secondary'
              }`}
            >
              <SunIcon className="h-4 w-4 text-amber-500" />
              Light Enterprise
            </button>
          </div>
        </section>

        {/* WebSocket & Monitoring Auth */}
        <section className="vg-card p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <LockIcon className="h-4 w-4 text-[#06B6D4]" />
              <h3 className="text-sm font-semibold vg-text">
                Real-Time Stream &amp; API Key Auth
              </h3>
            </div>
            <WebSocketStatusPill status={wsStatus} onReconnect={reconnectWs} />
          </div>

          <p className="text-xs vg-text-secondary">
            Backend endpoint: <span className="font-mono text-[#06B6D4]">{API_BASE_URL}</span>. If `MONITORING_AUTH_REQUIRED=true` is enabled on the backend, enter your monitoring key here (stored locally in your browser).
          </p>

          <form onSubmit={handleSaveKey} className="space-y-3">
            <div>
              <label className="block text-[11px] font-medium uppercase tracking-wide vg-text-muted mb-1">
                Monitoring API Key (`X-API-Key`)
              </label>
              <input
                type="password"
                value={draftKey}
                onChange={(e) => setDraftKey(e.target.value)}
                placeholder="Optional unless backend monitoring auth is enabled"
                className="vg-input w-full px-3 py-2 text-xs font-mono"
              />
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="submit"
                className="rounded-xl bg-[#3B82F6] px-4 py-2 text-xs font-semibold text-white hover:bg-[#2563EB] cursor-pointer"
              >
                Save Credentials
              </button>
              <button
                type="button"
                onClick={handleClearKey}
                className="rounded-xl border border-[var(--vg-border)] px-3 py-2 text-xs font-medium vg-text-secondary hover:text-[var(--vg-text)] cursor-pointer"
              >
                Clear Key
              </button>
              <button
                type="button"
                onClick={() => setWsEnabled((prev) => !prev)}
                className="rounded-xl border border-[var(--vg-border)] px-3 py-2 text-xs font-medium vg-text-secondary hover:text-[var(--vg-text)] cursor-pointer"
              >
                {wsEnabled ? 'Pause WS Stream' : 'Resume WS Stream'}
              </button>
            </div>

            {savedNotice && (
              <p className="text-xs text-emerald-500 font-medium">
                Monitoring credentials updated and WebSocket stream refreshed.
              </p>
            )}
            {wsLastError && wsStatus !== 'connected' && (
              <p className="text-xs text-amber-400">{wsLastError}</p>
            )}
          </form>
        </section>
      </div>

      {/* Active Backend & Invariant Registry Status */}
      <section className="vg-card p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold vg-text">
              Registered Safety Invariants (`GET /api/v1/agent/invariants`)
            </h3>
            <p className="text-xs vg-text-secondary">
              Deterministic fail-safe guardrails that cannot be overridden by LLM assessments
            </p>
          </div>
          <button
            type="button"
            onClick={reload}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--vg-border)] px-3 py-1.5 text-xs font-medium vg-text hover:border-[#3B82F6]/50 cursor-pointer"
          >
            <RefreshIcon className="h-3.5 w-3.5 text-[#06B6D4]" />
            Refresh
          </button>
        </div>

        <ErrorAlert error={error} onRetry={reload} />

        {loading ? (
          <LoadingSkeleton rows={4} />
        ) : !data?.invariants ? (
          <EmptyState
            title="Invariant registry protected or unavailable"
            description="Ensure backend is running and enter your Monitoring API Key above if monitoring auth is enabled."
          />
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {data.invariants.invariants.map((inv) => (
              <div key={inv.invariant_id} className="vg-card-alt p-3.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-bold text-[#06B6D4]">
                    {inv.invariant_id}
                  </span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                      inv.enabled
                        ? 'bg-emerald-500/15 text-emerald-500'
                        : 'bg-slate-500/15 vg-text-muted'
                    }`}
                  >
                    {inv.enabled ? 'Enabled' : 'Disabled'} • {inv.severity}
                  </span>
                </div>
                <p className="mt-1 font-semibold vg-text">{inv.name}</p>
                <p className="mt-1 vg-text-secondary">{inv.description}</p>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}

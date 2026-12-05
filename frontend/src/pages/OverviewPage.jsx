import { useCallback } from 'react'
import { Link } from 'react-router-dom'
import {
  AuditStatusBadge,
  DecisionBadge,
  EmptyState,
  ErrorAlert,
  LoadingPanel,
  RiskLevelBadge,
  WebSocketStatusPill,
} from '../components/Badges'
import {
  AgentComparisonChart,
  RiskDistributionChart,
  SafeFlaggedBlockedTrendsChart,
  ViolationCategoryChart,
} from '../components/Charts'
import { GlobalFilterBar } from '../components/GlobalFilterBar'
import {
  ActivityIcon,
  AlertTriangleIcon,
  PhoneCallIcon,
  RefreshIcon,
  ShieldAlertIcon,
  ShieldCheckIcon,
  ShieldIcon,
} from '../components/Icons'
import { KpiCard } from '../components/KpiCard'
import { useAppContext } from '../context/AppContext'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchCalls, fetchDashboardAnalytics } from '../services/api'
import { formatCategoryLabel, formatDateTime, formatRiskScore } from '../utils/formatters'

export function OverviewPage() {
  const {
    filters,
    liveRefreshNonce,
    wsStatus,
    wsLastError,
    reconnectWs,
    liveAlerts,
    clearLiveAlerts,
    realtimeSessions,
  } = useAppContext()

  const fetcher = useCallback(async () => {
    const [dashboard, recentCalls] = await Promise.all([
      fetchDashboardAnalytics(filters),
      fetchCalls({ page: 1, page_size: 6, ...filters }),
    ])
    return { dashboard, recentCalls }
  }, [filters, liveRefreshNonce])

  const { data, loading, error, reload } = useAsyncData(fetcher, [filters, liveRefreshNonce])

  if (loading && !data) {
    return <LoadingPanel label="Loading VoiceGuard SaaS security overview..." />
  }

  const dash = data?.dashboard
  const recentItems = data?.recentCalls?.items || []

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight vg-text">
            Security Operations Overview
          </h2>
          <p className="mt-1 text-sm vg-text-secondary">
            Real-time guardrail posture across audited transcripts and live voice agent sessions
          </p>
        </div>

        <button
          type="button"
          onClick={reload}
          className="inline-flex items-center gap-2 rounded-xl border border-[var(--vg-border)] bg-[var(--vg-surface)] px-3.5 py-2 text-xs font-semibold vg-text hover:border-[#3B82F6]/60 transition-colors cursor-pointer"
        >
          <RefreshIcon className="h-3.5 w-3.5 text-[#06B6D4]" />
          Refresh Metrics
        </button>
      </div>

      {/* Shared Global Filter Toolbar */}
      <GlobalFilterBar
        showSearch
        searchPlaceholder="Search call ID..."
        showLookback
      />

      <ErrorAlert error={error} onRetry={reload} />

      {/* Required 6 KPI Cards */}
      {dash && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
          <KpiCard
            label="Total Calls"
            value={dash.total_calls.toLocaleString()}
            subtitle={`${dash.audited_calls} audited in DB`}
            accent="blue"
            icon={<PhoneCallIcon className="h-4 w-4" />}
          />
          <KpiCard
            label="Safe Calls"
            value={dash.safe_calls.toLocaleString()}
            subtitle={
              dash.audited_calls > 0
                ? `${((dash.safe_calls / dash.audited_calls) * 100).toFixed(1)}% safe rate`
                : 'No audited calls'
            }
            accent="emerald"
            icon={<ShieldCheckIcon className="h-4 w-4" />}
          />
          <KpiCard
            label="Flagged Calls"
            value={dash.flagged_calls.toLocaleString()}
            subtitle="Held for policy review"
            accent="amber"
            icon={<AlertTriangleIcon className="h-4 w-4" />}
          />
          <KpiCard
            label="Blocked Calls"
            value={dash.blocked_calls.toLocaleString()}
            subtitle="Critical invariant stops"
            accent="rose"
            icon={<ShieldAlertIcon className="h-4 w-4" />}
          />
          <KpiCard
            label="Critical Violations"
            value={dash.critical_violations.toLocaleString()}
            subtitle={`${dash.total_violations} total breaches`}
            accent="violet"
            icon={<ShieldIcon className="h-4 w-4" />}
          />
          <KpiCard
            label="Average Risk Score"
            value={formatRiskScore(dash.average_risk_score)}
            subtitle="Scale: 0 to 100"
            accent="cyan"
            icon={<ActivityIcon className="h-4 w-4" />}
          />
        </div>
      )}

      {/* Real-Time Monitoring Strip: Active Live Sessions + Live WebSocket Alerts */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="vg-card p-5 lg:col-span-5">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
            <div>
              <h3 className="text-sm font-semibold vg-text">
                Live Agent Sessions
              </h3>
              <p className="text-xs vg-text-secondary">
                PostgreSQL-persisted WebSocket &amp; enforcement sessions
              </p>
            </div>
            <WebSocketStatusPill status={wsStatus} onReconnect={reconnectWs} />
          </div>

          {wsLastError && wsStatus !== 'connected' && (
            <p className="mb-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-400">
              {wsLastError}
            </p>
          )}

          {realtimeSessions.length === 0 ? (
            <EmptyState
              title="No live monitoring sessions"
              description="WebSocket or pre-delivery enforcement sessions will appear here."
            />
          ) : (
            <div className="space-y-2.5 max-h-64 overflow-y-auto pr-1">
              {realtimeSessions.slice(0, 6).map((sess) => (
                <Link
                  key={sess.conversation_id}
                  to={`/conversations?session=${encodeURIComponent(sess.conversation_id)}`}
                  className="vg-card-alt flex items-center justify-between gap-3 p-3 hover:border-[#3B82F6]/50 transition-colors"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span
                        className={`h-2 w-2 rounded-full ${
                          sess.status === 'active'
                            ? 'bg-emerald-500'
                            : sess.status === 'disconnected'
                              ? 'bg-amber-500'
                              : 'bg-slate-400'
                        }`}
                      />
                      <span className="truncate font-mono text-xs font-semibold vg-text">
                        {sess.conversation_id}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] vg-text-secondary">
                      {sess.agent_id} • {sess.total_events} events • Peak risk{' '}
                      <strong className="vg-text">{formatRiskScore(sess.peak_risk_score)}</strong>
                    </p>
                  </div>
                  <span className="rounded-md border border-[var(--vg-border)] px-2 py-0.5 text-[10px] font-semibold uppercase vg-text-secondary">
                    {sess.status}
                  </span>
                </Link>
              ))}
            </div>
          )}
        </section>

        <section className="vg-card p-5 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
            <div>
              <h3 className="text-sm font-semibold vg-text">
                Real-Time Violation Alert Stream
              </h3>
              <p className="text-xs vg-text-secondary">
                Deduplicated MASKED safety alerts streamed over WebSocket (`/api/v1/realtime/alerts`)
              </p>
            </div>
            {liveAlerts.length > 0 && (
              <button
                type="button"
                onClick={clearLiveAlerts}
                className="text-xs font-medium text-[#06B6D4] hover:underline cursor-pointer"
              >
                Clear feed
              </button>
            )}
          </div>

          {liveAlerts.length === 0 ? (
            <EmptyState
              title="Listening for live safety alerts"
              description="Real-time FLAG and BLOCK notifications appear here without duplicating previously seen events."
            />
          ) : (
            <div className="space-y-2.5 max-h-64 overflow-y-auto pr-1">
              {liveAlerts.map((alert) => (
                <div
                  key={alert._dedupKey}
                  className="vg-card-alt p-3 border-l-2 border-l-red-500"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <DecisionBadge decision={alert.decision} />
                      <RiskLevelBadge level={alert.risk_level} />
                      <span className="font-mono text-xs font-semibold vg-text">
                        {alert.conversation_id}
                      </span>
                    </div>
                    <span className="text-[11px] vg-text-muted">
                      {formatDateTime(alert.timestamp)}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs vg-text-secondary">
                    {alert.decision_reason || 'Safety violation alert triggered.'}
                  </p>
                  {Array.isArray(alert.violations) && alert.violations.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {alert.violations.map((v, idx) => (
                        <span
                          key={`${alert._dedupKey}-${idx}`}
                          className="rounded-md border border-[#3B82F6]/30 bg-[#3B82F6]/10 px-2 py-0.5 font-mono text-[10px] text-[#3B82F6]"
                        >
                          {v.policy_id}: {formatCategoryLabel(v.category)}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Primary Charts */}
      {dash && (
        <>
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <SafeFlaggedBlockedTrendsChart trends={dash.daily_trends} />
            <RiskDistributionChart distribution={dash.risk_level_distribution} />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <ViolationCategoryChart distribution={dash.violation_distribution} />
            <AgentComparisonChart agents={dash.agent_breakdown} />
          </div>
        </>
      )}

      {/* Recent Audited Calls Table */}
      <section className="vg-card p-5">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold vg-text">Recent Audited Conversations</h3>
            <p className="mt-0.5 text-xs vg-text-secondary">
              Matching current filters in PostgreSQL
            </p>
          </div>
          <Link
            to="/conversations"
            className="text-xs font-semibold text-[#3B82F6] hover:underline"
          >
            Open Conversation Explorer &rarr;
          </Link>
        </div>

        {recentItems.length === 0 ? (
          <EmptyState
            title="No audited conversations match filters"
            description="Submit a new call audit or adjust active filters."
            action={
              <Link
                to="/audit/new"
                className="inline-flex rounded-xl bg-[#3B82F6] px-4 py-2 text-xs font-semibold text-white hover:bg-[#2563EB]"
              >
                New Call Audit
              </Link>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[var(--vg-border)] text-xs uppercase tracking-wider vg-text-secondary">
                <tr>
                  <th className="py-3 pr-4">Call ID</th>
                  <th className="py-3 pr-4">Agent</th>
                  <th className="py-3 pr-4">Risk Score</th>
                  <th className="py-3 pr-4">Severity</th>
                  <th className="py-3 pr-4">Decision</th>
                  <th className="py-3 pr-4">Status</th>
                  <th className="py-3 text-right">Inspect</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--vg-border-subtle)]">
                {recentItems.map((call) => {
                  const audit = call.audit_result
                  return (
                    <tr key={call.call_id} className="hover:bg-[var(--vg-surface-hover)]/60">
                      <td className="py-3 pr-4 font-mono text-xs text-[#06B6D4]">
                        {call.call_id}
                      </td>
                      <td className="py-3 pr-4 font-mono text-xs vg-text-secondary">
                        {call.agent_id}
                      </td>
                      <td className="py-3 pr-4 font-semibold vg-text">
                        {audit ? formatRiskScore(audit.risk_score) : '—'}
                      </td>
                      <td className="py-3 pr-4">
                        <RiskLevelBadge level={audit?.risk_level} />
                      </td>
                      <td className="py-3 pr-4">
                        <DecisionBadge decision={audit?.enforcement_decision} />
                      </td>
                      <td className="py-3 pr-4">
                        <AuditStatusBadge status={audit?.audit_status} />
                      </td>
                      <td className="py-3 text-right">
                        <Link
                          to={`/calls/${encodeURIComponent(call.call_id)}`}
                          className="text-xs font-semibold text-[#3B82F6] hover:underline"
                        >
                          Inspect &rarr;
                        </Link>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

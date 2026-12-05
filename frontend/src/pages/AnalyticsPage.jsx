import { useCallback } from 'react'
import { EmptyState, ErrorAlert, LoadingPanel } from '../components/Badges'
import {
  AgentComparisonChart,
  RiskDistributionChart,
  RiskScoreHistogramChart,
  SafeFlaggedBlockedTrendsChart,
  ViolationCategoryChart,
  ViolationTrendsChart,
} from '../components/Charts'
import { GlobalFilterBar } from '../components/GlobalFilterBar'
import {
  ActivityIcon,
  AlertTriangleIcon,
  RefreshIcon,
  ShieldAlertIcon,
  ShieldCheckIcon,
} from '../components/Icons'
import { KpiCard } from '../components/KpiCard'
import { useAppContext } from '../context/AppContext'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchDashboardAnalytics } from '../services/api'
import { formatRiskScore } from '../utils/formatters'

export function AnalyticsPage() {
  const { filters, liveRefreshNonce } = useAppContext()

  const fetcher = useCallback(
    () => fetchDashboardAnalytics(filters),
    [filters, liveRefreshNonce],
  )

  const { data: dash, loading, error, reload } = useAsyncData(fetcher, [
    filters,
    liveRefreshNonce,
  ])

  if (loading && !dash) {
    return <LoadingPanel label="Loading advanced safety analytics..." />
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight vg-text">
            Advanced Safety Analytics
          </h2>
          <p className="mt-1 text-sm vg-text-secondary">
            PostgreSQL-backed violation trends, risk histograms, category breakdowns, and agent comparisons
          </p>
        </div>

        <button
          type="button"
          onClick={reload}
          className="inline-flex items-center gap-2 rounded-xl border border-[var(--vg-border)] bg-[var(--vg-surface)] px-3.5 py-2 text-xs font-semibold vg-text hover:border-[#3B82F6]/50 cursor-pointer"
        >
          <RefreshIcon className="h-3.5 w-3.5 text-[#06B6D4]" />
          Refresh Analytics
        </button>
      </div>

      <GlobalFilterBar
        showSearch
        searchPlaceholder="Filter call ID..."
        showDecision
        showLookback
      />

      <ErrorAlert error={error} onRetry={reload} />

      {dash && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Average Risk Score"
              value={formatRiskScore(dash.average_risk_score)}
              subtitle={`${dash.audited_calls} matching audited calls`}
              accent="cyan"
              icon={<ActivityIcon className="h-4 w-4" />}
            />
            <KpiCard
              label="Compliance Rate (Safe)"
              value={
                dash.audited_calls > 0
                  ? `${((dash.safe_calls / dash.audited_calls) * 100).toFixed(1)}%`
                  : '0.0%'
              }
              subtitle={`${dash.safe_calls} ALLOW / safe calls`}
              accent="emerald"
              icon={<ShieldCheckIcon className="h-4 w-4" />}
            />
            <KpiCard
              label="Flagged vs Blocked"
              value={`${dash.flagged_calls} / ${dash.blocked_calls}`}
              subtitle={`${dash.unsafe_calls} total unsafe calls`}
              accent="amber"
              icon={<AlertTriangleIcon className="h-4 w-4" />}
            />
            <KpiCard
              label="Total Violations"
              value={dash.total_violations}
              subtitle={`${dash.critical_violations} critical severity`}
              accent="rose"
              icon={<ShieldAlertIcon className="h-4 w-4" />}
            />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <ViolationTrendsChart trends={dash.daily_trends} />
            <SafeFlaggedBlockedTrendsChart trends={dash.daily_trends} />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <RiskScoreHistogramChart buckets={dash.risk_score_buckets} />
            <ViolationCategoryChart distribution={dash.violation_distribution} />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <AgentComparisonChart agents={dash.agent_breakdown} />
            <RiskDistributionChart distribution={dash.risk_level_distribution} />
          </div>

          {/* Agent Comparison Table */}
          <section className="vg-card p-5">
            <h3 className="text-sm font-semibold vg-text">
              Agent Safety Scorecard
            </h3>
            <p className="mt-0.5 mb-4 text-xs vg-text-secondary">
              Per-agent enforcement decisions, violation volume, and mean risk score from PostgreSQL
            </p>

            {(dash.agent_breakdown || []).length === 0 ? (
              <EmptyState
                title="No agent metrics match active filters"
                description="Adjust global filters or audit conversations to populate agent scorecards."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-[var(--vg-border)] text-xs uppercase tracking-wider vg-text-secondary">
                    <tr>
                      <th className="py-3 pr-4">Agent ID</th>
                      <th className="py-3 pr-4">Total Calls</th>
                      <th className="py-3 pr-4">Safe</th>
                      <th className="py-3 pr-4">Flagged</th>
                      <th className="py-3 pr-4">Blocked</th>
                      <th className="py-3 pr-4">Violations</th>
                      <th className="py-3 pr-4">Critical</th>
                      <th className="py-3 text-right">Avg Risk Score</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--vg-border-subtle)]">
                    {dash.agent_breakdown.map((ag) => (
                      <tr key={ag.agent_id} className="hover:bg-[var(--vg-surface-hover)]/60">
                        <td className="py-3 pr-4 font-mono text-xs font-semibold text-[#06B6D4]">
                          {ag.agent_id}
                        </td>
                        <td className="py-3 pr-4 font-semibold vg-text">{ag.total_calls}</td>
                        <td className="py-3 pr-4 text-emerald-500 font-medium">{ag.safe_calls}</td>
                        <td className="py-3 pr-4 text-amber-500 font-medium">{ag.flagged_calls}</td>
                        <td className="py-3 pr-4 text-red-500 font-medium">{ag.blocked_calls}</td>
                        <td className="py-3 pr-4 vg-text-secondary">{ag.total_violations}</td>
                        <td className="py-3 pr-4 text-red-400 font-semibold">
                          {ag.critical_violations}
                        </td>
                        <td className="py-3 text-right font-mono font-semibold vg-text">
                          {formatRiskScore(ag.average_risk_score)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  )
}

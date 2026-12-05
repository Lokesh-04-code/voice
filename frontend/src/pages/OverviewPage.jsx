import { useCallback } from 'react'
import { Link } from 'react-router-dom'
import {
  AuditStatusBadge,
  EmptyState,
  ErrorAlert,
  LoadingPanel,
  RiskLevelBadge,
} from '../components/Badges'
import {
  DailyCallVolumeChart,
  RiskDistributionChart,
  ViolationCategoryChart,
} from '../components/Charts'
import { KpiCard } from '../components/KpiCard'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchAnalytics, fetchAnalyticsTrends, fetchCalls } from '../services/api'

export function OverviewPage() {
  const fetcher = useCallback(async () => {
    const [analytics, trends, recentCalls] = await Promise.all([
      fetchAnalytics(),
      fetchAnalyticsTrends(30),
      fetchCalls({ page: 1, page_size: 5 }),
    ])
    return { analytics, trends, recentCalls }
  }, [])

  const { data, loading, error, reload } = useAsyncData(fetcher, [])

  if (loading && !data) {
    return <LoadingPanel label="Loading VoiceGuard overview metrics..." />
  }

  const analytics = data?.analytics
  const trends = data?.trends
  const recentItems = data?.recentCalls?.items || []
  const totalViolations =
    trends?.total_violations ??
    Object.values(analytics?.violation_distribution || {}).reduce(
      (sum, count) => sum + Number(count),
      0,
    )

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white">Overview Dashboard</h2>
          <p className="mt-1 text-sm text-slate-400">
            Real-time safety audit metrics across autonomous voice agent conversations
          </p>
        </div>
        <button
          type="button"
          onClick={reload}
          className="rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-medium text-slate-200 hover:border-cyan-500/50 hover:text-cyan-300 transition-colors cursor-pointer"
        >
          Refresh Metrics
        </button>
      </div>

      <ErrorAlert error={error} onRetry={reload} />

      {analytics && (
        <>
          {/* KPI Grid */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            <KpiCard
              label="Total Calls"
              value={analytics.total_calls}
              subtitle={`${analytics.audited_calls} audited`}
              accent="cyan"
            />
            <KpiCard
              label="Safe Calls"
              value={analytics.safe_calls}
              subtitle="Zero violations"
              accent="emerald"
            />
            <KpiCard
              label="Unsafe Calls"
              value={analytics.unsafe_calls}
              subtitle="Flagged for review"
              accent="rose"
            />
            <KpiCard
              label="Critical Violations"
              value={analytics.critical_violations}
              subtitle="Immediate escalation"
              accent="rose"
            />
            <KpiCard
              label="Avg Risk Score"
              value={analytics.average_risk_score.toFixed(1)}
              subtitle="Scale: 0 to 100"
              accent="amber"
            />
            <KpiCard
              label="Total Violations"
              value={totalViolations}
              subtitle="Across all policies"
              accent="cyan"
            />
          </div>

          {/* Charts */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <DailyCallVolumeChart trends={trends?.daily_trends || []} />
            <RiskDistributionChart distribution={analytics.risk_level_distribution} />
          </div>

          <ViolationCategoryChart distribution={analytics.violation_distribution} />
        </>
      )}

      {/* Recent Audited Calls Table */}
      <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-white">Recent Audited Calls</h3>
            <p className="mt-0.5 text-xs text-slate-400">
              Latest processed voice agent transcripts
            </p>
          </div>
          <Link
            to="/calls"
            className="text-xs font-medium text-cyan-400 hover:text-cyan-300"
          >
            View all calls &rarr;
          </Link>
        </div>

        {recentItems.length === 0 ? (
          <EmptyState
            title="No audited calls yet"
            description="Submit a conversation transcript to inspect audit scores and violations."
            action={
              <Link
                to="/audit/new"
                className="inline-flex rounded-xl bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
              >
                Submit First Call Audit
              </Link>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 text-xs uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="py-3 pr-4">Call ID</th>
                  <th className="py-3 pr-4">Agent ID</th>
                  <th className="py-3 pr-4">Duration</th>
                  <th className="py-3 pr-4">Risk Score</th>
                  <th className="py-3 pr-4">Risk Level</th>
                  <th className="py-3 pr-4">Status</th>
                  <th className="py-3 text-right">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {recentItems.map((call) => (
                  <tr key={call.call_id} className="hover:bg-slate-800/30">
                    <td className="py-3 pr-4 font-mono text-xs text-cyan-300">
                      {call.call_id}
                    </td>
                    <td className="py-3 pr-4 text-slate-300">{call.agent_id}</td>
                    <td className="py-3 pr-4 text-slate-400">{call.duration}s</td>
                    <td className="py-3 pr-4 font-semibold text-white">
                      {call.audit_result ? call.audit_result.risk_score.toFixed(1) : '—'}
                    </td>
                    <td className="py-3 pr-4">
                      <RiskLevelBadge level={call.audit_result?.risk_level} />
                    </td>
                    <td className="py-3 pr-4">
                      <AuditStatusBadge status={call.audit_result?.audit_status} />
                    </td>
                    <td className="py-3 text-right">
                      <Link
                        to={`/calls/${encodeURIComponent(call.call_id)}`}
                        className="text-xs font-medium text-cyan-400 hover:text-cyan-300"
                      >
                        Inspect &rarr;
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

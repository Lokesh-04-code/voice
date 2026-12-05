import { useCallback, useState } from 'react'
import { ErrorAlert, LoadingPanel } from '../components/Badges'
import {
  ProcessingTrendsChart,
  RiskDistributionChart,
  SafeVsUnsafeChart,
  ViolationCategoryChart,
} from '../components/Charts'
import { KpiCard } from '../components/KpiCard'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchAnalytics, fetchAnalyticsTrends } from '../services/api'

export function AnalyticsPage() {
  const [days, setDays] = useState(30)

  const fetcher = useCallback(async () => {
    const [analytics, trends] = await Promise.all([
      fetchAnalytics(),
      fetchAnalyticsTrends(days),
    ])
    return { analytics, trends }
  }, [days])

  const { data, loading, error, reload } = useAsyncData(fetcher, [days])

  if (loading && !data) {
    return <LoadingPanel label="Loading safety analytics..." />
  }

  const analytics = data?.analytics
  const trends = data?.trends

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white">Safety Analytics</h2>
          <p className="mt-1 text-sm text-slate-400">
            Compliance ratios, violation distributions, risk tiers, and processing trends
          </p>
        </div>

        <div className="flex items-center gap-3">
          <select
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            aria-label="Trend lookback window"
            className="rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-200"
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
          <button
            type="button"
            onClick={reload}
            className="rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-medium text-slate-200 hover:border-cyan-500/40 cursor-pointer"
          >
            Refresh
          </button>
        </div>
      </div>

      <ErrorAlert error={error} onRetry={reload} />

      {analytics && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Average Risk Score"
              value={analytics.average_risk_score.toFixed(2)}
              subtitle="Mean across audited calls"
              accent="amber"
            />
            <KpiCard
              label="Safe Calls"
              value={analytics.safe_calls}
              subtitle={
                analytics.audited_calls > 0
                  ? `${((analytics.safe_calls / analytics.audited_calls) * 100).toFixed(1)}% compliance`
                  : 'No calls yet'
              }
              accent="emerald"
            />
            <KpiCard
              label="Unsafe Calls"
              value={analytics.unsafe_calls}
              subtitle={`${analytics.critical_violations} critical violations`}
              accent="rose"
            />
            <KpiCard
              label="Total Violations"
              value={trends?.total_violations ?? 0}
              subtitle={`${Object.keys(analytics.violation_distribution).length} active categories`}
              accent="cyan"
            />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <SafeVsUnsafeChart
              safeCalls={analytics.safe_calls}
              unsafeCalls={analytics.unsafe_calls}
            />
            <RiskDistributionChart distribution={analytics.risk_level_distribution} />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <ViolationCategoryChart distribution={analytics.violation_distribution} />
            <ProcessingTrendsChart trends={trends?.daily_trends || []} />
          </div>
        </>
      )}
    </div>
  )
}

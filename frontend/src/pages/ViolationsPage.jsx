import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  DecisionBadge,
  EmptyState,
  ErrorAlert,
  LoadingPanel,
  RiskLevelBadge,
} from '../components/Badges'
import { GlobalFilterBar } from '../components/GlobalFilterBar'
import { RefreshIcon } from '../components/Icons'
import { useAppContext } from '../context/AppContext'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchViolations } from '../services/api'
import { formatCategoryLabel, formatDateTime, formatRiskScore } from '../utils/formatters'

export function ViolationsPage() {
  const { filters, liveRefreshNonce, liveAlerts } = useAppContext()
  const [page, setPage] = useState(1)
  const [pageSize] = useState(15)

  useEffect(() => {
    setPage(1)
  }, [filters])

  const fetcher = useCallback(
    () =>
      fetchViolations({
        page,
        page_size: pageSize,
        ...filters,
      }),
    [page, pageSize, filters, liveRefreshNonce],
  )

  const { data, loading, error, reload } = useAsyncData(fetcher, [
    page,
    pageSize,
    filters,
    liveRefreshNonce,
  ])

  if (loading && !data) {
    return <LoadingPanel label="Loading persisted safety violations..." />
  }

  const items = data?.items || []
  const total = data?.total ?? 0
  const totalPages = data?.total_pages ?? 0

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight vg-text">
            Policy &amp; Privacy Violations
          </h2>
          <p className="mt-1 text-sm vg-text-secondary">
            Persisted deterministic and semantic breaches across monitored conversations
          </p>
        </div>
        <button
          type="button"
          onClick={reload}
          className="inline-flex items-center gap-2 rounded-xl border border-[var(--vg-border)] bg-[var(--vg-surface)] px-3.5 py-2 text-xs font-semibold vg-text hover:border-[#3B82F6]/50 cursor-pointer"
        >
          <RefreshIcon className="h-3.5 w-3.5 text-[#06B6D4]" />
          Refresh Violations
        </button>
      </div>

      <GlobalFilterBar
        showSearch
        searchPlaceholder="Search call ID, policy, or category..."
        showDecision
      />

      <ErrorAlert error={error} onRetry={reload} />

      {liveAlerts.length > 0 && (
        <section className="vg-card p-4 border-l-4 border-l-red-500">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-red-500">
              Latest Live WebSocket Alerts ({liveAlerts.length})
            </h3>
            <span className="text-[11px] vg-text-muted">PII Masked</span>
          </div>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
            {liveAlerts.slice(0, 4).map((alert) => (
              <div
                key={alert._dedupKey}
                className="vg-card-alt p-3 text-xs flex flex-col gap-1"
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold text-[#8B5CF6]">
                    {alert.conversation_id}
                  </span>
                  <DecisionBadge decision={alert.decision} />
                </div>
                <p className="vg-text-secondary truncate">{alert.decision_reason}</p>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="vg-card p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs vg-text-secondary">
            Showing <strong className="vg-text">{items.length}</strong> of{' '}
            <strong className="vg-text">{total}</strong> persisted violations
          </p>
        </div>

        {items.length === 0 ? (
          <EmptyState
            title="No violations match your filters"
            description="No persisted policy breaches match the active filter criteria."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[var(--vg-border)] text-xs uppercase tracking-wider vg-text-secondary">
                <tr>
                  <th className="py-3 pr-4">Policy / Category</th>
                  <th className="py-3 pr-4">Severity</th>
                  <th className="py-3 pr-4">Decision</th>
                  <th className="py-3 pr-4">Source</th>
                  <th className="py-3 pr-4">Agent / Call</th>
                  <th className="py-3 pr-4">Masked Evidence</th>
                  <th className="py-3 pr-4">Recorded</th>
                  <th className="py-3 text-right">Call</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--vg-border-subtle)]">
                {items.map((v) => (
                  <tr key={v.violation_id} className="hover:bg-[var(--vg-surface-hover)]/60">
                    <td className="py-3.5 pr-4">
                      <span className="rounded bg-[#3B82F6]/15 border border-[#3B82F6]/30 px-2 py-0.5 font-mono text-[11px] font-semibold text-[#3B82F6]">
                        {v.policy_id}
                      </span>
                      <p className="mt-1 text-xs font-medium vg-text">
                        {formatCategoryLabel(v.category)}
                      </p>
                    </td>
                    <td className="py-3.5 pr-4">
                      <RiskLevelBadge level={v.severity} />
                    </td>
                    <td className="py-3.5 pr-4">
                      <DecisionBadge decision={v.enforcement_decision} />
                    </td>
                    <td className="py-3.5 pr-4">
                      <span className="rounded-md border border-[var(--vg-border)] px-2 py-0.5 font-mono text-[11px] vg-text-secondary">
                        {v.source}
                      </span>
                    </td>
                    <td className="py-3.5 pr-4 text-xs">
                      <p className="font-mono vg-text">{v.agent_id}</p>
                      <p className="font-mono text-[11px] text-[#06B6D4]">{v.call_id}</p>
                      <p className="text-[11px] vg-text-muted">
                        Score: {formatRiskScore(v.risk_score)}
                      </p>
                    </td>
                    <td className="py-3.5 pr-4 max-w-xs">
                      <p className="text-xs vg-text-secondary line-clamp-2">{v.evidence}</p>
                      <p className="mt-1 text-[11px] text-[#06B6D4]">
                        {v.recommended_action}
                      </p>
                    </td>
                    <td className="py-3.5 pr-4 text-xs vg-text-muted whitespace-nowrap">
                      {formatDateTime(v.created_at)}
                    </td>
                    <td className="py-3.5 text-right">
                      <Link
                        to={`/conversations?call=${encodeURIComponent(v.call_id)}`}
                        className="text-xs font-semibold text-[#3B82F6] hover:underline whitespace-nowrap"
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

        {totalPages > 1 && (
          <div className="mt-5 flex items-center justify-between border-t border-[var(--vg-border)] pt-4 text-xs">
            <span className="vg-text-muted">
              Page {page} of {totalPages}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="rounded-lg border border-[var(--vg-border)] px-3 py-1.5 disabled:opacity-40 cursor-pointer"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="rounded-lg border border-[var(--vg-border)] px-3 py-1.5 disabled:opacity-40 cursor-pointer"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </section>
    </div>
  )
}

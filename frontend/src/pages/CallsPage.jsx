import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AuditStatusBadge,
  DecisionBadge,
  EmptyState,
  ErrorAlert,
  LoadingPanel,
  RiskLevelBadge,
} from '../components/Badges'
import { GlobalFilterBar } from '../components/GlobalFilterBar'
import { useAppContext } from '../context/AppContext'
import { useAsyncData } from '../hooks/useAsyncData'
import { downloadAuditReportCsv, extractApiError, fetchCalls } from '../services/api'
import { formatDateTime, formatRiskScore } from '../utils/formatters'

export function CallsPage() {
  const { filters, liveRefreshNonce } = useAppContext()
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [exportError, setExportError] = useState(null)
  const [exporting, setExporting] = useState(false)

  useEffect(() => {
    setPage(1)
  }, [filters])

  const fetcher = useCallback(
    () =>
      fetchCalls({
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

  async function handleExportCsv() {
    setExporting(true)
    setExportError(null)
    try {
      await downloadAuditReportCsv(filters)
    } catch (err) {
      setExportError(extractApiError(err, 'Failed to export CSV report'))
    } finally {
      setExporting(false)
    }
  }

  const items = data?.items || []
  const total = data?.total ?? 0
  const totalPages = data?.total_pages ?? 0

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight vg-text">
            Call Audit Management
          </h2>
          <p className="mt-1 text-sm vg-text-secondary">
            Search, filter, paginate, and export audited voice agent conversations
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <Link
            to="/audit/new"
            className="rounded-xl bg-[#3B82F6] px-4 py-2 text-xs font-semibold text-white hover:bg-[#2563EB] transition-colors"
          >
            + New Call Audit
          </Link>
          <button
            type="button"
            onClick={handleExportCsv}
            disabled={exporting}
            className="rounded-xl border border-[#06B6D4]/40 bg-[#06B6D4]/12 px-4 py-2 text-xs font-semibold text-[#06B6D4] hover:bg-[#06B6D4]/20 disabled:opacity-50 transition-colors cursor-pointer"
          >
            {exporting ? 'Exporting CSV...' : 'Export Filtered CSV'}
          </button>
        </div>
      </div>

      <GlobalFilterBar
        showSearch
        searchPlaceholder="Search call ID..."
        showDecision
      />

      <ErrorAlert error={error || exportError} onRetry={reload} />

      {loading && !data ? (
        <LoadingPanel label="Fetching audited calls..." />
      ) : items.length === 0 ? (
        <EmptyState
          title="No matching calls found"
          description="Try adjusting your global filters or submit a new call audit."
        />
      ) : (
        <section className="vg-card p-5">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[var(--vg-border)] text-xs uppercase tracking-wider vg-text-secondary">
                <tr>
                  <th className="py-3 pr-4">Call ID</th>
                  <th className="py-3 pr-4">Agent ID</th>
                  <th className="py-3 pr-4">Customer ID</th>
                  <th className="py-3 pr-4">Duration</th>
                  <th className="py-3 pr-4">Risk Score</th>
                  <th className="py-3 pr-4">Severity</th>
                  <th className="py-3 pr-4">Decision</th>
                  <th className="py-3 pr-4">Status</th>
                  <th className="py-3 pr-4">Created Date</th>
                  <th className="py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--vg-border-subtle)]">
                {items.map((call) => (
                  <tr key={call.call_id} className="hover:bg-[var(--vg-surface-hover)]/60">
                    <td className="py-3 pr-4 font-mono text-xs text-[#06B6D4]">
                      {call.call_id}
                    </td>
                    <td className="py-3 pr-4 font-mono text-xs vg-text">{call.agent_id}</td>
                    <td className="py-3 pr-4 font-mono text-xs vg-text-secondary">
                      {call.customer_id}
                    </td>
                    <td className="py-3 pr-4 text-xs vg-text-secondary">{call.duration}s</td>
                    <td className="py-3 pr-4 font-semibold vg-text">
                      {call.audit_result ? formatRiskScore(call.audit_result.risk_score) : '—'}
                    </td>
                    <td className="py-3 pr-4">
                      <RiskLevelBadge level={call.audit_result?.risk_level} />
                    </td>
                    <td className="py-3 pr-4">
                      <DecisionBadge decision={call.audit_result?.enforcement_decision} />
                    </td>
                    <td className="py-3 pr-4">
                      <AuditStatusBadge status={call.audit_result?.audit_status} />
                    </td>
                    <td className="py-3 pr-4 text-xs vg-text-muted whitespace-nowrap">
                      {formatDateTime(call.created_at)}
                    </td>
                    <td className="py-3 text-right">
                      <Link
                        to={`/calls/${encodeURIComponent(call.call_id)}`}
                        className="inline-flex rounded-lg border border-[#3B82F6]/35 bg-[#3B82F6]/12 px-3 py-1 text-xs font-semibold text-[#3B82F6] hover:bg-[#3B82F6]/20 whitespace-nowrap"
                      >
                        View Details
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          <div className="mt-5 flex flex-wrap items-center justify-between gap-4 border-t border-[var(--vg-border)] pt-4 text-xs vg-text-secondary">
            <div className="flex items-center gap-3">
              <span>
                Showing page <strong className="vg-text">{page}</strong> of{' '}
                <strong className="vg-text">{Math.max(totalPages, 1)}</strong> ({total}{' '}
                total records)
              </span>
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value))
                  setPage(1)
                }}
                aria-label="Rows per page"
                className="vg-input px-2.5 py-1 text-xs"
              >
                <option value={10}>10 / page</option>
                <option value={20}>20 / page</option>
                <option value={50}>50 / page</option>
              </select>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="rounded-lg border border-[var(--vg-border)] bg-[var(--vg-surface-alt)] px-3 py-1.5 vg-text hover:border-[#3B82F6]/50 disabled:opacity-40 cursor-pointer"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="rounded-lg border border-[var(--vg-border)] bg-[var(--vg-surface-alt)] px-3 py-1.5 vg-text hover:border-[#3B82F6]/50 disabled:opacity-40 cursor-pointer"
              >
                Next
              </button>
            </div>
          </div>
        </section>
      )}
    </div>
  )
}

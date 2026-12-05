import { useCallback, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AuditStatusBadge,
  EmptyState,
  ErrorAlert,
  LoadingPanel,
  RiskLevelBadge,
} from '../components/Badges'
import { useAsyncData } from '../hooks/useAsyncData'
import { downloadAuditReportCsv, extractApiError, fetchCalls } from '../services/api'

const INITIAL_FILTERS = {
  search: '',
  agent_id: '',
  risk_level: '',
  start_date: '',
  end_date: '',
}

export function CallsPage() {
  const [draftFilters, setDraftFilters] = useState(INITIAL_FILTERS)
  const [appliedFilters, setAppliedFilters] = useState(INITIAL_FILTERS)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [exportError, setExportError] = useState(null)
  const [exporting, setExporting] = useState(false)

  const fetcher = useCallback(
    () =>
      fetchCalls({
        page,
        page_size: pageSize,
        ...appliedFilters,
      }),
    [page, pageSize, appliedFilters],
  )

  const { data, loading, error, reload } = useAsyncData(fetcher, [
    page,
    pageSize,
    appliedFilters,
  ])

  function handleApplyFilters(event) {
    event.preventDefault()
    setPage(1)
    setAppliedFilters({ ...draftFilters })
  }

  function handleResetFilters() {
    setDraftFilters(INITIAL_FILTERS)
    setAppliedFilters(INITIAL_FILTERS)
    setPage(1)
  }

  async function handleExportCsv() {
    setExporting(true)
    setExportError(null)
    try {
      await downloadAuditReportCsv({
        risk_level: appliedFilters.risk_level,
        agent_id: appliedFilters.agent_id,
        search: appliedFilters.search,
        start_date: appliedFilters.start_date,
        end_date: appliedFilters.end_date,
      })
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
          <h2 className="text-xl font-bold text-white">Call Audit Management</h2>
          <p className="mt-1 text-sm text-slate-400">
            Search, filter, paginate, and inspect audited voice agent conversations
          </p>
        </div>
        <button
          type="button"
          onClick={handleExportCsv}
          disabled={exporting}
          className="rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-4 py-2 text-xs font-semibold text-cyan-300 hover:bg-cyan-500/20 disabled:opacity-50 transition-colors cursor-pointer"
        >
          {exporting ? 'Exporting CSV...' : 'Export Filtered CSV'}
        </button>
      </div>

      {/* Filters */}
      <form
        onSubmit={handleApplyFilters}
        className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg"
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <div>
            <label className="block text-xs font-medium text-slate-400">
              Search Call ID
            </label>
            <input
              type="text"
              value={draftFilters.search}
              onChange={(e) =>
                setDraftFilters((prev) => ({ ...prev, search: e.target.value }))
              }
              placeholder="e.g. call-001"
              className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-400">
              Agent ID
            </label>
            <input
              type="text"
              value={draftFilters.agent_id}
              onChange={(e) =>
                setDraftFilters((prev) => ({ ...prev, agent_id: e.target.value }))
              }
              placeholder="e.g. agent-01"
              className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-400">
              Risk Level
            </label>
            <select
              value={draftFilters.risk_level}
              onChange={(e) =>
                setDraftFilters((prev) => ({ ...prev, risk_level: e.target.value }))
              }
              className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-500 focus:outline-none"
            >
              <option value="">All levels</option>
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="critical">Critical</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-400">
              Start Date
            </label>
            <input
              type="date"
              value={draftFilters.start_date}
              onChange={(e) =>
                setDraftFilters((prev) => ({ ...prev, start_date: e.target.value }))
              }
              className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-400">
              End Date
            </label>
            <input
              type="date"
              value={draftFilters.end_date}
              onChange={(e) =>
                setDraftFilters((prev) => ({ ...prev, end_date: e.target.value }))
              }
              className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-500 focus:outline-none"
            />
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-end gap-3">
          <button
            type="button"
            onClick={handleResetFilters}
            className="rounded-xl border border-slate-700 bg-slate-950 px-4 py-2 text-xs font-medium text-slate-300 hover:text-white cursor-pointer"
          >
            Reset
          </button>
          <button
            type="submit"
            className="rounded-xl bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 transition-colors cursor-pointer"
          >
            Apply Filters
          </button>
        </div>
      </form>

      <ErrorAlert error={error || exportError} onRetry={reload} />

      {loading && !data ? (
        <LoadingPanel label="Fetching audited calls..." />
      ) : items.length === 0 ? (
        <EmptyState
          title="No matching calls found"
          description="Try adjusting your filters or submit a new call audit."
        />
      ) : (
        <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 text-xs uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="py-3 pr-4">Call ID</th>
                  <th className="py-3 pr-4">Agent ID</th>
                  <th className="py-3 pr-4">Customer ID</th>
                  <th className="py-3 pr-4">Duration</th>
                  <th className="py-3 pr-4">Risk Score</th>
                  <th className="py-3 pr-4">Risk Level</th>
                  <th className="py-3 pr-4">Audit Status</th>
                  <th className="py-3 pr-4">Created Date</th>
                  <th className="py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {items.map((call) => (
                  <tr key={call.call_id} className="hover:bg-slate-800/30">
                    <td className="py-3 pr-4 font-mono text-xs text-cyan-300">
                      {call.call_id}
                    </td>
                    <td className="py-3 pr-4 text-slate-200">{call.agent_id}</td>
                    <td className="py-3 pr-4 text-slate-300">{call.customer_id}</td>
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
                    <td className="py-3 pr-4 text-xs text-slate-400">
                      {new Date(call.created_at).toLocaleString()}
                    </td>
                    <td className="py-3 text-right">
                      <Link
                        to={`/calls/${encodeURIComponent(call.call_id)}`}
                        className="inline-flex rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-xs font-medium text-cyan-300 hover:bg-cyan-500/20"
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
          <div className="mt-5 flex flex-wrap items-center justify-between gap-4 border-t border-slate-800 pt-4 text-xs text-slate-400">
            <div className="flex items-center gap-3">
              <span>
                Showing page <strong className="text-white">{page}</strong> of{' '}
                <strong className="text-white">{Math.max(totalPages, 1)}</strong> ({total}{' '}
                total records)
              </span>
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value))
                  setPage(1)
                }}
                aria-label="Rows per page"
                className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-slate-200"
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
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-200 hover:border-cyan-500/40 disabled:opacity-40 cursor-pointer"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-200 hover:border-cyan-500/40 disabled:opacity-40 cursor-pointer"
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

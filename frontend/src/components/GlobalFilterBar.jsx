import { useAppContext } from '../context/AppContext'
import { countActiveFilters, formatCategoryLabel } from '../utils/formatters'
import { SearchIcon } from './Icons'

export function GlobalFilterBar({
  showSearch = true,
  searchPlaceholder = 'Search ID or policy...',
  showDecision = false,
  showLookback = false,
}) {
  const { filters, updateFilters, resetFilters, filterOptions } = useAppContext()
  const activeCount = countActiveFilters(filters)

  return (
    <section
      aria-label="Global dashboard filters"
      className="vg-card p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider vg-text-secondary">
            Global Filters
          </span>
          {activeCount > 0 && (
            <span className="rounded-full bg-[#3B82F6]/15 border border-[#3B82F6]/35 px-2 py-0.5 text-[11px] font-semibold text-[#3B82F6]">
              {activeCount} active
            </span>
          )}
        </div>
        {activeCount > 0 && (
          <button
            type="button"
            onClick={resetFilters}
            className="text-xs font-medium text-[#06B6D4] hover:underline cursor-pointer"
          >
            Reset all filters
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-6">
        {showSearch && (
          <div>
            <label className="block text-[11px] font-medium uppercase tracking-wide vg-text-muted mb-1">
              Search
            </label>
            <div className="relative">
              <SearchIcon className="h-3.5 w-3.5 vg-text-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                value={filters.search}
                onChange={(e) => updateFilters({ search: e.target.value })}
                placeholder={searchPlaceholder}
                className="vg-input w-full pl-8 pr-3 py-2 text-xs"
              />
            </div>
          </div>
        )}

        <div>
          <label className="block text-[11px] font-medium uppercase tracking-wide vg-text-muted mb-1">
            Agent
          </label>
          <select
            aria-label="Filter by agent"
            value={filters.agent_id}
            onChange={(e) => updateFilters({ agent_id: e.target.value })}
            className="vg-input w-full px-3 py-2 text-xs"
          >
            <option value="">All agents</option>
            {filterOptions.agents.map((agent) => (
              <option key={agent} value={agent}>
                {agent}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-[11px] font-medium uppercase tracking-wide vg-text-muted mb-1">
            Severity
          </label>
          <select
            aria-label="Filter by severity"
            value={filters.risk_level}
            onChange={(e) => updateFilters({ risk_level: e.target.value })}
            className="vg-input w-full px-3 py-2 text-xs"
          >
            <option value="">All severities</option>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="critical">Critical</option>
          </select>
        </div>

        <div>
          <label className="block text-[11px] font-medium uppercase tracking-wide vg-text-muted mb-1">
            Violation Category
          </label>
          <select
            aria-label="Filter by violation category"
            value={filters.category}
            onChange={(e) => updateFilters({ category: e.target.value })}
            className="vg-input w-full px-3 py-2 text-xs"
          >
            <option value="">All categories</option>
            {filterOptions.categories.map((cat) => (
              <option key={cat} value={cat}>
                {formatCategoryLabel(cat)}
              </option>
            ))}
          </select>
        </div>

        {showDecision && (
          <div>
            <label className="block text-[11px] font-medium uppercase tracking-wide vg-text-muted mb-1">
              Decision
            </label>
            <select
              aria-label="Filter by enforcement decision"
              value={filters.decision}
              onChange={(e) => updateFilters({ decision: e.target.value })}
              className="vg-input w-full px-3 py-2 text-xs"
            >
              <option value="">All decisions</option>
              <option value="ALLOW">ALLOW</option>
              <option value="FLAG">FLAG</option>
              <option value="BLOCK">BLOCK</option>
            </select>
          </div>
        )}

        <div>
          <label className="block text-[11px] font-medium uppercase tracking-wide vg-text-muted mb-1">
            Start Date
          </label>
          <input
            type="date"
            aria-label="Filter start date"
            value={filters.start_date}
            onChange={(e) => updateFilters({ start_date: e.target.value })}
            className="vg-input w-full px-3 py-2 text-xs"
          />
        </div>

        <div>
          <label className="block text-[11px] font-medium uppercase tracking-wide vg-text-muted mb-1">
            End Date
          </label>
          <input
            type="date"
            aria-label="Filter end date"
            value={filters.end_date}
            onChange={(e) => updateFilters({ end_date: e.target.value })}
            className="vg-input w-full px-3 py-2 text-xs"
          />
        </div>

        {showLookback && (
          <div>
            <label className="block text-[11px] font-medium uppercase tracking-wide vg-text-muted mb-1">
              Trend Window
            </label>
            <select
              aria-label="Trend lookback days"
              value={filters.days}
              onChange={(e) => updateFilters({ days: Number(e.target.value) })}
              className="vg-input w-full px-3 py-2 text-xs"
            >
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={90}>Last 90 days</option>
              <option value={365}>Last 365 days</option>
            </select>
          </div>
        )}
      </div>
    </section>
  )
}

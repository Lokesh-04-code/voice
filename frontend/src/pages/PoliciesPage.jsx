import { useCallback } from 'react'
import { EmptyState, ErrorAlert, LoadingPanel, RiskLevelBadge } from '../components/Badges'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchPolicies } from '../services/api'

export function PoliciesPage() {
  const fetcher = useCallback(() => fetchPolicies(), [])
  const { data, loading, error, reload } = useAsyncData(fetcher, [])

  if (loading && !data) {
    return <LoadingPanel label="Loading configured safety policies..." />
  }

  const policies = data?.policies || []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white">Policy Management</h2>
          <p className="mt-1 text-sm text-slate-400">
            Active deterministic safety policies loaded from the backend PolicyRegistry (read-only)
          </p>
        </div>
        <span className="rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-xs font-medium text-cyan-300">
          {policies.length} Configured Policies
        </span>
      </div>

      <ErrorAlert error={error} onRetry={reload} />

      {policies.length === 0 ? (
        <EmptyState
          title="No policies loaded"
          description="No safety policies were returned by the backend registry."
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {policies.map((policy) => (
            <article
              key={policy.policy_id}
              className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-xs font-semibold text-cyan-300">
                      {policy.policy_id}
                    </span>
                    <h3 className="text-base font-semibold text-white">
                      {policy.name}
                    </h3>
                  </div>
                  <p className="mt-1 text-xs font-mono text-slate-400">
                    Category: {policy.category}
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <RiskLevelBadge level={policy.severity} />
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
                      policy.enabled
                        ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                        : 'border-slate-700 bg-slate-800 text-slate-400'
                    }`}
                  >
                    {policy.enabled ? 'Enabled' : 'Disabled'}
                  </span>
                </div>
              </div>

              <p className="mt-3 text-sm text-slate-300">{policy.description}</p>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-3 text-xs">
                <span className="text-slate-400">
                  Risk Weight:{' '}
                  <strong className="text-white">{policy.risk_weight}</strong>
                </span>
                <span className="text-cyan-300">{policy.recommended_action}</span>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  )
}

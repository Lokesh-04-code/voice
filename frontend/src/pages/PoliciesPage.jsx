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
          <h2 className="text-2xl font-bold tracking-tight vg-text">
            Safety Policy Registry
          </h2>
          <p className="mt-1 text-sm vg-text-secondary">
            Active deterministic and compliance guardrails loaded from the backend PolicyRegistry
          </p>
        </div>
        <span className="rounded-full border border-[#3B82F6]/35 bg-[#3B82F6]/12 px-3 py-1 text-xs font-semibold text-[#3B82F6]">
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
            <article key={policy.policy_id} className="vg-card p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="rounded-md border border-[#3B82F6]/35 bg-[#3B82F6]/12 px-2 py-0.5 font-mono text-xs font-semibold text-[#3B82F6]">
                      {policy.policy_id}
                    </span>
                    <h3 className="text-base font-semibold vg-text">
                      {policy.name}
                    </h3>
                  </div>
                  <p className="mt-1 text-xs font-mono vg-text-muted">
                    Category: {policy.category}
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <RiskLevelBadge level={policy.severity} />
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
                      policy.enabled
                        ? 'border-emerald-500/35 bg-emerald-500/12 text-emerald-500'
                        : 'border-[var(--vg-border)] bg-[var(--vg-surface-alt)] vg-text-muted'
                    }`}
                  >
                    {policy.enabled ? 'Enabled' : 'Disabled'}
                  </span>
                </div>
              </div>

              <p className="mt-3 text-sm vg-text-secondary">{policy.description}</p>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--vg-border)] pt-3 text-xs">
                <span className="vg-text-secondary">
                  Risk Weight:{' '}
                  <strong className="vg-text">{policy.risk_weight}</strong>
                </span>
                <span className="font-medium text-[#06B6D4]">
                  {policy.recommended_action}
                </span>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  )
}

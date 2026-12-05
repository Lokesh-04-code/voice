import { useCallback } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  AuditStatusBadge,
  DecisionBadge,
  EmptyState,
  ErrorAlert,
  LoadingPanel,
  RiskLevelBadge,
} from '../components/Badges'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchCallDetail } from '../services/api'
import { formatCategoryLabel, formatDateTime, formatRiskScore } from '../utils/formatters'

export function CallDetailPage() {
  const { callId } = useParams()
  const fetcher = useCallback(() => fetchCallDetail(callId), [callId])
  const { data: call, loading, error, reload } = useAsyncData(fetcher, [callId])

  if (loading && !call) {
    return <LoadingPanel label={`Loading audit details for ${callId}...`} />
  }

  const audit = call?.audit_result
  const violations = audit?.violations || []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link
            to="/calls"
            className="text-xs font-semibold text-[#3B82F6] hover:underline"
          >
            &larr; Back to Call Audits
          </Link>
          <h2 className="mt-1 text-2xl font-bold tracking-tight vg-text">
            Audit Details:{' '}
            <span className="font-mono text-[#06B6D4]">{callId}</span>
          </h2>
        </div>
        {audit && (
          <div className="flex flex-wrap items-center gap-2.5">
            <DecisionBadge decision={audit.enforcement_decision} />
            <RiskLevelBadge level={audit.risk_level} />
            <AuditStatusBadge status={audit.audit_status} />
          </div>
        )}
      </div>

      <ErrorAlert error={error} onRetry={reload} />

      {call && (
        <>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-5">
            <div className="vg-card p-4">
              <p className="text-xs vg-text-secondary">Final Risk Score</p>
              <p className="mt-2 text-3xl font-bold vg-text">
                {audit ? formatRiskScore(audit.risk_score) : '—'}
                <span className="text-sm font-normal vg-text-muted"> / 100</span>
              </p>
            </div>
            <div className="vg-card p-4">
              <p className="text-xs vg-text-secondary">Agent ID</p>
              <p className="mt-2 font-mono text-sm font-semibold vg-text">
                {call.agent_id}
              </p>
            </div>
            <div className="vg-card p-4">
              <p className="text-xs vg-text-secondary">Customer ID</p>
              <p className="mt-2 font-mono text-sm font-semibold vg-text">
                {call.customer_id}
              </p>
            </div>
            <div className="vg-card p-4">
              <p className="text-xs vg-text-secondary">Duration</p>
              <p className="mt-2 text-sm font-semibold vg-text">
                {call.duration} seconds
              </p>
            </div>
            <div className="vg-card p-4">
              <p className="text-xs vg-text-secondary">Created At</p>
              <p className="mt-2 text-xs font-medium vg-text-secondary">
                {formatDateTime(call.created_at)}
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section className="vg-card p-5">
              <div className="mb-4 flex items-center justify-between">
                <h3 className="text-sm font-semibold vg-text">
                  Detected Violations ({violations.length})
                </h3>
                {audit?.audit_id && (
                  <span className="font-mono text-[11px] vg-text-muted">
                    Audit {audit.audit_id.slice(0, 8)}
                  </span>
                )}
              </div>

              {violations.length === 0 ? (
                <EmptyState
                  title="No policy violations detected"
                  description="This conversation satisfied all active VoiceGuard safety checks."
                />
              ) : (
                <div className="space-y-3">
                  {violations.map((v) => (
                    <div key={v.violation_id} className="vg-card-alt p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="rounded-md border border-[#3B82F6]/35 bg-[#3B82F6]/12 px-2 py-0.5 font-mono text-xs font-semibold text-[#3B82F6]">
                            {v.policy_id}
                          </span>
                          <span className="text-sm font-semibold vg-text">
                            {formatCategoryLabel(v.category)}
                          </span>
                        </div>
                        <RiskLevelBadge level={v.severity} />
                      </div>
                      <p className="mt-2.5 text-sm vg-text-secondary">
                        <span className="text-xs font-semibold uppercase tracking-wider vg-text">
                          Masked Evidence:{' '}
                        </span>
                        {v.evidence}
                      </p>
                      <p className="mt-2 text-xs text-[#06B6D4]">
                        <span className="font-semibold vg-text-secondary">
                          Recommended Action:{' '}
                        </span>
                        {v.recommended_action}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="vg-card p-5">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold vg-text">
                  Conversation Transcript ({call.transcript.length} turns)
                </h3>
                <span className="rounded-full border border-emerald-500/35 bg-emerald-500/12 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-500">
                  Sensitive PII Masked
                </span>
              </div>
              <div className="space-y-3 max-h-[34rem] overflow-y-auto pr-1">
                {call.transcript.map((turn, idx) => {
                  const isAgent = turn.speaker === 'agent'
                  return (
                    <div
                      key={idx}
                      className={`rounded-xl border p-3.5 ${
                        isAgent
                          ? 'border-[#3B82F6]/30 bg-[#3B82F6]/8'
                          : 'border-[var(--vg-border-subtle)] bg-[var(--vg-surface-alt)]'
                      }`}
                    >
                      <div className="flex items-center justify-between text-xs">
                        <span
                          className={`font-semibold uppercase tracking-wider ${
                            isAgent ? 'text-[#3B82F6]' : 'text-[#06B6D4]'
                          }`}
                        >
                          {turn.speaker}
                        </span>
                        {turn.timestamp !== null && turn.timestamp !== undefined && (
                          <span className="font-mono vg-text-muted">
                            t = {turn.timestamp}s
                          </span>
                        )}
                      </div>
                      <p className="mt-1.5 text-sm vg-text">{turn.text}</p>
                    </div>
                  )
                })}
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  )
}

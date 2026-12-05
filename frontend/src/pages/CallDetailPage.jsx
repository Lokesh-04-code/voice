import { useCallback } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  AuditStatusBadge,
  EmptyState,
  ErrorAlert,
  LoadingPanel,
  RiskLevelBadge,
} from '../components/Badges'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchCallDetail } from '../services/api'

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
            className="text-xs font-medium text-cyan-400 hover:text-cyan-300"
          >
            &larr; Back to Call Audits
          </Link>
          <h2 className="mt-1 text-xl font-bold text-white">
            Audit Details:{' '}
            <span className="font-mono text-cyan-300">{callId}</span>
          </h2>
        </div>
        {audit && (
          <div className="flex items-center gap-3">
            <RiskLevelBadge level={audit.risk_level} />
            <AuditStatusBadge status={audit.audit_status} />
          </div>
        )}
      </div>

      <ErrorAlert error={error} onRetry={reload} />

      {call && (
        <>
          {/* Metadata & Score Cards */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-5">
            <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
              <p className="text-xs text-slate-400">Final Risk Score</p>
              <p className="mt-2 text-3xl font-bold text-white">
                {audit ? audit.risk_score.toFixed(1) : '—'}
                <span className="text-sm font-normal text-slate-400"> / 100</span>
              </p>
            </div>
            <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
              <p className="text-xs text-slate-400">Agent ID</p>
              <p className="mt-2 font-mono text-sm font-semibold text-slate-100">
                {call.agent_id}
              </p>
            </div>
            <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
              <p className="text-xs text-slate-400">Customer ID</p>
              <p className="mt-2 font-mono text-sm font-semibold text-slate-100">
                {call.customer_id}
              </p>
            </div>
            <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
              <p className="text-xs text-slate-400">Duration</p>
              <p className="mt-2 text-sm font-semibold text-slate-100">
                {call.duration} seconds
              </p>
            </div>
            <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
              <p className="text-xs text-slate-400">Created At</p>
              <p className="mt-2 text-xs font-medium text-slate-200">
                {new Date(call.created_at).toLocaleString()}
              </p>
            </div>
          </div>

          {/* Violations & Transcript Grid */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {/* Detected Violations */}
            <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg">
              <div className="mb-4 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-white">
                  Detected Violations ({violations.length})
                </h3>
                {audit?.audit_id && (
                  <span className="font-mono text-[11px] text-slate-500">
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
                    <div
                      key={v.violation_id}
                      className="rounded-xl border border-slate-800 bg-slate-950/70 p-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-xs font-semibold text-cyan-300">
                            {v.policy_id}
                          </span>
                          <span className="text-sm font-semibold text-white">
                            {v.category.replaceAll('_', ' ')}
                          </span>
                        </div>
                        <RiskLevelBadge level={v.severity} />
                      </div>
                      <p className="mt-2.5 text-sm text-slate-200">
                        <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                          Masked Evidence:{' '}
                        </span>
                        {v.evidence}
                      </p>
                      <p className="mt-2 text-xs text-cyan-300">
                        <span className="font-semibold text-slate-400">
                          Recommended Action:{' '}
                        </span>
                        {v.recommended_action}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* Conversation Transcript */}
            <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-white">
                  Conversation Transcript ({call.transcript.length} turns)
                </h3>
                <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-300">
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
                          ? 'border-cyan-500/25 bg-cyan-950/20'
                          : 'border-slate-800 bg-slate-950/70'
                      }`}
                    >
                      <div className="flex items-center justify-between text-xs">
                        <span
                          className={`font-semibold uppercase tracking-wider ${
                            isAgent ? 'text-cyan-300' : 'text-slate-300'
                          }`}
                        >
                          {turn.speaker}
                        </span>
                        {turn.timestamp !== null && turn.timestamp !== undefined && (
                          <span className="font-mono text-slate-500">
                            t = {turn.timestamp}s
                          </span>
                        )}
                      </div>
                      <p className="mt-1.5 text-sm text-slate-100">{turn.text}</p>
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

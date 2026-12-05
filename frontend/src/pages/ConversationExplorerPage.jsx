import { useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  AuditStatusBadge,
  DecisionBadge,
  EmptyState,
  ErrorAlert,
  LoadingSkeleton,
  RiskLevelBadge,
} from '../components/Badges'
import { GlobalFilterBar } from '../components/GlobalFilterBar'
import { RefreshIcon } from '../components/Icons'
import { useAppContext } from '../context/AppContext'
import { useAsyncData } from '../hooks/useAsyncData'
import {
  extractApiError,
  fetchCallDetail,
  fetchCalls,
  fetchRealtimeSessionDetail,
  fetchRealtimeSessions,
} from '../services/api'
import { formatCategoryLabel, formatDateTime, formatRiskScore } from '../utils/formatters'

export function ConversationExplorerPage() {
  const { filters, liveRefreshNonce } = useAppContext()
  const [searchParams, setSearchParams] = useSearchParams()
  const initialSession = searchParams.get('session')

  const [tab, setTab] = useState(initialSession ? 'realtime' : 'audited')
  const [page, setPage] = useState(1)
  const [pageSize] = useState(12)

  const [selectedCallId, setSelectedCallId] = useState(searchParams.get('call') || '')
  const [selectedSessionId, setSelectedSessionId] = useState(initialSession || '')
  const [detailData, setDetailData] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState(null)

  useEffect(() => {
    setPage(1)
  }, [filters])

  const callsFetcher = useCallback(
    () =>
      fetchCalls({
        page,
        page_size: pageSize,
        ...filters,
      }),
    [page, pageSize, filters, liveRefreshNonce],
  )

  const sessionsFetcher = useCallback(
    () =>
      fetchRealtimeSessions({
        agent_id: filters.agent_id,
        limit: 100,
      }),
    [filters.agent_id, liveRefreshNonce],
  )

  const callsQuery = useAsyncData(callsFetcher, [page, pageSize, filters, liveRefreshNonce])
  const sessionsQuery = useAsyncData(sessionsFetcher, [filters.agent_id, liveRefreshNonce])

  const callItems = callsQuery.data?.items || []
  const totalCalls = callsQuery.data?.total ?? 0
  const totalPages = callsQuery.data?.total_pages ?? 0

  const sessionItems = (sessionsQuery.data?.sessions || []).filter((s) => {
    if (!filters.search) return true
    const q = filters.search.toLowerCase()
    return (
      s.conversation_id.toLowerCase().includes(q) ||
      s.agent_id.toLowerCase().includes(q)
    )
  })

  // Auto-select first conversation when list loads
  useEffect(() => {
    if (tab === 'audited' && !selectedCallId && callItems.length > 0) {
      setSelectedCallId(callItems[0].call_id)
    }
    if (tab === 'realtime' && !selectedSessionId && sessionItems.length > 0) {
      setSelectedSessionId(sessionItems[0].conversation_id)
    }
  }, [tab, callItems, sessionItems, selectedCallId, selectedSessionId])

  const loadSelectedDetail = useCallback(async () => {
    const activeId = tab === 'audited' ? selectedCallId : selectedSessionId
    if (!activeId) {
      setDetailData(null)
      return
    }
    setDetailLoading(true)
    setDetailError(null)
    try {
      const res =
        tab === 'audited'
          ? await fetchCallDetail(activeId)
          : await fetchRealtimeSessionDetail(activeId)
      setDetailData(res)
    } catch (err) {
      setDetailError(extractApiError(err, 'Failed to load conversation transcript'))
    } finally {
      setDetailLoading(false)
    }
  }, [tab, selectedCallId, selectedSessionId, liveRefreshNonce])

  useEffect(() => {
    loadSelectedDetail()
  }, [loadSelectedDetail])

  function handleSelectCall(callId) {
    setSelectedCallId(callId)
    setSearchParams({ call: callId })
  }

  function handleSelectSession(sessionId) {
    setSelectedSessionId(sessionId)
    setSearchParams({ session: sessionId })
  }

  const activeError = tab === 'audited' ? callsQuery.error : sessionsQuery.error

  return (
    <div className="space-y-6">
      {/* Header + Mode Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight vg-text">
            Conversation Explorer
          </h2>
          <p className="mt-1 text-sm vg-text-secondary">
            Split-pane transcript inspection, highlighted violations, and live WebSocket session logs
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-xl border border-[var(--vg-border)] bg-[var(--vg-surface)] p-1">
            <button
              type="button"
              onClick={() => setTab('audited')}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                tab === 'audited'
                  ? 'bg-[#3B82F6] text-white'
                  : 'vg-text-secondary hover:text-[var(--vg-text)]'
              }`}
            >
              Audited Transcripts ({totalCalls})
            </button>
            <button
              type="button"
              onClick={() => setTab('realtime')}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                tab === 'realtime'
                  ? 'bg-[#8B5CF6] text-white'
                  : 'vg-text-secondary hover:text-[var(--vg-text)]'
              }`}
            >
              Live Sessions ({sessionItems.length})
            </button>
          </div>
          <button
            type="button"
            onClick={() => {
              callsQuery.reload()
              sessionsQuery.reload()
              loadSelectedDetail()
            }}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--vg-border)] bg-[var(--vg-surface)] px-3 py-2 text-xs font-semibold vg-text hover:border-[#3B82F6]/50 cursor-pointer"
          >
            <RefreshIcon className="h-3.5 w-3.5 text-[#06B6D4]" />
            Refresh
          </button>
        </div>
      </div>

      <GlobalFilterBar
        showSearch
        searchPlaceholder="Search conversation / call ID..."
        showDecision
      />

      <ErrorAlert
        error={activeError}
        onRetry={tab === 'audited' ? callsQuery.reload : sessionsQuery.reload}
      />

      {/* Explorer Split Grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left List Column */}
        <section className="vg-card p-4 lg:col-span-5 flex flex-col">
          <div className="mb-3 flex items-center justify-between border-b border-[var(--vg-border)] pb-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider vg-text-secondary">
              {tab === 'audited' ? 'Conversation History' : 'Real-Time Sessions'}
            </h3>
            <span className="text-xs vg-text-muted">
              {tab === 'audited' ? `${totalCalls} matches` : `${sessionItems.length} sessions`}
            </span>
          </div>

          {(tab === 'audited' ? callsQuery.loading : sessionsQuery.loading) && !detailData ? (
            <LoadingSkeleton rows={6} />
          ) : tab === 'audited' ? (
            callItems.length === 0 ? (
              <EmptyState
                title="No conversations match filters"
                description="Try clearing search, date range, severity, or category filters."
              />
            ) : (
              <>
                <div className="space-y-2 flex-1 max-h-[38rem] overflow-y-auto pr-1">
                  {callItems.map((call) => {
                    const isSelected = selectedCallId === call.call_id
                    const audit = call.audit_result
                    return (
                      <button
                        key={call.call_id}
                        type="button"
                        onClick={() => handleSelectCall(call.call_id)}
                        className={`w-full text-left rounded-xl border p-3.5 transition-colors cursor-pointer ${
                          isSelected
                            ? 'border-[#3B82F6] bg-[#3B82F6]/10'
                            : 'border-[var(--vg-border-subtle)] bg-[var(--vg-surface-alt)] hover:border-[#3B82F6]/40'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate font-mono text-xs font-semibold text-[#06B6D4]">
                            {call.call_id}
                          </span>
                          <DecisionBadge decision={audit?.enforcement_decision} />
                        </div>
                        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                          <span className="font-mono vg-text-secondary">
                            {call.agent_id}
                          </span>
                          <div className="flex items-center gap-2">
                            <RiskLevelBadge level={audit?.risk_level} />
                            <span className="font-semibold vg-text">
                              {audit ? formatRiskScore(audit.risk_score) : '—'}
                            </span>
                          </div>
                        </div>
                        <p className="mt-1.5 text-[11px] vg-text-muted">
                          {formatDateTime(call.created_at)} • {audit?.total_violations ?? 0} violations
                        </p>
                      </button>
                    )
                  })}
                </div>

                {totalPages > 1 && (
                  <div className="mt-4 flex items-center justify-between border-t border-[var(--vg-border)] pt-3 text-xs">
                    <span className="vg-text-muted">
                      Page {page} of {totalPages}
                    </span>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={page <= 1}
                        onClick={() => setPage((p) => Math.max(1, p - 1))}
                        className="rounded-lg border border-[var(--vg-border)] px-2.5 py-1 disabled:opacity-40 cursor-pointer"
                      >
                        Prev
                      </button>
                      <button
                        type="button"
                        disabled={page >= totalPages}
                        onClick={() => setPage((p) => p + 1)}
                        className="rounded-lg border border-[var(--vg-border)] px-2.5 py-1 disabled:opacity-40 cursor-pointer"
                      >
                        Next
                      </button>
                    </div>
                  </div>
                )}
              </>
            )
          ) : sessionItems.length === 0 ? (
            <EmptyState
              title="No real-time sessions recorded"
              description="WebSocket sessions and external enforcement calls will appear here."
            />
          ) : (
            <div className="space-y-2 flex-1 max-h-[38rem] overflow-y-auto pr-1">
              {sessionItems.map((sess) => {
                const isSelected = selectedSessionId === sess.conversation_id
                return (
                  <button
                    key={sess.conversation_id}
                    type="button"
                    onClick={() => handleSelectSession(sess.conversation_id)}
                    className={`w-full text-left rounded-xl border p-3.5 transition-colors cursor-pointer ${
                      isSelected
                        ? 'border-[#8B5CF6] bg-[#8B5CF6]/10'
                        : 'border-[var(--vg-border-subtle)] bg-[var(--vg-surface-alt)] hover:border-[#8B5CF6]/40'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-mono text-xs font-semibold text-[#8B5CF6]">
                        {sess.conversation_id}
                      </span>
                      <span className="rounded-md border border-[var(--vg-border)] px-2 py-0.5 text-[10px] font-semibold uppercase vg-text-secondary">
                        {sess.status}
                      </span>
                    </div>
                    <div className="mt-2 flex items-center justify-between text-xs">
                      <span className="font-mono vg-text-secondary">{sess.agent_id}</span>
                      <span className="font-semibold vg-text">
                        Peak {formatRiskScore(sess.peak_risk_score)}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] vg-text-muted">
                      {sess.total_events} events • {sess.critical_alerts} critical alerts
                    </p>
                  </button>
                )
              })}
            </div>
          )}
        </section>

        {/* Right Conversation Detail & Highlighted Transcript */}
        <section className="vg-card p-5 lg:col-span-7">
          {detailLoading ? (
            <LoadingSkeleton rows={6} />
          ) : detailError ? (
            <ErrorAlert error={detailError} onRetry={loadSelectedDetail} />
          ) : !detailData ? (
            <EmptyState
              title="Select a conversation"
              description="Choose an audited call or live session from the list to inspect its masked transcript and violations."
            />
          ) : tab === 'audited' ? (
            <AuditedDetailView call={detailData} />
          ) : (
            <RealtimeDetailView session={detailData} />
          )}
        </section>
      </div>
    </div>
  )
}

function AuditedDetailView({ call }) {
  const audit = call.audit_result
  const violations = audit?.violations || []

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--vg-border)] pb-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider vg-text-muted">
            Audited Conversation
          </p>
          <h3 className="mt-0.5 font-mono text-base font-bold text-[#06B6D4]">
            {call.call_id}
          </h3>
          <p className="mt-1 text-xs vg-text-secondary">
            Agent <span className="font-mono vg-text">{call.agent_id}</span> • Customer{' '}
            <span className="font-mono vg-text">{call.customer_id}</span> • {call.duration}s
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <DecisionBadge decision={audit?.enforcement_decision} />
          <RiskLevelBadge level={audit?.risk_level} />
          <AuditStatusBadge status={audit?.audit_status} />
          <Link
            to={`/calls/${encodeURIComponent(call.call_id)}`}
            className="rounded-lg border border-[var(--vg-border)] px-2.5 py-1 text-xs font-medium text-[#3B82F6] hover:border-[#3B82F6]/50"
          >
            Full Page &rarr;
          </Link>
        </div>
      </div>

      {/* Metrics Strip */}
      <div className="grid grid-cols-3 gap-3">
        <div className="vg-card-alt p-3">
          <p className="text-[11px] uppercase vg-text-muted">Risk Score</p>
          <p className="mt-1 text-xl font-bold vg-text">
            {audit ? formatRiskScore(audit.risk_score) : '—'}{' '}
            <span className="text-xs font-normal vg-text-muted">/ 100</span>
          </p>
        </div>
        <div className="vg-card-alt p-3">
          <p className="text-[11px] uppercase vg-text-muted">Violations</p>
          <p className="mt-1 text-xl font-bold vg-text">{violations.length}</p>
        </div>
        <div className="vg-card-alt p-3">
          <p className="text-[11px] uppercase vg-text-muted">Turns</p>
          <p className="mt-1 text-xl font-bold vg-text">{call.transcript?.length || 0}</p>
        </div>
      </div>

      {/* Highlighted Violations */}
      {violations.length > 0 && (
        <div className="space-y-2.5">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-red-400">
            Highlighted Policy Violations ({violations.length})
          </h4>
          {violations.map((v) => (
            <div
              key={v.violation_id}
              className="rounded-xl border border-red-500/35 bg-red-500/8 p-3.5 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="rounded bg-[#3B82F6]/15 border border-[#3B82F6]/35 px-2 py-0.5 font-mono font-semibold text-[#3B82F6]">
                    {v.policy_id}
                  </span>
                  <span className="font-semibold vg-text">
                    {formatCategoryLabel(v.category)}
                  </span>
                </div>
                <RiskLevelBadge level={v.severity} />
              </div>
              <p className="mt-2 vg-text-secondary">
                <strong className="vg-text">Evidence:</strong> {v.evidence}
              </p>
              <p className="mt-1 text-[#06B6D4]">
                <strong>Action:</strong> {v.recommended_action}
              </p>
            </div>
          ))}
        </div>
      )}

      {/* Readable Transcript Layout */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h4 className="text-xs font-semibold uppercase tracking-wider vg-text-secondary">
            Conversation Transcript (PII Masked)
          </h4>
          <span className="text-[11px] text-emerald-500 font-medium">
            Privacy Safe
          </span>
        </div>
        <div className="space-y-2.5 max-h-[26rem] overflow-y-auto pr-1">
          {(call.transcript || []).map((turn, idx) => {
            const isAgent = turn.speaker === 'agent'
            const matchedViolation = isAgent
              ? violations.find(
                  (v) =>
                    v.evidence &&
                    turn.text &&
                    turn.text.toLowerCase().includes(v.evidence.slice(0, 20).toLowerCase()),
                )
              : null
            return (
              <div
                key={idx}
                className={`rounded-xl border p-3.5 ${
                  matchedViolation
                    ? 'border-red-500/50 bg-red-500/10'
                    : isAgent
                      ? 'border-[#3B82F6]/30 bg-[#3B82F6]/8'
                      : 'border-[var(--vg-border-subtle)] bg-[var(--vg-surface-alt)]'
                }`}
              >
                <div className="flex items-center justify-between text-[11px]">
                  <div className="flex items-center gap-2">
                    <span
                      className={`font-bold uppercase tracking-wider ${
                        isAgent ? 'text-[#3B82F6]' : 'text-[#06B6D4]'
                      }`}
                    >
                      {turn.speaker}
                    </span>
                    {matchedViolation && (
                      <span className="rounded bg-red-500/20 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-red-400">
                        {matchedViolation.policy_id}
                      </span>
                    )}
                  </div>
                  {turn.timestamp !== null && turn.timestamp !== undefined && (
                    <span className="font-mono vg-text-muted">t={turn.timestamp}s</span>
                  )}
                </div>
                <p className="mt-1.5 text-sm leading-relaxed vg-text">{turn.text}</p>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}

function RealtimeDetailView({ session }) {
  const events = session.events || []
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--vg-border)] pb-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider vg-text-muted">
            Real-Time Monitoring Session
          </p>
          <h3 className="mt-0.5 font-mono text-base font-bold text-[#8B5CF6]">
            {session.conversation_id}
          </h3>
          <p className="mt-1 text-xs vg-text-secondary">
            Agent <span className="font-mono vg-text">{session.agent_id}</span> • Customer{' '}
            <span className="font-mono vg-text">{session.customer_id}</span>
          </p>
        </div>
        <span className="rounded-full border border-[#8B5CF6]/40 bg-[#8B5CF6]/12 px-3 py-1 text-xs font-semibold uppercase text-[#8B5CF6]">
          {session.status}
        </span>
      </div>

      <div className="grid grid-cols-3 gap-3">
        <div className="vg-card-alt p-3">
          <p className="text-[11px] uppercase vg-text-muted">Peak Risk</p>
          <p className="mt-1 text-xl font-bold vg-text">
            {formatRiskScore(session.peak_risk_score)}
          </p>
        </div>
        <div className="vg-card-alt p-3">
          <p className="text-[11px] uppercase vg-text-muted">Critical Alerts</p>
          <p className="mt-1 text-xl font-bold text-red-500">{session.critical_alerts}</p>
        </div>
        <div className="vg-card-alt p-3">
          <p className="text-[11px] uppercase vg-text-muted">Events</p>
          <p className="mt-1 text-xl font-bold vg-text">{session.total_events}</p>
        </div>
      </div>

      <div className="space-y-2.5 max-h-[28rem] overflow-y-auto pr-1">
        {events.map((evt) => (
          <div
            key={evt.event_id}
            className={`rounded-xl border p-3.5 ${
              evt.enforcement_decision === 'BLOCK'
                ? 'border-red-500/45 bg-red-500/10'
                : evt.enforcement_decision === 'FLAG'
                  ? 'border-amber-500/40 bg-amber-500/10'
                  : 'border-[var(--vg-border-subtle)] bg-[var(--vg-surface-alt)]'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2">
                <span className="font-mono text-[11px] vg-text-muted">
                  #{evt.sequence_number}
                </span>
                <span className="font-semibold uppercase text-[#06B6D4]">
                  {evt.speaker || evt.event_type}
                </span>
                {evt.speaker === 'agent' && (
                  <DecisionBadge decision={evt.enforcement_decision} />
                )}
              </div>
              <span className="font-mono text-[11px] vg-text-muted">
                {evt.latency_ms ? `${evt.latency_ms.toFixed(1)} ms` : formatDateTime(evt.created_at)}
              </span>
            </div>
            {evt.masked_text && (
              <p className="mt-1.5 text-sm vg-text">{evt.masked_text}</p>
            )}
            {evt.decision_reason && evt.speaker === 'agent' && (
              <p className="mt-1.5 text-xs vg-text-secondary">{evt.decision_reason}</p>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}

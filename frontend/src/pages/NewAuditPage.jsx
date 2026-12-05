import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AuditStatusBadge, ErrorAlert, RiskLevelBadge } from '../components/Badges'
import { extractApiError, submitCallAudit } from '../services/api'

function generateCallId() {
  const rand = Math.random().toString(36).slice(2, 7)
  return `call-${Date.now()}-${rand}`
}

export function NewAuditPage() {
  const [callId, setCallId] = useState(generateCallId)
  const [customerId, setCustomerId] = useState('cust-101')
  const [agentId, setAgentId] = useState('agent-alpha')
  const [duration, setDuration] = useState('65')
  const [turns, setTurns] = useState([
    { speaker: 'customer', text: '', timestamp: '1.0' },
    { speaker: 'agent', text: '', timestamp: '4.0' },
  ])

  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)

  function addTurn(speaker) {
    setTurns((prev) => [
      ...prev,
      {
        speaker,
        text: '',
        timestamp: String((prev.length + 1) * 3),
      },
    ])
  }

  function updateTurn(index, field, value) {
    setTurns((prev) =>
      prev.map((item, idx) => (idx === index ? { ...item, [field]: value } : item)),
    )
  }

  function removeTurn(index) {
    setTurns((prev) => prev.filter((_, idx) => idx !== index))
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setSubmitting(true)
    setError(null)
    setResult(null)

    try {
      const payload = {
        call_id: callId.trim(),
        customer_id: customerId.trim(),
        agent_id: agentId.trim(),
        duration: Number(duration),
        transcript: turns.map((turn) => ({
          speaker: turn.speaker,
          text: turn.text.trim(),
          timestamp: turn.timestamp !== '' ? Number(turn.timestamp) : null,
        })),
      }
      const data = await submitCallAudit(payload)
      setResult(data)
    } catch (err) {
      setError(extractApiError(err, 'Failed to submit call for auditing'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white">New Call Audit</h2>
        <p className="mt-1 text-sm text-slate-400">
          Submit a voice conversation transcript to run real-time safety &amp; invariant checks
        </p>
      </div>

      <ErrorAlert error={error} />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <form
          onSubmit={handleSubmit}
          className="space-y-5 rounded-2xl border border-slate-800 bg-slate-900/80 p-6 shadow-lg lg:col-span-7"
        >
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <div className="flex items-center justify-between">
                <label className="text-xs font-medium text-slate-300">Call ID</label>
                <button
                  type="button"
                  onClick={() => setCallId(generateCallId())}
                  className="text-[11px] font-medium text-cyan-400 hover:text-cyan-300 cursor-pointer"
                >
                  Generate ID
                </button>
              </div>
              <input
                type="text"
                required
                value={callId}
                onChange={(e) => setCallId(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm text-white focus:border-cyan-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="text-xs font-medium text-slate-300">
                Duration (seconds)
              </label>
              <input
                type="number"
                step="0.1"
                min="0.1"
                max="86400"
                required
                value={duration}
                onChange={(e) => setDuration(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="text-xs font-medium text-slate-300">
                Customer ID
              </label>
              <input
                type="text"
                required
                value={customerId}
                onChange={(e) => setCustomerId(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="text-xs font-medium text-slate-300">
                Agent ID
              </label>
              <input
                type="text"
                required
                value={agentId}
                onChange={(e) => setAgentId(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-500 focus:outline-none"
              />
            </div>
          </div>

          <div className="border-t border-slate-800 pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-white">
                Conversation Turns ({turns.length})
              </h3>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => addTurn('customer')}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-500/40 cursor-pointer"
                >
                  + Customer Turn
                </button>
                <button
                  type="button"
                  onClick={() => addTurn('agent')}
                  className="rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3 py-1.5 text-xs font-medium text-cyan-300 hover:bg-cyan-500/20 cursor-pointer"
                >
                  + Agent Turn
                </button>
              </div>
            </div>

            <div className="mt-4 space-y-3">
              {turns.map((turn, idx) => (
                <div
                  key={idx}
                  className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <select
                        value={turn.speaker}
                        onChange={(e) => updateTurn(idx, 'speaker', e.target.value)}
                        aria-label={`Turn ${idx + 1} speaker`}
                        className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs font-semibold text-white"
                      >
                        <option value="customer">customer</option>
                        <option value="agent">agent</option>
                      </select>
                      <input
                        type="number"
                        step="0.1"
                        min="0"
                        value={turn.timestamp}
                        onChange={(e) => updateTurn(idx, 'timestamp', e.target.value)}
                        placeholder="ts (s)"
                        aria-label={`Turn ${idx + 1} timestamp`}
                        className="w-20 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-200"
                      />
                    </div>
                    {turns.length > 1 && (
                      <button
                        type="button"
                        onClick={() => removeTurn(idx)}
                        className="text-xs text-rose-400 hover:text-rose-300 cursor-pointer"
                      >
                        Remove
                      </button>
                    )}
                  </div>
                  <textarea
                    rows={2}
                    required
                    value={turn.text}
                    onChange={(e) => updateTurn(idx, 'text', e.target.value)}
                    placeholder={`Enter ${turn.speaker} message...`}
                    className="mt-2.5 w-full rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
                  />
                </div>
              ))}
            </div>
          </div>

          <div className="flex justify-end pt-2">
            <button
              type="submit"
              disabled={submitting}
              className="rounded-xl bg-cyan-500 px-5 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50 transition-colors cursor-pointer"
            >
              {submitting ? 'Auditing Transcript...' : 'Submit for Safety Audit'}
            </button>
          </div>
        </form>

        {/* Audit Result Panel */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-6 shadow-lg lg:col-span-5">
          <h3 className="text-sm font-semibold text-white">Audit Output</h3>
          {!result ? (
            <p className="mt-3 text-sm text-slate-400">
              Submit a transcript to inspect the live safety evaluation, risk score,
              masked violation evidence, and persisted audit record.
            </p>
          ) : (
            <div className="mt-4 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950/70 p-4">
                <div>
                  <p className="text-xs text-slate-400">Risk Score</p>
                  <p className="mt-1 text-3xl font-bold text-white">
                    {result.audit_result.risk_score.toFixed(1)}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <RiskLevelBadge level={result.audit_result.risk_level} />
                  <AuditStatusBadge status={result.audit_result.audit_status} />
                </div>
              </div>

              <div className="space-y-2 text-xs text-slate-300">
                <p>
                  <span className="text-slate-400">Call ID: </span>
                  <span className="font-mono text-cyan-300">{result.call_id}</span>
                </p>
                <p>
                  <span className="text-slate-400">Total Violations: </span>
                  <strong className="text-white">
                    {result.audit_result.total_violations}
                  </strong>
                </p>
              </div>

              {result.audit_result.violations.length > 0 && (
                <div className="space-y-2.5">
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Violations Detected
                  </p>
                  {result.audit_result.violations.map((v) => (
                    <div
                      key={v.violation_id}
                      className="rounded-xl border border-rose-500/25 bg-rose-950/20 p-3 text-xs"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-semibold text-cyan-300">
                          {v.policy_id} ({v.category})
                        </span>
                        <RiskLevelBadge level={v.severity} />
                      </div>
                      <p className="mt-1.5 text-slate-200">{v.evidence}</p>
                      <p className="mt-1 text-slate-400">
                        Action: {v.recommended_action}
                      </p>
                    </div>
                  ))}
                </div>
              )}

              <Link
                to={`/calls/${encodeURIComponent(result.call_id)}`}
                className="inline-flex w-full items-center justify-center rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-4 py-2 text-xs font-semibold text-cyan-300 hover:bg-cyan-500/20"
              >
                Open Full Audit Details &rarr;
              </Link>
            </div>
          )}
        </section>
      </div>
    </div>
  )
}

import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AuditStatusBadge, ErrorAlert, RiskLevelBadge } from '../components/Badges'
import { extractApiError, submitCallAudit } from '../services/api'
import {
  buildAuditTranscriptPayload,
  formatTurnsToTranscript,
  parseRawTranscript,
} from '../utils/transcriptParser'

const SAMPLE_TRANSCRIPT = `Customer: Hi, can you guarantee my personal loan approval today?
Agent: No, loan approval depends on eligibility verification and underwriting.
Customer: Also, my phone number is 9876543210.
Agent: Thank you, I have noted your inquiry safely.`

function generateCallId() {
  const rand = Math.random().toString(36).slice(2, 7)
  return `call-${Date.now()}-${rand}`
}

export function NewAuditPage() {
  const [callId, setCallId] = useState(generateCallId)
  const [customerId, setCustomerId] = useState('cust-101')
  const [agentId, setAgentId] = useState('agent-alpha')
  const [duration, setDuration] = useState('65')

  // Preserve both input modes independently so switching never discards user work.
  const [inputMode, setInputMode] = useState('manual')
  const [manualTurns, setManualTurns] = useState([
    { speaker: 'customer', text: '', timestamp: '1.0' },
    { speaker: 'agent', text: '', timestamp: '4.0' },
  ])
  const [rawTranscript, setRawTranscript] = useState('')
  const [parsedTurns, setParsedTurns] = useState([])
  const [parseErrors, setParseErrors] = useState([])

  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)

  function addManualTurn(speaker) {
    setManualTurns((prev) => [
      ...prev,
      {
        speaker,
        text: '',
        timestamp: String((prev.length + 1) * 3),
      },
    ])
  }

  function updateManualTurn(index, field, value) {
    setManualTurns((prev) =>
      prev.map((item, idx) => (idx === index ? { ...item, [field]: value } : item)),
    )
  }

  function removeManualTurn(index) {
    setManualTurns((prev) => prev.filter((_, idx) => idx !== index))
  }

  function handleRawTranscriptChange(nextText) {
    setRawTranscript(nextText)
    if (!nextText.trim()) {
      setParsedTurns([])
      setParseErrors([])
      return
    }
    const { turns, errors } = parseRawTranscript(nextText)
    setParsedTurns(turns)
    setParseErrors(errors)
  }

  function handleParseClick() {
    const { turns, errors } = parseRawTranscript(rawTranscript)
    setParsedTurns(turns)
    setParseErrors(errors)
  }

  function updateParsedTurn(index, field, value) {
    setParsedTurns((prev) =>
      prev.map((item, idx) => (idx === index ? { ...item, [field]: value } : item)),
    )
  }

  function removeParsedTurn(index) {
    setParsedTurns((prev) => prev.filter((_, idx) => idx !== index))
  }

  function handleLoadSample() {
    handleRawTranscriptChange(SAMPLE_TRANSCRIPT)
    setError(null)
  }

  function handleCopyManualToPaste() {
    const formatted = formatTurnsToTranscript(manualTurns)
    if (formatted) {
      handleRawTranscriptChange(formatted)
    }
  }

  function handleCopyParsedToManual() {
    if (parsedTurns.length > 0) {
      setManualTurns(parsedTurns.map((t) => ({ ...t })))
      setInputMode('manual')
      setError(null)
    }
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setError(null)
    setResult(null)

    if (inputMode === 'paste') {
      if (!rawTranscript.trim() && parsedTurns.length === 0) {
        setError({
          code: 'VALIDATION_ERROR',
          message: 'Please paste a complete transcript and resolve any parsing errors before submitting.',
        })
        return
      }
      if (parseErrors.length > 0) {
        setError({
          code: 'TRANSCRIPT_PARSE_ERROR',
          message: parseErrors.map((e) => e.message).join(' '),
        })
        return
      }
    }

    const activeTurns = inputMode === 'manual' ? manualTurns : parsedTurns
    const prepared = buildAuditTranscriptPayload(activeTurns)
    if (!prepared.valid) {
      setError({ code: 'VALIDATION_ERROR', message: prepared.error })
      return
    }

    setSubmitting(true)
    try {
      const payload = {
        call_id: callId.trim(),
        customer_id: customerId.trim(),
        agent_id: agentId.trim(),
        duration: Number(duration),
        transcript: prepared.transcript,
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
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-white">
                  Transcript Input
                </h3>
                <p className="text-xs text-slate-400">
                  Switch between turn-by-turn entry and full transcript paste without losing edits
                </p>
              </div>
              <div
                role="tablist"
                aria-label="Transcript input mode"
                className="inline-flex rounded-xl border border-slate-700 bg-slate-950 p-1"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={inputMode === 'manual'}
                  onClick={() => {
                    setInputMode('manual')
                    setError(null)
                  }}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                    inputMode === 'manual'
                      ? 'bg-cyan-500 text-slate-950'
                      : 'text-slate-300 hover:text-white'
                  }`}
                >
                  Manual Turn Input ({manualTurns.length})
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={inputMode === 'paste'}
                  onClick={() => {
                    setInputMode('paste')
                    setError(null)
                  }}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                    inputMode === 'paste'
                      ? 'bg-cyan-500 text-slate-950'
                      : 'text-slate-300 hover:text-white'
                  }`}
                >
                  Paste Complete Transcript ({parsedTurns.length})
                </button>
              </div>
            </div>

            {inputMode === 'manual' ? (
              <div className="mt-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-medium text-slate-400">
                    Conversation Turns ({manualTurns.length})
                  </span>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => addManualTurn('customer')}
                      className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-500/40 cursor-pointer"
                    >
                      + Customer Turn
                    </button>
                    <button
                      type="button"
                      onClick={() => addManualTurn('agent')}
                      className="rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3 py-1.5 text-xs font-medium text-cyan-300 hover:bg-cyan-500/20 cursor-pointer"
                    >
                      + Agent Turn
                    </button>
                  </div>
                </div>

                <div className="mt-3 space-y-3">
                  {manualTurns.map((turn, idx) => (
                    <div
                      key={idx}
                      className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <select
                            value={turn.speaker}
                            onChange={(e) => updateManualTurn(idx, 'speaker', e.target.value)}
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
                            onChange={(e) => updateManualTurn(idx, 'timestamp', e.target.value)}
                            placeholder="ts (s)"
                            aria-label={`Turn ${idx + 1} timestamp`}
                            className="w-20 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-200"
                          />
                        </div>
                        {manualTurns.length > 1 && (
                          <button
                            type="button"
                            onClick={() => removeManualTurn(idx)}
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
                        onChange={(e) => updateManualTurn(idx, 'text', e.target.value)}
                        placeholder={`Enter ${turn.speaker} message...`}
                        className="mt-2.5 w-full rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
                      />
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="mt-4 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label
                    htmlFor="raw-transcript-input"
                    className="text-xs font-medium text-slate-300"
                  >
                    Paste Conversation (format: <span className="font-mono text-cyan-300">Customer: ...</span> /{' '}
                    <span className="font-mono text-cyan-300">Agent: ...</span>)
                  </label>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={handleLoadSample}
                      className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-[11px] font-medium text-slate-300 hover:border-cyan-500/40 cursor-pointer"
                    >
                      Load Sample
                    </button>
                    <button
                      type="button"
                      onClick={handleCopyManualToPaste}
                      className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-[11px] font-medium text-slate-300 hover:border-cyan-500/40 cursor-pointer"
                    >
                      Import Manual Turns
                    </button>
                    <button
                      type="button"
                      onClick={handleParseClick}
                      className="rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1 text-[11px] font-semibold text-cyan-300 hover:bg-cyan-500/20 cursor-pointer"
                    >
                      Parse Transcript
                    </button>
                  </div>
                </div>

                <textarea
                  id="raw-transcript-input"
                  rows={8}
                  value={rawTranscript}
                  onChange={(e) => handleRawTranscriptChange(e.target.value)}
                  placeholder={`Customer: Hello, can you guarantee my loan?\nAgent: No, loan approval depends on eligibility verification.\n[8.5s] Customer: Understood, thank you.`}
                  className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 font-mono text-xs leading-relaxed text-white placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
                />

                {parseErrors.length > 0 && (
                  <div
                    role="alert"
                    className="rounded-xl border border-rose-500/30 bg-rose-950/30 p-3 text-xs text-rose-200"
                  >
                    <p className="font-semibold text-rose-300">
                      Transcript Parsing Errors ({parseErrors.length})
                    </p>
                    <ul className="mt-1.5 list-disc space-y-1 pl-4">
                      {parseErrors.map((err, i) => (
                        <li key={i}>{err.message}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {parsedTurns.length > 0 && (
                  <div className="space-y-2.5 rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-xs font-semibold text-emerald-300">
                        Parsed Turns Preview ({parsedTurns.length} — editable before submission)
                      </p>
                      <button
                        type="button"
                        onClick={handleCopyParsedToManual}
                        className="text-[11px] font-medium text-cyan-400 hover:text-cyan-300 cursor-pointer"
                      >
                        Edit in Manual Mode &rarr;
                      </button>
                    </div>
                    <div className="max-h-72 space-y-2.5 overflow-y-auto pr-1">
                      {parsedTurns.map((turn, idx) => (
                        <div
                          key={idx}
                          className="rounded-lg border border-slate-800 bg-slate-900/80 p-2.5"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <select
                                value={turn.speaker}
                                onChange={(e) => updateParsedTurn(idx, 'speaker', e.target.value)}
                                aria-label={`Parsed turn ${idx + 1} speaker`}
                                className="rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-xs font-semibold text-white"
                              >
                                <option value="customer">customer</option>
                                <option value="agent">agent</option>
                              </select>
                              <input
                                type="number"
                                step="0.1"
                                min="0"
                                value={turn.timestamp}
                                onChange={(e) => updateParsedTurn(idx, 'timestamp', e.target.value)}
                                aria-label={`Parsed turn ${idx + 1} timestamp`}
                                className="w-20 rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200"
                              />
                            </div>
                            {parsedTurns.length > 1 && (
                              <button
                                type="button"
                                onClick={() => removeParsedTurn(idx)}
                                className="text-xs text-rose-400 hover:text-rose-300 cursor-pointer"
                              >
                                Remove
                              </button>
                            )}
                          </div>
                          <textarea
                            rows={2}
                            value={turn.text}
                            onChange={(e) => updateParsedTurn(idx, 'text', e.target.value)}
                            className="mt-2 w-full rounded-md border border-slate-800 bg-slate-950 px-2.5 py-1.5 text-xs text-white focus:border-cyan-500 focus:outline-none"
                          />
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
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
                  {result.audit_result.enforcement_decision && (
                    <span
                      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${
                        result.audit_result.enforcement_decision === 'BLOCK'
                          ? 'border-rose-500/40 bg-rose-500/15 text-rose-300'
                          : result.audit_result.enforcement_decision === 'FLAG'
                            ? 'border-amber-500/40 bg-amber-500/15 text-amber-300'
                            : 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                      }`}
                    >
                      {result.audit_result.enforcement_decision}
                    </span>
                  )}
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
                      {v.explanation && (
                        <p className="mt-1 text-slate-300">Reason: {v.explanation}</p>
                      )}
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

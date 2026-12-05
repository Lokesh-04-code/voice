const RISK_STYLES = {
  low: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
  medium: 'border-amber-500/30 bg-amber-500/10 text-amber-300',
  high: 'border-orange-500/30 bg-orange-500/10 text-orange-300',
  critical: 'border-rose-500/40 bg-rose-500/15 text-rose-300',
}

const AUDIT_STATUS_STYLES = {
  safe: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
  unsafe: 'border-rose-500/40 bg-rose-500/15 text-rose-300',
  pending: 'border-slate-600 bg-slate-800 text-slate-300',
}

export function RiskLevelBadge({ level }) {
  const key = (level || 'low').toLowerCase()
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${
        RISK_STYLES[key] || RISK_STYLES.low
      }`}
    >
      {key}
    </span>
  )
}

export function AuditStatusBadge({ status }) {
  const key = (status || 'pending').toLowerCase()
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${
        AUDIT_STATUS_STYLES[key] || AUDIT_STATUS_STYLES.pending
      }`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          key === 'safe'
            ? 'bg-emerald-400'
            : key === 'unsafe'
              ? 'bg-rose-400'
              : 'bg-slate-400'
        }`}
      />
      {key}
    </span>
  )
}

export function ErrorAlert({ error, onRetry }) {
  if (!error) return null
  const message = typeof error === 'string' ? error : error.message
  const code = typeof error === 'object' ? error.code : null

  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/30 bg-rose-950/40 px-4 py-3 text-sm text-rose-200"
    >
      <div>
        <span className="font-semibold text-rose-300">
          {code ? `[${code}] ` : 'Error: '}
        </span>
        <span>{message}</span>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="rounded-lg border border-rose-400/40 bg-rose-500/15 px-3 py-1 text-xs font-medium text-rose-200 hover:bg-rose-500/25 transition-colors cursor-pointer"
        >
          Retry
        </button>
      )}
    </div>
  )
}

export function LoadingPanel({ label = 'Loading data...' }) {
  return (
    <div className="flex items-center justify-center gap-3 rounded-2xl border border-slate-800 bg-slate-900/60 p-10 text-sm text-slate-400">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-cyan-400 border-t-transparent" />
      <span>{label}</span>
    </div>
  )
}

export function EmptyState({ title, description, action }) {
  return (
    <div className="rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 p-10 text-center">
      <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
      {description && <p className="mt-1 text-sm text-slate-400">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

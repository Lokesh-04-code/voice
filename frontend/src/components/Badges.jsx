const RISK_STYLES = {
  low: 'border-emerald-500/35 bg-emerald-500/12 text-emerald-500',
  medium: 'border-amber-500/35 bg-amber-500/12 text-amber-500',
  high: 'border-orange-500/35 bg-orange-500/12 text-orange-500',
  critical: 'border-red-500/40 bg-red-500/15 text-red-500',
}

const AUDIT_STATUS_STYLES = {
  safe: 'border-emerald-500/35 bg-emerald-500/12 text-emerald-500',
  unsafe: 'border-red-500/40 bg-red-500/15 text-red-500',
  pending: 'border-slate-500/35 bg-slate-500/12 vg-text-secondary',
}

const DECISION_STYLES = {
  ALLOW: 'border-emerald-500/35 bg-emerald-500/12 text-emerald-500',
  FLAG: 'border-amber-500/35 bg-amber-500/12 text-amber-500',
  BLOCK: 'border-red-500/40 bg-red-500/15 text-red-500',
}

export function RiskLevelBadge({ level }) {
  const key = (level || 'low').toLowerCase()
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${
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
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${
        AUDIT_STATUS_STYLES[key] || AUDIT_STATUS_STYLES.pending
      }`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          key === 'safe'
            ? 'bg-emerald-500'
            : key === 'unsafe'
              ? 'bg-red-500'
              : 'bg-slate-400'
        }`}
      />
      {key}
    </span>
  )
}

export function DecisionBadge({ decision }) {
  const key = (decision || 'ALLOW').toUpperCase()
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 font-mono text-[11px] font-bold tracking-wider ${
        DECISION_STYLES[key] || DECISION_STYLES.ALLOW
      }`}
    >
      {key}
    </span>
  )
}

export function WebSocketStatusPill({ status, onReconnect }) {
  const configs = {
    connected: {
      dot: 'bg-emerald-500',
      text: 'WS Live',
      cls: 'border-emerald-500/35 bg-emerald-500/10 text-emerald-500',
    },
    connecting: {
      dot: 'bg-cyan-400 animate-pulse',
      text: 'WS Connecting',
      cls: 'border-cyan-500/35 bg-cyan-500/10 text-cyan-400',
    },
    reconnecting: {
      dot: 'bg-amber-500 animate-pulse',
      text: 'WS Reconnecting',
      cls: 'border-amber-500/35 bg-amber-500/10 text-amber-500',
    },
    auth_error: {
      dot: 'bg-red-500',
      text: 'WS Auth Required',
      cls: 'border-red-500/40 bg-red-500/12 text-red-500',
    },
    disconnected: {
      dot: 'bg-slate-400',
      text: 'WS Offline',
      cls: 'border-slate-500/35 bg-slate-500/10 vg-text-secondary',
    },
  }
  const cfg = configs[status] || configs.disconnected

  return (
    <div className="inline-flex items-center gap-1.5">
      <span
        className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium ${cfg.cls}`}
      >
        <span className={`h-2 w-2 rounded-full ${cfg.dot}`} />
        {cfg.text}
      </span>
      {(status === 'disconnected' || status === 'reconnecting' || status === 'auth_error') &&
        onReconnect && (
          <button
            type="button"
            onClick={onReconnect}
            className="rounded-lg border border-[var(--vg-border)] px-2 py-1 text-[11px] font-medium vg-text-secondary hover:text-[var(--vg-text)] cursor-pointer"
          >
            Reconnect
          </button>
        )}
    </div>
  )
}

export function ErrorAlert({ error, onRetry }) {
  if (!error) return null
  const message = typeof error === 'string' ? error : error.message
  const code = typeof error === 'object' ? error.code : null

  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-500/35 bg-red-500/10 px-4 py-3 text-sm text-red-400"
    >
      <div>
        <span className="font-semibold text-red-500">
          {code ? `[${code}] ` : 'Error: '}
        </span>
        <span className="vg-text">{message}</span>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="rounded-lg border border-red-500/40 bg-red-500/15 px-3 py-1 text-xs font-semibold text-red-400 hover:bg-red-500/25 transition-colors cursor-pointer"
        >
          Retry
        </button>
      )}
    </div>
  )
}

export function LoadingPanel({ label = 'Loading data...' }) {
  return (
    <div className="vg-card p-6 space-y-4" aria-busy="true" aria-label={label}>
      <div className="flex items-center gap-3 text-sm vg-text-secondary">
        <span className="h-4 w-4 animate-spin rounded-full border-2 border-[#3B82F6] border-t-transparent" />
        <span>{label}</span>
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[1, 2, 3, 4].map((n) => (
          <div key={n} className="vg-skeleton h-24 rounded-xl" />
        ))}
      </div>
      <div className="vg-skeleton h-56 rounded-xl" />
    </div>
  )
}

export function LoadingSkeleton({ rows = 4 }) {
  return (
    <div className="space-y-3" aria-busy="true">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="vg-skeleton h-12 rounded-xl" />
      ))}
    </div>
  )
}

export function EmptyState({ title, description, action }) {
  return (
    <div className="rounded-2xl border border-dashed border-[var(--vg-border)] bg-[var(--vg-surface-alt)] p-8 text-center">
      <h3 className="text-sm font-semibold vg-text">{title}</h3>
      {description && <p className="mt-1 text-xs vg-text-secondary">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

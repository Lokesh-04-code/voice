const ACCENT_MAP = {
  cyan: 'border-cyan-500/25 bg-cyan-500/5 text-cyan-400',
  emerald: 'border-emerald-500/25 bg-emerald-500/5 text-emerald-400',
  rose: 'border-rose-500/25 bg-rose-500/5 text-rose-400',
  amber: 'border-amber-500/25 bg-amber-500/5 text-amber-400',
  slate: 'border-slate-700 bg-slate-800/40 text-slate-300',
}

export function KpiCard({ label, value, subtitle, accent = 'cyan' }) {
  const accentStyle = ACCENT_MAP[accent] || ACCENT_MAP.cyan
  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg transition-colors hover:border-slate-700">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
          {label}
        </p>
        <span className={`h-2.5 w-2.5 rounded-full border ${accentStyle}`} />
      </div>
      <p className="mt-3 text-3xl font-bold tracking-tight text-white">
        {value}
      </p>
      {subtitle && <p className="mt-1.5 text-xs text-slate-400">{subtitle}</p>}
    </div>
  )
}

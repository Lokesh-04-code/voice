const ACCENT_MAP = {
  blue: {
    pill: 'bg-[#3B82F6]/12 text-[#3B82F6] border-[#3B82F6]/30',
    dot: 'bg-[#3B82F6]',
  },
  violet: {
    pill: 'bg-[#8B5CF6]/12 text-[#8B5CF6] border-[#8B5CF6]/30',
    dot: 'bg-[#8B5CF6]',
  },
  cyan: {
    pill: 'bg-[#06B6D4]/12 text-[#06B6D4] border-[#06B6D4]/30',
    dot: 'bg-[#06B6D4]',
  },
  emerald: {
    pill: 'bg-emerald-500/12 text-emerald-500 border-emerald-500/30',
    dot: 'bg-emerald-500',
  },
  amber: {
    pill: 'bg-amber-500/12 text-amber-500 border-amber-500/30',
    dot: 'bg-amber-500',
  },
  rose: {
    pill: 'bg-red-500/12 text-red-500 border-red-500/30',
    dot: 'bg-red-500',
  },
  slate: {
    pill: 'bg-slate-500/12 vg-text-secondary border-slate-500/30',
    dot: 'bg-slate-400',
  },
}

export function KpiCard({ label, value, subtitle, accent = 'blue', icon = null }) {
  const styles = ACCENT_MAP[accent] || ACCENT_MAP.blue
  return (
    <div className="vg-card p-5 hover:border-[#3B82F6]/40">
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-wider vg-text-secondary">
          {label}
        </p>
        {icon ? (
          <span
            className={`flex h-8 w-8 items-center justify-center rounded-lg border ${styles.pill}`}
          >
            {icon}
          </span>
        ) : (
          <span className={`h-2.5 w-2.5 rounded-full ${styles.dot}`} />
        )}
      </div>
      <p className="mt-3 text-2xl font-bold tracking-tight vg-text sm:text-3xl">
        {value}
      </p>
      {subtitle && <p className="mt-1.5 text-xs vg-text-muted">{subtitle}</p>}
    </div>
  )
}

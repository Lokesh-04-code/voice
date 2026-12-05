import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { EmptyState } from './Badges'

const TOOLTIP_STYLE = {
  backgroundColor: '#0f172a',
  border: '1px solid #334155',
  borderRadius: '0.75rem',
  color: '#f8fafc',
  fontSize: '12px',
}

const RISK_COLORS = {
  low: '#10b981',
  medium: '#f59e0b',
  high: '#f97316',
  critical: '#f43f5e',
}

function ChartCard({ title, subtitle, children }) {
  return (
    <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg">
      <div className="mb-4">
        <h3 className="text-sm font-semibold text-white">{title}</h3>
        {subtitle && <p className="mt-0.5 text-xs text-slate-400">{subtitle}</p>}
      </div>
      {children}
    </section>
  )
}

export function DailyCallVolumeChart({ trends }) {
  const data = trends || []
  return (
    <ChartCard
      title="Daily Call Volume"
      subtitle="Safe vs. unsafe calls processed per day"
    >
      {data.length === 0 ? (
        <EmptyState
          title="No daily volume yet"
          description="Submit calls to view daily call volume trends."
        />
      ) : (
        <div className="h-72 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <BarChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="date" stroke="#94a3b8" fontSize={12} />
              <YAxis stroke="#94a3b8" fontSize={12} allowDecimals={false} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Legend wrapperStyle={{ fontSize: '12px' }} />
              <Bar dataKey="safe_calls" name="Safe Calls" stackId="a" fill="#10b981" radius={[0, 0, 0, 0]} />
              <Bar dataKey="unsafe_calls" name="Unsafe Calls" stackId="a" fill="#f43f5e" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartCard>
  )
}

export function RiskDistributionChart({ distribution }) {
  const entries = ['low', 'medium', 'high', 'critical'].map((level) => ({
    name: level.toUpperCase(),
    key: level,
    count: Number(distribution?.[level] ?? 0),
  }))
  const hasData = entries.some((item) => item.count > 0)

  return (
    <ChartCard
      title="Risk Level Distribution"
      subtitle="Breakdown across Low, Medium, High, and Critical tiers"
    >
      {!hasData ? (
        <EmptyState
          title="No risk records yet"
          description="Audited calls will populate risk distribution tiers."
        />
      ) : (
        <div className="h-72 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <PieChart>
              <Pie
                data={entries.filter((e) => e.count > 0)}
                dataKey="count"
                nameKey="name"
                cx="50%"
                cy="50%"
                innerRadius={56}
                outerRadius={92}
                paddingAngle={3}
              >
                {entries
                  .filter((e) => e.count > 0)
                  .map((entry) => (
                    <Cell key={entry.key} fill={RISK_COLORS[entry.key]} />
                  ))}
              </Pie>
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Legend wrapperStyle={{ fontSize: '12px' }} />
            </PieChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartCard>
  )
}

export function ViolationCategoryChart({ distribution }) {
  const data = Object.entries(distribution || {}).map(([category, count]) => ({
    category: category.replaceAll('_', ' '),
    count: Number(count),
  }))

  return (
    <ChartCard
      title="Violation Categories"
      subtitle="Frequency of detected policy and safety breaches"
    >
      {data.length === 0 ? (
        <EmptyState
          title="Zero violations recorded"
          description="Detected safety violations by category will appear here."
        />
      ) : (
        <div className="h-72 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <BarChart data={data} layout="vertical" margin={{ left: 20 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis type="number" stroke="#94a3b8" fontSize={12} allowDecimals={false} />
              <YAxis
                type="category"
                dataKey="category"
                stroke="#94a3b8"
                fontSize={12}
                width={140}
              />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Bar dataKey="count" name="Violations" fill="#06b6d4" radius={[0, 4, 4, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartCard>
  )
}

export function SafeVsUnsafeChart({ safeCalls = 0, unsafeCalls = 0 }) {
  const total = safeCalls + unsafeCalls
  const data = [
    { name: 'Safe Calls', value: safeCalls, color: '#10b981' },
    { name: 'Unsafe Calls', value: unsafeCalls, color: '#f43f5e' },
  ]

  return (
    <ChartCard
      title="Safe vs. Unsafe Calls"
      subtitle="Proportion of compliant vs. flagged conversations"
    >
      {total === 0 ? (
        <EmptyState
          title="No audited calls yet"
          description="Submit transcripts to compare safe vs. unsafe rates."
        />
      ) : (
        <div className="h-72 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <BarChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="name" stroke="#94a3b8" fontSize={12} />
              <YAxis stroke="#94a3b8" fontSize={12} allowDecimals={false} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Bar dataKey="value" name="Calls" radius={[6, 6, 0, 0]}>
                {data.map((entry) => (
                  <Cell key={entry.name} fill={entry.color} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartCard>
  )
}

export function ProcessingTrendsChart({ trends }) {
  const data = trends || []
  return (
    <ChartCard
      title="Call Processing & Risk Trends"
      subtitle="Total call throughput vs. daily average risk score"
    >
      {data.length === 0 ? (
        <EmptyState
          title="No trend data available"
          description="Daily processing and risk trends will appear as calls are audited."
        />
      ) : (
        <div className="h-72 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <ComposedChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="date" stroke="#94a3b8" fontSize={12} />
              <YAxis yAxisId="left" stroke="#94a3b8" fontSize={12} allowDecimals={false} />
              <YAxis yAxisId="right" orientation="right" stroke="#22d3ee" fontSize={12} domain={[0, 100]} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Legend wrapperStyle={{ fontSize: '12px' }} />
              <Area
                yAxisId="left"
                type="monotone"
                dataKey="total_calls"
                name="Total Calls"
                fill="#06b6d4"
                fillOpacity={0.18}
                stroke="#06b6d4"
              />
              <Line
                yAxisId="right"
                type="monotone"
                dataKey="average_risk_score"
                name="Avg Risk Score"
                stroke="#f59e0b"
                strokeWidth={2}
                dot={{ r: 3 }}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartCard>
  )
}

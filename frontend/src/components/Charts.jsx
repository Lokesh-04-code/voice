import {
  Area,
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
  backgroundColor: 'var(--vg-tooltip-bg)',
  border: '1px solid var(--vg-tooltip-border)',
  borderRadius: '0.75rem',
  color: 'var(--vg-text)',
  fontSize: '12px',
}

const AXIS_TICK = '#94a3b8'
const GRID_STROKE = 'var(--vg-grid)'

const RISK_COLORS = {
  low: '#10b981',
  medium: '#f59e0b',
  high: '#f97316',
  critical: '#ef4444',
}

function ChartCard({ title, subtitle, action, children }) {
  return (
    <section className="vg-card p-5">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold vg-text">{title}</h3>
          {subtitle && <p className="mt-0.5 text-xs vg-text-secondary">{subtitle}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  )
}

export function SafeFlaggedBlockedTrendsChart({ trends }) {
  const data = trends || []
  return (
    <ChartCard
      title="Safe, Flagged & Blocked Call Trends"
      subtitle="Daily enforcement decisions across audited conversations"
    >
      {data.length === 0 ? (
        <EmptyState
          title="No trend data matching filters"
          description="Submit or adjust filters to view daily enforcement call outcomes."
        />
      ) : (
        <div className="h-72 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <BarChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke={GRID_STROKE} />
              <XAxis dataKey="date" stroke={AXIS_TICK} fontSize={11} />
              <YAxis stroke={AXIS_TICK} fontSize={11} allowDecimals={false} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Legend wrapperStyle={{ fontSize: '12px' }} />
              <Bar dataKey="safe_calls" name="Safe (ALLOW)" stackId="calls" fill="#10b981" />
              <Bar dataKey="flagged_calls" name="Flagged (FLAG)" stackId="calls" fill="#f59e0b" />
              <Bar
                dataKey="blocked_calls"
                name="Blocked (BLOCK)"
                stackId="calls"
                fill="#ef4444"
                radius={[4, 4, 0, 0]}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartCard>
  )
}

export function ViolationTrendsChart({ trends }) {
  const data = trends || []
  return (
    <ChartCard
      title="Violation Trends Over Time"
      subtitle="Daily violation counts vs. average call risk score"
    >
      {data.length === 0 ? (
        <EmptyState
          title="No violation trends available"
          description="Violation trends appear here as calls are evaluated."
        />
      ) : (
        <div className="h-72 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <ComposedChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke={GRID_STROKE} />
              <XAxis dataKey="date" stroke={AXIS_TICK} fontSize={11} />
              <YAxis yAxisId="left" stroke={AXIS_TICK} fontSize={11} allowDecimals={false} />
              <YAxis
                yAxisId="right"
                orientation="right"
                stroke="#06b6d4"
                fontSize={11}
                domain={[0, 100]}
              />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Legend wrapperStyle={{ fontSize: '12px' }} />
              <Area
                yAxisId="left"
                type="monotone"
                dataKey="total_violations"
                name="Violations"
                fill="#8b5cf6"
                fillOpacity={0.22}
                stroke="#8b5cf6"
                strokeWidth={2}
              />
              <Line
                yAxisId="right"
                type="monotone"
                dataKey="average_risk_score"
                name="Avg Risk Score"
                stroke="#06b6d4"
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

export function RiskScoreHistogramChart({ buckets }) {
  const data = buckets || []
  const hasData = data.some((b) => b.count > 0)
  return (
    <ChartCard
      title="Risk Score Distribution"
      subtitle="Number of audited calls grouped by 20-point risk score band"
    >
      {!hasData ? (
        <EmptyState
          title="No scored calls yet"
          description="Audited calls populate the 0-100 risk histogram."
        />
      ) : (
        <div className="h-72 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <BarChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke={GRID_STROKE} />
              <XAxis dataKey="bucket" stroke={AXIS_TICK} fontSize={11} />
              <YAxis stroke={AXIS_TICK} fontSize={11} allowDecimals={false} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Bar dataKey="count" name="Audited Calls" radius={[6, 6, 0, 0]}>
                {data.map((entry, idx) => {
                  const palette = ['#10b981', '#06b6d4', '#f59e0b', '#f97316', '#ef4444']
                  return <Cell key={entry.bucket} fill={palette[idx] || '#3b82f6'} />
                })}
              </Bar>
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
      title="Severity Tier Breakdown"
      subtitle="Share across Low, Medium, High, and Critical tiers"
    >
      {!hasData ? (
        <EmptyState
          title="No risk records yet"
          description="Audited calls will populate severity tiers."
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
      title="Policy Violation Categories"
      subtitle="Detected policy and privacy breaches grouped by category"
    >
      {data.length === 0 ? (
        <EmptyState
          title="Zero violations recorded"
          description="Detected safety violations matching active filters appear here."
        />
      ) : (
        <div className="h-72 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <BarChart data={data} layout="vertical" margin={{ left: 20 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={GRID_STROKE} />
              <XAxis type="number" stroke={AXIS_TICK} fontSize={11} allowDecimals={false} />
              <YAxis
                type="category"
                dataKey="category"
                stroke={AXIS_TICK}
                fontSize={11}
                width={150}
              />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Bar dataKey="count" name="Violations" fill="#3b82f6" radius={[0, 4, 4, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartCard>
  )
}

export function AgentComparisonChart({ agents }) {
  const data = agents || []
  return (
    <ChartCard
      title="Agent-Wise Safety Comparison"
      subtitle="Call enforcement outcomes and violation volume per voice agent"
    >
      {data.length === 0 ? (
        <EmptyState
          title="No agent metrics available"
          description="Audited agent conversations populate agent comparison metrics."
        />
      ) : (
        <div className="h-72 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <BarChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke={GRID_STROKE} />
              <XAxis dataKey="agent_id" stroke={AXIS_TICK} fontSize={11} />
              <YAxis stroke={AXIS_TICK} fontSize={11} allowDecimals={false} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Legend wrapperStyle={{ fontSize: '12px' }} />
              <Bar dataKey="safe_calls" name="Safe" stackId="ag" fill="#10b981" />
              <Bar dataKey="flagged_calls" name="Flagged" stackId="ag" fill="#f59e0b" />
              <Bar
                dataKey="blocked_calls"
                name="Blocked"
                stackId="ag"
                fill="#ef4444"
                radius={[4, 4, 0, 0]}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartCard>
  )
}

export function DailyCallVolumeChart({ trends }) {
  return <SafeFlaggedBlockedTrendsChart trends={trends} />
}

export function SafeVsUnsafeChart({ safeCalls = 0, unsafeCalls = 0 }) {
  const total = safeCalls + unsafeCalls
  const data = [
    { name: 'Safe Calls', value: safeCalls, color: '#10b981' },
    { name: 'Unsafe Calls', value: unsafeCalls, color: '#ef4444' },
  ]

  return (
    <ChartCard
      title="Safe vs. Unsafe Calls"
      subtitle="Proportion of compliant vs. flagged/blocked conversations"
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
              <CartesianGrid strokeDasharray="3 3" stroke={GRID_STROKE} />
              <XAxis dataKey="name" stroke={AXIS_TICK} fontSize={11} />
              <YAxis stroke={AXIS_TICK} fontSize={11} allowDecimals={false} />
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
  return <ViolationTrendsChart trends={trends} />
}

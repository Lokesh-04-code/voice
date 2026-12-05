import { useCallback } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { EmptyState, ErrorAlert, LoadingPanel } from '../components/Badges'
import { KpiCard } from '../components/KpiCard'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchLatestBenchmark } from '../services/api'

const TOOLTIP_STYLE = {
  backgroundColor: '#0f172a',
  border: '1px solid #334155',
  borderRadius: '0.75rem',
  color: '#f8fafc',
  fontSize: '12px',
}

export function BenchmarkPage() {
  const fetcher = useCallback(() => fetchLatestBenchmark(), [])
  const { data: summary, loading, error, reload } = useAsyncData(fetcher, [])

  if (loading && !summary) {
    return <LoadingPanel label="Loading Stage 6 benchmark measurements..." />
  }

  const isPending = summary?.status === 'pending' || (summary && !summary?.engine_benchmark)
  const hasResults = Boolean(summary && !isPending && summary?.engine_benchmark)

  const engine = summary?.engine_benchmark
  const seq = engine?.sequential
  const conc = engine?.concurrent
  const api = summary?.api_benchmark
  const singleApi = api?.single_call_api
  const batchApi = api?.batch_api
  const traffic = api?.daily_traffic_model
  const dbVer = api?.database_verification
  const quality = summary?.detection_quality
  const overallQual = quality?.overall
  const groupedQual = quality?.grouped_evaluation || {}
  const specs = summary?.machine_specs

  const throughputComparison = engine
    ? [
        {
          mode: 'Engine Sequential',
          throughput: seq?.throughput_calls_per_sec || 0,
          avg_ms: seq?.latency?.avg_ms || 0,
          p95_ms: seq?.latency?.p95_ms || 0,
          p99_ms: seq?.latency?.p99_ms || 0,
        },
        {
          mode: `Engine Concurrent (${conc?.workers || 0}w)`,
          throughput: conc?.throughput_calls_per_sec || 0,
          avg_ms: conc?.latency?.avg_ms || 0,
          p95_ms: conc?.latency?.p95_ms || 0,
          p99_ms: conc?.latency?.p99_ms || 0,
        },
      ]
    : []

  const groupedQualityData = Object.entries(groupedQual).map(([group, m]) => ({
    group: group.replaceAll('_', ' '),
    precision: Number((m.precision * 100).toFixed(2)),
    recall: Number((m.recall * 100).toFixed(2)),
    f1: Number((m.f1_score * 100).toFixed(2)),
  }))

  const trafficPhases = traffic
    ? [
        { label: 'Normal (1x)', ...traffic.normal_traffic_simulation },
        { label: 'Burst (5x)', ...traffic.burst_5x_simulation },
        { label: 'Burst (10x)', ...traffic.burst_10x_simulation },
      ]
    : []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-white">Performance Benchmark</h2>
          <p className="mt-1 text-sm text-slate-400">
            Measured scalability, latency percentiles, and synthetic detection quality
          </p>
        </div>
        <button
          type="button"
          onClick={reload}
          className="rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-medium text-slate-200 hover:border-cyan-500/40 cursor-pointer"
        >
          Reload Results
        </button>
      </div>

      {/* Explicit Isolation Disclaimer */}
      <div className="rounded-2xl border border-cyan-500/30 bg-cyan-950/25 px-5 py-4 text-xs text-cyan-200">
        <strong className="font-semibold uppercase tracking-wider text-cyan-300">
          Isolated Synthetic Benchmark Telemetry:
        </strong>{' '}
        Metrics below come strictly from offline benchmark runs against{' '}
        <span className="font-mono">synthetic_calls.jsonl</span> and an isolated
        benchmark SQLite database. They are completely separate from live production
        call statistics.
      </div>

      <ErrorAlert error={error} onRetry={reload} />

      {!error && isPending && (
        <EmptyState
          title="Benchmark Results Pending"
          description={
            summary?.message ||
            'Benchmark outputs have not been generated yet. Run python benchmark/run_all.py to generate measured results.'
          }
          action={
            <button
              type="button"
              onClick={reload}
              className="rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-4 py-2 text-xs font-semibold text-cyan-300 hover:bg-cyan-500/20 cursor-pointer"
            >
              Check Again
            </button>
          }
        />
      )}

      {hasResults && (
        <>
          {/* Primary KPIs */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Total Records Processed"
              value={engine.total_records.toLocaleString()}
              subtitle={`${engine.valid_records.toLocaleString()} valid, ${engine.malformed_records.toLocaleString()} malformed`}
              accent="cyan"
            />
            <KpiCard
              label="Sequential Throughput"
              value={`${seq.throughput_calls_per_sec.toLocaleString()} /s`}
              subtitle={`Completed in ${seq.total_time_sec}s`}
              accent="emerald"
            />
            <KpiCard
              label="Concurrent Throughput"
              value={`${conc.throughput_calls_per_sec.toLocaleString()} /s`}
              subtitle={`${conc.workers} workers (${conc.total_time_sec}s)`}
              accent="cyan"
            />
            <KpiCard
              label="Engine Latency (Avg / P95 / P99)"
              value={`${seq.latency.avg_ms.toFixed(3)} ms`}
              subtitle={`P95: ${seq.latency.p95_ms.toFixed(3)} ms | P99: ${seq.latency.p99_ms.toFixed(3)} ms`}
              accent="amber"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <KpiCard
              label="CPU Usage (Engine)"
              value={`${conc.resources.cpu_percent_avg}%`}
              subtitle={`Seq: ${seq.resources.cpu_percent_avg}%`}
              accent="slate"
            />
            <KpiCard
              label="Peak Memory Usage"
              value={`${Math.max(seq.resources.peak_memory_mb, conc.resources.peak_memory_mb).toFixed(1)} MB`}
              subtitle={`Avg RSS: ${seq.resources.average_memory_mb.toFixed(1)} MB`}
              accent="slate"
            />
            <KpiCard
              label="Precision (Synthetic)"
              value={`${(overallQual.precision * 100).toFixed(2)}%`}
              subtitle={`TP ${overallQual.true_positives} / FP ${overallQual.false_positives}`}
              accent="emerald"
            />
            <KpiCard
              label="Recall (Synthetic)"
              value={`${(overallQual.recall * 100).toFixed(2)}%`}
              subtitle={`FN ${overallQual.false_negatives}`}
              accent="cyan"
            />
            <KpiCard
              label="F1-Score (Synthetic)"
              value={`${(overallQual.f1_score * 100).toFixed(2)}%`}
              subtitle="Synthetic ground-truth only"
              accent="emerald"
            />
          </div>

          {/* Charts */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg">
              <h3 className="text-sm font-semibold text-white">
                Engine Throughput Comparison (calls/sec)
              </h3>
              <p className="mt-0.5 mb-4 text-xs text-slate-400">
                Sequential vs. concurrent SafetyDetectionPipeline throughput
              </p>
              <div className="h-72 w-full min-w-0">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <BarChart data={throughputComparison}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="mode" stroke="#94a3b8" fontSize={12} />
                    <YAxis stroke="#94a3b8" fontSize={12} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Bar dataKey="throughput" name="Calls / sec" fill="#06b6d4" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg">
              <h3 className="text-sm font-semibold text-white">
                Detection Quality by Category Group (%)
              </h3>
              <p className="mt-0.5 mb-4 text-xs text-slate-400">
                Precision, recall, and F1 measured on synthetic ground-truth labels
              </p>
              <div className="h-72 w-full min-w-0">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <BarChart data={groupedQualityData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="group" stroke="#94a3b8" fontSize={11} />
                    <YAxis stroke="#94a3b8" fontSize={12} domain={[0, 100]} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend wrapperStyle={{ fontSize: '12px' }} />
                    <Bar dataKey="precision" name="Precision %" fill="#10b981" />
                    <Bar dataKey="recall" name="Recall %" fill="#06b6d4" />
                    <Bar dataKey="f1" name="F1 %" fill="#f59e0b" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
          </div>

          {/* API Benchmark + Traffic Simulation + Specs */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg">
              <h3 className="text-sm font-semibold text-white">
                End-to-End HTTP API &amp; Isolated DB Verification
              </h3>
              <dl className="mt-4 grid grid-cols-2 gap-3 text-xs">
                <div className="rounded-xl bg-slate-950/70 p-3">
                  <dt className="text-slate-400">Single-Call HTTP Throughput</dt>
                  <dd className="mt-1 text-base font-bold text-cyan-300">
                    {singleApi.throughput_calls_per_sec} req/s
                  </dd>
                  <dd className="mt-0.5 text-slate-500">
                    Avg {singleApi.latency.avg_ms} ms | P95 {singleApi.latency.p95_ms} ms | P99 {singleApi.latency.p99_ms} ms
                  </dd>
                </div>
                <div className="rounded-xl bg-slate-950/70 p-3">
                  <dt className="text-slate-400">Batch HTTP Throughput (500/req)</dt>
                  <dd className="mt-1 text-base font-bold text-emerald-300">
                    {batchApi.throughput_calls_per_sec} calls/s
                  </dd>
                  <dd className="mt-0.5 text-slate-500">
                    {batchApi.calls_created.toLocaleString()} calls in {batchApi.total_time_sec}s
                  </dd>
                </div>
                <div className="rounded-xl bg-slate-950/70 p-3">
                  <dt className="text-slate-400">Persisted Calls &amp; Audits</dt>
                  <dd className="mt-1 text-base font-bold text-white">
                    {dbVer.persisted_calls.toLocaleString()} / {dbVer.persisted_audits.toLocaleString()}
                  </dd>
                  <dd className="mt-0.5 text-slate-500">
                    Duplicates: {dbVer.duplicate_count} | Missing: {dbVer.missing_audits}
                  </dd>
                </div>
                <div className="rounded-xl bg-slate-950/70 p-3">
                  <dt className="text-slate-400">Benchmark SQLite Size</dt>
                  <dd className="mt-1 text-base font-bold text-white">
                    {dbVer.database_size_mb} MB
                  </dd>
                  <dd className="mt-0.5 text-slate-500">
                    Server Peak Mem: {api.server_resources.peak_memory_mb} MB
                  </dd>
                </div>
              </dl>
            </section>

            <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg">
              <h3 className="text-sm font-semibold text-white">
                100k Daily Traffic &amp; Burst Simulation
              </h3>
              <p className="mt-1 text-xs text-slate-400">{traffic.note}</p>
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 text-slate-400 uppercase">
                    <tr>
                      <th className="py-2 pr-3">Profile</th>
                      <th className="py-2 pr-3">Requests</th>
                      <th className="py-2 pr-3">Throughput</th>
                      <th className="py-2 pr-3">Avg (ms)</th>
                      <th className="py-2">P95 (ms)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {trafficPhases.map((p) => (
                      <tr key={p.label}>
                        <td className="py-2 pr-3 font-medium text-white">{p.label}</td>
                        <td className="py-2 pr-3 text-slate-300">{p.submitted}</td>
                        <td className="py-2 pr-3 text-cyan-300">{p.throughput_calls_per_sec} /s</td>
                        <td className="py-2 pr-3 text-slate-300">{p.latency.avg_ms}</td>
                        <td className="py-2 text-slate-300">{p.latency.p95_ms}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {specs && (
                <p className="mt-4 border-t border-slate-800 pt-3 text-[11px] text-slate-400">
                  Machine: {specs.os} | {specs.physical_cpus}P/{specs.logical_cpus}L CPUs |{' '}
                  {specs.total_ram_gb} GB RAM | Python {specs.python_version}
                </p>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  )
}

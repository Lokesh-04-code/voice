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
import { CpuIcon, RefreshIcon } from '../components/Icons'
import { KpiCard } from '../components/KpiCard'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchHybridEvaluation, fetchLatestBenchmark } from '../services/api'
import { formatDateTime, formatPct } from '../utils/formatters'

const TOOLTIP_STYLE = {
  backgroundColor: 'var(--vg-tooltip-bg)',
  border: '1px solid var(--vg-tooltip-border)',
  borderRadius: '0.75rem',
  color: 'var(--vg-text)',
  fontSize: '12px',
}

const MODE_LABELS = {
  deterministic_only: {
    title: 'Deterministic Engine',
    subtitle: 'Rule & Invariant Guardrails',
    accent: 'border-[#06B6D4]/40',
  },
  llm_only: {
    title: 'LLM-Only Evaluator',
    subtitle: 'Semantic Contextual Model',
    accent: 'border-[#8B5CF6]/40',
  },
  hybrid_combined: {
    title: 'Hybrid Combined Engine',
    subtitle: 'Deterministic + LLM Fusion',
    accent: 'border-[#3B82F6]/40',
  },
}

export function BenchmarkPage() {
  const fetcher = useCallback(async () => {
    const [hybridEval, sysBenchmark] = await Promise.all([
      fetchHybridEvaluation(),
      fetchLatestBenchmark(),
    ])
    return { hybridEval, sysBenchmark }
  }, [])

  const { data, loading, error, reload } = useAsyncData(fetcher, [])

  if (loading && !data) {
    return <LoadingPanel label="Loading AI safety evaluation & benchmark telemetry..." />
  }

  const hybrid = data?.hybridEval
  const summary = data?.sysBenchmark

  const hybridPending = !hybrid || hybrid.status === 'pending'
  const results = hybrid?.results || {}
  const modeKeys = ['deterministic_only', 'llm_only', 'hybrid_combined']

  const comparisonChartData = modeKeys
    .map((key) => {
      const m = results[key]
      if (!m || m.status !== 'completed' || !m.classification) return null
      return {
        mode: MODE_LABELS[key].title,
        precision: Number((m.classification.precision * 100).toFixed(2)),
        recall: Number((m.classification.recall * 100).toFixed(2)),
        f1: Number((m.classification.f1_score * 100).toFixed(2)),
      }
    })
    .filter(Boolean)

  // Stage 6 scalability telemetry
  const hasScaleResults = Boolean(summary && summary.status === 'available' && summary.engine_benchmark)
  const engine = summary?.engine_benchmark
  const seq = engine?.sequential
  const conc = engine?.concurrent
  const overallQual = summary?.detection_quality?.overall
  const groupedQual = summary?.detection_quality?.grouped_evaluation || {}
  const groupedQualityData = Object.entries(groupedQual).map(([group, m]) => ({
    group: group.replaceAll('_', ' '),
    precision: Number((m.precision * 100).toFixed(2)),
    recall: Number((m.recall * 100).toFixed(2)),
    f1: Number((m.f1_score * 100).toFixed(2)),
  }))

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight vg-text">
            AI Safety Evaluation Dashboard
          </h2>
          <p className="mt-1 text-sm vg-text-secondary">
            Honest precision, recall, F1, false positives/negatives, latency, and scalability measurements
          </p>
        </div>
        <button
          type="button"
          onClick={reload}
          className="inline-flex items-center gap-2 rounded-xl border border-[var(--vg-border)] bg-[var(--vg-surface)] px-3.5 py-2 text-xs font-semibold vg-text hover:border-[#3B82F6]/50 cursor-pointer"
        >
          <RefreshIcon className="h-3.5 w-3.5 text-[#06B6D4]" />
          Reload Evaluation
        </button>
      </div>

      <ErrorAlert error={error} onRetry={reload} />

      {/* Section 1: Three-Way Model Comparison (Deterministic vs LLM-Only vs Hybrid) */}
      <section className="space-y-4">
        <div className="vg-card p-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-[#3B82F6]/40 bg-[#3B82F6]/12 text-[#3B82F6]">
                <CpuIcon className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-base font-semibold vg-text">
                  Detection Engine Comparison (Deterministic vs. LLM-Only vs. Hybrid)
                </h3>
                <p className="mt-0.5 text-xs vg-text-secondary">
                  Evaluated against labelled synthetic evaluation dataset (`benchmark/evaluation_dataset.py`). Missing or skipped LLM runs are reported transparently—never fabricated.
                </p>
              </div>
            </div>
            {hybrid && hybrid.status === 'available' && (
              <div className="text-right text-xs vg-text-secondary">
                <p>
                  Dataset <strong className="vg-text">{hybrid.dataset?.version}</strong> ({hybrid.dataset?.total_cases} cases)
                </p>
                <p>
                  Provider: <strong className="font-mono vg-text">{hybrid.llm_configuration?.provider}</strong> ({hybrid.llm_configuration?.model_name})
                </p>
                <p className="text-[11px] vg-text-muted">
                  Generated {formatDateTime(hybrid.generated_at)}
                </p>
              </div>
            )}
          </div>
        </div>

        {hybridPending ? (
          <EmptyState
            title="AI Evaluation Report Not Generated Yet"
            description={
              hybrid?.message ||
              'Run python -m benchmark.evaluate_hybrid to measure deterministic, LLM-only, and hybrid scores.'
            }
          />
        ) : (
          <>
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
              {modeKeys.map((key) => {
                const meta = MODE_LABELS[key]
                const item = results[key]
                const completed = item?.status === 'completed'
                const cls = item?.classification
                const lat = item?.latency

                return (
                  <article
                    key={key}
                    className={`vg-card p-5 border-t-2 ${meta.accent} flex flex-col justify-between`}
                  >
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <h4 className="text-sm font-bold vg-text">{meta.title}</h4>
                          <p className="text-xs vg-text-muted">{meta.subtitle}</p>
                        </div>
                        <span
                          className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase ${
                            completed
                              ? 'border-emerald-500/35 bg-emerald-500/12 text-emerald-500'
                              : 'border-amber-500/35 bg-amber-500/12 text-amber-500'
                          }`}
                        >
                          {completed ? 'Measured' : item?.status || 'Unavailable'}
                        </span>
                      </div>

                      {!completed ? (
                        <div className="mt-5 vg-card-alt p-4 text-xs vg-text-secondary space-y-2">
                          <p className="font-semibold text-amber-400">
                            Benchmark metrics unavailable
                          </p>
                          <p>
                            {item?.reason ||
                              'Live LLM evaluation was skipped because no active LLM API key/provider was enabled during the benchmark run.'}
                          </p>
                          <p className="font-mono text-[11px] vg-text-muted">
                            Samples evaluated: {item?.cases_evaluated ?? 0}
                          </p>
                        </div>
                      ) : (
                        <dl className="mt-4 grid grid-cols-2 gap-2.5 text-xs">
                          <div className="vg-card-alt p-3">
                            <dt className="vg-text-muted">Precision</dt>
                            <dd className="mt-1 text-lg font-bold text-emerald-500">
                              {formatPct(cls?.precision)}
                            </dd>
                          </div>
                          <div className="vg-card-alt p-3">
                            <dt className="vg-text-muted">Recall</dt>
                            <dd className="mt-1 text-lg font-bold text-[#06B6D4]">
                              {formatPct(cls?.recall)}
                            </dd>
                          </div>
                          <div className="vg-card-alt p-3">
                            <dt className="vg-text-muted">F1-Score</dt>
                            <dd className="mt-1 text-lg font-bold text-[#3B82F6]">
                              {formatPct(cls?.f1_score)}
                            </dd>
                          </div>
                          <div className="vg-card-alt p-3">
                            <dt className="vg-text-muted">Avg Latency</dt>
                            <dd className="mt-1 text-lg font-bold vg-text">
                              {lat?.avg_ms !== undefined ? `${lat.avg_ms.toFixed(3)} ms` : '—'}
                            </dd>
                          </div>
                          <div className="vg-card-alt p-3">
                            <dt className="vg-text-muted">False Positives</dt>
                            <dd className="mt-1 text-base font-bold text-amber-500">
                              {cls?.false_positives ?? '—'}
                            </dd>
                          </div>
                          <div className="vg-card-alt p-3">
                            <dt className="vg-text-muted">False Negatives</dt>
                            <dd className="mt-1 text-base font-bold text-red-500">
                              {cls?.false_negatives ?? '—'}
                            </dd>
                          </div>
                        </dl>
                      )}
                    </div>

                    <div className="mt-4 border-t border-[var(--vg-border)] pt-3 flex items-center justify-between text-[11px] vg-text-muted">
                      <span>Sample Count</span>
                      <span className="font-mono font-semibold vg-text">
                        {item?.cases_evaluated ?? 0} cases
                      </span>
                    </div>
                  </article>
                )
              })}
            </div>

            {comparisonChartData.length > 0 && (
              <section className="vg-card p-5">
                <h4 className="text-sm font-semibold vg-text">
                  Measured Quality Comparison (%)
                </h4>
                <p className="mt-0.5 mb-4 text-xs vg-text-secondary">
                  Only modes with completed benchmark runs are charted
                </p>
                <div className="h-64 w-full min-w-0">
                  <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                    <BarChart data={comparisonChartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--vg-grid)" />
                      <XAxis dataKey="mode" stroke="#94a3b8" fontSize={12} />
                      <YAxis stroke="#94a3b8" fontSize={12} domain={[0, 100]} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Legend wrapperStyle={{ fontSize: '12px' }} />
                      <Bar dataKey="precision" name="Precision %" fill="#10b981" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="recall" name="Recall %" fill="#06b6d4" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="f1" name="F1-Score %" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </section>
            )}
          </>
        )}
      </section>

      {/* Section 2: Large-Scale Throughput & Synthetic Stress Benchmark (Stage 6) */}
      <section className="space-y-4">
        <div className="vg-card p-5">
          <h3 className="text-sm font-semibold vg-text">
            Large-Scale Synthetic Stress Benchmark (Isolated Benchmark DB)
          </h3>
          <p className="mt-0.5 text-xs vg-text-secondary">
            Metrics below originate strictly from `benchmark/results/benchmark_summary.json` and remain isolated from live customer calls.
          </p>
        </div>

        {!hasScaleResults ? (
          <EmptyState
            title="Synthetic Scale Benchmark Pending"
            description={
              summary?.message ||
              'Run python benchmark/run_all.py to generate throughput and latency percentile results.'
            }
          />
        ) : (
          <>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <KpiCard
                label="Records Evaluated"
                value={engine.total_records.toLocaleString()}
                subtitle={`${engine.valid_records.toLocaleString()} valid transcripts`}
                accent="blue"
              />
              <KpiCard
                label="Concurrent Throughput"
                value={`${conc.throughput_calls_per_sec.toLocaleString()} /s`}
                subtitle={`${conc.workers} workers (${conc.total_time_sec}s total)`}
                accent="emerald"
              />
              <KpiCard
                label="Seq Latency (Avg / P95)"
                value={`${seq.latency.avg_ms.toFixed(3)} ms`}
                subtitle={`P95: ${seq.latency.p95_ms.toFixed(3)} ms | P99: ${seq.latency.p99_ms.toFixed(3)} ms`}
                accent="cyan"
              />
              <KpiCard
                label="Synthetic F1-Score"
                value={`${(overallQual.f1_score * 100).toFixed(2)}%`}
                subtitle={`TP ${overallQual.true_positives} / FP ${overallQual.false_positives} / FN ${overallQual.false_negatives}`}
                accent="violet"
              />
            </div>

            {groupedQualityData.length > 0 && (
              <section className="vg-card p-5">
                <h4 className="text-sm font-semibold vg-text">
                  Synthetic Quality by Violation Category (%)
                </h4>
                <p className="mt-0.5 mb-4 text-xs vg-text-secondary">
                  Precision, recall, and F1 per synthetic policy category
                </p>
                <div className="h-72 w-full min-w-0">
                  <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                    <BarChart data={groupedQualityData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--vg-grid)" />
                      <XAxis dataKey="group" stroke="#94a3b8" fontSize={11} />
                      <YAxis stroke="#94a3b8" fontSize={12} domain={[0, 100]} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Legend wrapperStyle={{ fontSize: '12px' }} />
                      <Bar dataKey="precision" name="Precision %" fill="#10b981" />
                      <Bar dataKey="recall" name="Recall %" fill="#06b6d4" />
                      <Bar dataKey="f1" name="F1 %" fill="#8b5cf6" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </section>
            )}
          </>
        )}
      </section>
    </div>
  )
}

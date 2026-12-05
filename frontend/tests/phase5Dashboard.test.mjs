import test from 'node:test'
import assert from 'node:assert/strict'
import {
  buildFilterQueryParams,
  buildWebSocketUrl,
  countActiveFilters,
  deduplicateIncomingAlerts,
  formatCategoryLabel,
  formatPct,
  formatRiskScore,
  INITIAL_GLOBAL_FILTERS,
} from '../src/utils/formatters.js'

test('global filter normalization strips empty values and counts active criteria', () => {
  assert.equal(countActiveFilters(INITIAL_GLOBAL_FILTERS), 0)

  const populated = {
    ...INITIAL_GLOBAL_FILTERS,
    agent_id: 'agent-alpha',
    risk_level: 'critical',
    category: 'financial_guarantee',
    start_date: '2026-12-01',
  }
  assert.equal(countActiveFilters(populated), 4)

  const params = buildFilterQueryParams(populated, { page: 2 })
  assert.deepEqual(params, {
    agent_id: 'agent-alpha',
    risk_level: 'critical',
    category: 'financial_guarantee',
    start_date: '2026-12-01',
    days: 30,
    page: 2,
  })
})

test('WebSocket URL builder handles HTTP/HTTPS protocols and optional API key', () => {
  assert.equal(
    buildWebSocketUrl('http://localhost:8000/api/v1', '/realtime/alerts', ''),
    'ws://localhost:8000/api/v1/realtime/alerts',
  )
  assert.equal(
    buildWebSocketUrl('https://guard.example.com/api/v1/', '/realtime/alerts', 'key+123'),
    'wss://guard.example.com/api/v1/realtime/alerts?api_key=key%2B123',
  )
})

test('deduplicateIncomingAlerts blocks duplicate events and preserves newest order', () => {
  const evt1 = {
    type: 'critical_alert',
    conversation_id: 'conv-1',
    event_id: 'evt-1',
    decision: 'BLOCK',
    timestamp: '2026-12-05T12:00:00Z',
  }
  const evt2 = {
    type: 'safety_alert',
    conversation_id: 'conv-2',
    event_id: 'evt-2',
    decision: 'FLAG',
    timestamp: '2026-12-05T12:01:00Z',
  }

  const r1 = deduplicateIncomingAlerts([], evt1)
  assert.equal(r1.added, true)
  assert.equal(r1.nextList.length, 1)

  const dup = deduplicateIncomingAlerts(r1.nextList, { ...evt1 })
  assert.equal(dup.added, false)
  assert.equal(dup.nextList.length, 1)

  const r2 = deduplicateIncomingAlerts(r1.nextList, evt2)
  assert.equal(r2.added, true)
  assert.equal(r2.nextList.length, 2)
  assert.equal(r2.nextList[0].conversation_id, 'conv-2')
})

test('formatters handle missing/null evaluation values honestly', () => {
  assert.equal(formatPct(null), '—')
  assert.equal(formatPct(undefined), '—')
  assert.equal(formatPct(0.9091), '90.9%')
  assert.equal(formatRiskScore(82.44), '82.4')
  assert.equal(formatRiskScore(NaN), '0.0')
  assert.equal(formatCategoryLabel('pii_leakage'), 'Pii Leakage')
})

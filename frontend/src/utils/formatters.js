/**
 * Pure formatting, filter normalization, and real-time alert deduplication helpers.
 */

export const INITIAL_GLOBAL_FILTERS = {
  search: '',
  agent_id: '',
  risk_level: '',
  category: '',
  decision: '',
  start_date: '',
  end_date: '',
  days: 30,
}

export function buildFilterQueryParams(filters = {}, extra = {}) {
  const merged = { ...filters, ...extra }
  return Object.fromEntries(
    Object.entries(merged).filter(
      ([, value]) => value !== undefined && value !== null && value !== '',
    ),
  )
}

export function countActiveFilters(filters = {}) {
  const keys = ['search', 'agent_id', 'risk_level', 'category', 'decision', 'start_date', 'end_date']
  return keys.filter((key) => Boolean(String(filters[key] || '').trim())).length
}

export function buildWebSocketUrl(apiBaseUrl, wsPath, apiKey = '') {
  const fallback = 'http://localhost:8000/api/v1'
  const rawBase = (apiBaseUrl || fallback).trim().replace(/\/+$/, '')
  const wsBase = rawBase.replace(/^https:\/\//i, 'wss://').replace(/^http:\/\//i, 'ws://')
  const normalizedPath = wsPath.startsWith('/') ? wsPath : `/${wsPath}`
  const fullUrl = `${wsBase}${normalizedPath}`
  const cleanKey = String(apiKey || '').trim()
  if (!cleanKey) {
    return fullUrl
  }
  const separator = fullUrl.includes('?') ? '&' : '?'
  return `${fullUrl}${separator}api_key=${encodeURIComponent(cleanKey)}`
}

export function getAlertDedupKey(alert) {
  if (!alert || typeof alert !== 'object') return ''
  if (alert.conversation_id && alert.event_id) {
    return `${alert.conversation_id}:${alert.event_id}`
  }
  if (alert.conversation_id && alert.sequence_number !== undefined) {
    return `${alert.conversation_id}:seq:${alert.sequence_number}`
  }
  return `${alert.type || 'alert'}:${alert.timestamp || ''}:${alert.decision || ''}`
}

export function deduplicateIncomingAlerts(existingList, incomingAlert, maxItems = 25) {
  const incomingKey = getAlertDedupKey(incomingAlert)
  if (!incomingKey) {
    return { nextList: existingList, added: false }
  }
  const alreadyPresent = existingList.some((item) => getAlertDedupKey(item) === incomingKey)
  if (alreadyPresent) {
    return { nextList: existingList, added: false }
  }
  const enriched = {
    ...incomingAlert,
    _dedupKey: incomingKey,
    _receivedAt: new Date().toISOString(),
  }
  return {
    nextList: [enriched, ...existingList].slice(0, maxItems),
    added: true,
  }
}

export function formatCategoryLabel(category) {
  if (!category) return 'Uncategorized'
  return String(category)
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (char) => char.toUpperCase())
}

export function formatRiskScore(score) {
  const num = Number(score)
  if (!Number.isFinite(num)) return '0.0'
  return num.toFixed(1)
}

export function formatDateTime(isoValue) {
  if (!isoValue) return '—'
  const date = new Date(isoValue)
  if (Number.isNaN(date.getTime())) return String(isoValue)
  return date.toLocaleString()
}

export function formatPct(ratio) {
  if (ratio === null || ratio === undefined || Number.isNaN(Number(ratio))) {
    return '—'
  }
  return `${(Number(ratio) * 100).toFixed(1)}%`
}

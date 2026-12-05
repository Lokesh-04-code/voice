import axios from 'axios'

const apiBaseUrl =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1'

export const apiClient = axios.create({
  baseURL: apiBaseUrl,
  timeout: 10000,
})

export function extractApiError(error, fallback = 'An unexpected API error occurred') {
  if (!error) return { message: fallback, code: 'UNKNOWN_ERROR', status: null }

  if (error.response) {
    const { status, data } = error.response
    let message = fallback
    if (typeof data?.detail === 'string') {
      message = data.detail
    } else if (Array.isArray(data?.detail) && data.detail.length > 0) {
      message = data.detail
        .map((item) => {
          const loc = Array.isArray(item.loc) ? item.loc.slice(1).join('.') : ''
          return loc ? `${loc}: ${item.msg}` : item.msg
        })
        .join('; ')
    }
    return {
      message,
      code: data?.code || `HTTP_${status}`,
      status,
    }
  }

  if (error.request) {
    return {
      message: error.message || 'Network Error: unable to reach VoiceGuard backend',
      code: 'NETWORK_ERROR',
      status: null,
    }
  }

  return {
    message: error.message || fallback,
    code: 'CLIENT_ERROR',
    status: null,
  }
}

export async function fetchHealthStatus() {
  const response = await apiClient.get('/health')
  return response.data
}

export async function fetchAnalytics() {
  const response = await apiClient.get('/analytics')
  return response.data
}

export async function fetchAnalyticsTrends(days = 30) {
  const response = await apiClient.get('/analytics/trends', {
    params: { days },
  })
  return response.data
}

export async function fetchCalls(params = {}) {
  const cleanParams = Object.fromEntries(
    Object.entries(params).filter(
      ([, value]) => value !== undefined && value !== null && value !== '',
    ),
  )
  const response = await apiClient.get('/calls', { params: cleanParams })
  return response.data
}

export async function fetchCallDetail(callId) {
  const response = await apiClient.get(`/calls/${encodeURIComponent(callId)}`)
  return response.data
}

export async function submitCallAudit(payload) {
  const response = await apiClient.post('/calls/audit', payload)
  return response.data
}

export async function fetchPolicies() {
  const response = await apiClient.get('/policies')
  return response.data
}

export async function fetchLatestBenchmark() {
  const response = await apiClient.get('/benchmarks/latest')
  return response.data
}

export async function downloadAuditReportCsv(params = {}) {
  const cleanParams = Object.fromEntries(
    Object.entries(params).filter(
      ([, value]) => value !== undefined && value !== null && value !== '',
    ),
  )
  const response = await apiClient.get('/reports/export', {
    params: cleanParams,
    responseType: 'blob',
  })
  const blobUrl = window.URL.createObjectURL(new Blob([response.data], { type: 'text/csv' }))
  const link = document.createElement('a')
  link.href = blobUrl
  link.setAttribute('download', 'voiceguard_audit_report.csv')
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(blobUrl)
}

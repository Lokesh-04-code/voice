import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import {
  API_BASE_URL,
  fetchDashboardAnalytics,
  fetchRealtimeSessions,
  getStoredMonitoringKey,
  setStoredMonitoringKey,
} from '../services/api'
import {
  buildWebSocketUrl,
  deduplicateIncomingAlerts,
  INITIAL_GLOBAL_FILTERS,
} from '../utils/formatters'

const THEME_STORAGE_KEY = 'vg_theme'

function getInitialTheme() {
  try {
    const saved = window?.localStorage?.getItem(THEME_STORAGE_KEY)
    if (saved === 'light' || saved === 'dark') return saved
  } catch {
    // ignore storage errors
  }
  return 'dark'
}

const AppContext = createContext(null)

export function AppProvider({ children }) {
  const [theme, setTheme] = useState(getInitialTheme)
  const [filters, setFilters] = useState(INITIAL_GLOBAL_FILTERS)
  const [filterOptions, setFilterOptions] = useState({
    agents: [],
    categories: [],
  })
  const [monitoringKey, setMonitoringKey] = useState(getStoredMonitoringKey)

  const [wsStatus, setWsStatus] = useState('connecting')
  const [wsLastError, setWsLastError] = useState(null)
  const [wsEnabled, setWsEnabled] = useState(true)
  const [wsReconnectTrigger, setWsReconnectTrigger] = useState(0)
  const [liveAlerts, setLiveAlerts] = useState([])
  const [realtimeSessions, setRealtimeSessions] = useState([])
  const [liveRefreshNonce, setLiveRefreshNonce] = useState(0)

  const debounceRef = useRef(null)

  useEffect(() => {
    const root = document.documentElement
    root.classList.remove('dark', 'light')
    root.classList.add(theme)
    try {
      window?.localStorage?.setItem(THEME_STORAGE_KEY, theme)
    } catch {
      // ignore storage errors
    }
  }, [theme])

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))
  }, [])

  const updateFilters = useCallback((patch) => {
    setFilters((prev) => ({ ...prev, ...patch }))
  }, [])

  const resetFilters = useCallback(() => {
    setFilters(INITIAL_GLOBAL_FILTERS)
  }, [])

  const updateMonitoringKey = useCallback((nextKey) => {
    setStoredMonitoringKey(nextKey)
    setMonitoringKey(String(nextKey || '').trim())
    setWsReconnectTrigger((n) => n + 1)
  }, [])

  const scheduleDashboardRefresh = useCallback(() => {
    if (debounceRef.current) {
      clearTimeout(debounceRef.current)
    }
    debounceRef.current = setTimeout(() => {
      setLiveRefreshNonce((n) => n + 1)
    }, 450)
  }, [])

  const refreshFilterOptions = useCallback(async () => {
    try {
      const dash = await fetchDashboardAnalytics({})
      setFilterOptions({
        agents: dash.available_agents || [],
        categories: dash.available_categories || [],
      })
    } catch {
      // non-fatal background hydration
    }
  }, [])

  const refreshRealtimeSessions = useCallback(async () => {
    try {
      const res = await fetchRealtimeSessions({ limit: 50 })
      setRealtimeSessions(res.sessions || [])
    } catch {
      // ignore auth/network noise here; surfaced on explicit panels
    }
  }, [])

  useEffect(() => {
    refreshFilterOptions()
    refreshRealtimeSessions()
  }, [refreshFilterOptions, refreshRealtimeSessions, liveRefreshNonce, monitoringKey])

  // Real-time WebSocket subscription to /api/v1/realtime/alerts with backoff reconnects
  useEffect(() => {
    if (!wsEnabled || typeof WebSocket === 'undefined') {
      setWsStatus('disconnected')
      return undefined
    }

    let disposed = false
    let socket = null
    let reconnectTimer = null
    let pingTimer = null
    let attempt = 0

    function cleanupTimers() {
      if (reconnectTimer) clearTimeout(reconnectTimer)
      if (pingTimer) clearInterval(pingTimer)
      reconnectTimer = null
      pingTimer = null
    }

    function connect() {
      if (disposed) return
      setWsStatus(attempt > 0 ? 'reconnecting' : 'connecting')
      const url = buildWebSocketUrl(API_BASE_URL, '/realtime/alerts', monitoringKey)

      try {
        socket = new WebSocket(url)
      } catch (err) {
        setWsStatus('disconnected')
        setWsLastError(err?.message || 'Unable to create WebSocket connection')
        return
      }

      socket.onopen = () => {
        if (disposed) return
        attempt = 0
        setWsStatus('connected')
        setWsLastError(null)
        pingTimer = setInterval(() => {
          if (socket && socket.readyState === WebSocket.OPEN) {
            socket.send('ping')
          }
        }, 25000)
      }

      socket.onmessage = (event) => {
        if (disposed) return
        try {
          const payload = JSON.parse(event.data)
          if (
            payload.type === 'alerts_connected' ||
            payload.type === 'pong'
          ) {
            return
          }
          if (
            payload.type === 'critical_alert' ||
            payload.type === 'safety_alert'
          ) {
            setLiveAlerts((prev) => {
              const { nextList, added } = deduplicateIncomingAlerts(prev, payload)
              if (added) {
                scheduleDashboardRefresh()
              }
              return nextList
            })
          }
        } catch {
          // ignore malformed non-JSON control messages
        }
      }

      socket.onclose = (event) => {
        cleanupTimers()
        if (disposed) return
        if (event.code === 1008) {
          setWsStatus('auth_error')
          setWsLastError(
            'Monitoring WebSocket unauthorized (code 1008). Configure API key in Settings.',
          )
          return
        }
        attempt += 1
        const delayMs = Math.min(15000, 1000 * 2 ** Math.min(attempt - 1, 4))
        setWsStatus('reconnecting')
        setWsLastError(
          `Alert stream disconnected (code ${event.code || 1006}). Reconnecting in ${Math.round(
            delayMs / 1000,
          )}s...`,
        )
        reconnectTimer = setTimeout(connect, delayMs)
      }

      socket.onerror = () => {
        if (disposed) return
        setWsLastError('WebSocket connection error while reaching alert stream.')
      }
    }

    connect()

    return () => {
      disposed = true
      cleanupTimers()
      if (socket && socket.readyState <= WebSocket.OPEN) {
        socket.close(1000, 'Client cleanup')
      }
    }
  }, [wsEnabled, monitoringKey, wsReconnectTrigger, scheduleDashboardRefresh])

  useEffect(
    () => () => {
      if (debounceRef.current) clearTimeout(debounceRef.current)
    },
    [],
  )

  const reconnectWs = useCallback(() => {
    setWsEnabled(true)
    setWsReconnectTrigger((n) => n + 1)
  }, [])

  const clearLiveAlerts = useCallback(() => {
    setLiveAlerts([])
  }, [])

  const value = useMemo(
    () => ({
      theme,
      setTheme,
      toggleTheme,
      filters,
      setFilters,
      updateFilters,
      resetFilters,
      filterOptions,
      refreshFilterOptions,
      monitoringKey,
      updateMonitoringKey,
      wsStatus,
      wsLastError,
      wsEnabled,
      setWsEnabled,
      reconnectWs,
      liveAlerts,
      clearLiveAlerts,
      realtimeSessions,
      refreshRealtimeSessions,
      liveRefreshNonce,
    }),
    [
      theme,
      toggleTheme,
      filters,
      updateFilters,
      resetFilters,
      filterOptions,
      refreshFilterOptions,
      monitoringKey,
      updateMonitoringKey,
      wsStatus,
      wsLastError,
      wsEnabled,
      reconnectWs,
      liveAlerts,
      clearLiveAlerts,
      realtimeSessions,
      refreshRealtimeSessions,
      liveRefreshNonce,
    ],
  )

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>
}

export function useAppContext() {
  const ctx = useContext(AppContext)
  if (!ctx) {
    throw new Error('useAppContext must be used inside AppProvider')
  }
  return ctx
}

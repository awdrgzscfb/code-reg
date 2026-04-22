import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
})

// ── Config ──
export const getConfig = () => api.get('/config', { params: { _t: Date.now() } })
export const saveConfig = (cfg: Record<string, any>) => api.post('/config', cfg)

// ── Dashboard ──
export const getDashboardSummary = () => api.get('/dashboard-summary')

// ── Task ──
export const startTask = (count: number, workers: number, proxy?: string) =>
  api.post('/start', { count, workers, proxy })
export const stopTask = () => api.post('/stop')
export const getTaskStatus = () => api.get('/status')

// ── Accounts ──
export const getAccounts = () => api.get('/accounts')
export const retryOauth = () => api.post('/retry-oauth')
export const deleteAccounts = (mode: string, indices: number[] = []) =>
  api.delete('/accounts', { data: { mode, indices } })
export const setAccountsDisabled = (indices: number[], disabled: boolean) =>
  api.post('/accounts/set-disabled', { indices, disabled })
export const exportAccounts = (mode: string, indices: number[] = []) =>
  api.post('/export', { mode, indices }, { responseType: 'blob' })
export const getSyncStatus = () => api.get('/sync-status')
export const bisyncCpa = () => api.post('/bisync-cpa')
export const getPoolStatus = () => api.get('/pool-status')

// ── Keepalive ──
export const startKeepalive = () => api.post('/keepalive/start')
export const stopKeepalive = () => api.post('/keepalive/stop')
export const getKeepaliveStatus = () => api.get('/keepalive/status')
export const getKeepaliveHistory = () => api.get('/keepalive/history')
export const deleteKeepaliveHistory = (mode: string, indices: number[] = []) =>
  api.delete('/keepalive/history', { data: { mode, indices } })

// ── Logs ──
export const getLogHistoryList = () => api.get('/logs/history')
export const getLogHistoryFile = (filename: string) => api.get(`/logs/history/${filename}`)
export const deleteLogHistoryFile = (filename: string) => api.delete(`/logs/history/${filename}`)
export const deleteCurrentLog = () => api.delete('/logs/current')

// ── Webhook ──
export const testWebhook = (config?: Record<string, any>, force?: boolean) =>
  api.post('/webhook/test', { config, force })

// ── SingBox ──
export const parseSingboxSub = (url: string, proxy?: string) =>
  api.post('/singbox/parse', { url, proxy })
export const startSingbox = (url: string, proxy?: string, listenPort?: number, apiPort?: number) =>
  api.post('/singbox/start', { url, proxy, listen_port: listenPort, api_port: apiPort })
export const stopSingbox = () => api.post('/singbox/stop')
export const getSingboxStatus = (url?: string) => api.get('/singbox/status', { params: { url, _t: Date.now() } })
export const testSingboxNodes = (url: string, testUrl?: string) =>
  api.post('/singbox/test', { url, test_url: testUrl })

// ── SMS Provider ──
export const getSmsBalance = (provider?: string, apiKey?: string) =>
  api.get('/sms/balance', { params: { provider, api_key: apiKey } })
export const getSmsServices = (provider?: string, country?: number) =>
  api.get('/sms/services', { params: { provider, country } })
export const getSmsCountries = (provider?: string) =>
  api.get('/sms/countries', { params: { provider } })
export const getSmsPrices = (provider?: string, service?: string, country?: number, apiKey?: string) =>
  api.get('/sms/prices', { params: { provider, service, country, api_key: apiKey } })

export default api

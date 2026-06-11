import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

export const getTasks = () => api.get('/tasks')
export const createTask = (data) => api.post('/tasks', data)
export const createBatchTask = (data) => api.post('/tasks/batch', data)
export const updateTask = (id, data) => api.put(`/tasks/${id}`, data)
export const deleteTask = (id) => api.delete(`/tasks/${id}`)
export const runTask = (id) => api.post(`/tasks/${id}/run`)
export const getTaskDetail = (id) => api.get(`/tasks/${id}/detail`)
export const retryFailedTask = (id) => api.post(`/tasks/${id}/retry-failed`)

export const resolvePicker = (url) => api.post('/picker/resolve', { url })
export const searchPicker = (query, limit = 20, search_type = 'global', filters = {}) =>
  api.post('/picker/search', { query, limit, search_type, filters })
export const getVideoInfo = (url) => api.get('/video/info', { params: { url } })

export const downloadOnce = (url, quality = '1080') =>
  api.post('/download', null, { params: { url, quality } })

export const getDownloads = (params) => api.get('/downloads', { params })
export const deleteDownload = (id) => api.delete(`/downloads/${id}`)

export const getSettings = () => api.get('/settings')
export const updateSetting = (data) => api.put('/settings', data)
export const uploadCookies = (file) => {
  const formData = new FormData()
  formData.append('file', file)
  return api.post('/settings/cookies', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}
export const uploadCookiesRaw = (content) => api.post('/settings/cookies/raw', { content })
export const syncCookiesFromBrowser = (data) => api.post('/settings/cookies/sync', data)
export const openLoginBrowser = () => api.post('/settings/cookies/open-login')
export const syncManagedCookies = () => api.post('/settings/cookies/sync-managed', { commit: true })

export default api

import axios from 'axios'
import { ElMessage } from 'element-plus'

const api = axios.create({ baseURL: '/', timeout: 60000 })

api.interceptors.request.use(cfg => {
  const tok = localStorage.getItem('token')
  if (tok) cfg.headers.Authorization = `Bearer ${tok}`
  return cfg
})

api.interceptors.response.use(
  r => r,
  err => {
    const msg = err.response?.data?.detail || err.response?.data?.error || err.message
    if (err.response?.status === 401) {
      localStorage.removeItem('token')
      if (location.pathname !== '/login') location.href = '/login'
    } else {
      ElMessage.error(msg)
    }
    return Promise.reject(err)
  }
)

export default api
export const auth = {
  login: (email, password) => api.post('/api/auth/login', { email, password }).then(r => r.data),
  me: () => api.get('/api/auth/me').then(r => r.data),
}
export const builds = {
  list: params => api.get('/api/builds', { params }).then(r => r.data),
  get: key => api.get(`/api/builds/${key}`).then(r => r.data),
  promote: (key, payload) => api.post(`/api/builds/${key}/promote`, payload).then(r => r.data),
  downloadUrl: (key, artId) => `/api/builds/${key}/artifacts/${artId}/download`,
  latest: (product, channel) => api.get(`/api/builds/latest/${product}/${channel}`).then(r => r.data),
}
export const logs = {
  list: params => api.get('/api/logs', { params }).then(r => r.data),
  get: id => api.get(`/api/logs/${id}`).then(r => r.data),
  preview: (id, tail = 200) => api.get(`/api/logs/${id}/preview`, { params: { tail } }).then(r => r.data),
  downloadRaw: id => `/api/logs/${id}/download/raw`,
  downloadPlain: id => `/api/logs/${id}/download/plain`,
}
export const dumps = {
  list: params => api.get('/api/dumps', { params }).then(r => r.data),
  get: id => api.get(`/api/dumps/${id}`).then(r => r.data),
  top: (product, days = 7) => api.get('/api/dumps/stats/top', { params: { product, days } }).then(r => r.data),
  resymbolicate: id => api.post(`/api/dumps/${id}/resymbolicate`).then(r => r.data),
  downloadRaw: id => `/api/dumps/${id}/download/raw`,
  downloadDmp: id => `/api/dumps/${id}/download/dmp`,
  linkIssue: (id, url) => api.post(`/api/dumps/${id}/link-issue`, null, { params: { url } }).then(r => r.data),
}
export const admin = {
  users: () => api.get('/api/admin/users').then(r => r.data),
  createUser: p => api.post('/api/admin/users', p).then(r => r.data),
  disableUser: id => api.delete(`/api/admin/users/${id}`).then(r => r.data),
  audit: params => api.get('/api/admin/audit', { params }).then(r => r.data),
  retention: () => api.post('/api/admin/retention/run').then(r => r.data),
  stats: () => api.get('/api/admin/storage/stats').then(r => r.data),
}
import axios from 'axios'
import { ElMessage } from 'element-plus'

// 统一 API 客户端：携带 token、处理 {code, message, data} 响应包装
const request = axios.create({ baseURL: '/api/v1', timeout: 15000 })

request.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

request.interceptors.response.use(
  (resp) => {
    const body = resp.data
    if (body && typeof body === 'object' && 'code' in body) {
      if (body.code !== 0) {
        ElMessage.error(body.message || '请求失败')
        return Promise.reject(new Error(body.message))
      }
      return body.data
    }
    return body
  },
  (err) => {
    const status = err.response?.status
    // 统一格式 {code, message}；FastAPI 校验错误也已包装为该格式
    const message = err.response?.data?.message || err.message
    if (status === 401) {
      localStorage.removeItem('token')
      localStorage.removeItem('role')
      window.location.hash = '#/login'
    }
    ElMessage.error(message)
    return Promise.reject(new Error(message))
  }
)

export default request

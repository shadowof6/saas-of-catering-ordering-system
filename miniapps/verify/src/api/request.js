// 统一请求封装：携带 token、返回 {code, message, data} 的 data 部分
// API_BASE 部署时替换为正式域名（小程序要求 https 且配置白名单）
import { TENANT_ID } from '../config'

import { API_BASE } from '../config'

const request = (options) => {
  return new Promise((resolve, reject) => {
    uni.request({
      url: `${API_BASE}${options.url}`,
      method: options.method || 'GET',
      data: options.data || {},
      header: {
        ...(options.header || {}),
        ...(uni.getStorageSync('verify_token') ? { Authorization: `Bearer ${uni.getStorageSync('verify_token')}` } : {}),
      },
      success: (res) => {
        if (res.statusCode === 401) {
          uni.removeStorageSync('verify_token')
          const isLoginApi = options.url.startsWith('/auth/login')
          if (!isLoginApi) {
            // 登录态失效：跳回登录页（核销端无游客态）
            uni.reLaunch({ url: '/pages/login/index' })
          }
          uni.showToast({
            title: isLoginApi ? (res.data && res.data.message) || '用户名或密码错误' : '请重新登录',
            icon: 'none',
          })
          return reject(res)
        }
        // 兼容两种响应：统一包装 {code, message, data} 与裸响应（如登录返回 {token, role}）
        const body = res.data
        if (body && typeof body === 'object' && 'code' in body) {
          if (body.code !== 0) {
            uni.showToast({ title: body.message || '请求失败', icon: 'none' })
            return reject(res)
          }
          return resolve(body.data)
        }
        resolve(body)
      },
      fail: (err) => {
        uni.showToast({ title: '网络异常', icon: 'none' })
        reject(err)
      },
    })
  })
}

export default request

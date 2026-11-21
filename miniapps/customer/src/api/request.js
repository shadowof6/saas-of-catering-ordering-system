// 统一请求封装：携带 token、返回 {code, message, data} 的 data 部分
// API_BASE 部署时替换为正式域名（小程序要求 https 且配置白名单）
import { API_BASE } from '../config'
// 方案B：一商一小程序，租户标识内置于应用配置
import { TENANT_ID } from '../config'

const request = (options) => {
  return new Promise((resolve, reject) => {
    uni.request({
      url: `${API_BASE}${options.url}`,
      method: options.method || 'GET',
      data: options.data || {},
      header: {
        'X-Tenant-Id': String(TENANT_ID),  // 默认携带租户标识，业务页无需重复传
        ...(options.header || {}),
        ...(uni.getStorageSync('cust_token') ? { Authorization: `Bearer ${uni.getStorageSync('cust_token')}` } : {}),
      },
      success: (res) => {
        if (res.statusCode === 401) {
          uni.removeStorageSync('cust_token')
          // 登录接口的 401 是账号密码错误，展示后端具体提示；其余场景才是登录态失效
          const isLoginApi = options.url.startsWith('/auth/login')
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

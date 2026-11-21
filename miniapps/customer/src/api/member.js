import request from './request'

import { TENANT_ID } from '../config'

// 确保会员登录态：无 token 或失效时自动登录（wx.login code；DEBUG 下用设备内随机 openid 模拟）
export async function ensureLogin() {
  let token = uni.getStorageSync('cust_token')
  if (token) {
    const valid = await tryMe(token)
    if (valid) return token
  }
  const openid = uni.getStorageSync('debug_openid') || randId()
  uni.setStorageSync('debug_openid', openid)

  const login = () =>
    new Promise((resolve) => {
      // 生产：wx.login 取 code；开发者工具测试号 code 无效，后端 DEBUG 走 debug_openid
      if (wx.login) {
        wx.login({
          success: (res) => resolve(res.code || ''),
          fail: () => resolve(''),
        })
      } else resolve('')
    })
  const code = await login()
  const data = await request({
    url: '/shop/auth/login',
    method: 'POST',
    header: { 'X-Tenant-Id': String(TENANT_ID) },
    data: { code, debug_openid: openid, nickname: '', privacy_agreed: true },
  })
  uni.setStorageSync('cust_token', data.token)
  return data.token
}

async function tryMe(token) {
  try {
    await request({ url: '/shop/member/me', header: { 'X-Tenant-Id': String(TENANT_ID) } })
    return true
  } catch (e) {
    uni.removeStorageSync('cust_token')
    return false
  }
}

function randId() {
  return 'dev-' + Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4)
}

// 手机号验证码登录/注册弹窗（一个手机号 = 一个会员）
// 返回 Promise<token>；取消返回 null
export function phoneLoginModal() {
  return new Promise((resolve) => {
    uni.showModal({
      title: '第一步：输入手机号',
      editable: true,
      placeholderText: '11 位手机号',
      success: async (res) => {
        if (!res.confirm || !res.content) return resolve(null)
        const phone = res.content.trim()
        let debugCode = ''
        try {
          const sms = await request({ url: '/shop/auth/sms-code', method: 'POST', data: { phone } })
          if (sms.debug_code) {
            debugCode = sms.debug_code
            uni.showModal({ title: '【开发环境】验证码', content: debugCode, showCancel: false })
          }
        } catch (e) { return resolve(null) }
        uni.showModal({
          title: '第二步：输入验证码',
          editable: true,
          placeholderText: debugCode ? `开发环境验证码：${debugCode}` : '6 位验证码',
          success: async (res2) => {
            if (!res2.confirm || !res2.content) return resolve(null)
            try {
              const data = await request({
                url: '/shop/auth/phone-login', method: 'POST',
                data: { phone, sms_code: res2.content.trim() },
              })
              uni.setStorageSync('cust_token', data.token)
              resolve(data.token)
            } catch (e) { resolve(null) }
          },
        })
      },
    })
  })
}

<template>
  <view class="page">
    <!-- 未登录：游客模式不自动创建会员，提示显式登录 -->
    <view v-if="needLogin" class="login-tip">
      <text>登录会员后可查看积分与余额</text>
      <button class="login-btn" @click="doLogin">微信快捷登录 / 注册</button>
      <button class="phone-btn" @click="phoneLogin">手机号验证码登录 / 注册</button>
      <text class="agreement-link" @click="viewAgreement">查看《隐私协议》</text>
      <text class="sub">同一手机号对应同一会员账号（换设备登录不丢资产）</text>
    </view>

    <block v-else>
      <!-- 会员信息（含手机号）任何情况都展示 -->
      <view class="card" v-if="me.member_id">
        <view class="me-row">
          <text class="me-name">{{ me.nickname || '微信用户' }}</text>
          <text class="logout" @click="logout">退出登录</text>
        </view>
        <view class="me-row">
          <text class="me-phone">{{ me.phone || '未绑定手机号' }}</text>
        </view>
        <view class="me-row stats">
          <text>积分 {{ me.points || 0 }}</text>
          <text>余额 ¥{{ ((me.balance || 0) / 100).toFixed(2) }}</text>
        </view>
        <view class="me-row" v-if="me.balance">
          <text class="sub">本金 ¥{{ ((me.balance_principal || 0) / 100).toFixed(2) }} · 赠送 ¥{{ ((me.balance_bonus || 0) / 100).toFixed(2) }}</text>
        </view>
        <view class="me-row" v-if="!me.phone">
          <button class="bind-btn" @click="bindPhone">绑定手机号（领取期初积分 / 找回老账号）</button>
        </view>
      </view>

      <view v-if="!activityOn" class="off-tip">门店活动未开启，积分功能暂不可用</view>
      <block v-else>
        <view class="flows">
          <text class="title">积分明细</text>
          <view v-for="(f, i) in flows" :key="i" class="flow">
            <view class="left">
              <text class="scene">{{ f.scene_text }}</text>
              <text class="remark" v-if="f.remark">{{ f.remark }}</text>
            </view>
            <view class="right">
              <text class="delta" :class="{ neg: f.delta < 0 }">{{ f.delta > 0 ? '+' : '' }}{{ f.delta }}</text>
              <text class="after">余额 {{ f.balance_after }}</text>
            </view>
          </view>
          <view v-if="!flows.length" class="empty">暂无积分记录（积分均由商家人工发放）</view>
        </view>
      </block>
    </block>
  </view>
</template>

<script setup>
import { onShow } from '@dcloudio/uni-app'
import { ref } from 'vue'
import request from '../../api/request'
import { ensureLogin } from '../../api/member'
import { fetchActivitySwitch } from '../../api/shop'

const me = ref({})
const flows = ref([])
const needLogin = ref(false)
const activityOn = ref(true)

const load = async () => {
  me.value = await request({ url: '/shop/member/me' })
  const data = await request({ url: '/shop/points/flows' })
  flows.value = data.items
}

onShow(async () => {
  try {
    activityOn.value = await fetchActivitySwitch()
    if (!uni.getStorageSync('cust_token')) {
      needLogin.value = true
      me.value = {}
      flows.value = []
      return
    }
    needLogin.value = false
    await load()
  } catch (e) {
    console.error('[points]', e)
  }
})

const viewAgreement = () => uni.navigateTo({ url: '/pages/agreement/index' })

// 手机号验证码登录/注册：同号即同会员（换设备可找回账号）
const phoneLogin = () => {
  uni.showModal({
    title: '第一步：输入手机号',
    editable: true,
    placeholderText: '11 位手机号',
    success: async (res) => {
      if (!res.confirm || !res.content) return
      const phone = res.content.trim()
      let debugCode = ''
      try {
        const sms = await request({ url: '/shop/auth/sms-code', method: 'POST', data: { phone } })
        if (sms.debug_code) {
          debugCode = sms.debug_code
          uni.showModal({ title: '【开发环境】验证码', content: debugCode, showCancel: false })
        }
      } catch (e) { return }
      uni.showModal({
        title: '第二步：输入验证码',
        editable: true,
        placeholderText: debugCode ? `开发环境验证码：${debugCode}` : '6 位验证码',
        success: async (res2) => {
          if (!res2.confirm || !res2.content) return
          try {
            const data = await request({
              url: '/shop/auth/phone-login', method: 'POST',
              data: { phone, sms_code: res2.content.trim() },
            })
            uni.setStorageSync('cust_token', data.token)
            needLogin.value = false
            await load()
          } catch (e) { /* 已 toast */ }
        },
      })
    },
  })
}

const doLogin = async () => {
  try {
    await ensureLogin()
    needLogin.value = false
    await load()
  } catch (e) {
    console.error('[login]', e)
  }
}

// 退出登录：清除本机登录态，回到游客模式（不创建会员、原价点餐）
const logout = () => {
  uni.removeStorageSync('cust_token')
  me.value = {}
  flows.value = []
  needLogin.value = true
  uni.showToast({ title: '已退出登录，当前为游客模式', icon: 'none' })
}


const bindPhone = () => {
  uni.showModal({
    title: '第一步：输入手机号',
    editable: true,
    placeholderText: '11 位手机号',
    success: async (res) => {
      if (!res.confirm || !res.content) return
      const phone = res.content.trim()
      let debugCode = ''
      try {
        const sms = await request({ url: '/shop/auth/sms-code', method: 'POST', data: { phone } })
        if (sms.debug_code) {
          debugCode = sms.debug_code
          uni.showModal({ title: '【开发环境】验证码', content: debugCode, showCancel: false })
        }
      } catch (e) { return }
      uni.showModal({
        title: '第二步：输入短信验证码',
        editable: true,
        placeholderText: debugCode ? `开发环境验证码：${debugCode}` : '6 位验证码',
        success: async (res2) => {
          if (!res2.confirm || !res2.content) return
          try {
            const data = await request({
              url: '/shop/auth/bind-phone', method: 'POST',
              data: { phone, sms_code: res2.content.trim() },
            })
            // 若合并到老账号，切换登录态到老账号
            if (data.token) uni.setStorageSync('cust_token', data.token)
            uni.showToast({ title: data.message || '绑定成功', icon: 'none', duration: 3000 })
            await load()
          } catch (e) {
            // 手机号已被其他会员绑定 → 引导用手机号登录找回原账号
            const msg = e?.data?.data?.message || ''
            if (String(msg).includes('已绑定其他会员')) {
              uni.showModal({ title: '提示', content: '该手机号已属于原会员账号，请用「手机号验证码登录」找回', showCancel: false })
            }
          }
        },
      })
    },
  })
}
</script>

<style>
.page { padding: 24rpx; display: flex; flex-direction: column; gap: 24rpx; }
.card { background: linear-gradient(135deg, #ff9500, #ff6a00); border-radius: 16rpx; padding: 40rpx 32rpx; color: #fff; display: flex; flex-direction: column; gap: 16rpx; }
.me-row { display: flex; justify-content: space-between; align-items: center; }
.me-name { font-size: 32rpx; font-weight: 600; }
.me-phone { font-size: 26rpx; opacity: 0.9; }
.me-row.stats { margin-top: 8rpx; font-size: 28rpx; font-weight: 600; }
.sub { font-size: 22rpx; opacity: 0.85; }
.logout { font-size: 24rpx; opacity: 0.85; text-decoration: underline; }
.bind-btn { background: #fff; color: #ff6a00; font-size: 26rpx; border-radius: 40rpx; padding: 0 40rpx; }
.flows { background: #fff; border-radius: 16rpx; padding: 24rpx; }
.title { font-size: 28rpx; font-weight: 600; margin-bottom: 16rpx; display: block; }
.flow { display: flex; justify-content: space-between; padding: 16rpx 0; border-bottom: 1rpx solid #f5f5f5; }
.left { display: flex; flex-direction: column; gap: 4rpx; }
.scene { font-size: 26rpx; color: #333; }
.remark { font-size: 22rpx; color: #999; }
.right { display: flex; flex-direction: column; align-items: flex-end; gap: 4rpx; }
.delta { font-size: 28rpx; color: #389e0d; font-weight: 600; }
.delta.neg { color: #e64340; }
.after { font-size: 20rpx; color: #bbb; }
.empty { color: #999; font-size: 24rpx; text-align: center; padding: 40rpx 0; }
.login-tip { text-align: center; color: #666; padding: 100rpx 0; font-size: 28rpx; display: flex; flex-direction: column; gap: 20rpx; align-items: center; }
.login-btn { background: #ff6a00; color: #fff; font-size: 28rpx; border-radius: 40rpx; padding: 0 60rpx; }
.phone-btn { background: #fff; color: #ff6a00; font-size: 28rpx; border: 1rpx solid #ff6a00; border-radius: 40rpx; padding: 0 40rpx; }
.sub { font-size: 22rpx; color: #bbb; }
.off-tip { text-align: center; color: #999; padding: 60rpx 0; font-size: 28rpx; }
.phone-btn { background: #fff; color: #ff6a00; font-size: 28rpx; border: 1rpx solid #ff6a00; border-radius: 40rpx; padding: 0 40rpx; }
.agreement-link { font-size: 24rpx; color: #1890ff; text-decoration: underline; }
</style>

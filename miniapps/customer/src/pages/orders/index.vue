<template>
  <view class="page">
    <view class="filter">
      <view
        v-for="t in tabs" :key="t.value"
        class="tab" :class="{ active: status === t.value }"
        @click="switchTab(t.value)"
      >{{ t.label }}</view>
    </view>

    <view v-for="o in orders" :key="o.id" class="order">
      <view class="head">
        <text class="no">{{ o.order_no }}</text>
        <text class="status" :class="o.status">{{ statusText[o.status] || o.status }}</text>
      </view>
      <view class="items">
        <text v-for="(it, i) in o.items" :key="i" class="item">{{ it.name }} ×{{ it.quantity }}</text>
      </view>
      <view class="foot">
        <text class="type">{{ o.order_type === 'dine_in' ? '堂食' : '【打包】' }}</text>
        <text class="amount">¥{{ (o.total_amount / 100).toFixed(2) }}</text>
      </view>
      <view class="pay-line" v-if="o.balance_paid || o.wechat_paid">
        <text v-if="o.balance_paid">余额 ¥{{ (o.balance_paid / 100).toFixed(2) }}</text>
        <text v-if="o.balance_paid && o.wechat_paid"> + </text>
        <text v-if="o.wechat_paid">微信 ¥{{ (o.wechat_paid / 100).toFixed(2) }}</text>
      </view>
    </view>

    <view v-if="needLogin" class="empty">
      <text>登录会员后可查看订单</text>
      <button class="login-btn" @click="doLogin">微信快捷登录 / 注册</button>
    </view>
    <view v-else-if="!orders.length" class="empty">暂无订单</view>

    <!-- 游客查单：凭下单弹窗中的订单号 -->
    <view class="lookup" v-if="needLogin">
      <text class="lookup-title">游客查单（凭订单号）</text>
      <view class="lookup-row">
        <input class="lookup-input" v-model="lookupNo" placeholder="输入下单时的订单号" />
        <button class="lookup-btn" @click="doLookup">查询</button>
      </view>
      <view v-if="lookupResult" class="lookup-result">
        <text class="lr-no">{{ lookupResult.order_no }}</text>
        <text class="lr-status">{{ statusText[lookupResult.status] || lookupResult.status }}</text>
        <text class="lr-items">{{ lookupResult.items.map((it) => `${it.name}×${it.quantity}`).join('，') }}</text>
        <text class="lr-amount">合计 ¥{{ (lookupResult.total_amount / 100).toFixed(2) }}</text>
      </view>
    </view>
  </view>
</template>

<script setup>
import { onShow } from '@dcloudio/uni-app'
import { ref } from 'vue'
import request from '../../api/request'
import { ensureLogin } from '../../api/member'

const statusText = {
  pending_pay: '待支付', paid: '已支付', completed: '已完成', refunded: '已退款', closed: '已关闭',
}
const tabs = [
  { label: '全部', value: '' },
  { label: '待支付', value: 'pending_pay' },
  { label: '已支付', value: 'paid' },
  { label: '已完成', value: 'completed' },
]
const status = ref('')
const orders = ref([])

const needLogin = ref(false)

const doLogin = async () => {
  try {
    await ensureLogin()
    needLogin.value = false
    await load()
  } catch (e) { console.error('[login]', e) }
}

const load = async () => {
  const data = await request({ url: '/shop/orders', data: status.value ? { status: status.value } : {} })
  orders.value = data
}

const switchTab = async (v) => {
  status.value = v
  await load()
}

// 游客查单（凭订单号，无需登录）
const lookupNo = ref('')
const lookupResult = ref(null)
const doLookup = async () => {
  if (!lookupNo.value.trim()) return uni.showToast({ title: '请输入订单号', icon: 'none' })
  try {
    lookupResult.value = await request({ url: '/shop/orders/lookup', data: { order_no: lookupNo.value.trim() } })
  } catch (e) { /* 错误已 toast */ }
}

onShow(async () => {
  if (!uni.getStorageSync('cust_token')) {
    needLogin.value = true
    orders.value = []
    return
  }
  try {
    await load()
  } catch (e) {
    uni.removeStorageSync('cust_token')
    needLogin.value = true
    orders.value = []
    console.error('[orders]', e)
  }
})
</script>

<style>
.page { padding: 24rpx; }
.filter { display: flex; gap: 16rpx; margin-bottom: 20rpx; }
.tab { padding: 12rpx 28rpx; background: #fff; border-radius: 40rpx; font-size: 26rpx; color: #666; }
.tab.active { background: #ff6a00; color: #fff; font-weight: 600; }
.order { background: #fff; border-radius: 12rpx; padding: 24rpx; margin-bottom: 16rpx; }
.head { display: flex; justify-content: space-between; margin-bottom: 12rpx; }
.no { font-size: 24rpx; color: #999; }
.status { font-size: 26rpx; font-weight: 600; }
.status.pending_pay { color: #d48806; }
.status.paid { color: #1890ff; }
.status.completed { color: #389e0d; }
.status.refunded, .status.closed { color: #999; }
.items { display: flex; flex-direction: column; gap: 6rpx; padding-bottom: 12rpx; border-bottom: 1rpx solid #f5f5f5; }
.item { font-size: 28rpx; color: #333; }
.foot { display: flex; justify-content: space-between; margin-top: 12rpx; }
.type { font-size: 24rpx; color: #b25e00; }
.amount { font-size: 30rpx; color: #ff6a00; font-weight: 700; }
.pay-line { display: flex; justify-content: flex-end; gap: 4rpx; font-size: 22rpx; color: #999; margin-top: 6rpx; }
.empty { text-align: center; color: #999; padding: 120rpx 0; font-size: 28rpx; }
.login-btn { margin-top: 16rpx; background: #ff6a00; color: #fff; font-size: 26rpx; border-radius: 40rpx; padding: 0 60rpx; }
.lookup { background: #fff; border-radius: 12rpx; padding: 24rpx; margin-top: 24rpx; }
.lookup-title { font-size: 26rpx; font-weight: 600; display: block; margin-bottom: 16rpx; }
.lookup-row { display: flex; gap: 12rpx; }
.lookup-input { flex: 1; border: 1rpx solid #e5e5e5; border-radius: 8rpx; padding: 14rpx; font-size: 26rpx; }
.lookup-btn { background: #ff6a00; color: #fff; font-size: 24rpx; padding: 0 28rpx; margin: 0; }
.lookup-result { margin-top: 16rpx; border-top: 1rpx solid #f0f0f0; padding-top: 16rpx; display: flex; flex-direction: column; gap: 8rpx; font-size: 26rpx; }
.lr-no { color: #999; font-size: 22rpx; }
.lr-status { color: #389e0d; font-weight: 600; }
.lr-items { color: #333; }
.lr-amount { color: #ff6a00; font-weight: 700; }
</style>

<template>
  <view class="page">
    <view class="card" v-if="me.balance !== undefined">
      <text class="label">当前余额</text>
      <text class="balance">¥{{ ((me.balance || 0) / 100).toFixed(2) }}</text>
      <text class="sub" v-if="me.balance">本金 ¥{{ ((me.balance_principal || 0) / 100).toFixed(2) }} · 赠送 ¥{{ ((me.balance_bonus || 0) / 100).toFixed(2) }}</text>
    </view>

    <view class="packages">
      <view v-for="p in packages" :key="p.id" class="pkg" @click="doRecharge(p)">
        <text class="pkg-name">{{ p.name }}</text>
        <text class="pkg-price">¥{{ (p.price / 100).toFixed(2) }}</text>
        <text class="pkg-bonus" v-if="p.bonus">送 ¥{{ (p.bonus / 100).toFixed(2) }}</text>
      </view>
      <view v-if="!packages.length" class="empty">商家暂未配置储值套餐</view>
    </view>
    <text class="tip">储值为商家单用途预付卡行为，余额限本店消费使用</text>
  </view>
</template>

<script setup>
import { onShow } from '@dcloudio/uni-app'
import { ref } from 'vue'
import request from '../../api/request'
import { ensureLogin } from '../../api/member'

const me = ref({})
const packages = ref([])

onShow(async () => {
  try {
    await ensureLogin()
    me.value = await request({ url: '/shop/member/me' })
    packages.value = await request({ url: '/shop/recharge/packages' })
  } catch (e) { console.error('[recharge]', e) }
})

const doRecharge = async (p) => {
  try {
    const order = await request({ url: '/shop/recharge/orders', method: 'POST', data: { package_id: p.id } })
    // DEBUG：模拟微信支付回调完成入账；生产由微信支付回调触发
    await request({ url: `/debug/recharge/${order.recharge_id}/mock-paid`, method: 'POST' })
    uni.showToast({ title: '储值成功', icon: 'success' })
    me.value = await request({ url: '/shop/member/me' })
  } catch (e) { console.error('[recharge pay]', e) }
}
</script>

<style>
.page { padding: 24rpx; display: flex; flex-direction: column; gap: 24rpx; }
.card { background: linear-gradient(135deg, #ff9500, #ff6a00); border-radius: 16rpx; padding: 40rpx 32rpx; color: #fff; display: flex; flex-direction: column; gap: 8rpx; }
.label { font-size: 24rpx; opacity: 0.9; }
.balance { font-size: 56rpx; font-weight: 700; }
.sub { font-size: 22rpx; opacity: 0.85; }
.packages { display: flex; flex-wrap: wrap; gap: 16rpx; }
.pkg { width: 300rpx; background: #fff; border: 2rpx solid #ffd8b0; border-radius: 12rpx; padding: 28rpx 24rpx; display: flex; flex-direction: column; gap: 8rpx; }
.pkg-name { font-size: 28rpx; font-weight: 600; }
.pkg-price { font-size: 36rpx; color: #ff6a00; font-weight: 700; }
.pkg-bonus { font-size: 24rpx; color: #e64340; }
.empty { color: #999; font-size: 26rpx; text-align: center; padding: 40rpx 0; width: 100%; }
.tip { font-size: 22rpx; color: #bbb; text-align: center; }
</style>

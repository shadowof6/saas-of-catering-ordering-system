<template>
  <view class="page">
    <view class="tabs">
      <view class="tab" :class="{ active: period === 'week' }" @click="switchPeriod('week')">周榜</view>
      <view class="tab" :class="{ active: period === 'month' }" @click="switchPeriod('month')">月榜</view>
      <view class="tab" :class="{ active: period === 'quarter' }" @click="switchPeriod('quarter')">季度榜</view>
    </view>

    <view class="tip">榜单仅展示积分数据，奖励由商家线下兑现</view>

    <view v-if="!enabled" class="empty">商家未开启该榜单</view>
    <view v-else class="list">
      <view v-for="item in items" :key="item.member_id" class="row">
        <text class="rank" :class="'top' + item.rank">{{ item.rank <= 3 ? ['🥇', '🥈', '🥉'][item.rank - 1] : item.rank }}</text>
        <text class="nick">{{ item.nickname }}</text>
        <text class="score">{{ item.gained }} 分</text>
      </view>
      <view v-if="!items.length" class="empty">本周期暂无积分记录</view>
    </view>
  </view>
</template>

<script setup>
import { onLoad, onShow } from '@dcloudio/uni-app'
import { ref } from 'vue'
import request from '../../api/request'
import { ensureLogin } from '../../api/member'
import { isActivityOn } from '../../api/shop'

const period = ref('week')
const enabled = ref(true)
const items = ref([])

const load = async () => {
  const data = await request({ url: '/shop/leaderboard', data: { period: period.value } })
  enabled.value = data.enabled
  items.value = data.items
}

const switchPeriod = async (p) => {
  period.value = p
  await load()
}

onShow(async () => {
  try {
    if (!isActivityOn()) {
      enabled.value = false
      items.value = []
      return
    }
    await ensureLogin()
    await load()
  } catch (e) {
    console.error('[leaderboard]', e)
  }
})
</script>

<style>
.page { padding: 24rpx; }
.tabs { display: flex; background: #fff; border-radius: 12rpx; padding: 8rpx; }
.tab { flex: 1; text-align: center; padding: 16rpx 0; font-size: 28rpx; color: #666; border-radius: 8rpx; }
.tab.active { background: #ff6a00; color: #fff; font-weight: 600; }
.tip { text-align: center; color: #bbb; font-size: 22rpx; margin: 16rpx 0; }
.list { background: #fff; border-radius: 12rpx; padding: 8rpx 24rpx; }
.row { display: flex; align-items: center; gap: 20rpx; padding: 24rpx 0; border-bottom: 1rpx solid #f5f5f5; }
.rank { width: 60rpx; text-align: center; font-size: 28rpx; color: #666; }
.nick { flex: 1; font-size: 28rpx; color: #333; }
.score { color: #ff6a00; font-weight: 600; font-size: 28rpx; }
.empty { text-align: center; color: #999; padding: 80rpx 0; font-size: 26rpx; }
</style>

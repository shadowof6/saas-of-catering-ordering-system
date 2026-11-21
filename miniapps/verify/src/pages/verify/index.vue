<template>
  <view class="page">
    <!-- T5-02 核销券类型选择（前置操作）：未选定不可核销 -->
    <view class="session-bar">
      <view class="session-left">
        <text class="label">当前核销类型：</text>
        <picker :range="couponTypes" range-key="type_name" @change="onTypeChange">
          <view class="picker">{{ selectedType ? selectedType.type_name : '请选择本次券类型 ▾' }}</view>
        </picker>
      </view>
    </view>

    <view class="actions" :class="{ disabled: !selectedType }">
      <button class="btn" :disabled="!selectedType" @click="scanVerify">扫码核销</button>
      <button class="btn plain" :disabled="!selectedType" @click="manualInput">输入券号核销</button>
    </view>
    <view class="tip" v-if="!selectedType">请先选择本次活动对应的活动券类型</view>

    <!-- 核销结果 / 积分发放 -->
    <view class="result" v-if="lastCoupon">
      <text class="ok">✓ 核销成功：{{ lastCoupon.coupon_no }}</text>
      <text class="wait" v-if="!lastCoupon.points_granted">待商家发放积分</text>
      <view class="grant" v-if="!lastCoupon.points_granted">
        <input class="input" type="number" v-model="grantPoints" placeholder="积分数量" />
        <input class="input" v-model="grantRemark" placeholder="备注（选填）" />
        <button class="btn small" @click="doGrantPoints">发放积分</button>
        <text class="later" @click="onLaterGrant">稍后补发</text>
      </view>
      <text class="ok" v-else>已发积分：{{ lastCoupon.points_amount }}</text>
    </view>

    <!-- 查顾客券：按手机号 -->
    <view class="section">
      <view class="section-head">
        <text class="section-title">查顾客券（手机号）</text>
      </view>
      <view class="search-row">
        <input class="input" type="number" v-model="searchPhone" placeholder="顾客手机号" />
        <button class="btn small" @click="searchCoupons">查询</button>
      </view>
      <view v-if="searchMember" class="member-line">
        {{ searchMember.nickname }}（积分 {{ searchMember.points }}）
      </view>
      <view v-for="c in foundCoupons" :key="c.id" class="coupon-row">
        <view class="coupon-info">
          <text class="coupon-name">{{ c.coupon_type }}</text>
          <text class="coupon-no">{{ c.coupon_no }}</text>
        </view>
        <button class="btn tiny" @click="redeemFound(c)">核销</button>
      </view>
      <view v-if="searched && !foundCoupons.length" class="empty">
        {{ searchMember ? '该顾客没有未使用的活动券' : '未找到该手机号的会员' }}
      </view>
      <view class="hint" v-if="foundCoupons.length">点击券或「核销」按钮进行核销（需与当前核销类型一致）</view>
    </view>

    <!-- T5-03 分组签到查看 -->
    <view class="section">
      <view class="section-head">
        <text class="section-title">分组签到</text>
        <picker :range="groups" range-key="name" @change="onGroupChange">
          <view class="picker">{{ filterGroupName || '全部分组 ▾' }}</view>
        </picker>
      </view>
      <view v-for="(c, i) in checkins" :key="i" class="checkin-item">
        <text>{{ c.member }}</text>
        <text class="group">{{ c.group_name }}</text>
        <text class="time">{{ c.check_in_time.slice(11, 19) }}</text>
      </view>
      <view v-if="!checkins.length" class="empty">暂无签到记录</view>
    </view>

    <!-- T5-06 核销记录 -->
    <view class="section">
      <text class="section-title">核销记录（最近）</text>
      <view v-for="(r, i) in records" :key="i" class="record-item">
        <text>{{ r.coupon_no }}</text>
        <text class="group">{{ r.coupon_type }}</text>
        <text :class="r.points_granted ? 'granted' : 'wait'">
          {{ r.points_granted ? `已发 ${r.points_amount}` : '待发积分' }}
        </text>
      </view>
      <view v-if="!records.length" class="empty">暂无核销记录</view>
    </view>
  </view>
</template>

<script setup>
import { onShow } from '@dcloudio/uni-app'
import { computed, ref } from 'vue'
import request from '../../api/request'

const couponTypes = ref([])
const selectedType = ref(null)
const lastCoupon = ref(null)
const grantPoints = ref('')
const grantRemark = ref('')
const groups = ref([])
const filterGroupId = ref(0)
const checkins = ref([])
const records = ref([])

const filterGroupName = computed(() => {
  const g = groups.value.find((x) => x.id === filterGroupId.value)
  return g ? g.name : ''
})

const loadTypes = async () => {
  const data = await request({ url: '/verify/coupon-types' })
  couponTypes.value = data.types
  if (data.current_type_id) {
    selectedType.value = data.types.find((t) => t.id === data.current_type_id) || null
  }
}

const onTypeChange = async (e) => {
  const t = couponTypes.value[Number(e.detail.value)]
  const data = await request({ url: '/verify/session', method: 'POST', data: { coupon_type_id: t.id } })
  selectedType.value = t
  uni.showToast({ title: `已选定：${data.type_name}`, icon: 'none' })
}

const scanVerify = () => {
  uni.scanCode({
    success: (res) => doRedeem(res.result),
  })
}

const manualInput = () => {
  uni.showModal({
    title: '输入券号',
    editable: true,
    placeholderText: '12 位券号',
    success: (res) => { if (res.confirm && res.content) doRedeem(res.content) },
  })
}

const doRedeem = async (couponNo) => {
  try {
    const data = await request({
      url: '/verify/redeem', method: 'POST',
      data: { coupon_no: String(couponNo).trim() },
    })
    lastCoupon.value = data
    grantPoints.value = ''
    grantRemark.value = ''
    uni.showToast({ title: '核销成功', icon: 'success' })
    loadRecords()
  } catch (e) { /* 拦截原因已由 request 统一 toast（如券类型不一致禁止核销） */ }
}

const doGrantPoints = async () => {
  const points = Number(grantPoints.value)
  if (!points || points <= 0) return uni.showToast({ title: '请输入积分数量', icon: 'none' })
  try {
    await request({
      url: '/verify/grant-points', method: 'POST',
      data: { coupon_id: lastCoupon.value.coupon_id, points, remark: grantRemark.value },
    })
    lastCoupon.value = { ...lastCoupon.value, points_granted: true, points_amount: points }
    uni.showToast({ title: '积分已发放', icon: 'success' })
    loadRecords()
  } catch (e) { /* 已由统一 toast 提示 */ }
}

const onGroupChange = (e) => {
  filterGroupId.value = groups.value[Number(e.detail.value)]?.id || 0
  loadCheckins()
}

const loadCheckins = async () => {
  const data = await request({ url: '/verify/checkins', data: filterGroupId.value ? { group_id: filterGroupId.value } : {} })
  groups.value = data.groups
  checkins.value = data.items
}

const onLaterGrant = () => { lastCoupon.value = null }

const loadRecords = async () => {
  records.value = (await request({ url: '/verify/records' })).slice(0, 10)
}

// ---- 查顾客券（按手机号） ----
const searchPhone = ref('')
const searchMember = ref(null)
const foundCoupons = ref([])
const searched = ref(false)

const searchCoupons = async () => {
  if (!searchPhone.value.trim()) return uni.showToast({ title: '请输入手机号', icon: 'none' })
  const data = await request({ url: '/verify/search-coupons', data: { phone: searchPhone.value.trim() } })
  searchMember.value = data.member
  foundCoupons.value = data.coupons
  searched.value = true
}

const redeemFound = async (c) => {
  // 不做前端预判：统一交给后端三层校验，券类型不符时弹标准文案
  // 「活动券类型与本次活动核销类型不一致，禁止核销」
  doRedeem(c.coupon_no)
}

onShow(() => {
  // 登录门卫：无 token 直接回登录页
  if (!uni.getStorageSync('verify_token')) {
    uni.reLaunch({ url: '/pages/login/index' })
    return
  }
  loadTypes()
  loadCheckins()
  loadRecords()
})
</script>

<style>
.page { padding: 24rpx; display: flex; flex-direction: column; gap: 24rpx; padding-bottom: 60rpx; }
.session-bar { background: #fff7ef; border: 1rpx solid #ffcf9e; border-radius: 12rpx; padding: 24rpx; font-size: 28rpx; color: #b25e00; display: flex; }
.session-left { display: flex; align-items: center; gap: 8rpx; flex: 1; }
.label { font-weight: 600; }
.picker { color: #ff6a00; font-weight: 600; }
.actions { display: flex; gap: 16rpx; }
.actions.disabled { opacity: 0.5; }
.btn { flex: 1; background: #ff6a00; color: #fff; font-size: 28rpx; }
.btn.small { padding: 12rpx 0; font-size: 26rpx; }
.btn.plain { background: #fff; color: #ff6a00; border: 1rpx solid #ff6a00; }
.tip { font-size: 24rpx; color: #e64340; text-align: center; }
.result { background: #f0fff4; border: 1rpx solid #b7eb8f; border-radius: 12rpx; padding: 24rpx; display: flex; flex-direction: column; gap: 16rpx; }
.ok { color: #389e0d; font-size: 28rpx; font-weight: 600; }
.wait { color: #d48806; font-size: 26rpx; }
.grant { display: flex; flex-direction: column; gap: 12rpx; }
.input { border: 1rpx solid #e5e5e5; border-radius: 8rpx; padding: 16rpx; font-size: 28rpx; }
.later { text-align: center; color: #999; font-size: 24rpx; }
.section { background: #fff; border-radius: 12rpx; padding: 24rpx; }
.section-head { display: flex; justify-content: space-between; margin-bottom: 12rpx; }
.section-title { font-size: 28rpx; font-weight: 600; margin-bottom: 12rpx; }
.checkin-item, .record-item { display: flex; justify-content: space-between; font-size: 26rpx; padding: 12rpx 0; border-bottom: 1rpx solid #f5f5f5; }
.group { color: #1890ff; }
.time { color: #999; }
.granted { color: #389e0d; }
.empty { color: #999; font-size: 24rpx; text-align: center; padding: 16rpx 0; }
.search-row { display: flex; gap: 12rpx; margin-bottom: 12rpx; }
.search-row .input { flex: 1; border: 1rpx solid #e5e5e5; border-radius: 8rpx; padding: 14rpx; font-size: 26rpx; }
.btn.tiny { padding: 0 24rpx; font-size: 24rpx; line-height: 56rpx; }
.btn.tiny[disabled] { background: #ddd; color: #999; }
.member-line { font-size: 26rpx; color: #1890ff; margin-bottom: 8rpx; }
.coupon-row { display: flex; justify-content: space-between; align-items: center; padding: 14rpx 0; border-bottom: 1rpx solid #f5f5f5; }
.coupon-info { display: flex; flex-direction: column; gap: 4rpx; }
.coupon-name { font-size: 28rpx; font-weight: 600; }
.coupon-no { font-size: 22rpx; color: #999; }
.hint { font-size: 22rpx; color: #bbb; margin-top: 8rpx; }
</style>

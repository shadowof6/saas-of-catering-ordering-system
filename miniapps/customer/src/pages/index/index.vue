<template>
  <view class="page">
    <!-- 堂食坐席信息条（扫码进入时显示） -->
    <view class="seat-bar" v-if="seatName">
      <text>📍 {{ seatName }}</text>
      <text class="link" @click="leaveSeat">切换打包</text>
    </view>

    <!-- 功能入口（T4-07/T4-09：活动券/积分随门店活动开关隐藏） -->
    <view class="entry-nav">
      <block v-if="activityOn">
        <view class="entry" @click="activityCheckIn"><text class="ico">📍</text><text>活动区签到</text></view>
        <view class="entry" @click="goMember('/pages/coupons/index')"><text class="ico">🎟️</text><text>活动券</text></view>
        <view class="entry" @click="goMember('/pages/points/index')"><text class="ico">⭐</text><text>我的积分</text></view>
        <view class="entry" @click="goMember('/pages/leaderboard/index')"><text class="ico">🏆</text><text>积分榜单</text></view>
      </block>
      <view class="entry" @click="goMember('/pages/orders/index')"><text class="ico">📋</text><text>我的订单</text></view>
      <view class="entry" @click="goMember('/pages/recharge/index')"><text class="ico">💰</text><text>储值</text></view>
    </view>

    <view class="main">
      <!-- 左侧分类 -->
      <scroll-view class="cats" scroll-y>
        <view
          v-for="c in categories" :key="c.id"
          class="cat" :class="{ active: c.id === currentCat }"
          @click="currentCat = c.id"
        >{{ c.name }}</view>
      </scroll-view>

      <!-- 右侧商品 -->
      <scroll-view class="goods" scroll-y>
        <view v-for="p in filteredProducts" :key="p.id" class="goods-item">
          <image v-if="p.image" :src="STATIC_HOST + p.image" class="goods-img" mode="aspectFill" />
          <view class="info">
            <text class="name">
              {{ p.name }}
              <text class="new-tag" v-if="p.new_user_price">新人价</text>
            </text>
            <text class="price">
              <block v-if="p.new_user_price">¥{{ (p.new_user_price / 100).toFixed(2) }} <text class="orig">¥{{ (p.price / 100).toFixed(2) }}</text></block>
              <block v-else>¥{{ (p.price / 100).toFixed(2) }}</block>
            </text>
          </view>
          <view class="stepper">
            <text v-if="cart[p.id]" class="step-btn" @click="dec(p)">－</text>
            <text v-if="cart[p.id]" class="num">{{ cart[p.id] }}</text>
            <text class="step-btn plus" @click="inc(p)">＋</text>
          </view>
        </view>
        <view v-if="!filteredProducts.length" class="empty">该分类暂无在售商品</view>
      </scroll-view>
    </view>

    <!-- 底部购物车栏 -->
    <view class="cart-bar">
      <view class="cart-info" @click="showCart = !showCart">
        <text class="badge" v-if="totalCount">{{ totalCount }}</text>
        <text class="icon">🛒</text>
        <text class="total">¥{{ (totalAmount / 100).toFixed(2) }}</text>
      </view>
      <button class="submit" :disabled="!totalCount" @click="openConfirm">选好了</button>
    </view>

    <!-- 购物车弹出 -->
    <view class="cart-panel" v-if="showCart">
      <view class="cart-head"><text>购物车</text><text class="clear" @click="clearCart">清空</text></view>
      <view v-for="(qty, pid) in cart" :key="pid" class="cart-item">
        <text>{{ productMap[pid].name }}</text>
        <view class="stepper">
          <text class="step-btn" @click="dec(productMap[pid])">－</text>
          <text class="num">{{ qty }}</text>
          <text class="step-btn plus" @click="inc(productMap[pid])">＋</text>
        </view>
      </view>
    </view>

    <!-- 订单确认（T2-05：堂食/打包必选，不选无法提交） -->
    <view class="mask" v-if="showConfirm" @click="showConfirm = false" />
    <view class="confirm" v-if="showConfirm">
      <text class="confirm-title">确认订单</text>
      <view class="confirm-line">
        <text>订单类型（必选）</text>
        <view class="type-cards">
          <view class="type-card" :class="{ selected: orderType === 'dine_in' }" @click="orderType = 'dine_in'">
            <text class="type-icon">🍽️</text>
            <text>堂食</text>
            <text class="check" v-if="orderType === 'dine_in'">✓</text>
          </view>
          <view class="type-card" :class="{ selected: orderType === 'takeaway' }" @click="orderType = 'takeaway'">
            <text class="type-icon">🥡</text>
            <text>打包</text>
            <text class="check" v-if="orderType === 'takeaway'">✓</text>
          </view>
        </view>
      </view>
      <view class="confirm-line summary">
        <text>{{ cartSummary }}</text>
        <text>合计 ¥{{ (totalAmount / 100).toFixed(2) }}</text>
      </view>
      <button class="submit-btn" :disabled="!orderType" @click="submitOrder">
        {{ orderType ? '提交订单' : '请先选择堂食/打包' }}
      </button>
    </view>
  </view>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import request from '../../api/request'
import { fetchActivitySwitch } from '../../api/shop'
import { ensureLogin } from '../../api/member'
import { TENANT_ID, STATIC_HOST } from '../../config'

// 租户标识：方案B 一商一小程序，部署时写入（生产从配置/扫码参数获取）

const categories = ref([])
const products = ref([])
const currentCat = ref(0)
const cart = reactive({})
const showCart = ref(false)
const showConfirm = ref(false)
const orderType = ref('')
const seatName = ref('')
const seatToken = ref('')
const activityOn = ref(true)

const productMap = computed(() => Object.fromEntries(products.value.map((p) => [p.id, p])))
const filteredProducts = computed(() =>
  products.value.filter((p) => !currentCat.value || p.category_id === currentCat.value)
)
const totalCount = computed(() => Object.values(cart).reduce((s, n) => s + n, 0))
// 成交价：后端对有资格会员下发 new_user_price（未下发则为原价），购物车与列表保持一致
const priceOf = (p) => (p ? (p.new_user_price || p.price) : 0)
const totalAmount = computed(() =>
  Object.entries(cart).reduce((s, [pid, n]) => s + priceOf(productMap.value[pid]) * n, 0)
)
const cartSummary = computed(() =>
  Object.entries(cart).map(([pid, n]) => `${productMap.value[pid]?.name}x${n}`).join('，')
)

const inc = (p) => { cart[p.id] = (cart[p.id] || 0) + 1 }
const dec = (p) => {
  if (--cart[p.id] <= 0) delete cart[p.id]
  if (!totalCount.value) showCart.value = false
}
const clearCart = () => { Object.keys(cart).forEach((k) => delete cart[k]); showCart.value = false }
const leaveSeat = () => { seatName.value = ''; seatToken.value = ''; orderType.value = 'takeaway' }

// 直接进入功能页；页面内自行处理登录态（游客模式不自动创建会员）
const goMember = (url) => uni.navigateTo({ url })

// 活动区签到：粘贴坐席码（管理后台坐席管理里二维码链接 ?c= 后的字符串）
const activityCheckIn = () => {
  uni.showModal({
    title: '活动区签到',
    editable: true,
    placeholderText: '输入/粘贴坐席码',
    success: async (res) => {
      if (!res.confirm || !res.content) return
      try {
        await ensureLogin()
        const d = await request({
          url: '/shop/check-in', method: 'POST',
          data: { seat_token: res.content.trim() },
        })
        uni.showToast({ title: d.message, icon: 'none', duration: 3000 })
      } catch (e) { /* 错误已 toast */ }
    },
  })
}



const openConfirm = () => {
  // 堂食扫码进入默认堂食；否则需手动选择
  orderType.value = seatName.value ? 'dine_in' : ''
  showConfirm.value = true
}

const submitOrder = async () => {
  // 双重校验：未选择订单类型无法提交（需求 §4.2.3）
  if (!orderType.value) return uni.showToast({ title: '请先选择堂食/打包', icon: 'none' })
  try {
    const order = await request({
      url: '/shop/orders',
      method: 'POST',
      header: { 'X-Tenant-Id': String(TENANT_ID) },
      data: {
        order_type: orderType.value,
        seat_token: orderType.value === 'dine_in' ? seatToken.value : undefined,
        items: Object.entries(cart).map(([pid, quantity]) => ({ product_id: Number(pid), quantity })),
      },
    })
    showConfirm.value = false
    clearCart()
    // 支付：阶段三接入微信登录后自动拉起；当前展示订单状态（待支付/已支付）
    const paid = await request({
      url: `/shop/orders/${order.id}/pay`,
      method: 'POST',
      header: { 'X-Tenant-Id': String(TENANT_ID) },
    })
    const statusText = paid.status === 'paid' ? '已支付 ✓' : '待支付（微信支付通道联调后可完成支付）'
    uni.showModal({
      title: '下单成功',
      content: `订单号：${order.order_no}\n状态：${statusText}`,
      confirmText: '知道了',
      showCancel: false,
    })
  } catch (e) {
    console.error('[order] 提交失败', e)
  }
}

onLoad(async (query) => {
  // 游客模式：不自动创建会员（游客按原价下单，微信支付）。
  // 进入会员功能页（活动券/积分/订单/储值）时才按需创建/登录（见 goMember）。
  // T4-09：读取门店活动开关（关闭=纯点餐模式，隐藏活动入口）
  activityOn.value = await fetchActivitySwitch()
  // 扫码进入：堂食码直达点餐（T2-04）；活动区码优先签到（T4-02/阶段四开关分流）
  if (query && query.c) {
    try {
      const seat = await request({ url: '/shop/seat', data: { c: query.c }, header: { 'X-Tenant-Id': String(TENANT_ID) } })
      seatName.value = seat.name
      seatToken.value = query.c
      if (seat.is_activity && activityOn.value) {
        // 活动区坐席：开关开启时优先签到（需会员登录），签到绑定坐席分组；
        // 开关关闭时跳过签到，直接进入点餐（T4-09 需求原文）
        try {
          await ensureLogin()
          const result = await request({
            url: '/shop/check-in', method: 'POST',
            data: { seat_token: query.c },
          })
          uni.showToast({ title: result.message || '签到成功', icon: 'none', duration: 3000 })
        } catch (e) {
          console.error('[check-in] 签到失败', e)
          uni.showToast({ title: '签到未完成（不影响点餐）', icon: 'none', duration: 2500 })
        }
      }
    } catch (e) { /* 坐席码无效按普通进入处理 */ }
  }
  const [cats, goods] = await Promise.all([
    request({ url: '/shop/categories', header: { 'X-Tenant-Id': String(TENANT_ID) } }),
    request({ url: '/shop/products', header: { 'X-Tenant-Id': String(TENANT_ID) } }),
  ])
  categories.value = cats
  products.value = goods
  if (cats.length) currentCat.value = cats[0].id
})
</script>

<style>
.page { display: flex; flex-direction: column; height: 100vh; background: #f6f6f6; }
.seat-bar { background: #fff7ef; color: #b25e00; padding: 16rpx 24rpx; font-size: 26rpx; display: flex; justify-content: space-between; }
.seat-bar .link { color: #ff6a00; }
.entry-nav { display: flex; background: #fff; border-radius: 12rpx; padding: 20rpx 0; margin: 16rpx 0; }
.entry { flex: 1; display: flex; flex-direction: column; align-items: center; gap: 6rpx; font-size: 24rpx; color: #444; }
.entry .ico { font-size: 40rpx; }
.main { flex: 1; display: flex; overflow: hidden; }
.cats { width: 180rpx; background: #fff; }
.cat { padding: 28rpx 16rpx; font-size: 26rpx; color: #666; border-left: 6rpx solid transparent; }
.cat.active { color: #ff6a00; border-left-color: #ff6a00; background: #fff7ef; }
.goods { flex: 1; padding: 16rpx; box-sizing: border-box; }
.goods-item { background: #fff; border-radius: 12rpx; padding: 24rpx; margin-bottom: 16rpx; display: flex; justify-content: space-between; align-items: center; }
.goods-item .name { display: block; font-size: 28rpx; color: #333; }
.goods-item { display: flex; gap: 16rpx; }
.goods-img { width: 100rpx; height: 100rpx; border-radius: 8rpx; flex-shrink: 0; }
.goods-item .info { flex: 1; }
.goods-item .price { display: block; color: #ff6a00; font-size: 30rpx; font-weight: 600; margin-top: 8rpx; }
.new-tag { display: inline-block; background: #ff6a00; color: #fff; font-size: 18rpx; padding: 2rpx 8rpx; border-radius: 6rpx; margin-left: 8rpx; vertical-align: middle; font-weight: 400; }
.orig { color: #bbb; font-size: 22rpx; text-decoration: line-through; font-weight: 400; }
.stepper { display: flex; align-items: center; gap: 16rpx; }
.step-btn { width: 48rpx; height: 48rpx; line-height: 44rpx; text-align: center; border: 1rpx solid #ff6a00; color: #ff6a00; border-radius: 50%; font-size: 30rpx; }
.step-btn.plus { background: #ff6a00; color: #fff; }
.num { font-size: 28rpx; min-width: 40rpx; text-align: center; }
.empty { text-align: center; color: #999; padding: 80rpx 0; font-size: 26rpx; }
.cart-bar { background: #001529; display: flex; align-items: center; padding: 16rpx 24rpx; gap: 24rpx; }
.cart-info { flex: 1; display: flex; align-items: center; gap: 16rpx; color: #fff; position: relative; }
.cart-info .icon { font-size: 44rpx; }
.cart-info .total { font-size: 34rpx; font-weight: 600; }
.badge { position: absolute; top: -8rpx; left: 48rpx; background: #ff6a00; color: #fff; border-radius: 20rpx; font-size: 20rpx; padding: 2rpx 12rpx; }
.submit { background: #ff6a00; color: #fff; font-size: 30rpx; padding: 0 48rpx; border-radius: 40rpx; margin: 0; }
.submit[disabled] { background: #555; color: #999; }
.cart-panel { position: fixed; left: 0; right: 0; bottom: 110rpx; background: #fff; border-radius: 16rpx 16rpx 0 0; padding: 24rpx; max-height: 50vh; overflow-y: auto; }
.cart-head { display: flex; justify-content: space-between; font-size: 28rpx; font-weight: 600; margin-bottom: 16rpx; }
.cart-head .clear { color: #999; font-weight: 400; }
.cart-item { display: flex; justify-content: space-between; align-items: center; padding: 16rpx 0; font-size: 28rpx; border-bottom: 1rpx solid #f0f0f0; }
.mask { position: fixed; inset: 0; background: rgba(0,0,0,0.4); z-index: 10; }
.confirm { position: fixed; left: 0; right: 0; bottom: 0; background: #fff; border-radius: 16rpx 16rpx 0 0; padding: 32rpx; z-index: 11; }
.confirm-title { font-size: 32rpx; font-weight: 600; display: block; margin-bottom: 24rpx; }
.confirm-line { display: flex; justify-content: space-between; align-items: center; padding: 20rpx 0; font-size: 28rpx; }
.type-cards { display: flex; gap: 20rpx; flex: 1; justify-content: flex-end; }
.type-card {
  position: relative; width: 160rpx; padding: 20rpx 0; text-align: center;
  border: 2rpx solid #e5e5e5; border-radius: 12rpx; font-size: 28rpx; color: #666;
  display: flex; flex-direction: column; align-items: center; gap: 4rpx;
}
.type-card .type-icon { font-size: 40rpx; }
.type-card.selected { border-color: #ff6a00; background: #fff7ef; color: #ff6a00; font-weight: 600; }
.type-card .check {
  position: absolute; top: -12rpx; right: -12rpx; width: 36rpx; height: 36rpx; line-height: 36rpx;
  background: #ff6a00; color: #fff; border-radius: 50%; font-size: 22rpx;
}
.summary { color: #666; }
.submit-btn { background: #ff6a00; color: #fff; font-size: 30rpx; border-radius: 40rpx; margin-top: 24rpx; }
.submit-btn[disabled] { background: #ddd; color: #999; }
</style>

<template>
  <view class="page">
    <view v-if="!activityOn" class="off-tip">门店活动未开启</view>
    <block v-else>
      <!-- 未登录：提示登录（游客不自动创建会员） -->
      <view v-if="needLogin" class="login-tip">
        <text>登录会员后可查看活动券</text>
        <button class="login-btn" @click="doLogin">微信快捷登录 / 注册</button>
        <text class="sub">游客模式仅可点餐（原价），不创建会员</text>
      </view>
      <block v-else>
        <view v-for="(c, i) in coupons" :key="i" class="coupon" :class="c.status">
          <view class="left">
            <text class="name">{{ c.template_name }}</text>
            <text class="expire" v-if="c.expire_time">有效期至 {{ c.expire_time.slice(0, 10) }}</text>
            <text class="bigno" v-if="c.status === 'unused'">{{ c.coupon_no }}</text>
            <text class="no" v-else>{{ c.coupon_no }}</text>
          </view>
          <view class="right">
            <text class="status">{{ c.waiting_points ? '待商家发放积分' : c.status_text }}</text>
            <button v-if="c.status === 'unused'" class="show-btn" @click="showCode(c)">出示券码</button>
          </view>
        </view>
        <view v-if="!coupons.length" class="empty">
          <text>暂无活动券</text>
          <text class="sub">消费完成可获赠活动券（商家配置）</text>
        </view>
      </block>
    </block>

    <view class="mask" v-if="codeCoupon" @click="codeCoupon = null" />
    <view class="code-panel" v-if="codeCoupon">
      <text class="code-title">出示此码给店员核销</text>
      <canvas canvas-id="couponQr" id="couponQr" class="qr" />
      <text class="code-no">{{ codeCoupon.coupon_no }}</text>
      <text class="code-hint">店员扫码后即可核销（券号也可手动输入）</text>
      <button class="close-btn" @click="codeCoupon = null">关闭</button>
    </view>
  </view>
</template>

<script setup>
import { onShow } from '@dcloudio/uni-app'
import { nextTick, ref } from 'vue'
import QRCode from 'uqrcodejs'
import request from '../../api/request'
import { ensureLogin } from '../../api/member'
import { fetchActivitySwitch } from '../../api/shop'

const coupons = ref([])
const needLogin = ref(false)
const codeCoupon = ref(null)
const activityOn = ref(true)

onShow(async () => {
  try {
    activityOn.value = await fetchActivitySwitch()  // 实时拉取开关
    if (!activityOn.value) return  // 开关关闭：显示「门店活动未开启」（需求 T4-09）
    if (!uni.getStorageSync('token')) {
      needLogin.value = true
      return
    }
    needLogin.value = false
    coupons.value = await request({ url: '/shop/coupons' })
  } catch (e) {
    // token 失效（如后端数据重置后）→ 自动转入登录态，避免静默空白
    if (uni.getStorageSync('token') === '' || !uni.getStorageSync('token')) {
      needLogin.value = true
    }
    console.error('[coupons]', e)
  }
})

const doLogin = async () => {
  try {
    await ensureLogin()
    needLogin.value = false
    coupons.value = await request({ url: '/shop/coupons' })
  } catch (e) {
    console.error('[login]', e)
  }
}

const showCode = async (c) => {
  codeCoupon.value = c
  await nextTick()
  try {
    new QRCode({
      canvas: uni.createCanvasContext('couponQr'),
      canvasId: 'couponQr',
      text: c.coupon_no,
      width: 360,
      height: 360,
    })
  } catch (e) {
    console.error('[qr] 生成失败', e)
  }
}
</script>

<style>
.page { padding: 24rpx; }
.coupon { display: flex; justify-content: space-between; align-items: center; background: #fff; border-radius: 12rpx; padding: 28rpx 24rpx; margin-bottom: 16rpx; border-left: 8rpx solid #ff6a00; }
.coupon.used { opacity: 0.55; border-left-color: #999; }
.coupon.expired, .coupon.voided { opacity: 0.4; border-left-color: #bbb; }
.name { display: block; font-size: 30rpx; font-weight: 600; color: #333; }
.expire { display: block; font-size: 22rpx; color: #999; margin-top: 8rpx; }
.right { text-align: right; }
.status { display: block; font-size: 26rpx; color: #ff6a00; font-weight: 600; }
.no { display: block; font-size: 20rpx; color: #bbb; margin-top: 8rpx; }
.bigno { display: block; font-size: 34rpx; color: #ff6a00; font-weight: 700; letter-spacing: 4rpx; margin-top: 10rpx; }
.show-btn { margin-top: 12rpx; background: #ff6a00; color: #fff; font-size: 24rpx; padding: 0 24rpx; border-radius: 30rpx; }
.login-tip { text-align: center; color: #666; padding: 100rpx 0; font-size: 28rpx; display: flex; flex-direction: column; gap: 20rpx; align-items: center; }
.login-btn { background: #ff6a00; color: #fff; font-size: 28rpx; border-radius: 40rpx; padding: 0 60rpx; }
.sub { font-size: 22rpx; color: #bbb; }
.empty { text-align: center; color: #999; padding: 120rpx 0; font-size: 28rpx; display: flex; flex-direction: column; gap: 12rpx; }
.mask { position: fixed; inset: 0; background: rgba(0,0,0,0.55); z-index: 10; }
.code-panel { position: fixed; left: 50%; top: 50%; transform: translate(-50%, -50%); background: #fff; border-radius: 16rpx; padding: 40rpx 48rpx; z-index: 11; display: flex; flex-direction: column; align-items: center; gap: 16rpx; width: 560rpx; }
.code-title { font-size: 32rpx; font-weight: 600; }
.qr { width: 360rpx; height: 360rpx; }
.code-no { font-size: 34rpx; color: #ff6a00; font-weight: 700; letter-spacing: 4rpx; }
.code-hint { font-size: 22rpx; color: #999; }
.close-btn { margin-top: 8rpx; background: #f5f5f5; color: #666; font-size: 26rpx; width: 100%; }
.off-tip { text-align: center; color: #999; padding: 120rpx 0; font-size: 28rpx; }
</style>

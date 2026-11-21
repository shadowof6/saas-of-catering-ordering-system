<template>
  <view class="page">
    <view class="card">
      <text class="title">商家核销端</text>
      <input class="input" v-model="username" placeholder="员工账号" />
      <input class="input" v-model="password" password placeholder="密码" />
      <button class="btn" :loading="loading" @click="doLogin">登录</button>
      <text class="hint">服务员账号由店长在商家后台创建（T1-04）</text>
    </view>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import request from '../../api/request'

const username = ref('')
const password = ref('')
const loading = ref(false)

const doLogin = async () => {
  if (!username.value || !password.value) {
    return uni.showToast({ title: '请输入账号和密码', icon: 'none' })
  }
  loading.value = true
  try {
    const data = await request({
      url: '/auth/login',
      method: 'POST',
      data: { username: username.value, password: password.value },
    })
    console.log('[login] 登录成功:', data)
    // 核销端仅允许服务员/店长账号登录（阶段五补充角色校验）
    uni.setStorageSync('verify_token', data.token)
    uni.showToast({ title: '登录成功', icon: 'success' })
    setTimeout(() => uni.reLaunch({ url: '/pages/verify/index' }), 600)
  } catch (err) {
    console.error('[login] 登录失败:', err)
  } finally {
    loading.value = false
  }
}
</script>

<style>
.page { padding: 48rpx; }
.card { background: #fff; border-radius: 16rpx; padding: 48rpx 32rpx; display: flex; flex-direction: column; gap: 24rpx; }
.title { font-size: 36rpx; font-weight: 600; text-align: center; }
.input { border: 1rpx solid #e5e5e5; border-radius: 8rpx; padding: 20rpx; font-size: 28rpx; }
.btn { background: #ff6a00; color: #fff; font-size: 30rpx; }
.hint { font-size: 24rpx; color: #999; text-align: center; }
</style>

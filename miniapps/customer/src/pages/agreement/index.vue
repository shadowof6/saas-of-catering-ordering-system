<template>
  <view class="page">
    <text class="title">{{ title }}</text>
    <text class="content">{{ content }}</text>
  </view>
</template>

<script setup>
import { onLoad } from '@dcloudio/uni-app'
import { ref } from 'vue'
import request from '../../api/request'

const title = ref('隐私协议')
const content = ref('加载中...')

onLoad(async () => {
  try {
    const data = await request({ url: '/agreements/privacy' })
    title.value = data.title
    content.value = data.content
  } catch (e) { console.error('[agreement]', e) }
})
</script>

<style>
.page { padding: 32rpx; }
.title { display: block; font-size: 36rpx; font-weight: 700; text-align: center; margin-bottom: 24rpx; }
.content { font-size: 26rpx; color: #444; line-height: 1.8; white-space: pre-wrap; }
</style>

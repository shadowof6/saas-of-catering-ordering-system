import request from './request'

// 门店活动开关（T4-09）：开关关闭时顾客端隐藏活动相关入口
export async function fetchActivitySwitch() {
  try {
    const data = await request({ url: '/shop/activity-switch' })
    uni.setStorageSync('activity_on', data.is_activity_enable ? '1' : '0')
    return data.is_activity_enable
  } catch (e) {
    return uni.getStorageSync('activity_on') === '1'
  }
}

export function isActivityOn() {
  return uni.getStorageSync('activity_on') === '1'
}

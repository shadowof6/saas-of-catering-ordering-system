<template>
  <el-card style="max-width: 560px" v-loading="loading">
    <template #header>门店基础参数（T1-02）</template>
    <el-form label-width="160px">
      <el-form-item label="门店活动总开关">
        <el-switch v-model="config.is_activity_enable" @change="save" />
        <div class="hint">
          开启：活动营销模式（签到 / 活动券 / 积分榜单）；
          关闭：纯点餐模式，顾客端隐藏活动相关入口。变更将留痕。
        </div>
      </el-form-item>
      <el-form-item label="新人特惠小票标识">
        <el-switch v-model="config.print_new_user_tag" @change="save" />
        <div class="hint">新人福利商品订单小票打印「新人特惠」标识</div>
      </el-form-item>
      <el-divider />
      <el-form-item label="积分过期天数">
        <el-input-number v-model="config.points_expire_days" :min="1" :max="3650" @change="save" />
        <div class="hint">留空表示永不过期；由定时任务按规则执行过期扣减（T6-02）</div>
      </el-form-item>
      <el-form-item label="周榜">
        <el-switch v-model="config.leaderboard_weekly" @change="save" />
      </el-form-item>
      <el-form-item label="月榜">
        <el-switch v-model="config.leaderboard_monthly" @change="save" />
      </el-form-item>
      <el-form-item label="季度榜">
        <el-switch v-model="config.leaderboard_quarterly" @change="save" />
        <div class="hint">榜单仅数据展示（昵称不脱敏），系统不发放任何排名奖励</div>
      </el-form-item>
    </el-form>
  </el-card>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getStoreConfig, updateStoreConfig } from '../api/platform'

const config = reactive({ is_activity_enable: false, print_new_user_tag: true })
const loading = ref(false)

const load = async () => {
  loading.value = true
  try { Object.assign(config, await getStoreConfig()) } finally { loading.value = false }
}

const save = async () => {
  await updateStoreConfig({ is_activity_enable: config.is_activity_enable, print_new_user_tag: config.print_new_user_tag })
  ElMessage.success('已保存（操作已留痕）')
}

onMounted(load)
</script>

<style scoped>
.hint { color: #999; font-size: 12px; line-height: 1.6; margin-top: 4px; }
</style>

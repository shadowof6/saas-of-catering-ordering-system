<template>
  <div>
  <el-button style="margin-bottom: 12px" @click="exportLogs">导出 CSV</el-button>
  <el-table :data="logs" border v-loading="loading">
    <el-table-column prop="id" label="ID" width="70" />
    <el-table-column prop="action" label="动作" width="200" />
    <el-table-column prop="operator_name" label="操作人" width="120" />
    <el-table-column prop="role" label="角色" width="150" />
    <el-table-column prop="detail" label="详情" show-overflow-tooltip />
    <el-table-column prop="client_ip" label="IP" width="140" />
    <el-table-column prop="create_time" label="时间" width="180" />
  </el-table>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import request from '../api/request'

const logs = ref([])
const loading = ref(false)

const exportLogs = async () => {
  // 平台导全部、店长导本店（后端按角色过滤）
  const blob = await request.get('/logs/export', { responseType: 'blob' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = 'operation_logs.csv'
  a.click()
  URL.revokeObjectURL(url)
}

onMounted(async () => {
  loading.value = true
  try { logs.value = await request.get('/logs') } finally { loading.value = false }
})
</script>

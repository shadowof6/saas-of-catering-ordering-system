<template>
  <div>
    <el-alert
      type="info" show-icon :closable="false" style="margin-bottom: 12px"
      title="按手机号为唯一依据录入期初积分（旧系统迁移）；会员绑定该手机号后自动认领入账。已认领记录不可覆盖。"
    />
    <el-button type="primary" style="margin-bottom: 12px" @click="visible = true">录入期初积分</el-button>

    <el-table :data="rows" border v-loading="loading">
      <el-table-column prop="seq" label="编号" width="80" />
      <el-table-column prop="phone" label="手机号" width="150" />
      <el-table-column prop="points" label="期初积分" width="110" />
      <el-table-column label="认领状态" width="120">
        <template #default="{ row }">
          <el-tag :type="row.claimed_status === 'claimed' ? 'success' : 'warning'">
            {{ row.claimed_status === 'claimed' ? '已认领' : '待认领' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="claimed_member_id" label="认领会员ID" width="110">
        <template #default="{ row }">{{ row.claimed_member_id ?? '—' }}</template>
      </el-table-column>
      <el-table-column prop="remark" label="备注" />
    </el-table>

    <el-dialog v-model="visible" title="录入期初积分" width="560px">
      <el-alert type="warning" :closable="false" style="margin-bottom: 12px"
                title="每行一条：手机号,积分,备注（备注选填）。已存在的待认领记录会被更新。" />
      <el-input v-model="bulkText" type="textarea" :rows="8" placeholder="13800001111,500,老会员系统&#10;13800002222,300" />
      <template #footer>
        <el-button @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="doImport">导入</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { importInitialPoints, listInitialPoints } from '../api/member'

const rows = ref([])
const loading = ref(false)
const saving = ref(false)
const visible = ref(false)
const bulkText = ref('')

const load = async () => {
  loading.value = true
  try { rows.value = await listInitialPoints() } finally { loading.value = false }
}

const doImport = async () => {
  const lines = bulkText.value.trim().split('\n').filter(Boolean)
  if (!lines.length) return ElMessage.warning('请填写至少一行数据')
  const importRows = []
  for (const line of lines) {
    const [phone, points, remark] = line.split(',').map((s) => (s || '').trim())
    importRows.push({ phone, points: Number(points), remark: remark || '' })
  }
  saving.value = true
  try {
    const result = await importInitialPoints(importRows)
    ElMessage.success(`新建 ${result.created} 条，更新 ${result.updated} 条，失败 ${result.errors.length} 条`)
    if (result.errors.length) console.warn('导入失败明细', result.errors)
    visible.value = false
    bulkText.value = ''
    await load()
  } finally { saving.value = false }
}

onMounted(load)
</script>

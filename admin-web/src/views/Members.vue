<template>
  <div>
    <div style="margin-bottom: 12px; display: flex; gap: 8px">
      <el-input v-model="keyword" placeholder="昵称/手机号搜索" style="width: 220px" clearable @keyup.enter="load" />
      <el-button type="primary" @click="load">搜索</el-button>
      <el-button @click="levelVisible = true">新增会员等级</el-button>
    </div>

    <el-dialog v-model="levelVisible" title="新增会员等级" width="360px">
      <el-form label-width="80px">
        <el-form-item label="等级名称"><el-input v-model="levelName" placeholder="如：黄金会员" /></el-form-item>
        <el-form-item label="排序"><el-input-number v-model="levelSort" :min="0" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="levelVisible = false">取消</el-button>
        <el-button type="primary" @click="createLevelAction">创建</el-button>
      </template>
    </el-dialog>

    <div style="margin-bottom: 12px" v-if="selected.length">
      <el-button type="warning" @click="batchVisible = true">批量发积分（已选 {{ selected.length }} 人）</el-button>
    </div>
    <el-table :data="members" border v-loading="loading" @selection-change="(rows) => (selected = rows)">
      <el-table-column type="selection" width="45" />
      <el-table-column prop="seq" label="编号" width="80" />
      <el-table-column prop="nickname" label="昵称" width="140" />
      <el-table-column prop="phone" label="手机号" width="130" />
      <el-table-column label="余额" width="120">
        <template #default="{ row }">
          ¥{{ (row.balance / 100).toFixed(2) }}
          <el-tooltip :content="`本金 ¥${(row.balance_principal / 100).toFixed(2)} / 赠送 ¥${(row.balance_bonus / 100).toFixed(2)}`">
            <el-icon style="color: #999"><InfoFilled /></el-icon>
          </el-tooltip>
        </template>
      </el-table-column>
      <el-table-column prop="points" label="积分" width="90" />
      <el-table-column label="等级" width="140">
        <template #default="{ row }">
          <el-select :model-value="row.level_id" placeholder="未设置" size="small" clearable @change="(v) => setLevel(row, v)">
            <el-option v-for="l in levels" :key="l.id" :label="l.name" :value="l.id" />
          </el-select>
        </template>
      </el-table-column>
      <el-table-column label="注册时间" width="170">
        <template #default="{ row }">{{ (row.register_time || '').replace('T', ' ').slice(0, 19) || '—' }}</template>
      </el-table-column>
      <el-table-column label="操作" width="140">
        <template #default="{ row }">
          <el-button link type="primary" @click="openAdjust(row)">调整积分</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      style="margin-top: 12px" layout="prev, pager, next, total"
      :total="total" :page-size="pageSize" v-model:current-page="page" @current-change="load"
    />

    <!-- 批量发积分 -->
    <el-dialog v-model="batchVisible" title="批量发放积分" width="420px">
      <el-form label-width="90px">
        <el-form-item label="发放对象">{{ selected.length }} 位会员</el-form-item>
        <el-form-item label="积分值">
          <el-input-number v-model="batchDelta" :step="10" style="width: 160px" />
          <span style="color:#999;margin-left:8px;font-size:12px">负数为批量扣减</span>
        </el-form-item>
        <el-form-item label="备注" required>
          <el-input v-model="batchRemark" placeholder="必填，操作留痕" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="batchVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="doBatch">批量调整</el-button>
      </template>
    </el-dialog>

    <!-- 积分调整 -->
    <el-dialog v-model="adjustVisible" :title="`调整积分：${adjustTarget?.nickname || ''}`" width="420px">
      <el-form label-width="90px">
        <el-form-item label="变动值">
          <el-input-number v-model="adjustDelta" :step="10" style="width: 160px" />
          <span style="color: #999; margin-left: 8px">正数发放 / 负数扣减</span>
        </el-form-item>
        <el-form-item label="备注" required>
          <el-input v-model="adjustRemark" placeholder="必填，操作留痕" />
        </el-form-item>
        <el-form-item>
          <span style="color: #999; font-size: 12px">当前积分：{{ adjustTarget?.points }}；系统无自动积分，所有变动均人工操作并留痕</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="adjustVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="doAdjust">确认调整</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { InfoFilled } from '@element-plus/icons-vue'
import { listMembers, adjustPoints, listLevels, createLevel, assignLevel, batchAdjustPoints } from '../api/member'

const members = ref([])
const levels = ref([])
const loading = ref(false)
const saving = ref(false)
const keyword = ref('')
const page = ref(1)
const pageSize = 20
const total = ref(0)
const adjustVisible = ref(false)
const adjustTarget = ref(null)
const adjustDelta = ref(100)
const adjustRemark = ref('')
const selected = ref([])
const batchVisible = ref(false)
const batchDelta = ref(50)
const batchRemark = ref('')

const load = async () => {
  loading.value = true
  try {
    const data = await listMembers({ keyword: keyword.value || undefined, page: page.value, page_size: pageSize })
    members.value = data.items
    total.value = data.total
  } finally { loading.value = false }
}

// 等级管理（T3-02 会员等级自定义）：先创建等级，才能在列表中为会员指派
const levelVisible = ref(false)
const levelName = ref('')
const levelSort = ref(0)
const createLevelAction = async () => {
  if (!levelName.value.trim()) return ElMessage.warning('请输入等级名称')
  await createLevel({ name: levelName.value, sort: levelSort.value })
  ElMessage.success('等级已创建')
  levelVisible.value = false
  levelName.value = ''
  levels.value = await listLevels()
}

const setLevel = async (row, levelId) => {
  await assignLevel(row.id, levelId ?? null)
  ElMessage.success('等级已更新')
  await load()
}

const doBatch = async () => {
  if (!batchRemark.value.trim()) return ElMessage.warning('备注必填（操作留痕）')
  if (!batchDelta.value) return ElMessage.warning('变动值不能为 0')
  saving.value = true
  try {
    const result = await batchAdjustPoints({
      member_ids: selected.value.map((r) => r.id),
      delta: batchDelta.value,
      remark: batchRemark.value,
    })
    ElMessage.success(result.message)
    batchVisible.value = false
    await load()
  } finally { saving.value = false }
}

const openAdjust = (row) => {
  adjustTarget.value = row
  adjustDelta.value = 100
  adjustRemark.value = ''
  adjustVisible.value = true
}

const doAdjust = async () => {
  if (!adjustRemark.value.trim()) return ElMessage.warning('备注必填（操作留痕）')
  if (!adjustDelta.value) return ElMessage.warning('变动值不能为 0')
  saving.value = true
  try {
    await adjustPoints(adjustTarget.value.id, { delta: adjustDelta.value, remark: adjustRemark.value })
    ElMessage.success('积分已调整（流水 + 留痕）')
    adjustVisible.value = false
    await load()
  } finally { saving.value = false }
}

onMounted(async () => {
  await load()
  levels.value = await listLevels()
})
</script>

<template>
  <div>
    <el-alert type="info" show-icon :closable="false" style="margin-bottom: 12px"
              title="活动发布仅用于顾客端展示（名称/时间/规则说明），不绑定任何线上奖励（需求 §4.1.10）" />
    <el-button type="primary" style="margin-bottom: 12px" @click="openCreate">发布活动</el-button>

    <el-table :data="rows" border v-loading="loading">
      <el-table-column prop="seq" label="编号" width="80" />
      <el-table-column prop="name" label="活动名称" width="180" />
      <el-table-column label="时间" width="260">
        <template #default="{ row }">
          {{ (row.start_time || '').replace('T', ' ').slice(0, 16) || '—' }} ~ {{ (row.end_time || '').replace('T', ' ').slice(0, 16) || '—' }}
        </template>
      </el-table-column>
      <el-table-column prop="rule_desc" label="规则说明" show-overflow-tooltip />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="row.is_published ? 'success' : 'info'">{{ row.is_published ? '已发布' : '已下架' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="160">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button link :type="row.is_published ? 'warning' : 'success'" @click="toggle(row)">
            {{ row.is_published ? '下架' : '发布' }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="visible" :title="form.id ? '编辑活动' : '发布活动'" width="520px">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="90px">
        <el-form-item label="活动名称" prop="name"><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="开始时间"><el-date-picker v-model="form.start_time" type="datetime" value-format="YYYY-MM-DDTHH:mm:ss" /></el-form-item>
        <el-form-item label="结束时间"><el-date-picker v-model="form.end_time" type="datetime" value-format="YYYY-MM-DDTHH:mm:ss" /></el-form-item>
        <el-form-item label="规则说明">
          <el-input v-model="form.rule_desc" type="textarea" :rows="4" placeholder="活动规则说明，顾客端原样展示" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { listActivities, createActivity, updateActivity } from '../api/coupons'

const rows = ref([])
const loading = ref(false)
const saving = ref(false)
const visible = ref(false)
const formRef = ref()
const emptyForm = { id: null, name: '', start_time: null, end_time: null, rule_desc: '', is_published: true }
const form = reactive({ ...emptyForm })
const rules = { name: [{ required: true, message: '请输入活动名称', trigger: 'blur' }] }

const load = async () => {
  loading.value = true
  try { rows.value = await listActivities() } finally { loading.value = false }
}

const openCreate = () => {
  Object.assign(form, { ...emptyForm, start_time: null, end_time: null })
  formRef.value?.clearValidate()
  visible.value = true
}

const openEdit = (row) => { Object.assign(form, { ...row }); visible.value = true }

const save = async () => {
  const valid = await formRef.value.validate().then(() => true).catch(() => false)
  if (!valid) return
  saving.value = true
  const payload = { ...form }; delete payload.id
  try {
    if (form.id) { await updateActivity(form.id, payload); ElMessage.success('已保存') }
    else { await createActivity(payload); ElMessage.success('发布成功') }
    visible.value = false
    await load()
  } finally { saving.value = false }
}

const toggle = async (row) => {
  await updateActivity(row.id, { name: row.name, is_published: !row.is_published })
  await load()
}

onMounted(load)
</script>

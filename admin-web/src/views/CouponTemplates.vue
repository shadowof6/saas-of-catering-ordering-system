<template>
  <div>
    <el-button type="primary" style="margin-bottom: 12px" @click="openCreate">新增券模板</el-button>
    <el-table :data="rows" border v-loading="loading">
      <el-table-column prop="seq" label="编号" width="80" />
      <el-table-column prop="name" label="券名称" width="160" />
      <el-table-column prop="coupon_type_name" label="所属类型" width="120" />
      <el-table-column label="有效期" min-width="200">
        <template #default="{ row }">
          {{ row.validity_type === 'fixed' ? `${(row.fixed_start || '').slice(0, 10)} ~ ${(row.fixed_end || '').slice(0, 10)}` : `领取后 ${row.after_days} 天` }}
        </template>
      </el-table-column>
      <el-table-column prop="use_rule" label="使用规则" show-overflow-tooltip />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="row.status === 'enabled' ? 'success' : 'info'">{{ row.status === 'enabled' ? '启用' : '停用' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="200">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button link :type="row.status === 'enabled' ? 'warning' : 'success'" @click="toggle(row)">
            {{ row.status === 'enabled' ? '停用' : '启用' }}
          </el-button>
          <el-button link type="danger" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="visible" :title="form.id ? '编辑券模板' : '新增券模板'" width="520px">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="110px">
        <el-form-item label="券名称" prop="name"><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="所属券类型" prop="coupon_type_id">
          <el-select v-model="form.coupon_type_id" style="width: 100%" placeholder="必选（生成的券继承类型）">
            <el-option v-for="t in types" :key="t.id" :label="t.type_name" :value="t.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="有效期类型" prop="validity_type">
          <el-radio-group v-model="form.validity_type">
            <el-radio value="after_days">领取后 N 天</el-radio>
            <el-radio value="fixed">固定时间</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="form.validity_type === 'after_days'" label="有效天数" prop="after_days">
          <el-input-number v-model="form.after_days" :min="1" :max="3650" />
        </el-form-item>
        <template v-if="form.validity_type === 'fixed'">
          <el-form-item label="生效时间" prop="fixed_start">
            <el-date-picker v-model="form.fixed_start" type="datetime" value-format="YYYY-MM-DDTHH:mm:ss" />
          </el-form-item>
          <el-form-item label="失效时间" prop="fixed_end">
            <el-date-picker v-model="form.fixed_end" type="datetime" value-format="YYYY-MM-DDTHH:mm:ss" />
          </el-form-item>
        </template>
        <el-form-item label="使用规则"><el-input v-model="form.use_rule" placeholder="仅展示给顾客" /></el-form-item>
        <el-form-item label="叠加规则"><el-input v-model="form.stack_rule" placeholder="仅展示给顾客" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import request from '../api/request'
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listCouponTypes, listCouponTemplates, createCouponTemplate, updateCouponTemplate } from '../api/coupons'

const rows = ref([])
const types = ref([])
const loading = ref(false)
const saving = ref(false)
const visible = ref(false)
const formRef = ref()
const emptyForm = {
  id: null, name: '', coupon_type_id: null, validity_type: 'after_days',
  fixed_start: null, fixed_end: null, after_days: 7, use_rule: '', stack_rule: '',
}
const form = reactive({ ...emptyForm })
const rules = {
  name: [{ required: true, message: '请输入券名称', trigger: 'blur' }],
  coupon_type_id: [{ required: true, message: '必选券类型（需求 §4.1.3）', trigger: 'change' }],
}

const load = async () => {
  loading.value = true
  try {
    types.value = await listCouponTypes()
    rows.value = await listCouponTemplates()
  } finally { loading.value = false }
}

const openCreate = () => {
  Object.assign(form, { ...emptyForm, fixed_start: null, fixed_end: null })
  formRef.value?.clearValidate()
  visible.value = true
}

const openEdit = (row) => {
  Object.assign(form, { ...emptyForm, ...row })
  visible.value = true
}

// 启停（需求 §4.1.3）：停用模板不再发券，历史券不受影响
const toggle = async (row) => {
  await updateCouponTemplate(row.id, {
    name: row.name,
    coupon_type_id: row.coupon_type_id,
    validity_type: row.validity_type,
    fixed_start: row.fixed_start,
    fixed_end: row.fixed_end,
    after_days: row.after_days,
    use_rule: row.use_rule,
    stack_rule: row.stack_rule,
    status: row.status === 'enabled' ? 'disabled' : 'enabled',
  })
  ElMessage.success(row.status === 'enabled' ? '已停用（不再发券）' : '已启用')
  await load()
}

// 删除：已被券引用时后端拒绝（这是解除券类型引用的唯一途径）
const remove = async (row) => {
  await ElMessageBox.confirm(
    `删除券模板「${row.name}」？该模板已被券引用时无法删除。`,
    '删除券模板', { type: 'warning' }
  )
  await request.delete(`/coupon-templates/${row.id}`)
  ElMessage.success('已删除（引用已解除）')
  await load()
}

const save = async () => {
  const valid = await formRef.value.validate().then(() => true).catch(() => false)
  if (!valid) return
  saving.value = true
  const payload = { ...form }
  delete payload.id
  if (payload.validity_type === 'after_days') { payload.fixed_start = null; payload.fixed_end = null }
  else { payload.after_days = null }
  try {
    if (form.id) { await updateCouponTemplate(form.id, payload); ElMessage.success('已保存（留痕）') }
    else { await createCouponTemplate(payload); ElMessage.success('创建成功（留痕）') }
    visible.value = false
    await load()
  } finally { saving.value = false }
}

onMounted(load)
</script>

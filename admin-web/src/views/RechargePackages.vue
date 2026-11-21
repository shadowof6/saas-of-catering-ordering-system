<template>
  <div>
    <el-button type="primary" style="margin-bottom: 12px" @click="openCreate">新增套餐</el-button>

    <el-table :data="packages" border v-loading="loading">
      <el-table-column prop="seq" label="编号" width="80" />
      <el-table-column prop="name" label="套餐名称" />
      <el-table-column label="实付金额" width="120">
        <template #default="{ row }">¥{{ (row.price / 100).toFixed(2) }}</template>
      </el-table-column>
      <el-table-column label="赠送金额" width="120">
        <template #default="{ row }">¥{{ (row.bonus / 100).toFixed(2) }}</template>
      </el-table-column>
      <el-table-column label="到账合计" width="120">
        <template #default="{ row }">¥{{ ((row.price + row.bonus) / 100).toFixed(2) }}</template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="row.is_enabled ? 'success' : 'info'">{{ row.is_enabled ? '在售' : '停售' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="160">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button link :type="row.is_enabled ? 'warning' : 'success'" @click="toggle(row)">
            {{ row.is_enabled ? '停售' : '在售' }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="visible" :title="form.id ? '编辑套餐' : '新增套餐'" width="420px">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="100px">
        <el-form-item label="套餐名称" prop="name">
          <el-input v-model="form.name" placeholder="如：充100送20" />
        </el-form-item>
        <el-form-item label="实付(元)" prop="priceYuan">
          <el-input-number v-model="form.priceYuan" :min="0.01" :precision="2" style="width: 160px" />
        </el-form-item>
        <el-form-item label="赠送(元)">
          <el-input-number v-model="form.bonusYuan" :min="0" :precision="2" style="width: 160px" />
        </el-form-item>
        <el-form-item>
          <span style="color: #999; font-size: 12px">实付入本金、赠送入赠送账户，前端合并展示（需求 §6）</span>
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
import { listPackages, createPackage, updatePackage } from '../api/member'

const packages = ref([])
const loading = ref(false)
const saving = ref(false)
const visible = ref(false)
const formRef = ref()
const form = reactive({ id: null, name: '', priceYuan: 100, bonusYuan: 20 })
const rules = {
  name: [{ required: true, message: '请输入套餐名称', trigger: 'blur' }],
  priceYuan: [{ required: true, message: '请输入实付金额', trigger: 'blur' }],
}

const load = async () => {
  loading.value = true
  try { packages.value = await listPackages() } finally { loading.value = false }
}

const openCreate = () => {
  Object.assign(form, { id: null, name: '', priceYuan: 100, bonusYuan: 20 })
  formRef.value?.clearValidate()
  visible.value = true
}

const openEdit = (row) => {
  Object.assign(form, { id: row.id, name: row.name, priceYuan: row.price / 100, bonusYuan: row.bonus / 100 })
  visible.value = true
}

const save = async () => {
  const valid = await formRef.value.validate().then(() => true).catch(() => false)
  if (!valid) return
  saving.value = true
  const payload = { name: form.name, price: Math.round(form.priceYuan * 100), bonus: Math.round(form.bonusYuan * 100) }
  try {
    if (form.id) {
      await updatePackage(form.id, payload)
      ElMessage.success('已保存（留痕）')
    } else {
      await createPackage(payload)
      ElMessage.success('创建成功（留痕）')
    }
    visible.value = false
    await load()
  } finally { saving.value = false }
}

const toggle = async (row) => {
  await updatePackage(row.id, { is_enabled: !row.is_enabled })
  await load()
}

onMounted(load)
</script>

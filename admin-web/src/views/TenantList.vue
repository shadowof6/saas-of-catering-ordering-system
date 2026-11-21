<template>
  <div>
    <el-button type="primary" style="margin-bottom: 12px" @click="openCreate">开通商家</el-button>

    <el-table :data="tenants" border v-loading="loading">
      <el-table-column prop="id" label="ID" width="70" />
      <el-table-column prop="name" label="商家名称" />
      <el-table-column prop="contact_phone" label="联系电话" width="140" />
      <el-table-column prop="package_name" label="套餐" width="140" />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="row.is_enabled ? 'success' : 'info'">{{ row.is_enabled ? '已开通' : '已关停' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="220">
        <template #default="{ row }">
          <el-button link :type="row.is_enabled ? 'danger' : 'success'" @click="toggle(row)">
            {{ row.is_enabled ? '关停' : '开通' }}
          </el-button>
          <el-button v-if="!row.is_enabled" link type="danger" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="dialogVisible" title="开通商家" width="460px">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="90px">
        <el-form-item label="商家名称" prop="name"><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="联系电话"><el-input v-model="form.contact_phone" /></el-form-item>
        <el-form-item label="套餐名称"><el-input v-model="form.package_name" placeholder="如：年费版 / 买断版" /></el-form-item>
        <el-form-item label="店长账号" prop="owner_username"><el-input v-model="form.owner_username" /></el-form-item>
        <el-form-item label="店长密码"><el-input v-model="form.owner_password" type="password" show-password /></el-form-item>
        <el-form-item label="入驻协议">
          <el-checkbox v-model="form.agreeMerchant">
            已阅读并同意 <el-link type="primary" :underline="false" @click.stop="viewMerchantAgreement">《商家入驻协议》</el-link>
          </el-checkbox>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">开通</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listTenants, createTenant, updateTenant, deleteTenant } from '../api/platform'

const tenants = ref([])
const loading = ref(false)
const dialogVisible = ref(false)
const saving = ref(false)
const formRef = ref()
const form = reactive({ name: '', contact_phone: '', package_name: '', owner_username: '', owner_password: '', agreeMerchant: false })

const rules = {
  name: [{ required: true, message: '请输入商家名称', trigger: 'blur' }],
  owner_username: [{ required: true, message: '请输入店长账号', trigger: 'blur' }],
  owner_password: [
    { required: true, message: '请输入店长密码', trigger: 'blur' },
    { min: 8, message: '密码至少 8 位', trigger: 'blur' },
  ],
}

const load = async () => {
  loading.value = true
  try { tenants.value = await listTenants() } finally { loading.value = false }
}

const openCreate = () => {
  Object.assign(form, { name: '', contact_phone: '', package_name: '', owner_username: '', owner_password: '', agreeMerchant: false })
  formRef.value?.clearValidate()
  dialogVisible.value = true
}

const viewMerchantAgreement = async () => {
  const data = await request.get('/platform/agreements/merchant')
  ElMessageBox.alert(data.content, data.title, { confirmButtonText: '我已阅读' })
}

const save = async () => {
  const valid = await formRef.value.validate().then(() => true).catch(() => false)
  if (!valid) return
  if (!form.agreeMerchant) return ElMessage.warning('请先阅读并同意《商家入驻协议》')
  saving.value = true
  try {
    await createTenant(form)
    ElMessage.success('开通成功')
    dialogVisible.value = false
    await load()
  } finally { saving.value = false }
}

const toggle = async (row) => {
  await updateTenant(row.id, { is_enabled: !row.is_enabled })
  ElMessage.success(row.is_enabled ? '已关停' : '已开通')
  await load()
}

// 删除商家：仅关停状态可删，删除其全部业务数据（审计日志保留）
const remove = async (row) => {
  await ElMessageBox.confirm(
    `⚠️ 高危操作：将彻底删除商家「${row.name}」（ID: ${row.id}）及其全部业务数据` +
    `（商品/订单/会员/券等），且不可恢复。确认删除？`,
    '删除商家', { type: 'error', confirmButtonText: '确认删除', cancelButtonText: '取消' }
  )
  const result = await deleteTenant(row.id)
  const tableCount = Object.keys(result.deleted_rows).length
  ElMessage.success(`已删除「${row.name}」，共清除 ${tableCount} 张表的数据（审计日志已保留）`)
  await load()
}

onMounted(load)
</script>

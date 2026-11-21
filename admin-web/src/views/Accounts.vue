<template>
  <div>
    <el-alert
      type="info" show-icon :closable="false" style="margin-bottom: 12px"
      title="服务员权限边界：仅可在核销小程序选择核销券类型、查看签到、核销券、手动发放积分，无商品/价格/配置权限"
    />
    <el-button type="primary" style="margin-bottom: 12px" @click="openCreate">新增子账号</el-button>

    <el-table :data="accounts" border v-loading="loading">
      <el-table-column prop="seq" label="编号" width="80" />
      <el-table-column prop="username" label="用户名" width="160" />
      <el-table-column prop="real_name" label="姓名" width="140" />
      <el-table-column label="角色" width="140">
        <template #default="{ row }">
          <el-tag :type="row.role === 'merchant_owner' ? 'warning' : 'info'">
            {{ row.role === 'merchant_owner' ? '店长' : '服务员' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="row.is_enabled ? 'success' : 'danger'">{{ row.is_enabled ? '启用' : '停用' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" min-width="220">
        <template #default="{ row }">
          <el-button link type="primary" @click="openReset(row)">重置密码</el-button>
          <el-button
            v-if="row.id !== currentUserId" link
            :type="row.is_enabled ? 'danger' : 'success'"
            @click="toggle(row)"
          >{{ row.is_enabled ? '停用' : '启用' }}</el-button>
          <el-tag v-else size="small" type="info">当前账号</el-tag>
        </template>
      </el-table-column>
    </el-table>

    <!-- 新增子账号 -->
    <el-dialog v-model="createVisible" title="新增子账号" width="440px">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="80px">
        <el-form-item label="用户名" prop="username"><el-input v-model="form.username" /></el-form-item>
        <el-form-item label="姓名"><el-input v-model="form.real_name" placeholder="默认同用户名" /></el-form-item>
        <el-form-item label="初始密码" prop="password">
          <el-input v-model="form.password" type="password" show-password placeholder="至少 8 位" />
        </el-form-item>
        <el-form-item label="角色">
          <el-radio-group v-model="form.role">
            <el-radio value="merchant_staff">服务员（仅核销相关权限）</el-radio>
            <el-radio value="merchant_owner">店长（全业务权限）</el-radio>
          </el-radio-group>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">创建</el-button>
      </template>
    </el-dialog>

    <!-- 重置密码 -->
    <el-dialog v-model="resetVisible" :title="`重置密码：${resetTarget?.username || ''}`" width="400px">
      <el-input v-model="newPassword" type="password" show-password placeholder="新密码（至少 8 位）" />
      <template #footer>
        <el-button @click="resetVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="doReset">确认重置</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { listAccounts, createAccount, updateAccount, resetPassword } from '../api/platform'
import request from '../api/request'

const accounts = ref([])
const loading = ref(false)
const saving = ref(false)
const createVisible = ref(false)
const resetVisible = ref(false)
const resetTarget = ref(null)
const newPassword = ref('')
const formRef = ref()
const currentUserId = ref(null)

const form = reactive({ username: '', real_name: '', password: '', role: 'merchant_staff' })
const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [
    { required: true, message: '请输入初始密码', trigger: 'blur' },
    { min: 8, message: '密码至少 8 位', trigger: 'blur' },
  ],
}

const load = async () => {
  loading.value = true
  try {
    accounts.value = await listAccounts()
    // 当前账号 ID 用于禁用「停用自己」操作
    const me = await request.get('/auth/me')
    currentUserId.value = me.user_id
  } finally { loading.value = false }
}

const openCreate = () => {
  Object.assign(form, { username: '', real_name: '', password: '', role: 'merchant_staff' })
  formRef.value?.clearValidate()
  createVisible.value = true
}

const save = async () => {
  const valid = await formRef.value.validate().then(() => true).catch(() => false)
  if (!valid) return
  saving.value = true
  try {
    await createAccount(form)
    ElMessage.success('创建成功')
    createVisible.value = false
    await load()
  } finally { saving.value = false }
}

const openReset = (row) => {
  resetTarget.value = row
  newPassword.value = ''
  resetVisible.value = true
}

const doReset = async () => {
  if (newPassword.value.length < 8) return ElMessage.warning('密码至少 8 位')
  saving.value = true
  try {
    await resetPassword(resetTarget.value.id, newPassword.value)
    ElMessage.success('密码已重置（操作已留痕）')
    resetVisible.value = false
  } finally { saving.value = false }
}

const toggle = async (row) => {
  await updateAccount(row.id, { is_enabled: !row.is_enabled })
  ElMessage.success(row.is_enabled ? '已停用（该账号立即无法登录）' : '已启用')
  await load()
}

onMounted(load)
</script>

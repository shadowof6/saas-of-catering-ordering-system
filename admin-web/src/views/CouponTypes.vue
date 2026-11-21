<template>
  <div>
    <el-button type="primary" style="margin-bottom: 12px" @click="openCreate">新增券类型</el-button>
    <el-table :data="rows" border v-loading="loading">
      <el-table-column prop="seq" label="编号" width="80" />
      <el-table-column prop="type_name" label="类型名称" width="200" />
      <el-table-column prop="remark" label="备注" />
      <el-table-column prop="template_count" label="被模板引用数" width="130" />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="row.status === 'enabled' ? 'success' : 'info'">{{ row.status === 'enabled' ? '启用' : '停用' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="220">
        <template #default="{ row }">
          <el-button link type="primary" @click="toggle(row)">{{ row.status === 'enabled' ? '停用' : '启用' }}</el-button>
          <el-button link type="danger" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="visible" title="新增券类型" width="420px">
      <el-form :model="form" label-width="80px">
        <el-form-item label="名称"><el-input v-model="form.type_name" placeholder="如：A活动券" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="form.remark" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="visible = false">取消</el-button>
        <el-button type="primary" @click="save">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listCouponTypes, createCouponType, updateCouponType, deleteCouponType } from '../api/coupons'

const rows = ref([])
const loading = ref(false)
const visible = ref(false)
const form = reactive({ type_name: '', remark: '' })

const load = async () => {
  loading.value = true
  try { rows.value = await listCouponTypes() } finally { loading.value = false }
}

const openCreate = () => { form.type_name = ''; form.remark = ''; visible.value = true }

const save = async () => {
  if (!form.type_name.trim()) return ElMessage.warning('请输入名称')
  await createCouponType(form)
  ElMessage.success('创建成功（留痕）')
  visible.value = false
  await load()
}

const toggle = async (row) => {
  await updateCouponType(row.id, { status: row.status === 'enabled' ? 'disabled' : 'enabled' })
  await load()
}

const remove = async (row) => {
  await ElMessageBox.confirm(`删除券类型「${row.type_name}」？被模板引用时无法删除。`, '提示', { type: 'warning' })
  await deleteCouponType(row.id)
  ElMessage.success('已删除')
  await load()
}

onMounted(load)
</script>

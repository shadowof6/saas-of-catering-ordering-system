<template>
  <div>
    <el-alert
      type="info" show-icon :closable="false" style="margin-bottom: 12px"
      title="分组仅针对活动区：用于活动区坐席归属、签到分组与核销分组筛选；堂食坐席无分组"
    />
    <el-button type="primary" style="margin-bottom: 12px" @click="openCreate">新增分组</el-button>

    <el-table :data="groups" border v-loading="loading">
      <el-table-column prop="seq" label="编号" width="80" />
      <el-table-column prop="name" label="分组名称" />
      <el-table-column label="活动区坐席" min-width="200">
        <template #default="{ row }">
          <el-tag
            v-for="st in row.seats" :key="st.id"
            :type="st.is_enabled ? 'info' : 'danger'"
            size="small" style="margin-right: 6px"
          >{{ st.name }}</el-tag>
          <span v-if="!row.seats.length" style="color: #bbb">暂无坐席</span>
        </template>
      </el-table-column>
      <el-table-column prop="seat_count" label="数量" width="80" />
      <el-table-column prop="sort" label="排序" width="90" />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="row.status === 'enabled' ? 'success' : 'info'">
            {{ row.status === 'enabled' ? '启用' : '停用' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="280">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button link type="primary" @click="toggle(row)">{{ row.status === 'enabled' ? '停用' : '启用' }}</el-button>
          <el-button link type="danger" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="visible" :title="form.id ? '编辑分组' : '新增分组'" width="380px">
      <el-form :model="form" label-width="80px">
        <el-form-item label="名称"><el-input v-model="form.name" placeholder="如：主舞台组" /></el-form-item>
        <el-form-item label="排序">
          <el-input-number v-model="form.sort" :min="0" />
          <div style="color:#999;font-size:12px">数字小的排前面，保存后编号自动按新顺序刷新</div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="visible = false">取消</el-button>
        <el-button type="primary" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listGroups, createGroup, updateGroup, deleteGroup } from '../api/shop'

const groups = ref([])
const loading = ref(false)
const visible = ref(false)
const form = reactive({ id: null, name: '', sort: 0 })

const load = async () => {
  loading.value = true
  try { groups.value = await listGroups() } finally { loading.value = false }
}

const openCreate = () => {
  Object.assign(form, { id: null, name: '', sort: 0 })
  visible.value = true
}

const openEdit = (row) => {
  Object.assign(form, { id: row.id, name: row.name, sort: row.sort })
  visible.value = true
}

const save = async () => {
  if (!form.name.trim()) return ElMessage.warning('请输入分组名称')
  if (form.id) {
    await updateGroup(form.id, { name: form.name, sort: form.sort })
    ElMessage.success('已保存，编号按新顺序刷新')
  } else {
    await createGroup(form)
    ElMessage.success('创建成功（已留痕）')
  }
  visible.value = false
  await load()
}

const toggle = async (row) => {
  await updateGroup(row.id, { status: row.status === 'enabled' ? 'disabled' : 'enabled' })
  await load()
}

const remove = async (row) => {
  await ElMessageBox.confirm(`确认删除分组「${row.name}」？（分组下有坐席时不可删除）`, '提示', { type: 'warning' })
  await deleteGroup(row.id)
  ElMessage.success('已删除')
  await load()
}

onMounted(load)
</script>

<style scoped>
</style>

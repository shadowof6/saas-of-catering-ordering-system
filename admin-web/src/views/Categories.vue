<template>
  <div>
    <el-button type="primary" style="margin-bottom: 12px" @click="openCreate">新增分类</el-button>
    <el-table :data="cats" border v-loading="loading">
      <el-table-column prop="seq" label="编号" width="80" />
      <el-table-column prop="name" label="分类名称" />
      <el-table-column prop="sort" label="排序" width="90" />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="row.status === 'enabled' ? 'success' : 'info'">
            {{ row.status === 'enabled' ? '启用' : '禁用' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="220">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button link type="primary" @click="toggle(row)">{{ row.status === 'enabled' ? '禁用' : '启用' }}</el-button>
          <el-button link type="danger" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="visible" :title="form.id ? '编辑分类' : '新增分类'" width="380px">
      <el-form :model="form" label-width="80px">
        <el-form-item label="名称"><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="排序">
        <el-input-number v-model="form.sort" :min="0" />
        <div style="color:#999;font-size:12px">数字小的排前面，保存后编号自动按新顺序刷新</div>
      </el-form-item>
      <el-form-item label="消费赠券">
        <el-select v-model="form.gift_coupon_template_id" placeholder="选择券模板（该分类商品完成消费自动赠送）" clearable style="width: 100%">
          <el-option v-for="t in templates" :key="t.id" :label="t.name" :value="t.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="赠券数量" v-if="form.gift_coupon_template_id">
        <el-input-number v-model="form.gift_coupon_count" :min="1" :max="20" style="width: 160px" />
      </el-form-item>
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
import { listCategories, createCategory, updateCategory, deleteCategory } from '../api/shop'
import { listCouponTemplates } from '../api/coupons'

const cats = ref([])
const loading = ref(false)
const visible = ref(false)
const form = reactive({ id: null, name: '', sort: 0, gift_coupon_template_id: null, gift_coupon_count: 1 })
const templates = ref([])

const load = async () => {
  loading.value = true
  try {
    cats.value = await listCategories()
    templates.value = await listCouponTemplates()
  } finally { loading.value = false }
}

const openCreate = () => {
  Object.assign(form, { id: null, name: '', sort: 0, gift_coupon_template_id: null, gift_coupon_count: 1 })
  visible.value = true
}

const openEdit = (row) => {
  Object.assign(form, {
    id: row.id, name: row.name, sort: row.sort,
    gift_coupon_template_id: row.gift_coupon_template_id,
    gift_coupon_count: row.gift_coupon_count || 1,
  })
  visible.value = true
}

const save = async () => {
  if (!form.name.trim()) return ElMessage.warning('请输入分类名称')
  const payload = {
    name: form.name, sort: form.sort,
    gift_coupon_template_id: form.gift_coupon_template_id,
    gift_coupon_count: form.gift_coupon_template_id ? form.gift_coupon_count : 0,
  }
  if (form.id) {
    await updateCategory(form.id, payload)
    ElMessage.success('已保存，编号按新顺序刷新')
  } else {
    await createCategory(payload)
    ElMessage.success('创建成功（已留痕）')
  }
  visible.value = false
  await load()
}

const toggle = async (row) => {
  await updateCategory(row.id, { status: row.status === 'enabled' ? 'disabled' : 'enabled' })
  await load()
}

const remove = async (row) => {
  await ElMessageBox.confirm(`确认删除分类「${row.name}」？`, '提示', { type: 'warning' })
  await deleteCategory(row.id)
  ElMessage.success('已删除')
  await load()
}

onMounted(load)
</script>

<template>
  <div>
    <div style="margin-bottom: 12px; display: flex; gap: 8px; align-items: center">
      <el-select v-model="filterCategory" placeholder="全部分类" clearable style="width: 160px" @change="load">
        <el-option v-for="c in cats" :key="c.id" :label="c.name" :value="c.id" />
      </el-select>
      <el-button type="primary" @click="openCreate">新增商品</el-button>
      <el-upload :show-file-list="false" :custom-request="doImport" accept=".csv">
        <el-button>批量导入 CSV</el-button>
      </el-upload>
      <el-button @click="doExport">导出 CSV</el-button>
    </div>

    <el-table :data="products" border v-loading="loading">
      <el-table-column prop="seq" label="编号" width="80" />
      <el-table-column label="图片" width="80">
        <template #default="{ row }">
          <img v-if="row.image" :src="row.image" style="width:48px;height:48px;object-fit:cover;border-radius:4px" />
          <span v-else style="color:#ccc">—</span>
        </template>
      </el-table-column>
      <el-table-column label="商品" min-width="200">
        <template #default="{ row }">{{ row.name }}</template>
      </el-table-column>
      <el-table-column label="分类" width="120">
        <template #default="{ row }">{{ catName(row.category_id) }}</template>
      </el-table-column>
      <el-table-column label="价格" width="110">
        <template #default="{ row }">¥{{ (row.price / 100).toFixed(2) }}</template>
      </el-table-column>
      <el-table-column label="库存" width="100">
        <template #default="{ row }">{{ row.stock < 0 ? '不限' : row.stock }}</template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="row.is_on_sale ? 'success' : 'info'">{{ row.is_on_sale ? '上架' : '下架' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="180">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button link :type="row.is_on_sale ? 'warning' : 'success'" @click="toggleSale(row)">
            {{ row.is_on_sale ? '下架' : '上架' }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="visible" :title="form.id ? '编辑商品' : '新增商品'" width="460px">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="90px">
        <el-form-item label="商品名称" prop="name"><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="分类" prop="category_id">
          <el-select v-model="form.category_id" style="width: 100%">
            <el-option v-for="c in cats" :key="c.id" :label="c.name" :value="c.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="价格(元)" prop="price">
          <el-input-number v-model="form.priceYuan" :min="0" :precision="2" :step="1" style="width: 160px" />
        </el-form-item>
        <el-form-item label="库存">
          <el-input-number v-model="form.stock" :min="-1" :step="1" style="width: 160px" />
          <span style="color: #999; margin-left: 8px">-1 表示不限</span>
        </el-form-item>
        <el-form-item label="排序"><el-input-number v-model="form.sort" :min="0" /></el-form-item>
        <el-form-item label="商品图片">
          <div style="display:flex;align-items:center;gap:12px">
            <img v-if="form.image" :src="form.image" style="width:64px;height:64px;object-fit:cover;border:1px solid #eee" />
            <el-upload :show-file-list="false" :http-request="uploadImage" accept=".jpg,.jpeg,.png,.webp">
              <el-button size="small">{{ form.image ? '重新上传' : '上传图片' }}</el-button>
            </el-upload>
          </div>
        </el-form-item>
        <el-form-item label="消费赠券">
          <el-select v-model="form.gift_coupon_template_id" placeholder="选择券模板（完成订单自动赠送）" clearable style="width: 100%">
            <el-option v-for="t in templates" :key="t.id" :label="`${t.name}（${t.coupon_type_name}）`" :value="t.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="赠券数量" v-if="form.gift_coupon_template_id">
          <el-input-number v-model="form.gift_coupon_count" :min="1" :max="20" style="width: 160px" />
        </el-form-item>
        <el-form-item label="新人福利">
          <el-switch v-model="form.is_new_user_goods" />
          <span style="color: #999; margin-left: 8px; font-size: 12px">注册 7 天内会员限购一次，退款不返还资格</span>
        </el-form-item>
        <el-form-item label="新人价(元)" v-if="form.is_new_user_goods" prop="newUserPriceYuan">
          <el-input-number v-model="form.newUserPriceYuan" :min="0" :precision="2" style="width: 160px" />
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
import {
  listCategories, listProducts, createProduct, updateProduct, listCouponTemplates,
} from '../api/shop'
import request from '../api/request'

const cats = ref([])
const products = ref([])
const loading = ref(false)
const saving = ref(false)
const visible = ref(false)
const filterCategory = ref(null)
const formRef = ref()

const emptyForm = { id: null, name: '', category_id: null, priceYuan: 0, stock: -1, sort: 0, image: '', gift_coupon_template_id: null, gift_coupon_count: 1, is_new_user_goods: false, newUserPriceYuan: 0 }
let pendingImage = null
const templates = ref([])
const form = reactive({ ...emptyForm })
const rules = {
  name: [{ required: true, message: '请输入商品名称', trigger: 'blur' }],
  category_id: [{ required: true, message: '请选择分类', trigger: 'change' }],
  priceYuan: [{ required: true, message: '请输入价格', trigger: 'blur' }],
}

const catName = (id) => cats.value.find((c) => c.id === id)?.name || id

const load = async () => {
  loading.value = true
  try {
    cats.value = await listCategories()
    products.value = await listProducts(filterCategory.value || 0)
    try { templates.value = await listCouponTemplates() } catch (e) { templates.value = [] }
  } finally { loading.value = false }
}

const openCreate = () => {
  Object.assign(form, emptyForm)
  formRef.value?.clearValidate()
  visible.value = true
}

const openEdit = (row) => {
  pendingImage = null
  Object.assign(form, {
    ...row,
    priceYuan: row.price / 100,
    gift_coupon_count: row.gift_coupon_count || 1,
    is_new_user_goods: !!row.is_new_user_goods,
    newUserPriceYuan: (row.new_user_price || 0) / 100,
  })
  visible.value = true
}

// 图片上传：已建档商品直接传；新建商品先预览、保存后自动补传
const uploadImage = async ({ file }) => {
  if (!form.id) {
    pendingImage = file
    form.image = URL.createObjectURL(file)
    ElMessage.success('图片已选择，保存商品后自动上传')
    return
  }
  const fd = new FormData()
  fd.append('file', file)
  const result = await request.post(`/uploads/products/${form.id}/image`, fd, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  form.image = result.url
  ElMessage.success('图片上传成功')
}

const save = async () => {
  const valid = await formRef.value.validate().then(() => true).catch(() => false)
  if (!valid) return
  saving.value = true
  const payload = {
    name: form.name,
    category_id: form.category_id,
    price: Math.round(form.priceYuan * 100),
    stock: form.stock,
    sort: form.sort,
    gift_coupon_template_id: form.gift_coupon_template_id,
    gift_coupon_count: form.gift_coupon_template_id ? form.gift_coupon_count : 0,
    is_new_user_goods: form.is_new_user_goods,
    new_user_price: form.is_new_user_goods ? Math.round(form.newUserPriceYuan * 100) : null,
    image: form.image || '',
  }
  try {
    if (form.id) {
      await updateProduct(form.id, payload)
      ElMessage.success('已保存（变更留痕）')
    } else {
      const created = await createProduct(payload)
      ElMessage.success('创建成功（已留痕）')
      // 新建商品有待传图片 → 自动上传并回填
      if (pendingImage) {
        const fd = new FormData()
        fd.append('file', pendingImage)
        const r = await request.post(`/uploads/products/${created.id}/image`, fd, {
          headers: { 'Content-Type': 'multipart/form-data' },
        })
        await updateProduct(created.id, { image: r.url })
        pendingImage = null
      }
    }
    visible.value = false
    await load()
  } finally { saving.value = false }
}

const toggleSale = async (row) => {
  await updateProduct(row.id, { is_on_sale: !row.is_on_sale })
  await load()
}

const doImport = async ({ file }) => {
  const fd = new FormData()
  fd.append('file', file)
  const result = await request.post('/products/import', fd, { headers: { 'Content-Type': 'multipart/form-data' } })
  ElMessage.success(`导入成功 ${result.created} 条，失败 ${result.errors.length} 条`)
  await load()
}

const doExport = async () => {
  // window.open 无法携带 Authorization，改用带 token 的请求下载
  const resp = await request.get('/products/export', { responseType: 'blob' })
  // blob 响应绕过了统一拦截器，直接是文件流
  const url = URL.createObjectURL(resp)
  const a = document.createElement('a')
  a.href = url
  a.download = 'products.csv'
  a.click()
  URL.revokeObjectURL(url)
}

onMounted(load)
</script>

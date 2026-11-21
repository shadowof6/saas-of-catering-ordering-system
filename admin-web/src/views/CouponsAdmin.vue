<template>
  <div>
    <div style="margin-bottom: 12px; display: flex; gap: 8px; flex-wrap: wrap">
      <el-input v-model="f.coupon_no" placeholder="券号" style="width: 150px" clearable />
      <el-input v-model="f.phone" placeholder="顾客手机号" style="width: 140px" clearable />
      <el-select v-model="f.coupon_type_id" placeholder="券类型" clearable style="width: 130px">
        <el-option v-for="t in types" :key="t.id" :label="t.type_name" :value="t.id" />
      </el-select>
      <el-select v-model="f.status" placeholder="状态" clearable style="width: 120px">
        <el-option label="未使用" value="unused" />
        <el-option label="已核销" value="used" />
        <el-option label="已过期" value="expired" />
        <el-option label="已作废" value="voided" />
      </el-select>
      <el-button type="primary" @click="load">查询</el-button>
      <el-button @click="exportRecords">导出核销记录</el-button>
      <el-button type="success" @click="reissueVisible = true">手动补发券</el-button>
    </div>

    <el-table :data="rows" border v-loading="loading">
      <el-table-column prop="coupon_no" label="券号" width="150" />
      <el-table-column prop="member" label="顾客" width="120" />
      <el-table-column prop="phone" label="手机号" width="130" />
      <el-table-column prop="coupon_type" label="类型" width="110" />
      <el-table-column label="来源" width="90">
        <template #default="{ row }">{{ row.source === 'gift' ? '消费赠券' : '手动补发' }}</template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="statusType[row.status]">{{ statusText[row.status] }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="领取/过期" min-width="220">
        <template #default="{ row }">
          {{ (row.receive_time || '').slice(0, 10) }} ~ {{ (row.expire_time || '').slice(0, 10) || '—' }}
        </template>
      </el-table-column>
      <el-table-column label="积分" width="110">
        <template #default="{ row }">
          <span v-if="row.status === 'used'">{{ row.points_granted ? `已发 ${row.points_amount}` : '待发放' }}</span>
          <span v-else>—</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="100">
        <template #default="{ row }">
          <el-button v-if="row.status === 'unused'" link type="danger" @click="doVoid(row)">作废</el-button>
        </template>
      </el-table-column>
    </el-table>

    <!-- 补发 -->
    <el-dialog v-model="reissueVisible" title="手动补发券（过期券唯一补发通道）" width="440px">
      <el-form label-width="100px">
        <el-form-item label="顾客手机号"><el-input v-model="reissue.phone" placeholder="先查会员" /></el-form-item>
        <el-form-item label="会员">{{ reissue.member ? `${reissue.member.nickname}（ID ${reissue.member.id}）` : '未查询' }}
          <el-button link type="primary" style="margin-left: 8px" @click="lookupMember">查询会员</el-button>
        </el-form-item>
        <el-form-item label="券模板">
          <el-select v-model="reissue.template_id" style="width: 100%">
            <el-option v-for="t in templates" :key="t.id" :label="`${t.name}（${t.coupon_type_name}）`" :value="t.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="reissueVisible = false">取消</el-button>
        <el-button type="primary" :disabled="!reissue.member || !reissue.template_id" @click="doReissue">补发</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  listCoupons, listCouponTypes, listCouponTemplates,
  voidCoupon, reissueCoupon, exportVerifyRecords,
} from '../api/coupons'
import request from '../api/request'

const rows = ref([])
const types = ref([])
const templates = ref([])
const loading = ref(false)
const f = reactive({ coupon_no: '', phone: '', coupon_type_id: null, status: null })
const reissueVisible = ref(false)
const reissue = reactive({ phone: '', member: null, template_id: null })

const statusText = { unused: '未使用', used: '已核销', expired: '已过期', voided: '已作废' }
const statusType = { unused: 'success', used: 'info', expired: 'warning', voided: 'danger' }

const load = async () => {
  loading.value = true
  try {
    types.value = await listCouponTypes()
    templates.value = await listCouponTemplates()
    rows.value = await listCoupons({
      coupon_no: f.coupon_no || undefined,
      phone: f.phone || undefined,
      coupon_type_id: f.coupon_type_id || undefined,
      status: f.status || undefined,
    })
  } finally { loading.value = false }
}

const doVoid = async (row) => {
  await ElMessageBox.confirm(`作废券 ${row.coupon_no}？作废后不可核销。`, '作废确认', { type: 'warning' })
  await voidCoupon(row.id)
  ElMessage.success('已作废（留痕）')
  await load()
}

const lookupMember = async () => {
  if (!reissue.phone.trim()) return ElMessage.warning('请输入手机号')
  const data = await request.get('/verify/search-coupons', { params: { phone: reissue.phone.trim() } })
  reissue.member = data.member
  if (!data.member) ElMessage.warning('未找到该手机号的会员')
}

const doReissue = async () => {
  await reissueCoupon(reissue.member.id, reissue.template_id)
  ElMessage.success('补发成功（留痕）')
  reissueVisible.value = false
  reissue.phone = ''; reissue.member = null; reissue.template_id = null
  await load()
}

const exportRecords = async () => {
  const blob = await exportVerifyRecords()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = 'verify_records.csv'
  a.click()
  URL.revokeObjectURL(url)
}

onMounted(load)
</script>

<template>
  <div>
    <div style="margin-bottom: 12px; display: flex; gap: 8px">
      <el-select v-model="filterType" placeholder="订单类型" clearable style="width: 140px" @change="load">
        <el-option label="堂食" value="dine_in" />
        <el-option label="打包" value="takeaway" />
      </el-select>
      <el-select v-model="filterStatus" placeholder="状态" clearable style="width: 140px" @change="load">
        <el-option label="待支付" value="pending_pay" />
        <el-option label="已支付" value="paid" />
        <el-option label="已完成" value="completed" />
        <el-option label="已退款" value="refunded" />
      </el-select>
    </div>

    <el-table :data="orders" border v-loading="loading" row-key="id">
      <el-table-column prop="order_no" label="订单号" width="220" />
      <el-table-column label="类型" width="90">
        <template #default="{ row }">
          <el-tag :type="row.order_type === 'dine_in' ? 'primary' : 'warning'">
            {{ row.order_type === 'dine_in' ? '堂食' : '打包' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="明细" min-width="240">
        <template #default="{ row }">
          <span>{{ row.items.map((i) => `${i.name}x${i.quantity}`).join('，') }}</span>
        </template>
      </el-table-column>
      <el-table-column label="总额" width="100">
        <template #default="{ row }">¥{{ (row.total_amount / 100).toFixed(2) }}</template>
      </el-table-column>
      <el-table-column label="支付" width="150">
        <template #default="{ row }">
          <span v-if="row.balance_paid">余额 ¥{{ (row.balance_paid / 100).toFixed(2) }}</span>
          <span v-if="row.balance_paid && row.wechat_paid"> + </span>
          <span v-if="row.wechat_paid">微信 ¥{{ (row.wechat_paid / 100).toFixed(2) }}</span>
          <span v-if="!row.balance_paid && !row.wechat_paid">—</span>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="statusType(row.status)">{{ statusText(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="300">
        <template #default="{ row }">
          <template v-if="row.status === 'pending_pay'">
            <el-button link type="warning" @click="mockPaid(row)">模拟收款(开发)</el-button>
            <el-button link type="danger" @click="close(row)">关闭订单</el-button>
          </template>
          <el-button v-if="row.status === 'paid'" link type="success" @click="complete(row)">完成</el-button>
          <el-button v-if="['paid', 'completed'].includes(row.status)" link type="danger" @click="refund(row)">退款</el-button>
          <el-button v-if="['paid', 'completed'].includes(row.status)" link type="primary" @click="print(row)">打印</el-button>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listOrders, completeOrder, refundOrder, printOrder, closeOrder, mockOrderPaid } from '../api/shop'
import request from '../api/request'

const orders = ref([])
const loading = ref(false)
const filterType = ref('')
const filterStatus = ref('')

const statusText = (s) => ({
  pending_pay: '待支付', paid: '已支付', completed: '已完成', refunded: '已退款', closed: '已关闭',
}[s] || s)
const statusType = (s) => ({
  pending_pay: 'info', paid: 'primary', completed: 'success', refunded: 'danger', closed: 'info',
}[s] || 'info')

const load = async () => {
  loading.value = true
  try {
    const data = await listOrders({
      order_type: filterType.value || undefined,
      status: filterStatus.value || undefined,
    })
    orders.value = data.items
  } finally { loading.value = false }
}

const complete = async (row) => {
  const data = await completeOrder(row.id)
  // 后端返回实际赠券结果（有配置赠券商品且订单归属会员时才会赠券）
  ElMessage.success(data.message || '订单已完成')
  await load()
}

const refund = async (row) => {
  await ElMessageBox.confirm(
    `确认退款 ¥${(row.total_amount / 100).toFixed(2)}？余额原路退回；已赠活动券将作废（阶段四），积分需手动扣回。`,
    '订单退款', { type: 'warning' }
  )
  await refundOrder(row.id)
  ElMessage.success('已退款（已留痕）')
  await load()
}

const print = async (row) => {
  const data = await printOrder(row.id)
  ElMessage.success(`已推送后厨打印（任务 #${data.job_id}）`)
}

const mockPaid = async (row) => {
  await ElMessageBox.confirm(
    `【开发环境】将订单 ${row.order_no} 标记为微信已收款 ¥${(row.total_amount / 100).toFixed(2)}？`,
    '模拟收款', { type: 'warning' }
  )
  await mockOrderPaid(row.id)
  ElMessage.success('已模拟支付成功')
  await load()
}

const close = async (row) => {
  await ElMessageBox.confirm(
    `关闭待支付订单 ${row.order_no}？库存将归还。`, '关闭订单', { type: 'warning' }
  )
  await closeOrder(row.id)
  ElMessage.success('订单已关闭')
  await load()
}

onMounted(load)
</script>

<template>
  <div>
    <div style="margin-bottom: 12px; display: flex; gap: 8px; align-items: center">
      <el-radio-group v-model="seatType" @change="load">
        <el-radio-button value="dining">堂食坐席</el-radio-button>
        <el-radio-button value="activity">活动区坐席</el-radio-button>
      </el-radio-group>
      <el-select
        v-if="seatType === 'activity'" v-model="filterGroup" placeholder="全部分组"
        clearable style="width: 160px" @change="load"
      >
        <el-option v-for="g in groups" :key="g.id" :label="g.name" :value="g.id" />
      </el-select>
      <el-button type="primary" @click="openCreate">新增{{ seatType === 'activity' ? '活动区' : '堂食' }}坐席</el-button>
      <el-button v-if="seatType === 'activity'" :disabled="!selected.length" @click="openMove">
        批量迁移分组（已选 {{ selected.length }}）
      </el-button>
    </div>

    <el-table :data="seats" border v-loading="loading" @selection-change="(rows) => (selected = rows)">
      <el-table-column v-if="seatType === 'activity'" type="selection" width="45" />
      <el-table-column prop="seq" label="编号" width="80" />
      <el-table-column prop="name" label="坐席名称" width="140" />
      <el-table-column v-if="seatType === 'activity'" label="所属分组" width="140">
        <template #default="{ row }">{{ groupName(row.group_id) }}</template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="row.is_enabled ? 'success' : 'info'">{{ row.is_enabled ? '启用' : '停用' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="二维码" min-width="300">
        <template #default="{ row }">
          <div style="display: flex; align-items: center; gap: 12px">
            <img
              v-if="qrImages[row.id]"
              :src="qrImages[row.id]"
              style="width: 72px; height: 72px; border: 1px solid #eee"
              :alt="row.name"
            />
            <div v-else class="qr-placeholder">生成中…</div>
            <span style="color: #999; font-size: 12px; word-break: break-all">{{ row.qr_url }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="260">
        <template #default="{ row }">
          <el-button link type="primary" @click="printSeat(row)">打印</el-button>
          <el-button link type="warning" @click="resetToken(row)">重置二维码</el-button>
          <el-button v-if="seatType === 'activity'" link type="primary" @click="openMoveOne(row)">迁移</el-button>
          <el-button link :type="row.is_enabled ? 'danger' : 'success'" @click="toggle(row)">
            {{ row.is_enabled ? '停用' : '启用' }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <!-- 新增坐席 -->
    <el-dialog v-model="visible" :title="`新增${seatType === 'activity' ? '活动区' : '堂食'}坐席`" width="400px">
      <el-form label-width="90px">
        <el-form-item label="坐席名称">
          <el-input v-model="name" :placeholder="seatType === 'activity' ? '如：活动区1号' : '桌号，如 A01'" />
        </el-form-item>
        <el-form-item v-if="seatType === 'activity'" label="所属分组">
          <el-select v-model="createForm.group_id" style="width: 100%" placeholder="必选（活动区坐席必须归属分组）">
            <el-option v-for="g in enabledGroups" :key="g.id" :label="g.name" :value="g.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="visible = false">取消</el-button>
        <el-button type="primary" @click="save">创建</el-button>
      </template>
    </el-dialog>

    <!-- 批量迁移 -->
    <el-dialog v-model="moveVisible" title="迁移到分组" width="380px">
      <el-select v-model="moveTarget" style="width: 100%" placeholder="选择目标分组">
        <el-option v-for="g in enabledGroups" :key="g.id" :label="g.name" :value="g.id" />
      </el-select>
      <template #footer>
        <el-button @click="moveVisible = false">取消</el-button>
        <el-button type="primary" @click="doMove">迁移</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import QRCode from 'qrcode'
import {
  listSeats, listGroups, createSeat, updateSeat, resetSeatToken, batchMoveSeats,
} from '../api/shop'

const seatType = ref('dining')
const seats = ref([])
const groups = ref([])
const loading = ref(false)
const visible = ref(false)
const moveVisible = ref(false)
const name = ref('')
const createForm = reactive({ group_id: null })
const filterGroup = ref(null)
const selected = ref([])
const moveTarget = ref(null)
const moveSeatIds = ref([])
// 二维码以 dataURL 图片渲染（canvas ref 在表格重渲染时不可靠）
const qrImages = reactive({})

const enabledGroups = computed(() => groups.value.filter((g) => g.status === 'enabled'))
const groupName = (id) => groups.value.find((g) => g.id === id)?.name || id

const load = async () => {
  loading.value = true
  try {
    groups.value = await listGroups()
    seats.value = await listSeats(seatType.value, filterGroup.value || 0)
    // 预生成 dataURL（异步，完成后表格内 img 自动显示）
    await Promise.all(seats.value.map(async (s) => {
      try {
        qrImages[s.id] = await QRCode.toDataURL(s.qr_url, { width: 144, margin: 1 })
      } catch (e) {
        console.error('[qr] 生成失败', s.id, e)
      }
    }))
  } finally { loading.value = false }
}

const openCreate = () => {
  name.value = ''
  createForm.group_id = null
  visible.value = true
}

const save = async () => {
  if (!name.value.trim()) return ElMessage.warning('请输入坐席名称')
  if (seatType.value === 'activity' && !createForm.group_id) {
    return ElMessage.warning('活动区坐席必须归属分组（需求 §4.1.8）')
  }
  await createSeat({
    name: name.value,
    group_id: seatType.value === 'activity' ? createForm.group_id : undefined,
  })
  ElMessage.success('创建成功（已留痕）')
  visible.value = false
  await load()
}

const openMove = () => {
  moveSeatIds.value = selected.value.map((s) => s.id)
  moveTarget.value = null
  moveVisible.value = true
}

const openMoveOne = (row) => {
  moveSeatIds.value = [row.id]
  moveTarget.value = null
  moveVisible.value = true
}

const doMove = async () => {
  if (!moveTarget.value) return ElMessage.warning('请选择目标分组')
  const result = await batchMoveSeats(moveSeatIds.value, moveTarget.value)
  ElMessage.success(result.message)
  moveVisible.value = false
  await load()
}

const printSeat = (row) => {
  const w = window.open('', '_blank', 'width=420,height=560')
  w.document.write(`
    <html><body style="text-align:center;font-family:sans-serif">
      <h2>${row.name}</h2>
      <div id="qr"></div>
      <p>请使用微信扫码点餐</p>
      <script src="https://cdn.jsdelivr.net/npm/qrcode@1.5.3/build/qrcode.min.js"><\/script>
      <script>QRCode.toCanvas(document.createElement('canvas'),'${row.qr_url}').then(c=>document.getElementById('qr').appendChild(c))<\/script>
    </body></html>`)
  w.document.close()
  setTimeout(() => w.print(), 800)
}

const resetToken = async (row) => {
  await ElMessageBox.confirm(
    `重置后「${row.name}」旧二维码立即失效，需重新打印张贴。确认重置？`, '重置二维码', { type: 'warning' }
  )
  await resetSeatToken(row.id)
  ElMessage.success('已重置（已留痕）')
  await load()
}

const toggle = async (row) => {
  await updateSeat(row.id, { is_enabled: !row.is_enabled })
  await load()
}

onMounted(load)
</script>
<style scoped>
.qr-placeholder {
  width: 72px; height: 72px; border: 1px dashed #ddd; border-radius: 4px;
  display: flex; align-items: center; justify-content: center;
  color: #bbb; font-size: 12px;
}
</style>

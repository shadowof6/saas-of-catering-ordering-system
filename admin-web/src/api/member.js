import request from './request'

// 会员管理（T3-02）
export const listMembers = (params) => request.get('/members', { params })
export const adjustPoints = (id, data) => request.post(`/members/${id}/points-adjust`, data)
export const batchAdjustPoints = (data) => request.post('/members/points-batch-adjust', data)
export const listLevels = () => request.get('/member-levels')
export const createLevel = (data) => request.post('/member-levels', data)
export const assignLevel = (memberId, levelId) =>
  request.post(`/members/${memberId}/level`, { level_id: levelId })

// 储值套餐（T3-03）
export const listPackages = () => request.get('/recharge-packages')
export const createPackage = (data) => request.post('/recharge-packages', data)
export const updatePackage = (id, data) => request.patch(`/recharge-packages/${id}`, data)

// 期初积分迁移（T3-04）
export const importInitialPoints = (rows) => request.post('/initial-points/import', { rows })
export const listInitialPoints = () => request.get('/initial-points')

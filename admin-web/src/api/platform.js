import request from './request'

// 平台管理员接口（T1-01 租户管理）
export const login = (data) => request.post('/auth/login', data)
export const listTenants = () => request.get('/platform/tenants')
export const createTenant = (data) => request.post('/platform/tenants', data)
export const updateTenant = (id, data) => request.patch(`/platform/tenants/${id}`, data)
export const deleteTenant = (id) => request.delete(`/platform/tenants/${id}`)

// 门店配置（T1-02 门店活动总开关）
export const getStoreConfig = () => request.get('/store/config')
export const updateStoreConfig = (data) => request.put('/store/config', data)

// 子账号管理（T1-04，店长专用）
export const listAccounts = () => request.get('/accounts')
export const createAccount = (data) => request.post('/accounts', data)
export const updateAccount = (id, data) => request.patch(`/accounts/${id}`, data)
export const resetPassword = (id, newPassword) =>
  request.post(`/accounts/${id}/reset-password`, { new_password: newPassword })

import request from './request'

// 商品分类（T2-01）
export const listCategories = () => request.get('/categories')
export const createCategory = (data) => request.post('/categories', data)
export const updateCategory = (id, data) => request.patch(`/categories/${id}`, data)
export const deleteCategory = (id) => request.delete(`/categories/${id}`)

// 商品管理（T2-02）
export const listProducts = (categoryId = 0) =>
  request.get('/products', { params: categoryId ? { category_id: categoryId } : {} })
export const createProduct = (data) => request.post('/products', data)
export const updateProduct = (id, data) => request.patch(`/products/${id}`, data)

// 坐席管理（T2-03 堂食 / T4-01 活动区）
export const listSeats = (type = 'dining', groupId = 0) =>
  request.get('/seats', { params: { type, group_id: groupId || undefined } })
export const createSeat = (data) => request.post('/seats', data)
export const updateSeat = (id, data) => request.patch(`/seats/${id}`, data)
export const resetSeatToken = (id) => request.post(`/seats/${id}/reset-token`)
export const batchMoveSeats = (seatIds, targetGroupId) =>
  request.post('/seats/batch-move', { seat_ids: seatIds, target_group_id: targetGroupId })

// 活动分组管理（T4-01）
export const listGroups = () => request.get('/activity-groups')
export const createGroup = (data) => request.post('/activity-groups', data)
export const updateGroup = (id, data) => request.patch(`/activity-groups/${id}`, data)
export const deleteGroup = (id) => request.delete(`/activity-groups/${id}`)

// 订单管理（T2-09）
export const listOrders = (params) => request.get('/orders', { params })
export const completeOrder = (id) => request.post(`/orders/${id}/complete`)
export const refundOrder = (id) => request.post(`/orders/${id}/refund`)
export const printOrder = (id) => request.post(`/orders/${id}/print`)
export const closeOrder = (id) => request.post(`/orders/${id}/close`)
export const mockOrderPaid = (id) => request.post(`/orders/${id}/mock-paid`)

// 券模板（赠券配置用）
export const listCouponTemplates = () => request.get('/coupon-templates')

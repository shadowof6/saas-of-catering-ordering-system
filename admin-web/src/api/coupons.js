import request from './request'

// 券类型（T4-03）
export const listCouponTypes = () => request.get('/coupon-types')
export const createCouponType = (d) => request.post('/coupon-types', d)
export const updateCouponType = (id, d) => request.patch(`/coupon-types/${id}`, d)
export const deleteCouponType = (id) => request.delete(`/coupon-types/${id}`)

// 券模板（T4-04）
export const listCouponTemplates = () => request.get('/coupon-templates')
export const createCouponTemplate = (d) => request.post('/coupon-templates', d)
export const updateCouponTemplate = (id, d) => request.patch(`/coupon-templates/${id}`, d)

// 活动券管理（T4-06）
export const listCoupons = (params) => request.get('/coupons', { params })
export const voidCoupon = (couponId) => request.post('/coupons/void', { coupon_id: couponId })
export const reissueCoupon = (memberId, templateId) =>
  request.post('/verify/reissue', { member_id: memberId, template_id: templateId })
export const exportVerifyRecords = () => request.get('/verify/records/export', { responseType: 'blob' })

// 门店活动发布（T4-08）
export const listActivities = () => request.get('/activities')
export const createActivity = (d) => request.post('/activities', d)
export const updateActivity = (id, d) => request.patch(`/activities/${id}`, d)

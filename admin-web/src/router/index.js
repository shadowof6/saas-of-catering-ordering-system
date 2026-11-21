import { createRouter, createWebHashHistory } from 'vue-router'

const routes = [
  { path: '/login', component: () => import('../views/Login.vue') },
  {
    path: '/',
    component: () => import('../layout/AdminLayout.vue'),
    redirect: () => {
      // 按角色落地：平台管理员→商家管理；商家店长→商品管理（T1-04 权限隔离）
      return localStorage.getItem('role') === 'platform_admin' ? '/tenants' : '/products'
    },
    children: [
      { path: 'tenants', component: () => import('../views/TenantList.vue'), meta: { title: '商家管理', platform: true } },
      { path: 'store-config', component: () => import('../views/StoreConfig.vue'), meta: { title: '门店配置', merchant: true } },
      { path: 'accounts', component: () => import('../views/Accounts.vue'), meta: { title: '子账号管理', merchant: true } },
      { path: 'members', component: () => import('../views/Members.vue'), meta: { title: '会员管理', merchant: true } },
      { path: 'recharge-packages', component: () => import('../views/RechargePackages.vue'), meta: { title: '储值套餐', merchant: true } },
      { path: 'initial-points', component: () => import('../views/InitialPoints.vue'), meta: { title: '期初积分', merchant: true } },
      { path: 'coupon-types', component: () => import('../views/CouponTypes.vue'), meta: { title: '券类型', merchant: true } },
      { path: 'coupon-templates', component: () => import('../views/CouponTemplates.vue'), meta: { title: '券模板', merchant: true } },
      { path: 'coupons-admin', component: () => import('../views/CouponsAdmin.vue'), meta: { title: '活动券管理', merchant: true } },
      { path: 'activities', component: () => import('../views/Activities.vue'), meta: { title: '门店活动', merchant: true } },
      { path: 'categories', component: () => import('../views/Categories.vue'), meta: { title: '商品分类', merchant: true } },
      { path: 'products', component: () => import('../views/Products.vue'), meta: { title: '商品管理', merchant: true } },
      { path: 'seats', component: () => import('../views/Seats.vue'), meta: { title: '坐席管理', merchant: true } },
      { path: 'activity-groups', component: () => import('../views/ActivityGroups.vue'), meta: { title: '活动分组', merchant: true } },
      { path: 'orders', component: () => import('../views/Orders.vue'), meta: { title: '订单管理', merchant: true } },
      { path: 'logs', component: () => import('../views/OperationLogs.vue'), meta: { title: '操作日志' } },
    ],
  },
]

const router = createRouter({ history: createWebHashHistory(), routes })

router.beforeEach((to) => {
  const role = localStorage.getItem('role')
  if (to.path !== '/login' && !localStorage.getItem('token')) return '/login'
  // 服务员仅使用核销小程序，不开放 Web 后台（与后端角色权限一致）
  if (to.path !== '/login' && role === 'merchant_staff') {
    localStorage.removeItem('token')
    localStorage.removeItem('role')
    return '/login'
  }
  // 页面级角色隔离：平台页店长不可见，商家页平台管理员不可见
  if (to.meta?.platform && role !== 'platform_admin') return '/products'
  if (to.meta?.merchant && role !== 'merchant_owner') return '/tenants'
})

export default router

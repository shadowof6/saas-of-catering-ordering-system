// ===== 商家租户配置（方案B：一商一小程序/H5） =====
// 构建时注入：VITE_TENANT_ID=2 npm run build:h5
// 未注入时默认商家 1。生产发布由模板授权流水线按商家写入。
export const TENANT_ID = Number(import.meta.env.VITE_TENANT_ID) || 1

// API 地址：H5 同源部署走相对路径；微信小程序填后端完整地址
// #ifdef H5
export const API_BASE = '/api/v1'
// #endif
// #ifndef H5
export const API_BASE = 'http://localhost:8000/api/v1'
// #endif

// 静态资源（商品图片）主机：H5 同源；小程序用完整地址
// #ifdef H5
export const STATIC_HOST = ''
// #endif
// #ifndef H5
export const STATIC_HOST = 'http://localhost:8000'
// #endif

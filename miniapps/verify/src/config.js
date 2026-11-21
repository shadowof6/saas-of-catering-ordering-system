// ===== 核销端配置（方案B：一商一小程序） =====
// 核销端登录需要租户上下文（对应后端 tenant.id）
export const TENANT_ID = Number(import.meta.env.VITE_TENANT_ID) || 1

// API 地址：H5 同源部署走相对路径；微信小程序填后端完整地址
// #ifdef H5
export const API_BASE = '/api/v1'
// #endif
// #ifndef H5
export const API_BASE = 'http://localhost:8000/api/v1'
// #endif

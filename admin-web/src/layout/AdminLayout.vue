<template>
  <el-container style="height: 100%">
    <el-aside width="220px" style="background: #001529">
      <div class="logo">SaaS 餐饮私域平台</div>
      <el-menu
        background-color="#001529" text-color="#bbbbbb" active-text-color="#ffffff"
        :default-active="$route.path" router
      >
        <el-menu-item v-if="isPlatform" index="/tenants">商家管理</el-menu-item>
        <template v-if="!isPlatform">
          <el-menu-item index="/categories">商品分类</el-menu-item>
          <el-menu-item index="/products">商品管理</el-menu-item>
          <el-menu-item index="/seats">坐席管理</el-menu-item>
          <el-menu-item index="/activity-groups">活动分组</el-menu-item>
          <el-menu-item index="/orders">订单管理</el-menu-item>
          <el-menu-item index="/coupon-types">券类型</el-menu-item>
          <el-menu-item index="/coupon-templates">券模板</el-menu-item>
          <el-menu-item index="/coupons-admin">活动券管理</el-menu-item>
          <el-menu-item index="/activities">门店活动</el-menu-item>
          <el-menu-item index="/members">会员管理</el-menu-item>
          <el-menu-item index="/recharge-packages">储值套餐</el-menu-item>
          <el-menu-item index="/initial-points">期初积分</el-menu-item>
          <el-menu-item index="/store-config">门店配置</el-menu-item>
          <el-menu-item index="/accounts">子账号管理</el-menu-item>
        </template>
        <el-menu-item index="/logs">操作日志</el-menu-item>
      </el-menu>
    </el-aside>
    <el-container>
      <el-header style="display: flex; align-items: center; justify-content: flex-end; border-bottom: 1px solid #eee">
        <el-button link type="danger" @click="logout">退出登录</el-button>
      </el-header>
      <el-main><router-view /></el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { computed } from 'vue'

// 平台管理员：商家管理；商家店长：门店配置（角色隔离，与后端权限一致）
const isPlatform = computed(() => localStorage.getItem('role') === 'platform_admin')

const logout = () => {
  localStorage.removeItem('token')
  localStorage.removeItem('role')
  window.location.hash = '#/login'
}
</script>

<style scoped>
.logo { color: #fff; font-size: 16px; font-weight: 600; padding: 20px 16px; }
</style>

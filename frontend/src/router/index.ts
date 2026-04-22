import { createRouter, createWebHashHistory } from 'vue-router'

const router = createRouter({
  history: createWebHashHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      component: () => import('@/layouts/AppLayout.vue'),
      children: [
        {
          path: '',
          name: 'overview',
          component: () => import('@/views/Overview.vue'),
          meta: { title: '仪表盘' }
        },
        {
          path: 'register-task',
          name: 'register-task',
          component: () => import('@/views/RegisterTask.vue'),
          meta: { title: '注册任务' }
        },
        {
          path: 'keepalive-task',
          name: 'keepalive-task',
          component: () => import('@/views/KeepaliveTask.vue'),
          meta: { title: '自动保活' }
        },
        {
          path: 'accounts',
          name: 'accounts',
          component: () => import('@/views/Accounts.vue'),
          meta: { title: '账号库' }
        },
        {
          path: 'keepalive-history',
          name: 'keepalive-history',
          component: () => import('@/views/KeepaliveHistory.vue'),
          meta: { title: '保活记录' }
        },
        {
          path: 'settings/mail',
          name: 'settings-mail',
          component: () => import('@/views/settings/MailSettings.vue'),
          meta: { title: '邮箱设置' }
        },
        {
          path: 'settings/teams',
          name: 'settings-teams',
          component: () => import('@/views/settings/TeamsSettings.vue'),
          meta: { title: 'Team 管理' }
        },
        {
          path: 'settings/proxy',
          name: 'settings-proxy',
          component: () => import('@/views/settings/ProxySettings.vue'),
          meta: { title: '网络代理' }
        },
        {
          path: 'settings/oauth',
          name: 'settings-oauth',
          component: () => import('@/views/settings/OAuthSettings.vue'),
          meta: { title: 'OAuth / Codex' }
        },
        {
          path: 'settings/cpa',
          name: 'settings-cpa',
          component: () => import('@/views/settings/CpaSettings.vue'),
          meta: { title: 'CPA 推送' }
        },
        {
          path: 'settings/webhooks',
          name: 'settings-webhooks',
          component: () => import('@/views/settings/WebhookSettings.vue'),
          meta: { title: 'Webhook 通知' }
        },
        {
          path: 'settings/keepalive',
          name: 'settings-keepalive',
          component: () => import('@/views/settings/KeepaliveSettings.vue'),
          meta: { title: '保活参数配置' }
        },
        {
          path: 'settings/sms',
          name: 'settings-sms',
          component: () => import('@/views/settings/SmsSettings.vue'),
          meta: { title: '手机验证' }
        }
      ]
    }
  ]
})

export default router

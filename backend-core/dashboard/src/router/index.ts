import { createRouter, createWebHistory } from 'vue-router'
import { DEV_MODE, useAuthStore } from 'src/stores/auth'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      component: () => import('../layouts/MainLayout.vue'),
      children: [
        {
          path: '',
          name: 'home',
          component: () => import('../views/HomeView.vue')
        },
        {
          path: '/design',
          name: 'design',
          component: () => import('../views/DesignStudioView.vue')
        },
        {
          path: '/crm',
          name: 'crm',
          component: () => import('../views/CrmView.vue')
        },
        {
          path: '/timeline',
          name: 'timeline',
          component: () => import('../views/TimelineView.vue')
        },
        {
          path: '/materials',
          name: 'materials',
          component: () => import('../views/MaterialsView.vue')
        },
        {
          path: '/budget',
          name: 'budget',
          component: () => import('../views/BudgetView.vue')
        },
        {
          path: '/resources',
          name: 'resources',
          component: () => import('../views/ResourcesView.vue')
        },
        {
          path: '/compliance',
          name: 'compliance',
          component: () => import('../views/ComplianceView.vue')
        },
        {
          path: '/punch-list',
          name: 'punch-list',
          component: () => import('../views/PunchListView.vue')
        },
        {
          path: '/plants',
          name: 'plants',
          component: () => import('../views/ModelLibraryView.vue'),
          props: { kind: 'plant' }
        },
        {
          path: '/furniture',
          name: 'furniture',
          component: () => import('../views/ModelLibraryView.vue'),
          props: { kind: 'furniture' }
        }
      ]
    },
    {
      // The login pages (SenseCraft's), open without signing in; the links in the
      // login emails point at /confirm and /reset_pass.
      path: '/',
      component: () => import('../layouts/AuthLayout.vue'),
      meta: { public: true },
      children: [
        { path: '/signin', name: 'signin', component: () => import('../views/SignInView.vue') },
        { path: '/register', name: 'register', component: () => import('../views/RegisterView.vue') },
        { path: '/confirm', name: 'confirm_registration', component: () => import('../views/ConfirmRegistrationView.vue') },
        { path: '/confirmPassword', name: 'confirm_password', component: () => import('../views/ConfirmPasswordView.vue') },
        { path: '/reset_pass', name: 'reset_pass', component: () => import('../views/ResetPasswordView.vue') }
      ]
    },
    { path: '/login', redirect: '/signin' }
  ]
})

// Everything else needs a signed-in user (not on the Vite dev server, VITE_DEV_MODE).
router.beforeEach(async to => {
  if (DEV_MODE || to.matched.some(r => r.meta.public)) return true
  if (await useAuthStore().ensureLoginUser()) return true
  return { name: 'signin', query: to.fullPath === '/' ? {} : { redirect: to.fullPath } }
})

export default router

import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import RescueWorkbench from '@/views/RescueWorkbench.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/rescue_dispatch', name: 'rescue-dispatch', component: RescueWorkbench },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router

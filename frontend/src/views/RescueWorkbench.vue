<template>
  <section class="page" data-module="rescue_dispatch">
    <header class="page-head">
      <div>
        <h2>风险救护候办</h2>
        <p class="page-desc">
          救护值班员按紧急度办理高风险单，选中风险单直接发出救护邀约；同一风险点只保留一项有效出勤安排，
          已出发的救护班不会被重复派车。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="refresh-worklist" type="button" @click="reload()">刷新候办</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">候办风险单</span>
        <strong class="stat-value" data-testid="stat-total">{{ worklist.total }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待发出邀约</span>
        <strong class="stat-value" data-testid="stat-waiting">{{ worklist.waiting }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">在途出勤</span>
        <strong class="stat-value" data-testid="stat-progress">{{ worklist.in_progress }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">仍需派人（交班）</span>
        <strong class="stat-value" data-testid="stat-handover">{{ handover.total }}</strong>
      </article>
    </div>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>
    <p v-if="noticeMessage" class="notice-text" role="status">{{ noticeMessage }}</p>

    <h3>候办风险单（按紧急度排序）</h3>
    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>评估编号</th><th>古树编号</th><th>紧急度</th><th>巡护范围</th><th>风险位置</th>
          <th>主要风险</th><th>回报来源</th><th>出勤状态</th><th>办理</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="item in worklist.items"
          :key="String(item.risk.id)"
          :data-testid="`worklist-row-${item.risk.评估编号}`"
          :data-status="String(item.risk.status)"
        >
          <td>{{ item.risk.评估编号 }}</td>
          <td>{{ item.risk.古树编号 }}</td>
          <td>
            <span :class="['urgency-badge', item.risk.紧急度 === '高' ? 'urgency-high' : 'urgency-mid']">
              {{ item.risk.紧急度 || '中' }}
            </span>
          </td>
          <td>{{ item.risk.巡护范围 || '未划分' }}</td>
          <td>{{ item.risk.风险位置 || '待登记' }}</td>
          <td>{{ item.risk.折枝风险 || item.risk.倒伏风险 }}</td>
          <td>{{ item.risk.回报来源 || '常规评估' }}</td>
          <td>
            <template v-if="item.dispatch">
              <span class="dispatch-status" :data-testid="`status-${item.risk.评估编号}`">
                {{ item.dispatch.状态 }}（{{ item.dispatch.救护资格单编号 }}）
              </span>
              <div class="muted-text">司机：{{ item.dispatch.司机 || '待应答' }} ｜ 现场：{{ item.dispatch.实际现场 || '待回传' }}</div>
            </template>
            <span v-else-if="item.dispatch_history.length" class="muted-text" :data-testid="`status-${item.risk.评估编号}`">
              已处置，资格单 {{ item.dispatch_history[item.dispatch_history.length - 1].救护资格单编号 }} 已接续改派
            </span>
            <span v-else class="muted-text" :data-testid="`status-${item.risk.评估编号}`">待发出救护邀约</span>
          </td>
          <td class="row-actions">
            <button
              v-if="!item.dispatch && item.risk.status === '风险较高'"
              class="btn primary"
              type="button"
              :data-testid="`invite-${item.risk.评估编号}`"
              :disabled="busy"
              @click="sendInvite(item)"
            >
              发出救护邀约
            </button>
            <button
              v-else-if="item.dispatch"
              class="btn"
              type="button"
              :data-testid="`open-${item.risk.评估编号}`"
              @click="openTicket(item.dispatch!.id)"
            >
              查看派工详情
            </button>
            <span v-else class="muted-text">—</span>
          </td>
        </tr>
        <tr v-if="!worklist.items.length">
          <td colspan="9" class="empty-state">暂无待办理的高风险单</td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="activeTicket" class="ticket-panel" data-testid="ticket-panel">
      <div class="ticket-head">
        <h3>派工详情 ｜ {{ activeTicket.救护资格单编号 }}</h3>
        <button class="btn ghost" type="button" @click="activeTicket = null">关闭</button>
      </div>
      <dl class="ticket-grid">
        <div><dt>当前处置对象</dt><dd>{{ activeTicket.评估编号 }}（{{ activeTicket.古树编号 }}）</dd></div>
        <div><dt>资格单状态</dt><dd data-testid="ticket-status">{{ activeTicket.状态 }}</dd></div>
        <div><dt>授权巡护范围</dt><dd>{{ activeTicket.授权范围 }}</dd></div>
        <div><dt>实际负责现场</dt><dd>{{ activeTicket.实际现场 || '待回传' }}</dd></div>
        <div><dt>司机 / 车辆</dt><dd>{{ activeTicket.司机 || '待应答' }} ｜ {{ activeTicket.车辆 || '待应答' }}</dd></div>
        <div><dt>邀约 / 出车时间</dt><dd>{{ activeTicket.邀约时间 }} ｜ {{ activeTicket.出车时间 || '未出车' }}</dd></div>
      </dl>

      <div v-if="activeTicket.改派记录?.length" class="ticket-sub">
        <h4>接续改派记录（原处置对象保留可查）</h4>
        <ul>
          <li v-for="(log, index) in activeTicket.改派记录" :key="index">
            {{ log.改派时间 }} ｜ {{ log.评估编号 }}（{{ log.风险位置 }}）｜ {{ log.原因 }}
          </li>
        </ul>
      </div>
      <div v-if="activeTicket.闭环记录?.length" class="ticket-sub">
        <h4>闭环记录</h4>
        <ul>
          <li v-for="(log, index) in activeTicket.闭环记录" :key="index">
            {{ log.时间 }} ｜ {{ log.结果 }}（当时资格单状态：{{ log.资格单状态 }}）
          </li>
        </ul>
      </div>

      <div class="ticket-actions">
        <button
          v-if="activeTicket.状态 === '待应答'"
          class="btn primary"
          type="button"
          data-testid="depart-btn"
          :disabled="busy"
          @click="depart"
        >
          应答并出车
        </button>
        <button
          v-if="activeTicket.状态 === '已出车'"
          class="btn"
          type="button"
          data-testid="reassign-btn"
          :disabled="busy"
          @click="openReassign"
        >
          出车途中接续改派
        </button>
        <button
          v-if="activeTicket.状态 === '已出车'"
          class="btn"
          type="button"
          data-testid="arrive-btn"
          :disabled="busy"
          @click="arrive"
        >
          登记抵达
        </button>
        <button
          v-if="activeTicket.状态 !== '已收班'"
          class="btn"
          type="button"
          data-testid="site-btn"
          :disabled="busy"
          @click="reportSite"
        >
          回传实际现场
        </button>
        <button
          v-if="activeTicket.状态 !== '已收班'"
          class="btn"
          type="button"
          data-testid="close-btn"
          :disabled="busy"
          @click="closeTicket"
        >
          收班
        </button>
      </div>
    </div>

    <h3 style="margin-top:24px;">风险评估交班记录（仍需派人的报案）</h3>
    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr><th>评估编号</th><th>古树编号</th><th>巡护范围</th><th>风险位置</th><th>紧急度</th><th>交班说明</th></tr>
      </thead>
      <tbody>
        <tr v-for="row in handover.items" :key="String(row.风险评估ID)" :data-testid="`handover-row-${row.评估编号}`">
          <td>{{ row.评估编号 }}</td>
          <td>{{ row.古树编号 }}</td>
          <td>{{ row.巡护范围 }}</td>
          <td>{{ row.风险位置 }}</td>
          <td>{{ row.紧急度 }}</td>
          <td>{{ row.原因 }}</td>
        </tr>
        <tr v-if="!handover.items.length">
          <td colspan="6" class="empty-state">当前高风险单均已有有效出勤安排，无待派人报案</td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showReassign" class="modal-backdrop" data-testid="reassign-modal">
      <form class="modal" @submit.prevent="confirmReassign">
        <h3>授权巡护范围内接续改派</h3>
        <p class="muted-text">
          当前救护班授权范围：{{ activeTicket?.授权范围 }}。只能改派到同一巡护范围、且尚无有效出勤的高风险单。
        </p>
        <label class="create-field">
          <span>接续处置风险单</span>
          <select v-model="reassignRiskId" data-testid="reassign-select" required>
            <option value="" disabled>请选择风险单</option>
            <option
              v-for="item in reassignCandidates"
              :key="String(item.risk.id)"
              :value="item.risk.id"
            >
              {{ item.risk.评估编号 }} ｜ {{ item.risk.风险位置 }} ｜ {{ item.risk.紧急度 }}紧急度
            </option>
          </select>
        </label>
        <label class="create-field">
          <span>改派原因</span>
          <input v-model="reassignReason" data-testid="reassign-reason" placeholder="如：原风险处置完成，新风险升高" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showReassign = false">取消</button>
          <button class="btn primary" type="submit" data-testid="reassign-confirm" :disabled="busy">
            确认接续改派
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ worklist.total }} 张候办风险单，资格单按处置对象全程保留</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  arriveDispatch,
  closeDispatch,
  departDispatch,
  fetchHandover,
  fetchTicket,
  fetchWorklist,
  inviteRescue,
  reassignDispatch,
  reportDispatchSite,
} from '@/api/rescue-dispatch'
import type { DispatchTicket, HandoverResult, WorklistItem, WorklistResult } from '@/api/rescue-dispatch'

const worklist = ref<WorklistResult>({ items: [], total: 0, waiting: 0, in_progress: 0 })
const handover = ref<HandoverResult>({ items: [], total: 0 })
const activeTicket = ref<DispatchTicket | null>(null)
const errorMessage = ref('')
const noticeMessage = ref('')
const busy = ref(false)
const showReassign = ref(false)
const reassignRiskId = ref<number | ''>('')
const reassignReason = ref('')

const reassignCandidates = computed<WorklistItem[]>(() =>
  worklist.value.items.filter(
    (item) =>
      item.risk.status === '风险较高' &&
      !item.dispatch &&
      item.risk.巡护范围 === activeTicket.value?.授权范围,
  ),
)

function notify(message: string) {
  noticeMessage.value = message
  window.setTimeout(() => {
    if (noticeMessage.value === message) noticeMessage.value = ''
  }, 4000)
}

async function reload(keepTicket = false) {
  errorMessage.value = ''
  try {
    const [list, hand] = await Promise.all([fetchWorklist(), fetchHandover()])
    worklist.value = list
    handover.value = hand
    if (keepTicket && activeTicket.value) {
      activeTicket.value = await fetchTicket(activeTicket.value.id)
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '候办数据读取失败'
  }
}

async function runWithGuard(action: () => Promise<{ ok: boolean; message: string }>) {
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await action()
    if (!result.ok) {
      errorMessage.value = result.message
      return
    }
    notify(result.message)
    await reload(true)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '救护办理失败'
  } finally {
    busy.value = false
  }
}

function sendInvite(item: WorklistItem) {
  void runWithGuard(() => inviteRescue(Number(item.risk.id)))
}

async function openTicket(id: number) {
  try {
    activeTicket.value = await fetchTicket(id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '派工详情读取失败'
  }
}

function depart() {
  if (!activeTicket.value) return
  void runWithGuard(() =>
    departDispatch(activeTicket.value!.id, '路救驾', '救护-甲01'),
  )
}

function arrive() {
  if (!activeTicket.value) return
  void runWithGuard(() => arriveDispatch(activeTicket.value!.id))
}

function openReassign() {
  reassignRiskId.value = ''
  reassignReason.value = ''
  showReassign.value = true
}

function confirmReassign() {
  if (!activeTicket.value || reassignRiskId.value === '') return
  const ticketId = activeTicket.value.id
  const riskId = Number(reassignRiskId.value)
  showReassign.value = false
  void runWithGuard(() =>
    reassignDispatch(ticketId, riskId, reassignReason.value || '出车途中原风险处置完成，巡护范围内新风险升高'),
  )
}

function reportSite() {
  if (!activeTicket.value) return
  const site = window.prompt('回传车辆实际负责的现场：', activeTicket.value.实际现场)
  if (!site) return
  void runWithGuard(() => reportDispatchSite(activeTicket.value!.id, site))
}

function closeTicket() {
  if (!activeTicket.value) return
  void runWithGuard(async () => {
    const result = await closeDispatch(activeTicket.value!.id)
    if (result.ok) activeTicket.value = null
    return result
  })
}

onMounted(() => {
  void reload()
})
</script>

<style scoped>
.urgency-badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 12px;
}
.urgency-high { background: #fde8e8; color: #b42318; }
.urgency-mid { background: #fef3c7; color: #b45309; }
.muted-text { color: #667085; font-size: 12px; }
.notice-text {
  background: #ecfdf3;
  border: 1px solid #a6f4c5;
  color: #027a48;
  padding: 8px 12px;
  border-radius: 6px;
  font-size: 13px;
}
.dispatch-status { font-weight: 600; color: #1f6feb; }
.ticket-panel {
  margin-top: 20px;
  background: #fff;
  border: 1px solid #e0e0e0;
  border-radius: 10px;
  padding: 16px;
}
.ticket-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.ticket-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin: 12px 0;
}
.ticket-grid dt { font-size: 12px; color: #667085; }
.ticket-grid dd { margin: 2px 0 0; font-size: 13px; }
.ticket-sub h4 { margin: 8px 0 4px; font-size: 13px; }
.ticket-sub ul { margin: 0; padding-left: 18px; font-size: 12px; color: #475467; }
.ticket-actions { display: flex; gap: 8px; margin-top: 12px; flex-wrap: wrap; }
select {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid #d0d5dd;
  border-radius: 6px;
  padding: 8px;
}
</style>

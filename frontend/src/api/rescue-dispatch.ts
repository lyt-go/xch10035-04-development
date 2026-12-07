/** 风险救护候办与救护资格单接口封装。 */
import { request } from './client'

export type DispatchTicket = {
  id: number
  救护资格单编号: string
  风险评估ID: number
  评估编号: string
  古树编号: string
  巡护范围: string
  授权范围: string
  风险位置: string
  实际现场: string
  状态: '待应答' | '已出车' | '已抵达' | '已收班'
  pending: boolean
  司机: string
  车辆: string
  值班员: string
  救护记录ID: number | null
  邀约时间: string
  出车时间: string
  抵达时间: string
  收班时间: string
  改派记录: { 风险评估ID: number; 评估编号: string; 风险位置: string; 改派时间: string; 原因: string }[]
  闭环记录: { 时间: string; 结果: string; 资格单状态: string }[]
  来源回报: string
}

export type WorklistItem = {
  risk: {
    id: number
    status: string
    评估编号: string
    古树编号: string
    倒伏风险: string
    折枝风险: string
    紧急度: string
    巡护范围: string
    风险位置: string
    回报来源: string
    [field: string]: string | number | boolean
  }
  dispatch: DispatchTicket | null
  dispatch_history: DispatchTicket[]
  in_progress: boolean
}

export type WorklistResult = {
  items: WorklistItem[]
  total: number
  waiting: number
  in_progress: number
}

export type HandoverResult = {
  items: {
    风险评估ID: number
    评估编号: string
    古树编号: string
    巡护范围: string
    风险位置: string
    紧急度: string
    倒伏风险: string
    折枝风险: string
    状态: string
    原因: string
  }[]
  total: number
}

type ActionResponse = {
  ok: boolean
  message: string
  entry: DispatchTicket | null
}

async function post(path: string, body: Record<string, unknown> = {}): Promise<ActionResponse> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  if (!response.ok) throw new Error('救护办理请求失败')
  return (await response.json()) as ActionResponse
}

export async function fetchWorklist(): Promise<WorklistResult> {
  const response = await request('/api/rescue-dispatch/worklist')
  if (!response.ok) throw new Error('风险救护候办读取失败')
  return (await response.json()) as WorklistResult
}

export async function fetchHandover(): Promise<HandoverResult> {
  const response = await request('/api/rescue-dispatch/handover')
  if (!response.ok) throw new Error('交班记录读取失败')
  return (await response.json()) as HandoverResult
}

export async function fetchTicket(id: number): Promise<DispatchTicket> {
  const response = await request(`/api/rescue-dispatch/${id}`)
  if (!response.ok) throw new Error('派工详情读取失败')
  return (await response.json()) as DispatchTicket
}

export const inviteRescue = (riskId: number, operator = '救护值班员') =>
  post('/api/rescue-dispatch/invite', { risk_id: riskId, operator })

export const departDispatch = (id: number, driver: string, vehicle: string) =>
  post(`/api/rescue-dispatch/${id}/depart`, { driver, vehicle })

export const arriveDispatch = (id: number) => post(`/api/rescue-dispatch/${id}/arrive`)

export const reassignDispatch = (id: number, riskId: number, reason: string) =>
  post(`/api/rescue-dispatch/${id}/reassign`, { risk_id: riskId, reason })

export const reportDispatchSite = (id: number, site: string) =>
  post(`/api/rescue-dispatch/${id}/site`, { site })

export const closeDispatch = (id: number) => post(`/api/rescue-dispatch/${id}/close`)

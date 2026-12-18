// Cầu nối giữa giao diện React và backend Python (tool_eq_dsp.py, ApiBridge qua pywebview).
// Hợp đồng dữ liệu khớp với các hàm `_push_js` và `get_init_state` trong ApiBridge.
// Khi chạy ngoài pywebview (xem trước trên trình duyệt), `isLive()` trả về false và UI giữ chế độ mô phỏng.
import { useSyncExternalStore } from 'react'

export type BackendState = {
  connected: boolean
  is_busy: boolean
  is_ai_proposed: boolean
  is_confirmed: boolean
  has_tested_on_ram: boolean
  has_orig_chip: boolean
  has_ai_dsp: boolean
  ab_ready: boolean
  ab_mode: string
  ab_status: string
  detect_text: string
  status_text: string
  ai_summary: string
  current_profile: string
  profile_info: string
}

export type InitState = {
  profiles: string[]
  current_profile: string
  profile_info: string
  api_key: string
  backend_state: BackendState
}

export type EqRow = {
  band: string
  en: boolean
  type: number
  type_name: string
  f0: number
  q: number
  gain: string
  note: string
}

export type DspTables = { pre_eq: EqRow[]; out_eq: EqRow[]; am: string[][]; ext: string[][] }

type Snapshot = { ready: boolean; backend: BackendState | null; tables: DspTables | null; logs: string[] }

const MAX_LOGS = 500
let snapshot: Snapshot = { ready: false, backend: null, tables: null, logs: [] }
const listeners = new Set<() => void>()

function update(patch: Partial<Snapshot>) {
  snapshot = { ...snapshot, ...patch }
  listeners.forEach(l => l())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}

export function useBridge(): Snapshot {
  return useSyncExternalStore(subscribe, () => snapshot, () => snapshot)
}

type RawApi = Record<string, (...args: unknown[]) => Promise<unknown>>

function rawApi(): RawApi | undefined {
  return (window as unknown as { pywebview?: { api?: RawApi } }).pywebview?.api
}

export function isLive(): boolean {
  return rawApi() !== undefined
}

async function call(method: string, ...args: unknown[]): Promise<unknown> {
  const api = rawApi()
  if (!api) throw new Error('Chưa kết nối backend (đang ở chế độ xem trước).')
  const fn = api[method]
  if (typeof fn !== 'function') throw new Error(`Backend không có hàm ${method}.`)
  return fn(...args)
}

// Các thao tác tương ứng với nút trong giao diện. Tên hàm phải khớp ApiBridge.
export const backend = {
  detect: (connType = 'USB HID', port = '') => call('trigger_detect_once', connType, port),
  readStatus: () => call('read_sys_status'),
  runAnalysis: (payload: Record<string, string> = {}) => call('run_step_by_step', payload),
  confirm: () => call('confirm_new_config'),
  applyToBoard: (ch = 'Kênh 1-2') => call('apply_to_board', ch),
  switchAb: (mode: 'A' | 'B', ch = 'Kênh 1-2') => call('switch_ab_ram', mode, ch),
  backup: () => call('manual_backup'),
  restore: () => call('restore_backup'),
  exportIni: () => call('export_to_ini'),
  saveFlash: () => call('save_flash'),
}

let installed = false

// Gọi một lần khi ứng dụng khởi động. Đăng ký các hàm mà backend gọi ngược qua evaluate_js.
export function installBridge() {
  if (installed) return
  installed = true
  const w = window as unknown as Record<string, unknown>
  w.onBackendState = (st: BackendState) => update({ backend: st })
  w.appendLog = (line: string) => update({ logs: [...snapshot.logs, line].slice(-MAX_LOGS) })
  w.renderDspTables = (t: DspTables) => update({ tables: t })

  const init = async () => {
    try {
      const s = (await call('get_init_state')) as InitState
      update({ ready: true, backend: s.backend_state })
    } catch {
      update({ ready: false })
    }
  }
  if (isLive()) void init()
  else window.addEventListener('pywebviewready', () => { void init() }, { once: true })
}

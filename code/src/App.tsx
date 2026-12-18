import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { backend, installBridge, isLive, useBridge } from './bridge'

const paths = {
  home: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  usb: 'M12 22v-7m0 0V3m-3 3 3-3 3 3M12 17H8a3 3 0 0 1-3-3v-2m7 2h4a3 3 0 0 0 3-3V9M3 8h4v4H3z M17 5h4v4h-4z',
  eq: 'M4 7h16M4 17h16M8 4v6m8 4v6',
  wave: 'M2 12h3l3-7 4 14 4-14 3 7h3',
  log: 'M6 3h9l4 4v14H6z M14 3v5h5M9 12h7m-7 4h7',
  gear: 'M10 2h4l1 3 3 1 3 2-1 4 1 4-3 2-3 1-1 3h-4l-1-3-3-1-3-2 1-4-1-4 3-2 3-1z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0z',
  chip: 'M6 6h12v12H6z M9 9h6v6H9z M9 2v4m6-4v4m-6 12v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4',
  arrow: 'M4 12h15m-6-6 6 6-6 6',
  next: 'm9 6 6 6-6 6',
  check: 'm5 12 4 4L19 6',
  bolt: 'm13 2-9 12h7l-1 8 10-12h-7z',
  spark: 'M12 2c0 6 4 10 10 10-6 0-10 4-10 10 0-6-4-10-10-10 6 0 10-4 10-10z',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
  trash: 'M3 6h18M9 6V3h6v3m4 0-1 15H6L5 6m5 4v7m4-7v7',
  info: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z M12 11v6m0-10v.1',
  clock: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z M12 6v6l4 2',
  close: 'm6 6 12 12M18 6 6 18',
  plug: 'M8 3v5m8-5v5M5 8h14v2a7 7 0 0 1-14 0z M12 17v4',
} as const
type IconName = keyof typeof paths
function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" className="shrink-0"><path d={paths[name]} /></svg>
}

const routes = [
  { id: 'dashboard', title: 'Tổng quan', icon: 'home' },
  { id: 'usb', title: 'USB', icon: 'usb' },
  { id: 'eq', title: 'EQ', icon: 'eq' },
  { id: 'drc', title: 'DRC', icon: 'wave' },
  { id: 'activity', title: 'Nhật ký', icon: 'log' },
] as const
type View = typeof routes[number]['id'] | 'flash'
type Tone = 'violet' | 'green' | 'blue' | 'amber'
const tones: Record<Tone, string> = {
  violet: 'bg-[#efe8ff] text-[#6234cd] dark:bg-[#322350] dark:text-[#d2bfff]',
  green: 'bg-[#e3f7ee] text-[#087553] dark:bg-[#123b31] dark:text-[#8be5bd]',
  blue: 'bg-[#e7efff] text-[#2b55a9] dark:bg-[#1d335a] dark:text-[#a7c6ff]',
  amber: 'bg-[#fff0d8] text-[#8c4b02] dark:bg-[#432e17] dark:text-[#ffd086]',
}
const muted = 'text-[var(--muted)]'
const accent = 'text-[var(--accent)]'
const card = 'min-w-0 rounded-2xl border border-[var(--line)] bg-[var(--panel)] shadow-[0_8px_22px_-12px_#4a1fb847]'
const primary = 'flex min-h-14 min-w-0 items-center justify-center gap-2.5 rounded-xl bg-[#6535df] px-4 py-2.5 text-center text-sm font-bold text-white shadow-[0_4px_10px_#5020ca33] hover:bg-[#5328c3]'
const secondary = 'flex min-h-11 min-w-0 items-center justify-center gap-2 rounded-xl border border-[var(--line)] bg-[var(--panel)] px-3 py-2 text-center text-sm font-bold text-[var(--accent)] hover:bg-[var(--soft)]'
const field = 'min-h-12 w-full min-w-0 scroll-m-8 rounded-xl border border-[var(--line)] bg-[var(--page)] px-3 py-2 text-base tabular-nums'
const panelPad = 'p-4 sm:p-5'
const defaultFilename = 'Anx_NS140ver2'

function NumberField({ label, unit, value, min, max, step, onCommit }: { label: string; unit: string; value: string; min: number; max: number; step: number; onCommit: (v: string) => void }) {
  const [draft, setDraft] = useState(value)
  useEffect(() => setDraft(value), [value])
  const n = Number(draft)
  const valid = draft.trim() !== '' && Number.isFinite(n) && n >= min && n <= max
  function commitDraft() { if (valid) onCommit(n.toFixed(1)); else setDraft(value) }
  function nudge(delta: number) {
    const base = valid ? n : Number(value) || 0
    const next = Math.min(max, Math.max(min, Math.round((base + delta) / step) * step))
    onCommit(next.toFixed(1))
  }
  const btn = 'grid w-12 shrink-0 place-items-center text-xl font-bold text-[var(--accent)] hover:bg-[var(--soft)] disabled:opacity-40'
  return <div className="grid min-w-0 gap-1.5">
    <span className="text-sm font-bold">{label} ({unit})</span>
    <div className="flex h-12 min-w-0 items-stretch overflow-hidden rounded-xl border border-[var(--line)] bg-[var(--page)]">
      <button type="button" aria-label={`Giảm ${label}`} className={btn} disabled={valid && n <= min} onClick={() => nudge(-step)}>−</button>
      <input aria-label={label} inputMode="decimal" autoComplete="off" className="min-w-0 flex-1 bg-transparent text-center text-base font-bold tabular-nums outline-none" value={draft} placeholder={missing}
        onChange={e => setDraft(e.target.value)} onBlur={commitDraft}
        onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); commitDraft() } }}/>
      <button type="button" aria-label={`Tăng ${label}`} className={btn} disabled={valid && n >= max} onClick={() => nudge(step)}>+</button>
    </div>
  </div>
}
function Tile({ name, tone = 'violet' }: { name: IconName; tone?: Tone }) {
  return <span className={`grid size-10 shrink-0 place-items-center rounded-[11px] ${tones[tone]}`}><Icon name={name} /></span>
}
function Brand() {
  return <div className="flex min-w-0 items-center gap-3">
    <span className="grid size-11 shrink-0 place-items-center rounded-[13px] bg-linear-to-br from-[#8751f7] to-[#5828ce] text-white shadow-[0_4px_12px_#5020ca40]"><span className="text-[0.8rem] font-black tracking-[.02em]">ANX</span></span>
    <span className="min-w-0"><span className="block text-[1.02rem] leading-tight font-extrabold tracking-tight">ANX MVSilicon AI DSP</span><span className={`block text-xs leading-snug ${muted}`}>USB OTG Audio Control</span></span>
  </div>
}
function Art() {
  return <svg aria-hidden="true" viewBox="0 0 420 225" className="pointer-events-none absolute right-0 bottom-0 hidden h-full w-[44%] phone-landscape:block">
    <defs>
      <linearGradient id="plate" x2="1" y2="1" gradientUnits="objectBoundingBox"><stop stopColor="#a77cff"/><stop offset="1" stopColor="#5120c2"/></linearGradient>
      <linearGradient id="core" x2="1" y2="1" gradientUnits="objectBoundingBox"><stop stopColor="#7243e4"/><stop offset="1" stopColor="#2c126d"/></linearGradient>
      <radialGradient id="aura"><stop stopColor="#ab76ff" stopOpacity=".58"/><stop offset="1" stopColor="#9051fe" stopOpacity="0"/></radialGradient>
      <pattern id="grid" width="19" height="19" patternUnits="userSpaceOnUse"><path d="M19 0H0v19" fill="none" stroke="#dac4ff" strokeOpacity=".15"/></pattern>
    </defs>
    <ellipse cx="244" cy="110" rx="187" ry="117" fill="url(#aura)"/>
    <path d="M60 0h360v225H60z" fill="url(#grid)" opacity=".7"/>
    <g fill="none" stroke="#c9aaff" strokeOpacity=".48" strokeWidth="1.3"><path d="M56 155h56l36-22m-69 49h62l43-25M120 56h48l30 19m98-5 36-23h47m-45 69h52l35-23m-126 81 44 26h56M73 103h43l26 16"/><circle cx="55" cy="155" r="3"/><circle cx="119" cy="56" r="3"/><circle cx="379" cy="47" r="3"/><circle cx="395" cy="200" r="3"/></g>
    <g transform="translate(240 113) scale(1.05)">
      <path d="m-104 8 104 59 104-59v13L0 81l-104-60z" fill="#301078" stroke="#a47aff" strokeOpacity=".6"/>
      <path d="m0-51 104 59L0 67-104 8z" fill="url(#plate)" stroke="#c9a6ff"/>
      <g fill="none" stroke="#d9c4ff" strokeWidth="5" strokeLinecap="round">{[-2,-1,0,1,2].map(i => <path key={i} d={`M${-66+i*14} ${29+i*8}l13-8 M${66+i*14} ${-11+i*8}l-13 8 M${-66+i*14} ${-11-i*8}l13 8 M${66+i*14} ${29-i*8}l-13-8`}/>)}</g>
      <path d="M-68 0 0 38 68 0v11L0 50l-68-39z" fill="#381782" stroke="#9264ed"/>
      <path d="m0-39 68 39L0 38-68 0z" fill="url(#core)" stroke="#e6d2ff" strokeWidth="1.5"/>
      <path d="m0-31 55 31L0 31-55 0z" fill="none" stroke="#ad82ff" strokeOpacity=".7"/>
      <path d="M-28 1h12l5-10 10 19 9-21 6 12h13" fill="none" stroke="#e9dbff" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/>
    </g>
    <g fill="#ead6ff"><circle cx="356" cy="77" r="3"/><circle cx="96" cy="69" r="2"/><path d="M319 20h2v12h-2z M314 25h12v2h-12z M136 188h2v10h-2z M132 192h10v2h-10z"/></g>
  </svg>
}

const usbStates = [
  { title: 'Chưa kết nối', text: 'Cắm cáp OTG vào thiết bị rồi chọn Bắt đầu kết nối.', icon: 'plug', tone: 'violet' },
  { title: 'Đang tìm thiết bị', text: 'Ứng dụng đang dò thiết bị DSP qua USB OTG.', icon: 'usb', tone: 'blue' },
  { title: 'Yêu cầu quyền truy cập', text: 'Cấp quyền mô phỏng để đọc thông tin mạch.', icon: 'info', tone: 'amber' },
  { title: 'Đang đọc chip', text: 'Đang đọc phiên bản và cấu hình gốc của NS140ver2.', icon: 'chip', tone: 'blue' },
  { title: 'Đã kết nối', text: 'Đã đọc thông tin mạch NS140ver2 trong phiên mô phỏng.', icon: 'check', tone: 'green' },
  { title: 'Lỗi kết nối', text: 'Không thể truy cập thiết bị. Kiểm tra cáp OTG hoặc thử cấp quyền lại.', icon: 'info', tone: 'amber' },
] as const
const freqs = [60, 120, 250, 500, 1000, 2000, 4000, 8000, 12000, 16000]
const exampleEq = [2, 3, 1, -1, 0, 1, 2, 2, 1, 0]
const drcFields = [
  { key: 'threshold', title: 'Ngưỡng', unit: 'dB', min: -60, max: 0, step: 1 },
  { key: 'ratio', title: 'Tỷ lệ nén', unit: ':1', min: 1, max: 20, step: .1 },
  { key: 'attack', title: 'Attack', unit: 'ms', min: 1, max: 500, step: 1 },
  { key: 'release', title: 'Release', unit: 'ms', min: 10, max: 3000, step: 1 },
] as const
const defaultDrc = { threshold: '-18.0', ratio: '3.0', attack: '10.0', release: '120.0' }
const blankDrc = { threshold: '', ratio: '', attack: '', release: '' }
const extremeDrc = { threshold: '-9999.5', ratio: '20.0', attack: '500.0', release: '3000.0' }
type Fixture = 'null' | 'extreme' | null
function getFixture(): Fixture {
  if (!import.meta.env.DEV) return null
  const mode = new URLSearchParams(location.search).get('fixture')
  return mode === 'null' || mode === 'extreme' ? mode : null
}
const longText = 'Bộ xử lý ANX phiên bản thử nghiệm quốc tế — ' + 'cấu hình hiệu chỉnh mở rộng '.repeat(12)
const missing = '—'
function compactText(value: string | null | undefined, limit = 40) {
  const text = value?.trim()
  if (!text) return missing
  const chars = Array.from(text)
  return chars.length > limit ? `${chars.slice(0, limit - 1).join('')}…` : text
}
function fixedGain(value: number | null) {
  return value !== null && Number.isFinite(value) ? `${value.toFixed(1)} dB` : `${missing} dB`
}
function fixedHz(value: number) { return `${value.toFixed(0)} Hz` }
function formatInput(input: HTMLInputElement) {
  if (input.value && input.validity.valid) input.value = input.valueAsNumber.toFixed(1)
}
type Log = { id: number; time: string; title: string; text: string; icon: IconName; tone: Tone }
type Detail = { title: string; text: string }
const sample: [string, string, IconName, Tone][] = [
  ['Khởi tạo ANX MVSilicon AI DSP', 'Phiên làm việc đã sẵn sàng.', 'check', 'green'],
  ['Nạp cấu hình mặc định', 'ACPWorkbench_ns140.ini', 'log', 'violet'],
  ['Chưa phát hiện USB OTG', 'Đang sử dụng cấu hình mẫu.', 'usb', 'amber'],
  ['Acoustic Engine sẵn sàng', 'Chế độ phân tích ngoại tuyến.', 'wave', 'blue'],
]
function stamp(date: Date) { return date.toLocaleTimeString('vi-VN', { hour12: false }) }
function initialLogs(fixture: Fixture): Log[] {
  if (fixture === 'null') return []
  const entries = fixture === 'extreme'
    ? Array.from({length: 500}, (_, i): [string, string, IconName, Tone] => [`Sự kiện ${String(i + 1).padStart(3, '0')} · ${longText}`, longText, 'log', 'violet'])
    : sample
  const now = Date.now()
  return entries.map(([title,text,icon,tone],i) => ({ id: i, time: stamp(new Date(now - (entries.length-i)*4000)), title,text,icon,tone }))
}
function ActivityRows({ logs, onDetail }: { logs: Log[]; onDetail: (detail: Detail) => void }) {
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const list = ref.current
    if (list) list.scrollTop = list.scrollHeight
  }, [logs])
  return <div ref={ref} data-stable="log-list" tabIndex={0} aria-label="Danh sách sự kiện, mới nhất ở cuối" className="h-48 min-w-0 overflow-y-auto overscroll-y-contain [scrollbar-gutter:stable]">
    {logs.length ? logs.map(item => <button key={item.id} onClick={() => onDetail({title:'Chi tiết sự kiện', text:`${item.time} · ${item.title}\n${item.text}`})} className="grid h-[4.5rem] w-full min-w-0 grid-cols-[auto_minmax(0,1fr)_8ch] items-center gap-2 border-b border-[var(--line)] px-3 text-left text-sm hover:bg-[var(--soft)]">
      <span className={`grid size-8 place-items-center rounded-full ${tones[item.tone]}`}><Icon name={item.icon} size={16}/></span>
      <span className="min-w-0"><span className="block truncate font-bold">{compactText(item.title)}</span><span className={`block truncate ${muted}`}>{compactText(item.text, 64)}</span></span>
      <time className={`text-right text-xs tabular-nums ${muted}`}>{item.time}</time>
    </button>) : <div className={`flex h-[4.5rem] items-center px-4 text-sm ${muted}`}>— Chưa có hoạt động nào.</div>}
  </div>
}
function StatusText({ text, label, onDetail }: { text: string | null; label: string; onDetail: (detail: Detail) => void }) {
  return <div className="flex h-12 min-w-0 items-center" aria-live="polite">
    <button type="button" disabled={!text} aria-label={text ? `${label}: xem chi tiết` : label} onClick={() => text && onDetail({title:label,text})} className={`flex h-12 w-full min-w-0 items-center gap-2 rounded-lg px-1 text-left text-sm ${muted}`}>
      <span className="line-clamp-2 min-w-0 flex-1 leading-5">{compactText(text, 75)}</span><span className={text ? 'flex' : 'invisible flex'}><Icon name="info" size={16}/></span>
    </button>
  </div>
}
function getView(): View {
  const id = location.hash.slice(1)
  return id === 'flash' || routes.some(x => x.id === id) ? id as View : 'dashboard'
}
function Section({ icon, title, sub, children }: { icon: IconName; title: string; sub?: string; children?: ReactNode }) {
  return <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
    <div className="flex min-w-0 items-center gap-3"><Tile name={icon}/><div className="min-w-0"><h2 className="text-base leading-snug font-extrabold">{title}</h2>{sub && <p className={`mt-0.5 text-sm ${muted}`}>{sub}</p>}</div></div>{children}
  </div>
}
function Modal({ title, onClose, children, sheet = false }: { title: string; onClose: () => void; children: ReactNode; sheet?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { const dialog = ref.current; dialog?.showModal(); return () => dialog?.close() }, [])
  return <dialog ref={ref} onCancel={e => { e.preventDefault(); onClose() }} aria-labelledby="dialog-title" className={`${card} fixed mx-auto max-h-[calc(100dvh-env(safe-area-inset-top)-env(safe-area-inset-bottom)-1.5rem)] overflow-y-auto p-4 text-[var(--ink)] backdrop:bg-[#160a33]/60 ${sheet ? 'inset-x-0 top-auto bottom-0 mb-0 w-full max-w-[34rem] rounded-b-none pb-[max(1rem,env(safe-area-inset-bottom))]' : 'inset-0 my-auto w-[min(93%,29rem)] sm:p-5'}`}>
    <div className="mb-3 flex items-center justify-between gap-2"><h2 id="dialog-title" className="text-xl font-extrabold">{title}</h2><button aria-label="Đóng" className={secondary} onClick={onClose}><Icon name="close"/></button></div>{children}
  </dialog>
}

export default function App() {
  const [fixture, setFixture] = useState(getFixture)
  useEffect(() => {
    const sync = () => setFixture(getFixture())
    window.addEventListener('popstate', sync)
    return () => window.removeEventListener('popstate', sync)
  }, [])
  return <Studio key={fixture ?? 'normal'} fixture={fixture}/>
}

function Studio({ fixture }: { fixture: Fixture }) {
  const device = fixture === 'null'
    ? { model: null, firmware: null }
    : fixture === 'extreme'
      ? { model: `NS140ver2 · ${longText}`, firmware: `ACPWorkbench v2.39.9 · ${longText}` }
      : { model: 'NS140ver2', firmware: 'ACPWorkbench v2.39.9' }
  const [view, setView] = useState<View>(getView)
  const [usb, setUsb] = useState(0)
  const [logs, setLogs] = useState<Log[]>(() => initialLogs(fixture))
  const serial = useRef(500)
  const heading = useRef<HTMLHeadingElement>(null)
  const contentScroll = useRef<HTMLDivElement>(null)
  const focusNext = useRef(false)
  const [step, setStep] = useState(0)
  const [eq, setEq] = useState<(number | null)[]>(() => fixture === 'null' ? freqs.map(() => null) : fixture === 'extreme' ? exampleEq.map((gain,i) => i === 0 ? -9999.5 : gain) : exampleEq)
  const [band, setBand] = useState(0)
  const [eqReset, setEqReset] = useState(0)
  const [drc, setDrc] = useState(() => fixture === 'null' ? blankDrc : fixture === 'extreme' ? extremeDrc : defaultDrc)
  const [appliedDrc, setAppliedDrc] = useState(drc)
  const [flash, setFlash] = useState(false)
  const [consent, setConsent] = useState(false)
  const [modal, setModal] = useState<'ini' | 'original' | 'new' | 'settings' | 'clear' | null>(null)
  const [detail, setDetail] = useState<Detail | null>(null)
  const [filename, setFilename] = useState(() => fixture === 'null' ? '' : fixture === 'extreme' ? `Anx_${'Configuration_'.repeat(6)}`.slice(0,80) : defaultFilename)
  const [theme, setTheme] = useState('system')
  const [feedback, setFeedback] = useState('')
  const bridge = useBridge()
  const live = isLive()
  const bs = bridge.backend
  const liveDevice = live ? { model: bs?.connected ? (bs.current_profile || null) : null, firmware: bs?.connected ? (bs.detect_text || null) : null } : null
  useEffect(() => { installBridge() }, [])
  useEffect(() => { if (live && bs) setUsb(bs.connected ? 4 : bs.is_busy ? 1 : 0) }, [live, bs])
  useEffect(() => { if (live && bs) setStep(bs.has_tested_on_ram ? 3 : bs.is_confirmed ? 2 : bs.is_ai_proposed ? 1 : 0) }, [live, bs])
  function liveCall(p: Promise<unknown>) { p.catch((e: Error) => setFeedback(e.message)) }
  const shownLogs = live ? bridge.logs.map((line, i) => ({ id: i, time: '', title: line, text: '', icon: 'log' as IconName, tone: 'violet' as Tone })) : logs
  function add(title: string, text: string, icon: IconName = 'check', tone: Tone = 'green') {
    const entry = {id: serial.current++, time: stamp(new Date()), title, text, icon, tone}
    setLogs(items => [...items, entry])
  }
  function go(next: View) {
    if (view === next) return
    focusNext.current = true
    setFeedback('')
    location.hash = next
    setView(next)
  }
  useEffect(() => {
    function sync() { setView(getView()) }
    window.addEventListener('hashchange', sync)
    return () => window.removeEventListener('hashchange', sync)
  }, [])
  useEffect(() => {
    contentScroll.current?.scrollTo({ top: 0, behavior: 'instant' })
    if (focusNext.current) { heading.current?.focus({preventScroll:true}); focusNext.current = false }
  }, [view])
  useEffect(() => {
    const root = document.documentElement
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const sync = () => { root.dataset.theme = theme === 'system' ? (media.matches ? 'dark' : 'light') : theme }
    sync()
    media.addEventListener('change', sync)
    return () => media.removeEventListener('change', sync)
  }, [theme])
  useEffect(() => {
    const viewport = window.visualViewport
    if (!viewport) return
    let timer: ReturnType<typeof setTimeout>
    function reveal() {
      clearTimeout(timer)
      timer = setTimeout(() => {
        if (!viewport || viewport.height > window.innerHeight - 100) return
        const target = document.activeElement
        if (target instanceof HTMLInputElement && ['text', 'number'].includes(target.type)) target.scrollIntoView({ block: 'center', behavior: 'instant' })
      }, 90)
    }
    viewport.addEventListener('resize', reveal)
    document.addEventListener('focusin', reveal)
    return () => { clearTimeout(timer); viewport.removeEventListener('resize', reveal); document.removeEventListener('focusin', reveal) }
  }, [])
  function changeUsb(index: number) {
    setUsb(index)
    const state = usbStates[index]
    add(state.title, state.text, state.icon, state.tone)
  }
  function workflow(target: number) {
    if (step < target - 1) { setFeedback(`Hãy hoàn tất bước ${target - 1} trước.`); return }
    setStep(target)
    setFlash(false)
    const labels = ['Phân tích hoàn tất', 'Đã xác nhận cấu hình', 'Đã thử RAM mô phỏng']
    const details = ['Offline Acoustic Engine · NS140ver2', 'Cấu hình mới sẵn sàng để thử RAM.', 'Cấu hình đã được chạy thử trong phiên.']
    setFeedback(labels[target-1])
    add(labels[target-1], details[target-1])
  }
  function configuration(original = false) {
    return `[Device]\nModel=NS140ver2\n[EQ]\n${freqs.map((f,i) => `${f}Hz=${original ? '0.0' : eq[i]?.toFixed(1) ?? ''}`).join('\n')}\n[DRC]\n${drcFields.map(f => `${f.key}=${(original ? defaultDrc : appliedDrc)[f.key]}`).join('\n')}\n`
  }
  function download() {
    const name = filename.trim().replace(/\.ini$/i,'').replace(/[^\p{L}\p{N}._-]+/gu, '_') || defaultFilename
    const url = URL.createObjectURL(new Blob([configuration()], {type:'text/plain'}))
    const a = document.createElement('a')
    a.href = url; a.download = `${name}.ini`; a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    add('Đã xuất tệp INI', `${name}.ini`, 'download', 'green')
    setFeedback(`Đã xuất ${name}.ini`)
    setModal(null)
  }
  const activity = (full: boolean) => <section data-stable="activity" aria-label={full ? 'Nhật ký đầy đủ' : 'Hoạt động gần đây'} className={card}>
    <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2 border-b border-[var(--line)] p-3"><div className="min-w-0"><h2 className="truncate text-base font-extrabold" title={full ? 'Danh sách sự kiện' : 'Nhật ký hoạt động'}>{full ? 'Danh sách sự kiện' : 'Nhật ký hoạt động'}</h2><p className={`truncate text-sm tabular-nums ${muted}`}>{Math.min(shownLogs.length,9999)}{shownLogs.length > 9999 ? '+' : ''} sự kiện trong phiên</p></div><button onClick={() => setModal('clear')} disabled={live} title={live ? 'Nhật ký backend không xóa từ giao diện' : undefined} className={secondary}><Icon name="trash" size={17}/> Xóa log</button></div>
    <ActivityRows logs={shownLogs} onDetail={setDetail}/>
    {!full && <div className="border-t border-[var(--line)] px-4 py-1.5 sm:px-5"><button onClick={() => go('activity')} className={`flex min-h-11 w-full items-center justify-center gap-2 text-sm font-bold ${accent}`}>Xem toàn bộ nhật ký <Icon name="arrow" size={17}/></button></div>}
  </section>
  const title = {dashboard:'Tổng quan DSP',usb:'Kết nối USB OTG',eq:'Bộ cân bằng EQ',drc:'Nén động DRC',activity:'Nhật ký hoạt động',flash:'Lưu Flash'}[view]
  const subtitle = {dashboard:'Quản lý thiết bị và tinh chỉnh âm thanh của bạn.',usb:'Theo dõi từng bước kết nối và đọc thông tin chip.',eq:'Tinh chỉnh âm sắc theo từng dải tần.',drc:'Kiểm soát dải động bằng bộ nén tín hiệu.',activity:'Theo dõi thao tác và trạng thái trong phiên hiện tại.',flash:'Xem lại cấu hình trước khi mô phỏng ghi vào bộ nhớ.'}[view]
  const usbState = usbStates[usb]
  const usbPrimary = live ? (bs?.connected ? 'Về tổng quan' : bs?.is_busy ? 'Đang dò thiết bị…' : 'Bắt đầu kết nối') : ['Bắt đầu kết nối','Mô phỏng tìm thấy thiết bị','Cấp quyền','Hoàn tất đọc chip','Về tổng quan','Thử lại'][usb]
  const gainPoints = eq.map((gain,i) => gain === null ? null : [42+i*53,115-Math.max(-12,Math.min(12,gain))*7.5])
  const curve = gainPoints.map((point,i) => point ? `${gainPoints[i-1] ? 'L' : 'M'}${point.join(' ')}` : '').join(' ')
  const connLabel = usb === 4 ? 'Đã kết nối' : usb === 1 || usb === 2 || usb === 3 ? 'Đang kết nối' : usb === 5 ? 'Lỗi kết nối' : 'Chưa kết nối'
  const drcChanges = drcFields.filter(f => drc[f.key] !== appliedDrc[f.key]).map(f => ({ key: f.key, label: f.title, before: `${appliedDrc[f.key]} ${f.unit}`, after: `${drc[f.key] || missing} ${f.unit}` }))
  const actions = [
    { title:'1. Phân tích', icon:'spark', action:() => live ? liveCall(backend.runAnalysis()) : workflow(1), done:step >= 1, strong:true },
    { title:'2. Xác nhận', icon:'check', action:() => live ? liveCall(backend.confirm()) : workflow(2), done:step >= 2 },
    { title:'3. Thử RAM', icon:'chip', action:() => live ? liveCall(backend.applyToBoard()) : workflow(3), done:step >= 3 },
    { title:'4A. Lưu .INI', icon:'download', action:() => live ? liveCall(backend.exportIni()) : setModal('ini'), done:false },
  ] satisfies {title:string;icon:IconName;action:()=>void;done:boolean;strong?:boolean}[]
  return <div className="h-svh overflow-hidden tabular-nums [padding-left:env(safe-area-inset-left)] [padding-right:env(safe-area-inset-right)]">
    <div className="mx-auto grid h-full w-full max-w-[34rem] min-w-0 grid-rows-[minmax(0,1fr)_auto] shadow-[0_0_0_1px_var(--line)] phone-landscape:max-w-[52rem]" data-mobile-shell data-fixture={fixture ?? 'normal'}>
      <div ref={contentScroll} className="min-h-0 min-w-0 overflow-y-auto overscroll-y-contain scroll-py-4 [scrollbar-gutter:stable]">
        <header className="border-b border-[var(--line)] bg-[var(--panel)] pt-[env(safe-area-inset-top)]">
          <div className="flex min-h-[4rem] items-center justify-between gap-3 px-4 pt-2 phone-landscape:px-5">
            <Brand/>
            <div className="flex items-center gap-2"><button aria-label="Cài đặt" onClick={() => setModal('settings')} className={`${secondary} !size-11 !p-0`}><Icon name="gear" size={18}/></button></div>
          </div>
          <div className="px-4 pb-3 phone-landscape:px-5"><span data-stable="conn-chip" className={`inline-flex h-8 items-center gap-1.5 rounded-full px-2.5 text-xs font-bold ${usb === 4 ? tones.green : tones.violet}`}><span className={`size-2 rounded-full ${usb === 4 ? 'bg-emerald-600' : 'bg-[#8a7fb0]'}`}/>{connLabel}</span></div>
        </header>
        <main className="grid w-full min-w-0 grid-cols-1 gap-4 px-4 pt-4 pb-6 phone-landscape:px-5" data-view={view}>
          {!live && <div role="note" className="flex items-center gap-2 rounded-xl border border-[#f1d9a8] bg-[#fff7e6] px-3 py-2 text-xs font-semibold text-[#7a4a06] dark:border-[#6b4b1d] dark:bg-[#3a2a12] dark:text-[#ffd98a]"><Icon name="info" size={15}/><span>Chế độ mô phỏng · không điều khiển phần cứng thật</span></div>}
          <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-2">
            <div className="min-w-0"><h1 tabIndex={-1} ref={heading} className="text-[1.65rem] leading-tight font-extrabold tracking-[-.035em]">{title}</h1><p className={`mt-1 text-sm ${muted}`}>{subtitle}</p></div>
            
          </div>
          {view === 'dashboard' && <>
            <section className="relative isolate overflow-hidden rounded-2xl bg-[linear-gradient(112deg,#29145f_0%,#472096_58%,#602cbb_100%)] px-4 py-4 text-white phone-landscape:px-5">
              <Art/>
              <div className="relative min-w-0 phone-landscape:max-w-[58%]">
                <div className="mb-2.5 inline-flex max-w-full items-center gap-2 rounded-full border border-white/25 bg-white/10 px-2.5 py-1 text-xs font-bold text-[#f2e8ff]"><Icon name="wave" size={15}/><span>OFFLINE ACOUSTIC ENGINE</span></div>
                <h2 className="text-[1.45rem] leading-tight font-extrabold tracking-[-.03em]">ANX MVSilicon AI DSP</h2>
                <p className="mt-1.5 text-sm font-medium text-[#f0e6ff]">Tinh chỉnh âm thanh thông minh qua USB OTG</p>
                <div className="mt-3 flex flex-wrap gap-2 text-xs font-bold text-[#ffecbf]">{['HPF 55 Hz','Baffle 329 Hz','Sóng đứng 858 Hz'].map(x => <span key={x} className="rounded-md bg-[#24104d]/55 px-2 py-1">{x}</span>)}</div>
                <button onClick={() => go('usb')} className="mt-4 flex min-h-14 w-full items-center justify-center gap-2 rounded-xl bg-white px-3 py-2 text-center text-sm font-extrabold text-[#42248d] hover:bg-[#f0e7ff] phone-landscape:w-fit"><Icon name="usb"/><span>Kết nối USB OTG &amp; đọc chip</span><Icon name="arrow" size={17}/></button>
              </div>
            </section>
            <div className="grid min-w-0 items-start gap-4 phone-landscape:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
              <div className="grid min-w-0 gap-4 sm:gap-5">
                <section data-stable="device" className={`${card} ${panelPad}`}><Section icon="chip" title="Thông tin thiết bị" sub={usb === 4 ? 'Đang điều khiển mạch DSP (mô phỏng)' : 'Kết nối để đọc thông tin mạch'}/>
                  <span className={`mt-2 inline-flex h-7 min-w-[8rem] items-center justify-center rounded-full px-3 text-xs font-bold ${usb === 4 ? tones.green : tones.violet}`}>{connLabel}</span>
                  <div className="mt-3 grid gap-2 rounded-xl bg-[var(--page)] p-3 min-[500px]:grid-cols-2">
                    {([['Mã mạch',live ? liveDevice?.model ?? null : usb === 4 ? device.model : null],['Phần mềm',live ? liveDevice?.firmware ?? null : usb === 4 ? device.firmware : null]] as const).map(([label,value]) => <button key={label} disabled={!value} onClick={() => value && setDetail({title:label,text:value})} className="flex h-12 min-w-0 items-center gap-2 rounded-lg px-1 text-left">
                      <span className="min-w-0 flex-1"><span className={`block truncate text-sm ${muted}`}>{label}</span><span className="block truncate text-sm font-bold">{compactText(value)}</span></span><span className={value ? 'flex' : 'invisible flex'}><Icon name="info" size={16}/></span>
                    </button>)}
                  </div>
                </section>
                <section data-stable="workflow" className={`${card} ${panelPad}`}><Section icon="spark" title="Quy trình tinh chỉnh"/>
                  <p className={`mt-2 truncate text-sm tabular-nums ${muted}`}>Đã hoàn thành {step}/3 bước chuẩn bị</p>
                  <div className="mt-3 grid gap-2 min-[355px]:grid-cols-2">
                    {actions.map(action => <button key={action.title} onClick={action.action} className={`${action.strong ? primary : secondary} !min-h-14 !justify-start !gap-2 !px-2.5 !text-left`}><Icon name={action.done ? 'check' : action.icon} size={18}/><span className="min-w-0 flex-1">{action.title}</span><span className="hidden shrink-0 min-[420px]:block" aria-hidden="true"><Icon name="next" size={15}/></span></button>)}
                  </div>
                  <div className="mt-2 grid gap-2">
                    <button onClick={() => go('flash')} className={`${secondary} !min-h-14 !justify-start !bg-[var(--soft)]`}><Icon name="bolt" size={18}/><span className="flex-1 text-left">4B. Lưu Flash</span><Icon name="next" size={15}/></button>
                    <div className="grid gap-2 min-[355px]:grid-cols-2"><button onClick={() => setModal('original')} className={secondary}><Icon name="log" size={17}/> Bản gốc chip</button><button onClick={() => setModal('new')} className={secondary}><Icon name="chip" size={17}/> Bản mới (AI)</button></div>
                  </div>
                  <StatusText text={feedback || null} label="Chi tiết tinh chỉnh" onDetail={setDetail}/>
                  <div className="mt-2 rounded-xl bg-[var(--page)] p-3"><h3 className="text-sm font-bold">Kết quả phân tích</h3>
                    <div data-stable="analysis-list" tabIndex={0} aria-label="Danh sách kết quả phân tích" className="h-20 overflow-y-auto overscroll-y-contain [scrollbar-gutter:stable]">
                      {[['HPF',55],['Baffle',329],['Sóng đứng',858]].map(([label,hz]) => <div key={label} className="flex h-8 items-center justify-between gap-2 text-sm"><span className="truncate">{label}</span><span className="shrink-0 font-bold tabular-nums">{step && !live && fixture !== 'null' ? fixedHz(Number(hz)) : '— Hz'}</span></div>)}
                    </div>
                  </div>
                </section>
              </div>
              <div className="grid min-w-0 gap-4 sm:gap-5">
                <div className={`flex items-start gap-3 rounded-2xl p-4 ${tones.blue}`}><Icon name="info" size={20}/><div><p className="text-sm font-extrabold">Gợi ý âm học</p><p className="mt-0.5 text-sm">Treble sáng, Mid ngọt rõ lời, Bass lực chắc.</p></div></div>
                {activity(false)}
              </div>
            </div>
          </>}
          {view === 'usb' && <div className="grid items-start gap-4 phone-landscape:grid-cols-2">
            <section className={`${card} ${panelPad}`} data-usb={usb} data-stable="usb-card">
              <div className="flex h-14 items-center gap-3" aria-live="polite">
                <Tile name={usbState.icon} tone={usbState.tone}/><div className="min-w-0 flex-1"><h2 data-stable="usb-heading" className="truncate text-base leading-snug font-extrabold">{usbState.title}</h2><p className={`truncate text-sm ${muted}`}>Trạng thái USB OTG</p></div>
              </div>
              <StatusText text={fixture === 'extreme' && usb === 5 ? `${usbState.text} ${longText}` : usbState.text} label="Chi tiết kết nối USB" onDetail={setDetail}/>
              <div className="mt-2 grid grid-cols-2 gap-2">
                <button data-stable="usb-primary" className={`${primary} col-span-2 h-14 !py-1 leading-tight`} onClick={() => live ? (bs?.connected ? go('dashboard') : liveCall(backend.detect())) : (usb === 4 ? go('dashboard') : changeUsb(usb === 5 ? 1 : usb+1))}><span className="line-clamp-2">{usbPrimary}</span></button>
                <button data-stable="usb-cancel" className={`${secondary} h-14 !px-2 !py-1 leading-tight disabled:text-[var(--muted)]`} disabled={live || usb === 0} onClick={() => changeUsb(0)}><span className="line-clamp-2">{usb === 4 ? 'Ngắt kết nối' : 'Đặt lại kết nối'}</span></button>
                <button data-stable="usb-deny" className={`${secondary} h-14 !px-2 !py-1 leading-tight disabled:text-[var(--muted)]`} disabled={usb !== 2} onClick={() => changeUsb(5)}><span className="line-clamp-2">Từ chối quyền</span></button>
              </div>
            </section>
            <section className={`${card} ${panelPad}`}><Section icon="info" title="Hướng dẫn kết nối"/>
              <ol className={`mt-3 list-decimal space-y-2 pl-5 text-sm ${muted}`}><li>Cắm cáp OTG vào điện thoại hoặc máy tính bảng.</li><li>Nối đầu còn lại với mạch DSP.</li><li>Cấp quyền USB và chờ đọc thông tin mạch.</li></ol><p className={`mt-4 rounded-xl p-3 text-sm ${tones.amber}`}>Đây là chế độ mô phỏng. Trình duyệt không gửi lệnh đến phần cứng.</p>
            </section>
          </div>}
          {view === 'eq' && <div className="grid items-start gap-4 phone-landscape:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
            <section className={`${card} ${panelPad}`}><Section icon="wave" title="Đáp tuyến tần số" sub="Độ lợi theo từng dải (dB)"/>
              <div className="mt-4 rounded-xl bg-[var(--page)] p-2 sm:p-4">
                <svg className={`block h-auto w-full ${accent}`} viewBox="0 0 540 240" role="img" aria-label="Đồ thị độ lợi 10 dải EQ">
                  <g stroke="currentColor" opacity=".25">{[25,70,115,160,205].map(y => <path key={y} d={`M36 ${y}H525`}/>)}{freqs.map((_,i) => <path key={i} d={`M${42+i*53} 25v180`}/>)}</g>
                  <g fontSize="12" fill="currentColor" opacity=".75">{[{y:25,t:'+12'},{y:70,t:'+6'},{y:115,t:'0'},{y:160,t:'−6'},{y:205,t:'−12'}].map(a => <text key={a.t} x="2" y={a.y + 4}>{a.t}</text>)}</g>
                  <path fill="none" stroke="currentColor" strokeWidth="4" strokeLinejoin="round" d={curve}/>
                  {gainPoints.map((point,i) => point && <circle key={i} cx={point[0]} cy={point[1]} r={band === i ? 8 : 5} fill="currentColor"/>)}
                  <text x="275" y="124" textAnchor="middle" fill="currentColor" fontSize="26">{gainPoints.some(Boolean) ? '' : missing}</text>
                </svg>
                <div className={`flex justify-between gap-1 text-xs font-bold tabular-nums ${muted}`}><span>60 Hz</span><span>1000 Hz</span><span>16000 Hz</span></div>
              </div>
              <div className="mt-3 rounded-xl bg-[var(--page)] p-2"><h3 className="px-2 text-sm font-bold">Các dải EQ</h3><div data-stable="eq-bands" aria-label="Danh sách dải EQ" className="h-36 overflow-y-auto overscroll-y-contain [scrollbar-gutter:stable]">
                {freqs.map((f,i) => <button type="button" key={f} aria-pressed={band === i} onClick={() => setBand(i)} className={`flex h-12 w-full items-center justify-between gap-2 rounded-lg px-2 text-sm tabular-nums ${band === i ? `bg-[var(--soft)] font-bold ${accent}` : muted}`}><span>{fixedHz(f)}</span><span>{fixedGain(eq[i])}</span></button>)}
              </div></div>
            </section>
            <form className={`${card} ${panelPad} grid gap-3`} onSubmit={e => { e.preventDefault(); add('Đã áp dụng EQ','Đã cập nhật 10 dải trong phiên.','eq'); setFeedback('Đã áp dụng EQ trong phiên.') }}>
              <Section icon="eq" title="Điều chỉnh dải tần"/>
              <label className="grid gap-1 text-sm font-bold">Tần số<select className={field} value={band} onChange={e => setBand(Number(e.target.value))}>{freqs.map((f,i) => <option key={f} value={i}>{fixedHz(f)}</option>)}</select></label>
              <NumberField key={band} label="Độ lợi" unit="dB" value={eq[band]?.toFixed(1) ?? ''} min={-12} max={12} step={0.5} onCommit={v => { setEq(old => old.map((x, i) => i === band ? Number(v) : x)); setFlash(false) }}/>
              <button data-stable="eq-primary" className={primary}>Áp dụng EQ</button><button type="button" onClick={() => { setEq(freqs.map(() => 0)); setEqReset(n => n+1); setFlash(false); setFeedback('Đã đặt tất cả dải về 0.0 dB.') }} className={secondary}>Đặt về 0.0 dB</button>
              <StatusText text={feedback || null} label="Chi tiết EQ" onDetail={setDetail}/>
            </form>
          </div>}
          {view === 'drc' && <form className={`${card} ${panelPad} grid gap-4`} onSubmit={e => { e.preventDefault(); const applied = {...drc}; for (const f of drcFields) applied[f.key] = Number(drc[f.key]).toFixed(1); setDrc(applied); setAppliedDrc(applied); setFlash(false); add('Đã áp dụng DRC', `Ngưỡng ${applied.threshold} dB · Tỷ lệ ${applied.ratio}:1`, 'wave'); setFeedback('Đã áp dụng DRC trong phiên.') }}><Section icon="wave" title="Tham số bộ nén"/>
            <div className="grid gap-3 min-[580px]:grid-cols-2">{drcFields.map(f => <NumberField key={f.key} label={f.title} unit={f.unit} value={drc[f.key]} min={f.min} max={f.max} step={f.step} onCommit={v => setDrc(old => ({...old, [f.key]: v}))}/>)}</div>
            <div aria-live="polite" className="rounded-xl bg-[var(--page)] p-3 text-sm"><p className="mb-1 font-bold">Thay đổi chưa áp dụng</p>{drcChanges.length ? drcChanges.map(c => <p key={c.key} className={`tabular-nums ${muted}`}>{c.label}: {c.before} → {c.after}</p>) : <p className={muted}>Chưa có thay đổi.</p>}</div>
            <div className="grid gap-2 min-[480px]:grid-cols-2"><button data-stable="drc-primary" className={primary}>Áp dụng DRC</button><button type="button" className={secondary} onClick={() => { setDrc(defaultDrc); setAppliedDrc(defaultDrc); setFlash(false); setFeedback('Đã khôi phục mặc định DRC.') }}>Khôi phục mặc định</button></div>
            <StatusText text={feedback || null} label="Chi tiết DRC" onDetail={setDetail}/>
          </form>}
          {view === 'flash' && <section data-stable="flash-card" className={`${card} ${panelPad} grid gap-4`}>
            <Section icon="bolt" title="Ghi cấu hình vào Flash" sub={`Mạch ${device.model ? 'NS140ver2' : missing}`}/>
            <div className={`flex gap-3 rounded-xl p-3 text-sm ${tones.amber}`}><Icon name="info"/><p>Thao tác này chỉ mô phỏng ghi Flash; không thay đổi bộ nhớ của thiết bị thực.</p></div>
            <StatusText text={flash ? 'Đã mô phỏng lưu cấu hình hiện tại.' : step < 3 ? 'Hãy hoàn tất Phân tích, Xác nhận và Thử RAM trước khi lưu.' : 'Cấu hình đã thử RAM. Bạn có thể mô phỏng ghi Flash.'} label="Trạng thái lưu Flash" onDetail={setDetail}/>
            <label data-stable="flash-consent" className={`flex h-14 min-w-0 items-center gap-3 text-sm font-semibold ${step < 3 || flash ? muted : ''}`}><input type="checkbox" className="size-5 shrink-0 accent-[#6535df]" disabled={step < 3 || flash} checked={consent} onChange={e => setConsent(e.target.checked)}/><span className="line-clamp-2 leading-5">Tôi xác nhận ghi cấu hình mô phỏng.</span></label>
            <div className="grid gap-2 min-[480px]:grid-cols-2"><button data-stable="flash-primary" className={`${primary} h-14 !py-1 leading-tight disabled:bg-[#493679]`} onClick={() => { if (live) { liveCall(backend.saveFlash()); return } if (step < 3) { go('dashboard'); return } if (!consent || flash) return; setFlash(true); setConsent(false); add('Đã mô phỏng lưu Flash','Cấu hình NS140ver2 được đánh dấu đã lưu trong phiên.','bolt') }} disabled={step >= 3 && (!consent || flash)}><span className="line-clamp-2">{step < 3 ? 'Về quy trình tinh chỉnh' : flash ? 'Đã lưu mô phỏng' : 'Xác nhận lưu Flash'}</span></button><button className={`${secondary} h-14`} onClick={() => setModal('ini')}>Xuất tệp INI</button></div>
          </section>}
          {view === 'activity' && activity(true)}
          <footer className={`flex flex-wrap items-center justify-between gap-2 border-t border-[var(--line)] pt-3 text-xs ${muted}`}><span className="flex items-center gap-2"><span className={`size-2 rounded-full ${usb === 4 ? 'bg-emerald-500' : 'bg-[#a79bc4]'}`}/>{usb === 4 ? (live ? 'Đã kết nối USB OTG' : 'Đã kết nối (mô phỏng)') : 'Chưa kết nối thiết bị'}</span><span className="tabular-nums">ANX MVSilicon AI DSP · v2.39.9</span></footer>
        </main>
      </div>
        <nav aria-label="Điều hướng chính" className="grid min-w-0 grid-cols-5 gap-2 border-t border-[var(--line)] bg-[var(--panel)] px-2 pt-1.5 pb-[max(.375rem,env(safe-area-inset-bottom))]">
          {routes.map(route => <button key={route.id} onClick={() => go(route.id)} aria-current={view === route.id ? 'page' : undefined} className={`flex min-h-11 min-w-0 flex-col items-center justify-center gap-1 rounded-xl px-0.5 py-1 text-center text-xs leading-tight font-bold short-landscape:flex-row short-landscape:gap-2 ${view === route.id ? 'bg-[var(--soft)] text-[var(--accent)]' : 'text-[var(--muted)] hover:bg-[var(--soft)]'}`}><Icon name={route.icon} size={19}/><span>{route.title}</span></button>)}
        </nav>
    </div>
    {modal && <Modal title={{ini:'Lưu cấu hình .INI',original:'Bản gốc chip',new:'Bản mới (AI)',settings:'Cài đặt',clear:'Xóa nhật ký?'}[modal]} onClose={() => setModal(null)}>
      {modal === 'ini' && <form className="grid gap-3" onSubmit={e => {e.preventDefault(); download()}}><label className="grid gap-1 text-sm font-bold">Tên tệp INI<input className={`${field} truncate`} type="text" value={filename} placeholder={defaultFilename} onChange={e => setFilename(e.target.value)} maxLength={80}/></label><button data-stable="ini-primary" className={primary}><Icon name="download"/> Tải tệp INI</button></form>}
      {(modal === 'original' || modal === 'new') && <><p className={`mb-3 text-sm ${muted}`}>{modal === 'original' ? 'Cấu hình gốc mẫu của mạch NS140ver2.' : 'Cấu hình hiện tại trong phiên mô phỏng.'}</p><pre tabIndex={0} className="max-h-[45dvh] overflow-y-auto rounded-xl bg-[var(--page)] p-3 text-sm whitespace-pre-wrap wrap-anywhere">{configuration(modal === 'original')}</pre></>}
      {modal === 'settings' && <label className="grid gap-1 text-sm font-bold">Giao diện<select className={field} value={theme} onChange={e => setTheme(e.target.value)}><option value="system">Theo hệ thống</option><option value="light">Sáng</option><option value="dark">Tối</option></select></label>}
      {modal === 'clear' && <><p className={`mb-4 text-sm ${muted}`}>Các sự kiện trong phiên hiện tại sẽ bị xóa.</p><div className="grid grid-cols-2 gap-2"><button className={secondary} onClick={() => setModal(null)}>Hủy</button><button className={primary} onClick={() => {setLogs([]);setModal(null)}}>Xóa log</button></div></>}
    </Modal>}
    {detail && <Modal title={detail.title} onClose={() => setDetail(null)} sheet><p className="min-h-12 text-sm wrap-anywhere whitespace-pre-wrap">{detail.text}</p></Modal>}
  </div>
}

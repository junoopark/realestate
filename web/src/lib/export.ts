// 차트 데이터 내려받기: 화면에 보이는 그대로(기간, 지역, 수준·전년동기 대비)를 엑셀(.xlsx)이나 CSV 로 저장한다.
// 기존 화면(frontend/js/export.js)의 파일 모양(데이터 시트 + 정보 시트, 파일 이름 규칙)을 그대로 옮겼다.
import { logActivity } from './auth'

const SHEETJS_SRC = 'https://cdn.sheetjs.com/xlsx-0.20.3/package/dist/xlsx.full.min.js'
const SITE = 'https://www.khmi.kr'

export type Cell = string | number | null
export type ExportPayload = {
  varId: string
  scope: string
  title: string
  subtitle: string
  source: string
  view: string
  viewLabel: string
  range: string
  sourceTable?: string
  method?: string
  release?: string
  /** 시계열: 기간과 지역별 값. */
  periods?: string[]
  series?: { name: string; values: (number | null)[] }[]
  provisionalAt?: number
  /** 시계열이 아닌 표: 머리글 줄부터. */
  table?: Cell[][]
  regionNames?: string[]
  periodText?: string
}

function rowsOf(payload: ExportPayload): Cell[][] {
  if (payload.table) return payload.table
  const periods = payload.periods ?? []
  const series = payload.series ?? []
  const provisional = payload.provisionalAt != null && payload.provisionalAt >= 0 && payload.provisionalAt < periods.length
  const head: Cell[] = ['기간', ...series.map((item) => item.name)]
  if (provisional) head.push('잠정')
  const rows = periods.map((period, index) => {
    // 계산 과정의 부동소수점 꼬리를 정리한다 (소수 6자리)
    const row: Cell[] = [period, ...series.map((item) => (item.values[index] == null || Number.isNaN(item.values[index]) ? null : Math.round((item.values[index] as number) * 1e6) / 1e6))]
    if (provisional) row.push(index >= (payload.provisionalAt as number) ? '잠정' : '')
    return row
  })
  // 모든 지역이 빈 기간은 뺀다 (화면에도 선이 없는 구간)
  return [head, ...rows.filter((row) => row.slice(1, 1 + series.length).some((value) => value != null))]
}

const kstNow = () => `${new Date(Date.now() + 9 * 3600 * 1000).toISOString().replace('T', ' ').slice(0, 16)} (KST)`
const regionNames = (payload: ExportPayload) => payload.regionNames ?? (payload.series ?? []).map((item) => item.name)

function infoRows(payload: ExportPayload, table: Cell[][]): Cell[][] {
  const periods = table.slice(1).map((row) => row[0])
  return [
    ['항목', '내용'],
    ['제목', payload.title],
    ['단위 · 주기', payload.subtitle],
    ['지역', regionNames(payload).join(', ')],
    ['기간', payload.periodText ?? (periods.length ? `${periods[0]} ~ ${periods[periods.length - 1]}` : '')],
    ['보기', payload.viewLabel],
    ['출처', payload.source],
    ['원 통계표', payload.sourceTable ?? ''],
    ['전처리 방법', payload.method ?? ''],
    ['공표 시기', payload.release ?? ''],
    ['잠정값', table[0].includes('잠정') ? "'잠정' 표시된 기간은 신고기한 등으로 바뀔 수 있는 값입니다." : '없음'],
    ['변수 ID', payload.varId],
    ['내려받은 시각', kstNow()],
    ['제공', `KHMI — Korea Housing Market Intelligence (${SITE})`],
    ['이용 안내', '공공 통계를 정리한 참고 자료이며 투자 권유나 가격 예측이 아닙니다. 각 통계의 저작권은 원 작성기관에 있습니다.'],
  ]
}

function fileName(payload: ExportPayload, extension: string): string {
  const ymd = new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10).replace(/-/g, '')
  const view = payload.view !== 'level' && !payload.title.includes(payload.viewLabel) ? payload.viewLabel : null
  return `${['KHMI', payload.varId, payload.title, regionNames(payload).join('-'), view, ymd].filter(Boolean).join('_').replace(/[\\/:*?"<>|]/g, '').replace(/[\s·]+/g, '').slice(0, 120)}.${extension}`
}

function save(blob: Blob, name: string) {
  const anchor = document.createElement('a')
  anchor.href = URL.createObjectURL(blob)
  anchor.download = name
  document.body.append(anchor)
  anchor.click()
  anchor.remove()
  setTimeout(() => URL.revokeObjectURL(anchor.href), 1000)
}

/** 엑셀에서 한글이 깨지지 않도록 UTF-8 BOM 을 붙인다. */
export function toCsv(table: Cell[][]): string {
  const cell = (value: Cell) => {
    if (value == null) return ''
    const text = String(value)
    return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
  }
  return `﻿${table.map((row) => row.map(cell).join(',')).join('\r\n')}\r\n`
}

type Xlsx = {
  utils: { book_new: () => unknown; aoa_to_sheet: (rows: Cell[][]) => Record<string, unknown>; book_append_sheet: (book: unknown, sheet: unknown, name: string) => void }
  write: (book: unknown, options: { bookType: string; type: string }) => ArrayBuffer
}
let sheetjs: Promise<Xlsx> | null = null

/** 엑셀 파일을 만드는 라이브러리(SheetJS)는 엑셀로 내려받을 때만 받는다. */
function loadSheetJs(): Promise<Xlsx> {
  const loaded = (window as unknown as { XLSX?: Xlsx }).XLSX
  if (loaded) return Promise.resolve(loaded)
  sheetjs ??= new Promise<Xlsx>((resolve, reject) => {
    const script = document.createElement('script')
    script.src = SHEETJS_SRC
    script.onload = () => {
      const xlsx = (window as unknown as { XLSX?: Xlsx }).XLSX
      if (xlsx) resolve(xlsx)
      else reject(new Error('SheetJS 로드 실패'))
    }
    script.onerror = () => {
      sheetjs = null
      reject(new Error('SheetJS 로드 실패'))
    }
    document.head.append(script)
  })
  return sheetjs
}

async function toXlsx(table: Cell[][], info: Cell[][]): Promise<Blob> {
  const XLSX = await loadSheetJs()
  const book = XLSX.utils.book_new()
  const data = XLSX.utils.aoa_to_sheet(table)
  data['!cols'] = table[0].map((head, index) => ({ wch: index === 0 ? 10 : Math.max(10, String(head).length * 2 + 2) }))
  const meta = XLSX.utils.aoa_to_sheet(info)
  meta['!cols'] = [{ wch: 14 }, { wch: 90 }]
  XLSX.utils.book_append_sheet(book, data, '데이터')
  XLSX.utils.book_append_sheet(book, meta, '정보')
  return new Blob([XLSX.write(book, { bookType: 'xlsx', type: 'array' })], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
}

const recent = new Map<string, number>() // 같은 차트·형식 연속 클릭(3초 안) 중복 방지

export async function download(payload: ExportPayload, format: 'xlsx' | 'csv') {
  const key = `${payload.varId}:${payload.scope}:${payload.view}:${format}`
  if (Date.now() - (recent.get(key) ?? 0) < 3000) return
  recent.set(key, Date.now())
  const table = rowsOf(payload)
  const name = fileName(payload, format)
  if (format === 'xlsx') save(await toXlsx(table, infoRows(payload, table)), name)
  else save(new Blob([toCsv(table)], { type: 'text/csv;charset=utf-8' }), name)
  void logActivity('download', {
    target: `${payload.varId}:${payload.scope}`.slice(0, 80),
    detail: { format, rows: table.length - 1, regions: regionNames(payload), range: payload.range, view: payload.view },
  })
}

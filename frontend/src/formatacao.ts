// Formatação no padrão brasileiro (mesmas regras de formatacao.py).
const cacheNumero = new Map<number, Intl.NumberFormat>()

export function numero(v: number | null | undefined, casas = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  let f = cacheNumero.get(casas)
  if (!f) {
    f = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas })
    cacheNumero.set(casas, f)
  }
  return f.format(v)
}

export const moeda = (v: number | null | undefined, casas = 2) =>
  v === null || v === undefined || Number.isNaN(v) ? '—' : `R$ ${numero(v, casas)}`

export const pct = (v: number | null | undefined, casas = 2) =>
  v === null || v === undefined || Number.isNaN(v) ? '—' : `${numero(v, casas)}%`

export const inteiro = (v: number | null | undefined) => numero(v, 0)

/** "2026-12-24" -> "24/12/2026" (aceita também data e hora ISO). */
export function data(iso: string | null | undefined): string {
  if (!iso) return '—'
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso)
  return m ? `${m[3]}/${m[2]}/${m[1]}` : iso
}

export function dataHora(iso: string | null | undefined): string {
  if (!iso) return '—'
  const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(iso)
  return m ? `${m[3]}/${m[2]}/${m[1]} ${m[4]}:${m[5]}` : data(iso)
}

/** "24/12/2026" -> "2026-12-24" */
export function dataBrParaIso(br: string): string | null {
  const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(br.trim())
  return m ? `${m[3]}-${m[2].padStart(2, '0')}-${m[1].padStart(2, '0')}` : null
}

/** Lê número digitado no formato brasileiro ("1.234,56", "12,5%", "R$ 10"). */
export function lerNumero(texto: string | number | null | undefined): number | null {
  if (texto === null || texto === undefined) return null
  if (typeof texto === 'number') return texto
  let t = texto.replace(/%|R\$/g, '').trim()
  if (!t) return null
  if (t.includes(',')) t = t.replace(/\./g, '').replace(',', '.')
  const v = Number(t)
  return Number.isFinite(v) ? v : null
}

export const hojeIso = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export const MESES = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto', 'Setembro',
  'Outubro', 'Novembro', 'Dezembro']

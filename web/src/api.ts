export type Lot = { id: number; expires_on: string; received_at: string; remaining_kg: number; received_kg: number }
export type Product = {
  key: string; name: string; zone: string; supplier: string; net_kg: number; bin_kg: number; pack_kg: number
  price_kg: number; barcode: string; weighed_at: string; lots: Lot[]; runs_out: string | null
  on_order_kg: number; on_order_due: string | null; suggested_kg: number; need_kg: number; safety_kg: number
  arrives: string; covers_until: string; can_order_today: boolean; forecast: { day: string; kg: number }[]
}
export type Zone = {
  key: string; name: string; min: number; max: number; critical: number
  temp: number | null; measured_at: string; series: { ts: string; v: number }[]
}
export type Alert = {
  id: number; code: string; target: string; severity: 'critical' | 'warning'; message: string
  opened_at: string; closed_at: string | null; acked_at: string | null
}
export type Overview = { clock: string; zones: Zone[]; products: Product[]; alerts: Alert[] }
export type Movement = { id: number; ts: string; product: string; name: string; kind: string; kg: number; source: string }
export type Detail = Product & { usage: { day: string; kg: number | null }[]; movements: Omit<Movement, 'id' | 'product' | 'name'>[] }
export type Supplier = { key: string; name: string; email: string; lead_days: number; order_weekdays: number[]; products: string[] }
export type Order = {
  id: number; supplier: string; created_at: string; due_on: string; status: string
  lines: { product: string; ordered_kg: number; received_kg: number | null }[]
}
export type Evaluation = {
  test: [string, string]; n: number; open_days: number; wape: Record<string, number>
  wape_month: Record<'lgbm' | 'mean4' | 'last', Record<string, number>>
  policies: Record<string, { stockout_days: number; missing_kg: number; waste_kg: number; waste_eur: number; avg_stock_eur: number }>
}

export const DEMO = import.meta.env.MODE === 'demo'

type Frame = { clock: string; temps: Record<string, number>; products: Record<string, Partial<Product>>; alerts: Alert[] }
let base: Overview | null = null
let frames: Frame[] = []
const t0 = Date.now()

/** Démo publique : une vraie matinée enregistrée depuis l'API, rejouée en boucle. */
async function demo<T>(path: string): Promise<T> {
  const get = async (f: string) => (await fetch(`./${f}.json`)).json()
  if (path !== 'overview') return get(path.replaceAll('/', '_'))
  if (!base) [base, frames] = await Promise.all([get('overview'), get('frames')])
  const i = Math.floor((Date.now() - t0) / 2000) % frames.length, f = frames[i]
  return {
    clock: f.clock, alerts: f.alerts,
    zones: base!.zones.map((z) => ({ ...z, temp: f.temps[z.key], series: [...z.series, ...frames.slice(0, i + 1).map((x) => ({ ts: x.clock, v: x.temps[z.key] }))] })),
    products: base!.products.map((p) => ({ ...p, ...f.products[p.key] })),
  } as T
}

export async function get<T>(path: string): Promise<T> {
  if (DEMO) return demo<T>(path)
  const r = await fetch(`/api/${path}`)
  if (!r.ok) throw new Error(`Le serveur a répondu ${r.status}.`)
  return r.json()
}

export async function send<T>(method: 'POST' | 'PUT', path: string, body?: unknown): Promise<T> {
  if (DEMO) throw new Error("C'est une démo en lecture seule : rien n'est enregistré.")
  const key = localStorage.getItem('smartstock-key')
  const r = await fetch(`/api/${path}`, {
    method, body: body ? JSON.stringify(body) : undefined,
    headers: { 'Content-Type': 'application/json', ...(key ? { 'X-API-Key': key } : {}) },
  })
  if (!r.ok) {
    const d = await r.json().catch(() => null)
    throw new Error(typeof d?.detail === 'string' ? d.detail : 'Valeurs refusées. Vérifiez les champs.')
  }
  return r.json()
}

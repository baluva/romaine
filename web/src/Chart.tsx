import { useState } from 'react'
import type { Detail, Evaluation, Zone } from './api'
import { day, deg, hour, kg, longDay, pct, shortDay } from './format'

/** Température sur 24 h, avec la limite à ne pas dépasser. */
export function TempLine({ zone }: { zone: Zone }) {
  const [at, setAt] = useState<number | null>(null)
  const s = zone.series, W = 260, H = 46
  if (s.length < 2) return null
  const lo = Math.min(...s.map((p) => p.v), zone.max) - 0.6, hi = Math.max(...s.map((p) => p.v), zone.max) + 0.6
  const t = s.map((p) => +day(p.ts)), first = t[0], span = t[t.length - 1] - first || 1
  const x = (i: number) => ((t[i] - first) / span) * W, y = (v: number) => H - ((v - lo) / (hi - lo)) * H
  const p = at === null ? null : s[at]
  return (
    <div className="templine">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={`Température de la zone ${zone.name} sur 24 heures`}
        onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); const at = first + ((e.clientX - r.left) / r.width) * span; setAt(t.reduce((best, v, i) => (Math.abs(v - at) < Math.abs(t[best] - at) ? i : best), 0)) }}
        onPointerLeave={() => setAt(null)}>
        <line x1="0" x2={W} y1={y(zone.max)} y2={y(zone.max)} className="limit" />
        <polyline points={s.map((q, i) => `${x(i)},${y(q.v)}`).join(' ')} className="line" />
        {at !== null && <line x1={x(at)} x2={x(at)} y1="0" y2={H} className="cross" />}
      </svg>
      <span className="templine-note">{p ? `${hour(p.ts)} : ${deg(p.v)}` : `24 h, maximum ${zone.max} °C`}</span>
    </div>
  )
}

/** Consommation passée (barres) puis prévue (barres claires). */
export function UsageChart({ d }: { d: Detail }) {
  const [at, setAt] = useState<number | null>(null)
  const today = d.forecast[0]?.day
  const past = d.usage.filter((u) => !today || u.day < today)
  const all = [...past.map((u) => ({ ...u, f: false })), ...d.forecast.map((u) => ({ ...u, f: true }))]
  const W = 560, G = 46, H = 170, max = Math.max(...all.map((a) => a.kg ?? 0)) * 1.08 || 1, bw = (W - G) / all.length
  const p = at === null ? null : all[at]
  const split = G + past.length * bw
  return (
    <figure className="usage">
      <div className="usage-read">{p ? <><b>{longDay(p.day)}</b> : {p.kg === null ? 'fermé' : `${kg(p.kg)} ${p.f ? (p.day === today ? "encore prévus aujourd'hui" : 'prévus') : 'consommés'}`}</> : 'Consommation par jour : 28 jours mesurés, 14 jours prévus'}</div>
      <svg viewBox={`0 0 ${W} ${H + 22}`} role="img" aria-label={`Consommation mesurée et prévue de ${d.name}`} onPointerLeave={() => setAt(null)}>
        {[0.5, 1].map((g) => <g key={g}><line x1={G} x2={W} y1={H - (g * H) / 1.08} y2={H - (g * H) / 1.08} className="grid" /><text x={G - 6} y={H - (g * H) / 1.08 + 4} textAnchor="end" className="tick">{kg((max / 1.08) * g)}</text></g>)}
        {all.map((a, i) => {
          const h = ((a.kg ?? 0) / max) * H
          return (
            <g key={a.day} onPointerEnter={() => setAt(i)}>
              <rect x={G + i * bw} y="0" width={bw} height={H} fill="transparent" />
              {a.kg !== null && h > 0 && <path d={`M${G + i * bw + 1},${H}v${-Math.max(h - 3, 0)}q0,-3 3,-3h${bw - 8}q3,0 3,3v${Math.max(h - 3, 0)}z`} className={a.f ? 'bar next' : 'bar'} opacity={at === null || at === i ? 1 : 0.55} />}
            </g>
          )
        })}
        <line x1={G} x2={W} y1={H} y2={H} className="axis" />
        <text x={G} y={H + 16} className="tick">{all[0] && shortDay(all[0].day)}</text>
        {today && <text x={split} y={H + 16} className="tick strong">aujourd'hui</text>}
        <text x={W} y={H + 16} textAnchor="end" className="tick">{all.length > 0 && shortDay(all[all.length - 1].day)}</text>
      </svg>
      <figcaption><i className="key" /> mesuré par la balance <i className="key next" /> prévu</figcaption>
    </figure>
  )
}

const SERIES = [
  { id: 'lgbm', name: 'Romaine', color: '#2F7A45' },
  { id: 'mean4', name: 'Moyenne des 4 mêmes jours', color: '#7A4FC0' },
  { id: 'last', name: 'Même jour la semaine passée', color: '#D08A1C' },
] as const

export function ErrorChart({ e }: { e: Evaluation }) {
  const [at, setAt] = useState<number | null>(null)
  const months = Object.keys(e.wape_month.lgbm), W = 640, H = 220, L = 40, max = 0.8
  const x = (i: number) => L + 20 + (i / (months.length - 1)) * (W - L - 40), y = (v: number) => H - (v / max) * H
  const name = (m: string) => new Date(`${m}-15`).toLocaleDateString('fr-FR', { month: 'long' })
  return (
    <figure className="errors">
      <figcaption>{SERIES.map((s) => <span key={s.id}><i style={{ background: s.color }} />{s.name}{at !== null && <b> {pct(e.wape_month[s.id][months[at]])}</b>}</span>)}</figcaption>
      <svg viewBox={`0 -8 ${W} ${H + 34}`} role="img" aria-label="Erreur de prévision par mois" onPointerLeave={() => setAt(null)}>
        {[0, 0.2, 0.4, 0.6, 0.8].map((g) => <g key={g}><line x1={L} x2={W} y1={y(g)} y2={y(g)} className={g ? 'grid' : 'axis'} /><text x={L - 6} y={y(g) + 4} textAnchor="end" className="tick">{g * 100} %</text></g>)}
        {at !== null && <line x1={x(at)} x2={x(at)} y1="0" y2={H} className="cross" />}
        {[...SERIES].reverse().map((s) => <g key={s.id}>
          <polyline points={months.map((m, i) => `${x(i)},${y(e.wape_month[s.id][m])}`).join(' ')} fill="none" stroke={s.color} strokeWidth={s.id === 'lgbm' ? 3 : 2} strokeLinejoin="round" />
          {months.map((m, i) => <circle key={m} cx={x(i)} cy={y(e.wape_month[s.id][m])} r="4.500" fill={s.color} stroke="#fff" strokeWidth="2" />)}
        </g>)}
        {months.map((m, i) => <g key={m}><text x={x(i)} y={H + 20} textAnchor="middle" className="tick">{name(m)}</text><rect x={x(i) - 50} y="0" width="100" height={H} fill="transparent" onPointerEnter={() => setAt(i)} /></g>)}
      </svg>
      <details><summary>Voir les chiffres</summary>
        <table><thead><tr><th>Mois</th>{SERIES.map((q) => <th key={q.id} className="n">{q.name}</th>)}</tr></thead>
          <tbody>{months.map((m) => <tr key={m}><td>{name(m)}</td>{SERIES.map((q) => <td key={q.id} className="n">{pct(e.wape_month[q.id][m])}</td>)}</tr>)}</tbody></table>
      </details>
    </figure>
  )
}

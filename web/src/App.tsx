import { useCallback, useEffect, useRef, useState } from 'react'
import { DEMO, get, send } from './api'
import type { Alert, Detail, Evaluation, Movement, Order, Overview, Product, Supplier, Zone } from './api'
import { ErrorChart, TempLine, UsageChart } from './Chart'
import { WEEKDAYS, day, dayMonth, daysBetween, deg, eur, hour, inText, kg, longDay, pct, shortDay } from './format'

const TABS = [['cuisine', 'Cuisine'], ['commandes', 'Commandes'], ['mouvements', 'Scans et mouvements'], ['alertes', 'Alertes'], ['fournisseurs', 'Fournisseurs'], ['fiabilite', 'Fiabilité']] as const
type Tab = (typeof TABS)[number][0]
const tabFromHash = () => (TABS.find(([k]) => k === location.hash.slice(1))?.[0] ?? 'cuisine') as Tab

function useData<T>(path: string, refresh: unknown = 0) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const load = useCallback(() => get<T>(path).then((d) => { setData(d); setError('') }, (e) => setError(e.message)), [path])
  useEffect(() => { load() }, [load, refresh])
  return { data, error, load }
}

export default function App() {
  const [tab, setTab] = useState<Tab>(tabFromHash)
  const [open, setOpen] = useState<string | null>(null)
  const { data, error, load } = useData<Overview>('overview')
  useEffect(() => { const t = setInterval(load, 2000); return () => clearInterval(t) }, [load])
  useEffect(() => { const f = () => setTab(tabFromHash()); addEventListener('hashchange', f); return () => removeEventListener('hashchange', f) }, [])
  const live = data?.alerts.filter((a) => !a.acked_at).length ?? 0
  return (
    <>
      <header className="top">
        <a className="brand" href="#cuisine"><svg viewBox="0 0 60 40" aria-hidden="true"><path d="M2 13h56v4H2zM13 2h4v12h-4z" /><path d="M14 17h2v7h-2zM5 24h20c0 7-4 11-10 11S5 31 5 24z" /><path className="w" d="M44 9a4 4 0 0 1 4 4v7c3 2 4 4 4 7 0 5-3 8-8 8s-8-3-8-8c0-3 1-5 4-7v-7a4 4 0 0 1 4-4z" /></svg>Romaine</a>
        <nav aria-label="Pages">{TABS.map(([k, label]) => <a key={k} href={`#${k}`} aria-current={tab === k ? 'page' : undefined}>{label}{k === 'alertes' && live > 0 && <b className="count">{live}</b>}</a>)}</nav>
        {data && <time dateTime={data.clock}>{shortDay(data.clock)} {day(data.clock).toLocaleDateString('fr-FR', { month: 'long' })}, <b>{hour(data.clock)}</b></time>}
      </header>
      {DEMO && <p className="demo">Démo : une matinée de juillet 2022 rejouée en boucle. Les ventes sont réelles, les capteurs sont simulés. <a href="https://github.com/baluva/romaine">Voir le code</a></p>}
      <main>
        {error && !data && <p className="notice">Impossible de joindre le serveur. Vérifiez que l'API tourne sur le port 8010, la page se mettra à jour toute seule.</p>}
        {data && data.products.length === 0 && <p className="notice">Aucun produit pour l'instant. Lancez <code>python simulator/seed.py</code> pour remplir la cuisine pilote.</p>}
        {data && data.products.length > 0 && <>
          {tab === 'cuisine' && <Kitchen o={data} onOpen={setOpen} />}
          {tab === 'commandes' && <Orders o={data} reload={load} />}
          {tab === 'mouvements' && <Movements clock={data.clock} />}
          {tab === 'alertes' && <Alerts clock={data.clock} reload={load} />}
          {tab === 'fournisseurs' && <Suppliers />}
          {tab === 'fiabilite' && <Reliability />}
        </>}
      </main>
      {open && data && <Drawer id={open} clock={data.clock} onClose={() => setOpen(null)} />}
    </>
  )
}

/* ---------- Cuisine ---------- */

type State = 'ok' | 'low' | 'out'
function state(p: Product, o: Overview): State {
  if (o.alerts.some((a) => a.code === 'stockout' && a.target === p.key)) return 'out'
  return p.suggested_kg > 0 && p.can_order_today ? 'low' : 'ok'
}

const DAYS = 15   // aujourd'hui et les 14 jours que couvre la prévision
const at = (d: number) => `${((Math.max(0, d) + 0.5) / DAYS) * 100}%`

function Kitchen({ o, onOpen }: { o: Overview; onOpen: (k: string) => void }) {
  const toOrder = o.products.filter((p) => p.can_order_today && p.suggested_kg > 0)
  const out = o.products.filter((p) => state(p, o) === 'out')
  const urgent = o.alerts.filter((a) => a.code === 'temp' || a.code === 'expiry')
  const days = Array.from({ length: DAYS }, (_, i) => { const d = day(o.clock.slice(0, 10)); d.setDate(d.getDate() + i); return d })
  return (
    <>
      <section className="brief">
        <h1>{out.length ? `${out.length === 1 ? 'Un produit va manquer' : `${out.length} produits vont manquer`} avant la prochaine livraison` : 'Rien ne va manquer avant la prochaine livraison'}</h1>
        <p>{toOrder.length ? <>{toOrder.length === 1 ? 'Une commande est prête' : `${toOrder.length} produits sont à commander aujourd'hui`} : {toOrder.map((p) => inText(p.name)).join(', ')}. <a href="#commandes">Vérifier et commander</a></> : "Aucune commande à passer aujourd'hui."}</p>
        {urgent.length > 0 && <ul className="urgent">{urgent.map((a) => <li key={a.id} className={a.severity}><Mark s={a.severity} />{a.message}</li>)}</ul>}
      </section>
      <div className="days" aria-hidden="true">
        <p>Le poids s'arrête au jour où le produit manquera</p>
        <div>{days.map((d, i) => <span key={i} className={d.getDay() === 0 ? 'sun' : ''}>{i === 0 ? 'auj.' : <><i>{d.toLocaleDateString('fr-FR', { weekday: 'short' }).slice(0, 1)}</i>{d.getDate()}</>}</span>)}</div>
      </div>
      {o.zones.map((z) => <ZoneBlock key={z.key} z={z} o={o} onOpen={onOpen} />)}
      <p className="legend"><span><i className="lg goal" />livraison suivante, à atteindre avec un peu de marge</span><span><i className="lg low" />à commander aujourd'hui</span><span><i className="lg out" />manquera avant la livraison</span><span>Étiquettes : date limite du premier lot, couleur du jour</span></p>
    </>
  )
}

function ZoneBlock({ z, o, onOpen }: { z: Zone; o: Overview; onOpen: (k: string) => void }) {
  const hot = z.temp !== null && z.temp > z.max
  return (
    <section className="zone">
      <header>
        <h2>{z.name}</h2>
        <p className={hot ? 'temp hot' : 'temp'}>{z.temp === null ? 'pas de mesure' : deg(z.temp)}{hot && <small> au-dessus du maximum</small>}</p>
        <TempLine zone={z} />
      </header>
      {o.products.filter((p) => p.zone === z.key).map((p) => <Beam key={p.key} p={p} s={state(p, o)} clock={o.clock} onOpen={onOpen} />)}
    </section>
  )
}

function DayLabel({ date, from }: { date: string; from: string }) {
  const far = daysBetween(from, date) > 180   // au-delà de six mois, l'année compte plus que le jour
  const d = (day(date).getDay() + 6) % 7
  return <span className={`daylabel d${d}`}><b>{WEEKDAYS[d].slice(0, 3)}</b>{far ? day(date).toLocaleDateString('fr-FR', { month: '2-digit', year: 'numeric' }) : dayMonth(date)}</span>
}

/** Un produit : le fléau gradué en jours, et le poids posé au jour de la rupture. */
function Beam({ p, s, clock, onOpen }: { p: Product; s: State; clock: string; onOpen: (k: string) => void }) {
  const last = p.runs_out ? Math.min(daysBetween(clock, p.runs_out), DAYS - 1) : null
  const goal = daysBetween(clock, p.covers_until)
  const x = last === null ? '100%' : at(last)
  return (
    <button className={`beam ${s}`} onClick={() => onOpen(p.key)}>
      <span className="beam-name">{p.name}</span>
      {p.lots[0] ? <DayLabel date={p.lots[0].expires_on} from={clock} /> : <span className="beam-empty">vide</span>}
      <span className="arm" aria-hidden="true">
        <span className="held" style={{ width: x }} />
        {goal < DAYS && <span className="goal" style={{ left: at(goal) }} />}
        <svg className="weight" style={{ left: x }} viewBox="0 0 24 34"><path d="M12 1a5 5 0 0 1 2 9.600V13h1c4 2 7 6 7 11 0 6-4 9-10 9S2 30 2 24c0-5 3-9 7-11h1v-2.400A5 5 0 0 1 12 1zm0 3a2 2 0 1 0 0 4 2 2 0 0 0 0-4z" fillRule="evenodd" /></svg>
      </span>
      <span className="beam-kg">{kg(p.net_kg)}</span>
      <span className="beam-note">{s === 'out' ? <><Mark s="critical" />{last === 0 ? "manque aujourd'hui" : `manque ${shortDay(p.runs_out!)}`}</> : s === 'low' ? <><Mark s="warning" />commander {kg(p.suggested_kg)}</> : p.on_order_kg > 0 && p.on_order_due ? `${kg(p.on_order_kg)} livrés ${shortDay(p.on_order_due)}` : last === null ? 'plus de 14 jours' : `jusqu'à ${shortDay(p.runs_out!)}`}</span>
    </button>
  )
}

function Mark({ s }: { s: string }) {
  return s === 'critical'
    ? <svg className="mark critical" viewBox="0 0 16 16" aria-label="Urgent"><path d="M5 1h6l4 4v6l-4 4H5l-4-4V5z" /><path d="M8 4v5M8 11v1.500" stroke="#fff" strokeWidth="2" /></svg>
    : <svg className="mark warning" viewBox="0 0 16 16" aria-label="À surveiller"><path d="M8 1l7.500 14H.5z" /><path d="M8 6v4M8 11.500v1.500" stroke="#fff" strokeWidth="1.800" /></svg>
}

const KINDS: Record<string, string> = { out: 'prélevé', in: 'livré', waste: 'jeté', return: 'remis dans le bac' }

function Drawer({ id, clock, onClose }: { id: string; clock: string; onClose: () => void }) {
  const { data: d } = useData<Detail>(`products/${id}`, clock.slice(0, 15))
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { ref.current?.showModal() }, [])
  return (
    <dialog ref={ref} className="drawer" onClose={onClose} onClick={(e) => { if (e.target === e.currentTarget) onClose() }}>
      {d && <div className="drawer-in">
        <button className="close" onClick={onClose}>Fermer</button>
        <h2>{d.name}</h2>
        <p className="big">{kg(d.net_kg)} <small>en stock, soit {eur(d.net_kg * d.price_kg)}. {d.runs_out ? `Tient jusqu'à ${longDay(d.runs_out)}.` : 'Tient plus de 14 jours.'}</small></p>
        <UsageChart d={d} />
        <h3>Lots, dans l'ordre où les utiliser</h3>
        {d.lots.length ? <table><tbody>{d.lots.map((l) => <tr key={l.id}><td><DayLabel date={l.expires_on} from={clock} /></td><td>reçu {shortDay(l.received_at)}</td><td className="n">{kg(l.remaining_kg)} <small>sur {kg(l.received_kg)}</small></td></tr>)}</tbody></table> : <p>Le bac est vide.</p>}
        <h3>Derniers mouvements</h3>
        <table><tbody>{d.movements.slice(0, 7).map((m, i) => <tr key={i}><td>{shortDay(m.ts)}, {hour(m.ts)}</td><td>{KINDS[m.kind]}</td><td className="n">{m.kg > 0 ? '+' : '−'}{kg(Math.abs(m.kg))}</td></tr>)}</tbody></table>
      </div>}
    </dialog>
  )
}

/* ---------- Commandes ---------- */

function Orders({ o, reload }: { o: Overview; reload: () => void }) {
  const { data: suppliers } = useData<Supplier[]>('suppliers')
  const { data: orders, load } = useData<Order[]>('orders')
  if (!suppliers || !orders) return null
  const names = Object.fromEntries(o.products.map((p) => [p.key, p.name]))
  const today = suppliers.filter((s) => o.products.some((p) => p.supplier === s.key && p.can_order_today))
  return (
    <>
      <h1>Commandes du {longDay(o.clock)}</h1>
      {today.length === 0 && <p>Aucun fournisseur ne prend de commande aujourd'hui.</p>}
      <div className="tickets">{today.map((s) => <Ticket key={s.key} s={s} products={o.products.filter((p) => p.supplier === s.key)} onSent={() => { load(); reload() }} />)}</div>
      <h2>Commandes passées</h2>
      <table className="wide"><thead><tr><th>Fournisseur</th><th>Passée</th><th>Livraison</th><th>Contenu</th><th>État</th></tr></thead>
        <tbody>{orders.map((x) => <tr key={x.id}><td>{x.supplier}</td><td>{shortDay(x.created_at)}</td><td>{shortDay(x.due_on)}</td>
          <td>{x.lines.map((l) => `${names[l.product]} ${kg(l.ordered_kg)}`).join(', ')}</td><td>{x.status === 'received' ? 'reçue' : 'en route'}</td></tr>)}</tbody></table>
    </>
  )
}

function Ticket({ s, products, onSent }: { s: Supplier; products: Product[]; onSent: () => void }) {
  const [edit, setEdit] = useState<Record<string, string>>({})
  const [msg, setMsg] = useState('')
  const [sent, setSent] = useState<Record<string, number> | null>(null)
  const qty = (p: Product) => (edit[p.key] !== undefined ? Number(edit[p.key].replace(',', '.')) || 0 : p.suggested_kg)
  const shown = products.filter((p) => p.suggested_kg > 0 || edit[p.key] !== undefined)
  const rest = products.filter((p) => !shown.includes(p))
  const total = shown.reduce((t, p) => t + qty(p) * p.price_kg, 0)
  const submit = async () => {
    const lines = Object.fromEntries(shown.map((p) => [p.key, qty(p)]).filter(([, q]) => (q as number) > 0)) as Record<string, number>
    try { await send('POST', 'orders', { supplier: s.key, lines }); setSent(lines); setEdit({}); setMsg('') ; onSent() } catch (e) { setMsg((e as Error).message) }
  }
  const mail = sent && `mailto:${s.email}?subject=${encodeURIComponent('Commande')}&body=${encodeURIComponent(`Bonjour,\n\nMerci de livrer :\n${Object.entries(sent).map(([k, q]) => `- ${products.find((p) => p.key === k)?.name} : ${q} kg`).join('\n')}\n`)}`
  return (
    <article className="ticket">
      <h2>{s.name}</h2>
      <p>Livraison {longDay(products[0].arrives)}. La suivante arrivera {longDay(products[0].covers_until)}.</p>
      {shown.map((p) => <div className="tline" key={p.key}>
        <label htmlFor={`q-${p.key}`}>{p.name}</label>
        <span className="qty"><input id={`q-${p.key}`} inputMode="decimal" value={edit[p.key] ?? String(p.suggested_kg).replace('.', ',')} onChange={(e) => setEdit({ ...edit, [p.key]: e.target.value })} /> kg</span>
        <small>Besoin {kg(p.need_kg)}, marge {kg(p.safety_kg)}, en stock {kg(p.net_kg)}{p.on_order_kg > 0 && `, en route ${kg(p.on_order_kg)}`}. Par {kg(p.pack_kg)}.</small>
      </div>)}
      {rest.length > 0 && <p className="rest">Pas besoin de : {rest.map((p, i) => <span key={p.key}>{i > 0 && ', '}<button className="link" onClick={() => setEdit({ ...edit, [p.key]: '0' })}>{inText(p.name)}</button></span>)}.</p>}
      {sent ? <p className="done">Commande enregistrée. <a href={mail!}>Ouvrir l'e-mail au fournisseur</a></p>
        : shown.length > 0 && <div className="send"><b>{eur(total)}</b><button className="primary" onClick={submit} disabled={total <= 0}>Enregistrer la commande</button></div>}
      {msg && <p className="notice" role="alert">{msg}</p>}
    </article>
  )
}

/* ---------- Scans et mouvements ---------- */

function Movements({ clock }: { clock: string }) {
  const { data } = useData<Movement[]>('movements', clock)
  const [mode, setMode] = useState<'receive' | 'discard'>('receive')
  const [code, setCode] = useState('')
  const [res, setRes] = useState<{ ok: boolean; message: string } | null>(null)
  const scan = async (e: React.FormEvent) => {
    e.preventDefault()
    try { setRes(await send('POST', 'scan', { code, mode })) } catch (x) { setRes({ ok: false, message: (x as Error).message }) }
    setCode('')
  }
  return (
    <>
      <h1>Scanner un produit</h1>
      <form className="scan" onSubmit={scan}>
        <fieldset><legend>Que faites-vous ?</legend>
          <label><input type="radio" checked={mode === 'receive'} onChange={() => setMode('receive')} /> Je reçois une livraison</label>
          <label><input type="radio" checked={mode === 'discard'} onChange={() => setMode('discard')} /> Je jette un produit</label></fieldset>
        <label className="code">Code-barres ou badge RFID<input autoFocus required maxLength={20} value={code} onChange={(e) => setCode(e.target.value)} /></label>
        <button className="primary">Valider le code</button>
        <p className={res && !res.ok ? 'bad' : ''} role="status">{res ? res.message : 'Un lecteur USB remplit ce champ et valide tout seul. La quantité vient ensuite de la balance.'}</p>
      </form>
      <h2>Ce que les balances ont vu</h2>
      <table className="wide"><thead><tr><th>Quand</th><th>Produit</th><th>Mouvement</th><th className="n">Quantité</th></tr></thead>
        <tbody>{data?.slice(0, 40).map((m) => <tr key={m.id}><td>{shortDay(m.ts)}, {hour(m.ts)}</td><td>{m.name}</td><td><span className={`kind ${m.kind}`}>{KINDS[m.kind]}</span></td><td className="n">{m.kg > 0 ? '+' : '−'}{kg(Math.abs(m.kg))}</td></tr>)}</tbody></table>
    </>
  )
}

/* ---------- Alertes ---------- */

function Alerts({ clock, reload }: { clock: string; reload: () => void }) {
  const { data, load } = useData<Alert[]>('alerts', clock)
  const [msg, setMsg] = useState('')
  const ack = (id: number) => send('POST', `alerts/${id}/ack`).then(() => { load(); reload() }, (e) => setMsg(e.message))
  const now = data?.filter((a) => !a.closed_at) ?? [], past = data?.filter((a) => a.closed_at) ?? []
  return (
    <>
      <h1>{now.length ? `${now.length} alerte${now.length > 1 ? 's' : ''} en cours` : 'Aucune alerte en cours'}</h1>
      {msg && <p className="notice" role="alert">{msg}</p>}
      <ul className="alerts">{now.map((a) => <li key={a.id}><Mark s={a.severity} /><div><p>{a.message}</p><small>depuis {shortDay(a.opened_at)}, {hour(a.opened_at)}</small></div>
        {a.acked_at ? <small>pris en charge</small> : <button onClick={() => ack(a.id)}>Je m'en occupe</button>}</li>)}</ul>
      <h2>Déjà réglées</h2>
      <table className="wide"><tbody>{past.map((a) => <tr key={a.id}><td>{shortDay(a.opened_at)} {dayMonth(a.opened_at)}, {hour(a.opened_at)}</td><td>{a.message}</td></tr>)}</tbody></table>
    </>
  )
}

/* ---------- Fournisseurs ---------- */

function Suppliers() {
  const { data, load } = useData<Supplier[]>('suppliers')
  return <><h1>Fournisseurs</h1><p>Les jours de commande et le délai servent au calcul des quantités. Gardez-les à jour.</p>
    <div className="suppliers">{data?.map((s) => <SupplierForm key={s.key} s={s} onSaved={load} />)}</div></>
}

function SupplierForm({ s, onSaved }: { s: Supplier; onSaved: () => void }) {
  const [f, setF] = useState(s)
  const [msg, setMsg] = useState('')
  const save = (e: React.FormEvent) => {
    e.preventDefault()
    send('PUT', `suppliers/${s.key}`, { name: f.name, email: f.email, lead_days: f.lead_days, order_weekdays: f.order_weekdays })
      .then(() => { setMsg('Fournisseur enregistré.'); onSaved() }, (x) => setMsg(x.message))
  }
  const toggle = (d: number) => setF({ ...f, order_weekdays: f.order_weekdays.includes(d) ? f.order_weekdays.filter((x) => x !== d) : [...f.order_weekdays, d] })
  return (
    <form className="supplier" onSubmit={save}>
      <label>Nom<input value={f.name} required onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
      <label>E-mail des commandes<input type="email" value={f.email} required onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
      <label>Livré après (jours)<input type="number" min={0} max={10} value={f.lead_days} onChange={(e) => setF({ ...f, lead_days: Number(e.target.value) })} /></label>
      <fieldset><legend>Prend les commandes le</legend>{WEEKDAYS.slice(0, 6).map((w, d) => <label key={w}><input type="checkbox" checked={f.order_weekdays.includes(d)} onChange={() => toggle(d)} /> {w}</label>)}</fieldset>
      <p>{s.products.join(', ')}</p>
      <div className="send"><span role="status">{msg}</span><button className="primary">Enregistrer le fournisseur</button></div>
    </form>
  )
}

/* ---------- Fiabilité ---------- */

function Reliability() {
  const { data: e } = useData<Evaluation>('evaluation')
  if (!e) return null
  const rows: [string, string][] = [['prevision', 'Romaine'], ['seuil x1.25', 'Seuil fixe serré'], ['seuil x1.5', 'Seuil fixe moyen'], ['seuil x2.0', 'Seuil fixe large']]
  return (
    <div className="prose">
      <h1>Peut-on faire confiance aux quantités proposées ?</h1>
      <p>Le modèle a été testé sur six mois de ventes qu'il n'avait jamais vus, d'avril à septembre 2022. Chaque prévision ne connaît que les jours précédents.</p>
      <h2>Erreur moyenne, de un à sept jours à l'avance</h2>
      <ErrorChart e={e} />
      <p>Sur la période, Romaine se trompe de {pct(e.wape['LightGBM'])} par produit et par jour, contre {pct(e.wape['Moyenne des 4 mêmes jours'])} pour la moyenne des quatre mêmes jours. En avril et en mai, la moyenne simple fait mieux. L'explication la plus probable : le modèle n'avait encore vu qu'un seul printemps.</p>
      <h2>Ce que ça change dans la réserve</h2>
      <p>La même demi-année rejouée avec les mêmes fournisseurs. Un seuil fixe consiste à recommander dès que le bac passe sous un niveau choisi à l'avance.</p>
      <table className="wide"><thead><tr><th>Façon de commander</th><th className="n">Ruptures (jours × produits)</th><th className="n">Jeté</th><th className="n">Stock moyen</th></tr></thead>
        <tbody>{rows.map(([k, n], i) => <tr key={k} className={i ? '' : 'us'}><td>{n}</td><td className="n">{e.policies[k].stockout_days}</td><td className="n">{eur(e.policies[k].waste_eur)}</td><td className="n">{eur(e.policies[k].avg_stock_eur)}</td></tr>)}</tbody></table>
      <p>Ce test est une simulation : les ventes sont réelles, mais les recettes qui les convertissent en ingrédients sont estimées.</p>
    </div>
  )
}

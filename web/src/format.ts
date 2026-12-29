const nf = (d: number) => new Intl.NumberFormat('fr-FR', { maximumFractionDigits: d, minimumFractionDigits: 0 })
export const kg = (v: number) => (Math.abs(v) < 1 ? `${nf(0).format(v * 1000)}\u00a0g` : `${nf(Math.abs(v) < 20 ? 1 : 0).format(v)}\u00a0kg`)
export const eur = (v: number) => `${nf(0).format(v)}\u00a0€`
export const deg = (v: number) => `${v.toFixed(1).replace('.', ',')}\u00a0°C`
export const pct = (v: number) => `${nf(1).format(v * 100)}\u00a0%`
// les dates arrivent sans fuseau : on les lit comme heure locale de la cuisine
export const day = (s: string) => new Date(s.length === 10 ? `${s}T12:00` : s)
const df = (o: Intl.DateTimeFormatOptions) => (s: string) => day(s).toLocaleDateString('fr-FR', o)
export const shortDay = df({ weekday: 'short', day: 'numeric' })
/** Nom de produit dans une phrase : « farine de tradition T65 ». */
export const inText = (s: string) => s[0].toLowerCase() + s.slice(1)
export const longDay = df({ weekday: 'long', day: 'numeric', month: 'long' })
export const dayMonth = df({ day: '2-digit', month: '2-digit' })
export const hour = (s: string) => day(s).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
export const fullDate = df({ weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
export const daysBetween = (a: string, b: string) => Math.round((+day(b.slice(0, 10)) - +day(a.slice(0, 10))) / 864e5)
export const WEEKDAYS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']

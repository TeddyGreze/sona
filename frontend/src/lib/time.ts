const pad = (n: number) => String(n).padStart(2, '0')

/** 62.35 → « 1:02,35 » (centièmes, virgule française). */
export function formatTime(seconds: number): string {
  const totalCs = Math.round(Math.max(0, seconds) * 100)
  const cs = totalCs % 100
  const totalS = Math.floor(totalCs / 100)
  const s = totalS % 60
  const m = Math.floor(totalS / 60) % 60
  const h = Math.floor(totalS / 3600)
  const head = h > 0 ? `${h}:${pad(m)}` : String(m)
  return `${head}:${pad(s)},${pad(cs)}`
}

/** 212.9 → « 3:32 ». */
export function formatDuration(seconds: number): string {
  const total = Math.floor(Math.max(0, seconds))
  const s = total % 60
  const m = Math.floor(total / 60) % 60
  const h = Math.floor(total / 3600)
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`
}

/** Accepte « 1:02,35 », « 1:02.35 », « 62,5 », « 1:02:03 ». Renvoie null si invalide. */
export function parseTime(text: string): number | null {
  const clean = text.trim().replace(',', '.')
  if (!/^\d+(:\d{1,2}){0,2}(\.\d+)?$/.test(clean)) return null
  const parts = clean.split(':')
  const seconds = Number(parts.pop())
  const units = parts.map(Number)
  if (units.length > 0 && seconds >= 60) return null
  if (units.length === 2 && units[1] >= 60) return null
  return units.reduce((acc, v) => acc * 60 + v, 0) * 60 ** (units.length > 0 ? 1 : 0) + seconds
}

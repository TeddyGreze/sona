/** Fenêtre visible de la forme d'onde (en secondes) et calcul des barres à dessiner. */

export type View = { start: number; end: number }
export type Hires = { data: Uint8Array; rate: number }

/** Zoom maximal : 2 s sur toute la largeur (≈ 10 ms par barre). */
export const MIN_SPAN = 2

export function clampView(v: View, duration: number): View {
  const span = Math.min(duration, Math.max(Math.min(MIN_SPAN, duration), v.end - v.start))
  let start = Math.max(0, v.start)
  if (start + span > duration) start = Math.max(0, duration - span)
  return { start, end: start + span }
}

/** Zoom d'un facteur `factor` (>1 : rapproche) en gardant `anchor` à la même position à l'écran. */
export function zoomAt(v: View, duration: number, anchor: number, factor: number): View {
  const span = v.end - v.start
  const next = Math.min(duration, Math.max(MIN_SPAN, span / factor))
  const ratio = span > 0 ? (anchor - v.start) / span : 0.5
  return clampView({ start: anchor - ratio * next, end: anchor - ratio * next + next }, duration)
}

export function panBy(v: View, duration: number, seconds: number): View {
  return clampView({ start: v.start + seconds, end: v.end + seconds }, duration)
}

/** Cadre une plage avec un peu de marge de chaque côté. */
export function fit(range: View, duration: number, padding = 0.08): View {
  const span = Math.max(MIN_SPAN, (range.end - range.start) * (1 + 2 * padding))
  const center = (range.start + range.end) / 2
  return clampView({ start: center - span / 2, end: center + span / 2 }, duration)
}

/** Suit la tête de lecture : ne bouge que si elle sort de la vue (tourne alors la « page »). */
export function follow(v: View, duration: number, t: number): View {
  const span = v.end - v.start
  if (t >= v.start && t <= v.end) return v
  return clampView({ start: t - span * 0.1, end: t - span * 0.1 + span }, duration)
}

/**
 * Hauteurs (0-1) des `count` barres visibles. Normalisées sur le maximum de toute la piste, pour que
 * zoomer sur un passage calme ne le fasse pas paraître fort. Les pics fins (100/s) remplacent les
 * pics globaux dès qu'ils sont disponibles ; d'ici là, les pics globaux s'étirent provisoirement.
 */
export function barsFor(view: View, count: number, low: number[], duration: number, hires: Hires | null): Float32Array {
  const out = new Float32Array(Math.max(1, count))
  const span = view.end - view.start
  if (!duration || span <= 0) return out
  if (hires && hires.data.length) {
    let max = 0
    for (const v of hires.data) if (v > max) max = v
    max = max || 1
    for (let i = 0; i < out.length; i++) {
      const a = Math.floor((view.start + (i / out.length) * span) * hires.rate)
      const b = Math.max(a + 1, Math.floor((view.start + ((i + 1) / out.length) * span) * hires.rate))
      let m = 0
      for (let j = Math.max(0, a); j < b && j < hires.data.length; j++) if (hires.data[j] > m) m = hires.data[j]
      out[i] = m / max
    }
    return out
  }
  const max = low.reduce((acc, v) => Math.max(acc, v), 0) || 1
  for (let i = 0; i < out.length; i++) {
    const t0 = view.start + (i / out.length) * span
    const t1 = view.start + ((i + 1) / out.length) * span
    const a = Math.floor((t0 / duration) * low.length)
    const b = Math.max(a + 1, Math.floor((t1 / duration) * low.length))
    let m = 0
    for (let j = Math.max(0, a); j < b && j < low.length; j++) m = Math.max(m, low[j])
    out[i] = m / max
  }
  return out
}

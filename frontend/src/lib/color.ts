export type Hsl = { h: number; s: number; l: number }

function rgbToHsl(r: number, g: number, b: number): Hsl {
  r /= 255
  g /= 255
  b /= 255
  const max = Math.max(r, g, b)
  const min = Math.min(r, g, b)
  const l = (max + min) / 2
  const d = max - min
  if (d === 0) return { h: 0, s: 0, l: l * 100 }
  const s = d / (1 - Math.abs(2 * l - 1))
  let h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4
  h = (h * 60 + 360) % 360
  return { h, s: s * 100, l: l * 100 }
}

const BINS = 24

/**
 * Couleur la plus « vivante » d'une pochette : histogramme des teintes pondéré par
 * la saturation, en ignorant les pixels trop sombres, trop clairs ou gris.
 */
export function pickAccent(data: Uint8ClampedArray): Hsl | null {
  const weight = new Array<number>(BINS).fill(0)
  const counts = new Array<number>(BINS).fill(0)
  const sums = Array.from({ length: BINS }, () => ({ x: 0, y: 0, s: 0, l: 0 }))
  let total = 0
  for (let i = 0; i < data.length; i += 4) {
    if (data[i + 3] < 128) continue
    total++
    const c = rgbToHsl(data[i], data[i + 1], data[i + 2])
    if (c.s < 25 || c.l < 12 || c.l > 92) continue
    const w = (c.s / 100) * (1 - Math.abs(c.l - 50) / 50)
    const bin = Math.floor(c.h / (360 / BINS)) % BINS
    weight[bin] += w
    counts[bin]++
    const rad = (c.h * Math.PI) / 180
    sums[bin].x += Math.cos(rad) * w
    sums[bin].y += Math.sin(rad) * w
    sums[bin].s += c.s * w
    sums[bin].l += c.l * w
  }
  // Fusionne chaque case avec ses voisines pour ne pas couper une teinte en deux.
  let best = -1
  let bestWeight = 0
  for (let i = 0; i < BINS; i++) {
    const w = weight[i] + 0.5 * (weight[(i + 1) % BINS] + weight[(i + BINS - 1) % BINS])
    if (w > bestWeight) {
      bestWeight = w
      best = i
    }
  }
  // Une petite zone vive suffit (veste rouge sur pochette sombre), mais pas quelques pixels isolés.
  if (best < 0 || total === 0 || counts[best] / total < 0.015) return null
  const sum = sums[best]
  const h = ((Math.atan2(sum.y, sum.x) * 180) / Math.PI + 360) % 360
  return { h: Math.round(h), s: Math.round(sum.s / weight[best]), l: Math.round(sum.l / weight[best]) }
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))

/** Version lisible de l'accent : sombre sur fond clair, claire sur fond sombre. */
export function accentCss({ h, s, l }: Hsl, mode: 'light' | 'dark'): string {
  const sat = clamp(s, 55, 90)
  // Les jaunes et les verts paraissent plus clairs : on les assombrit davantage en mode clair.
  const bright = h > 40 && h < 170
  const light = mode === 'light' ? clamp(l, 30, bright ? 36 : 46) : clamp(l, 58, 70)
  return `hsl(${Math.round(h)} ${Math.round(sat)}% ${Math.round(light)}%)`
}

import { describe, expect, it } from 'vitest'
import { accentCss, pickAccent } from './color'

function pixels(colors: [number, number, number][]): Uint8ClampedArray {
  const data = new Uint8ClampedArray(colors.length * 4)
  colors.forEach(([r, g, b], i) => data.set([r, g, b, 255], i * 4))
  return data
}

describe('pickAccent', () => {
  it('trouve la couleur dominante saturée malgré un fond gris', () => {
    const data = pixels([...Array(60).fill([128, 128, 128]), ...Array(40).fill([220, 30, 40])])
    const hsl = pickAccent(data)!
    expect(hsl.h < 10 || hsl.h > 350).toBe(true)
  })
  it('trouve une petite zone saturée dans une pochette sombre', () => {
    const data = pixels([...Array(95).fill([12, 10, 10]), ...Array(5).fill([90, 15, 18])])
    const hsl = pickAccent(data)!
    expect(hsl).not.toBeNull()
    expect(hsl.h < 10 || hsl.h > 350).toBe(true)
  })
  it('renvoie null pour une image en niveaux de gris', () => {
    expect(pickAccent(pixels(Array(100).fill([90, 90, 90])))).toBeNull()
  })
})

describe('accentCss', () => {
  it('assombrit en mode clair et éclaircit en mode sombre pour le contraste', () => {
    const hsl = { h: 50, s: 90, l: 85 }
    expect(accentCss(hsl, 'light')).toMatch(/hsl\(50 \d+% (3\d|4[0-6])%\)/)
    expect(accentCss({ h: 220, s: 80, l: 20 }, 'dark')).toMatch(/hsl\(220 \d+% (5[8-9]|6\d|70)%\)/)
  })
})

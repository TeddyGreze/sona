import { describe, expect, it } from 'vitest'
import { barsFor, clampView, fit, follow, MIN_SPAN, panBy, zoomAt } from './zoom'

const D = 300

describe('zoomAt', () => {
  it('garde l’instant visé sous le pointeur', () => {
    const v = zoomAt({ start: 0, end: 300 }, D, 150, 2)
    expect(v).toEqual({ start: 75, end: 225 })
    const anchored = zoomAt({ start: 0, end: 300 }, D, 30, 4)
    // 30 s était à 10 % de la largeur : il y reste
    expect((30 - anchored.start) / (anchored.end - anchored.start)).toBeCloseTo(0.1)
  })
  it('borne le zoom et la vue', () => {
    expect(zoomAt({ start: 0, end: 300 }, D, 10, 1e6).end - zoomAt({ start: 0, end: 300 }, D, 10, 1e6).start).toBeCloseTo(MIN_SPAN)
    expect(zoomAt({ start: 100, end: 200 }, D, 150, 0.01)).toEqual({ start: 0, end: 300 })
    expect(clampView({ start: -20, end: 40 }, D)).toEqual({ start: 0, end: 60 })
    expect(clampView({ start: 280, end: 340 }, D)).toEqual({ start: 240, end: 300 })
  })
})

describe('panBy, fit, follow', () => {
  it('déplace sans sortir de la piste', () => {
    expect(panBy({ start: 10, end: 70 }, D, -50)).toEqual({ start: 0, end: 60 })
  })
  it('cadre la sélection avec un peu de marge', () => {
    const v = fit({ start: 100, end: 120 }, D)
    expect(v.start).toBeLessThan(100)
    expect(v.end).toBeGreaterThan(120)
    expect(v.end - v.start).toBeLessThan(30)
  })
  it('suit la tête de lecture qui sort de la vue, sinon ne bouge pas', () => {
    const v = { start: 0, end: 60 }
    expect(follow(v, D, 30)).toBe(v)
    const next = follow(v, D, 61)
    expect(next.start).toBeGreaterThan(50)
    expect(next.end - next.start).toBe(60)
  })
})

describe('barsFor', () => {
  const low = Array.from({ length: 1600 }, (_, i) => (i < 800 ? 0.1 : 0.5))
  it('sans pics fins : rééchantillonne les pics globaux sur la fenêtre visible', () => {
    const bars = barsFor({ start: 0, end: 150 }, 300, low, D, null)
    expect(bars.length).toBe(300)
    expect(Math.max(...bars)).toBeCloseTo(0.2) // normalisé sur le maximum global (0,5), pas sur la fenêtre
  })
  it('avec pics fins : utilise la résolution 100/s', () => {
    const hires = new Uint8Array(D * 100).fill(0)
    hires[15000] = 255 // un seul pic à 150 s
    const bars = barsFor({ start: 149, end: 151 }, 200, low, D, { data: hires, rate: 100 })
    expect(bars.length).toBe(200)
    expect(Math.max(...bars)).toBeCloseTo(1)
    expect(bars.filter((b) => b > 0.5).length).toBeLessThan(5)
  })
})

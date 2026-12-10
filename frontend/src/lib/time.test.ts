import { describe, expect, it } from 'vitest'
import { formatDuration, formatTime, parseTime } from './time'

describe('formatTime', () => {
  it('affiche minutes, secondes et centièmes avec une virgule', () => {
    expect(formatTime(62.35)).toBe('1:02,35')
    expect(formatTime(0)).toBe('0:00,00')
  })
  it('gère les heures', () => {
    expect(formatTime(3723.5)).toBe('1:02:03,50')
  })
  it('n’arrondit jamais au-delà de 59,99', () => {
    expect(formatTime(59.999)).toBe('1:00,00')
  })
})

describe('formatDuration', () => {
  it('format court sans décimales', () => {
    expect(formatDuration(212.9)).toBe('3:32')
    expect(formatDuration(3723)).toBe('1:02:03')
  })
})

describe('parseTime', () => {
  it.each([
    ['1:02,35', 62.35],
    ['1:02.35', 62.35],
    ['62.5', 62.5],
    ['62,5', 62.5],
    ['1:02:03', 3723],
    [' 0:18 ', 18],
  ])('%s → %d', (text, expected) => {
    expect(parseTime(text)).toBeCloseTo(expected, 5)
  })
  it.each(['', 'abc', '1:75', '-3', '1::2'])('refuse %s', (text) => {
    expect(parseTime(text)).toBeNull()
  })
})

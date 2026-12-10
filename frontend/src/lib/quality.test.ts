import { describe, expect, it } from 'vitest'
import type { FormatOption } from '../types'
import { effectiveQuality, exportNotes } from './quality'

const opus: FormatOption = {
  id: 'opus', label: 'Opus', ext: 'opus', lossless: false, note: '', default: 'original',
  qualities: [
    { id: 'original', label: 'Original, sans ré-encodage' },
    { id: '160', label: '160 kb/s' },
    { id: '128', label: '128 kb/s' },
  ],
}
const mp3: FormatOption = {
  id: 'mp3', label: 'MP3', ext: 'mp3', lossless: false, note: '', default: 'v0',
  qualities: [{ id: '320', label: '320 kb/s' }, { id: 'v0', label: 'VBR V0' }, { id: '128', label: '128 kb/s' }],
}
const flac: FormatOption = {
  id: 'flac', label: 'FLAC', ext: 'flac', lossless: true, note: 'aucun gain de qualité', default: 'lossless',
  qualities: [{ id: 'lossless', label: 'Sans perte' }],
}
const source = { codec: 'opus', bitrate: 129000, sampleRate: 48000 }

describe('effectiveQuality', () => {
  it('garde le choix quand il est possible', () => {
    expect(effectiveQuality(opus, 'original', false)).toBe('original')
  })
  it('quitte « original » quand des fondus imposent un ré-encodage', () => {
    expect(effectiveQuality(opus, 'original', true)).toBe('160')
  })
  it('retombe sur la qualité par défaut si le choix n’existe pas pour ce format', () => {
    expect(effectiveQuality(mp3, 'original', false)).toBe('v0')
  })
})

describe('exportNotes', () => {
  it('reprend la note honnête du format sans perte', () => {
    expect(exportNotes({ format: flac, quality: 'lossless', source, trimmed: false, fades: false })).toContain(
      'aucun gain de qualité',
    )
  })
  it('signale un débit supérieur à la source', () => {
    const notes = exportNotes({ format: mp3, quality: '320', source, trimmed: false, fades: false })
    expect(notes.join(' ')).toMatch(/129 kb\/s/)
  })
  it('ne dit rien pour un débit inférieur à la source', () => {
    expect(exportNotes({ format: mp3, quality: '128', source, trimmed: false, fades: false })).toEqual([])
  })
  it('explique la précision de coupe en mode original', () => {
    const notes = exportNotes({ format: opus, quality: 'original', source, trimmed: true, fades: false })
    expect(notes.join(' ')).toMatch(/20 ms/)
  })
  it('explique pourquoi « original » est indisponible avec des fondus', () => {
    const notes = exportNotes({ format: opus, quality: '160', source, trimmed: false, fades: true })
    expect(notes.join(' ')).toMatch(/fondus/)
  })
})

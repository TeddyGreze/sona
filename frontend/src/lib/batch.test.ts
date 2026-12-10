import { describe, expect, it } from 'vitest'
import type { ExportSettings } from '../hooks/useSettings'
import type { FormatOption, TrackState } from '../types'
import { batchQualities, buildBatch } from './batch'
import { applyMatch } from './match'
import { newItem } from './queue'

const fmt = (id: 'mp3' | 'opus', copy: boolean): FormatOption => ({
  id, label: id.toUpperCase(), ext: id, lossless: false, note: '',
  default: copy ? 'original' : id === 'mp3' ? 'v0' : '160',
  qualities: [
    ...(copy ? [{ id: 'original', label: 'Original, sans ré-encodage' }] : []),
    { id: id === 'mp3' ? 'v0' : '160', label: id === 'mp3' ? 'VBR V0' : '160 kb/s' },
  ],
})

const ready = (title: string, copyOpus: boolean): TrackState => ({
  status: 'ready', progress: 1, error: null, preview: null, duration: 100,
  meta: { title, artist: 'A', album: '' },
  suggestions: [{ kind: 'silence', label: 's', start: 2, end: 95 }],
  formats: [fmt('mp3', false), fmt('opus', copyOpus)],
})

const settings: ExportSettings = {
  format: 'mp3', quality: {}, includeCover: true, square: true, autoTrim: 'silence', numbered: true, lyrics: 'lrc', loudness: 'off',
}

function item(state: TrackState | null, trackId: string | null = 't', error: string | null = null) {
  return { ...newItem(`https://x.com/${Math.random()}`), state, trackId, error }
}

describe('buildBatch', () => {
  it('prend les pistes prêtes dans l’ordre, avec coupe auto et retouches', () => {
    const a = item(ready('A', true), 'ta')
    const b = { ...item(ready('B', true), 'tb') }
    b.edits = { range: { start: 10, end: 50 }, fadeIn: 1, fadeOut: 0, meta: { title: 'B2', artist: 'X', album: 'Y' }, match: null }
    const loading = item({ ...ready('C', true), status: 'downloading' }, 'tc')
    const broken = item(null, null, 'Vidéo privée')
    const { body, uids, pending, failed } = buildBatch([a, loading, b, broken], settings)
    expect(uids).toEqual([a.uid, b.uid])
    expect(pending).toBe(1)
    expect(failed).toBe(1)
    expect(body!.items).toEqual([
      { trackId: 'ta', start: 2, end: 95, fadeIn: 0, fadeOut: 0, title: 'A', artist: 'A', album: '', coverUrl: null },
      { trackId: 'tb', start: 10, end: 50, fadeIn: 1, fadeOut: 0, title: 'B2', artist: 'X', album: 'Y', coverUrl: null },
    ])
    expect(body).toMatchObject({ format: 'mp3', quality: 'v0', numbered: true, squareCover: true, lyrics: 'lrc' })
  })
  it('transmet les vraies métadonnées et la pochette HD d’une correspondance appliquée', () => {
    const a = item(ready('A', true), 'ta')
    const hd = 'https://is1-ssl.mzstatic.com/x/1200x1200bb.jpg'
    a.edits = applyMatch(a.edits, {
      source: 'itunes', sourceLabel: 'Apple Music', id: '1', title: 'Thriller', artist: 'Michael Jackson', album: 'Thriller',
      year: '1982', track: 4, trackTotal: 9, disc: 1, genre: 'Pop', isrc: 'USSM19902989', duration: 358, cover: hd,
      score: 1, confidence: 'sure',
    })
    expect(buildBatch([a], settings).body!.items[0]).toMatchObject({
      title: 'Thriller', year: '1982', track: 4, trackTotal: 9, disc: 1, genre: 'Pop', isrc: 'USSM19902989', coverUrl: hd,
    })
  })
  it('aucun corps sans piste prête', () => {
    expect(buildBatch([item(null, null)], settings).body).toBeNull()
  })
})

describe('batchQualities', () => {
  it('« Original » proposé si au moins une piste le permet, avec un libellé honnête', () => {
    const items = [item(ready('A', true)), item(ready('B', false))]
    const { options, defaultId } = batchQualities(items, 'opus')
    expect(options[0]).toEqual({ id: 'original', label: 'Original si possible, sinon 160 kb/s' })
    expect(defaultId).toBe('original')
  })
  it('pas d’« Original » si aucune piste ne le permet', () => {
    const { options, defaultId } = batchQualities([item(ready('A', false))], 'opus')
    expect(options.map((o) => o.id)).toEqual(['160'])
    expect(defaultId).toBe('160')
  })
})

import { describe, expect, it } from 'vitest'
import type { Candidate } from '../types'
import { applyMatch, bestSure, candidateMeta, effectiveCover, exportCoverUrl, metaDiff, revertMatch } from './match'
import type { Edits } from './queue'

const cand: Candidate = {
  source: 'itunes', sourceLabel: 'Apple Music', id: '1', title: 'Thriller', artist: 'Michael Jackson', album: 'Thriller',
  year: '1982', track: 4, trackTotal: 9, disc: 1, genre: 'Pop', isrc: '', duration: 358,
  cover: 'https://is1-ssl.mzstatic.com/x/1200x1200bb.jpg', score: 0.98, confidence: 'sure',
}
const blank: Edits = { range: null, fadeIn: 0, fadeOut: 0, meta: null, match: null }
const suggested = { title: 'Thriller', artist: 'Michael Jackson', album: '' }

describe('appliquer puis annuler une correspondance', () => {
  it('remplace les métadonnées et la pochette, puis revient exactement à l’état d’avant', () => {
    const edited: Edits = { ...blank, meta: { title: 'Thriller (clip)', artist: 'MJ', album: '' } }
    const applied = applyMatch(edited, cand)
    expect(applied.meta).toEqual(candidateMeta(cand))
    expect(exportCoverUrl(applied)).toBe(cand.cover)
    expect(effectiveCover('t1', applied, true, 'https://i.ytimg.com/x.jpg')).toBe(`/api/covers?url=${encodeURIComponent(cand.cover!)}`)
    const reverted = revertMatch(applied)
    expect(reverted.meta).toEqual(edited.meta)
    expect(reverted.match).toBeNull()
    expect(exportCoverUrl(reverted)).toBeNull()
    expect(effectiveCover('t1', reverted, true, null)).toBe('/api/tracks/t1/cover')
  })
  it('sans retouche préalable, l’annulation rend les métadonnées suggérées', () => {
    expect(revertMatch(applyMatch(blank, cand)).meta).toBeNull()
  })
  it('sans pochette HD, on garde la miniature', () => {
    const applied = applyMatch(blank, { ...cand, cover: null })
    expect(exportCoverUrl(applied)).toBeNull()
    expect(effectiveCover('t1', applied, false, 'https://i.ytimg.com/x.jpg')).toBe('https://i.ytimg.com/x.jpg')
  })
})

describe('metaDiff', () => {
  it('liste les champs qui changent', () => {
    const rows = metaDiff(suggested, cand)
    expect(rows.find((r) => r.label === 'Album')).toEqual({ label: 'Album', before: '', after: 'Thriller', changed: true })
    expect(rows.find((r) => r.label === 'Titre')?.changed).toBe(false)
    expect(rows.find((r) => r.label === 'Piste')?.after).toBe('4 / 9')
  })
})

describe('bestSure', () => {
  it('ne retient qu’une correspondance sûre', () => {
    expect(bestSure({ status: 'done', candidates: [cand] })).toBe(cand)
    expect(bestSure({ status: 'done', candidates: [{ ...cand, confidence: 'likely' }] })).toBeNull()
    expect(bestSure(undefined)).toBeNull()
  })
})

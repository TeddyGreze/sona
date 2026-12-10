import { describe, expect, it } from 'vitest'
import type { TrackState } from '../types'
import { autoRange, effectiveRange, isModified, moveItem, newItem } from './queue'

const ready = (extra: Partial<TrackState> = {}): TrackState => ({
  status: 'ready', progress: 1, error: null, preview: null, duration: 200,
  meta: { title: 'T', artist: 'A', album: '' },
  suggestions: [
    { kind: 'silence', label: 's', start: 1.5, end: 198 },
    { kind: 'sponsorblock', label: 'sb', start: 20, end: 190 },
  ],
  ...extra,
})

describe('autoRange', () => {
  it('rien : le morceau entier', () => {
    expect(autoRange(ready(), 'none')).toEqual({ start: 0, end: 200 })
  })
  it('silences', () => {
    expect(autoRange(ready(), 'silence')).toEqual({ start: 1.5, end: 198 })
  })
  it('SponsorBlock d’abord, sinon silences', () => {
    expect(autoRange(ready(), 'smart')).toEqual({ start: 20, end: 190 })
    const noSb = ready({ suggestions: [{ kind: 'silence', label: 's', start: 1, end: 199 }] })
    expect(autoRange(noSb, 'smart')).toEqual({ start: 1, end: 199 })
  })
  it('null tant que la piste n’est pas prête', () => {
    expect(autoRange({ ...ready(), status: 'downloading' }, 'none')).toBeNull()
  })
})

describe('effectiveRange et isModified', () => {
  it('une coupe manuelle l’emporte sur la coupe auto', () => {
    const item = { ...newItem('https://x.com/a'), state: ready() }
    expect(effectiveRange(item, 'smart', true)).toEqual({ start: 20, end: 190 })
    expect(effectiveRange(item, 'smart', false)).toEqual({ start: 0, end: 200 })
    expect(isModified(item)).toBe(false)
    const edited = { ...item, edits: { ...item.edits, range: { start: 5, end: 100 } } }
    expect(effectiveRange(edited, 'smart', true)).toEqual({ start: 5, end: 100 })
    expect(isModified(edited)).toBe(true)
  })
  it('les fondus et les métadonnées comptent comme modifications', () => {
    const item = newItem('https://x.com/a')
    expect(isModified({ ...item, edits: { ...item.edits, fadeIn: 1 } })).toBe(true)
    expect(isModified({ ...item, edits: { ...item.edits, meta: { title: 'x', artist: '', album: '' } } })).toBe(true)
  })
})

describe('moveItem', () => {
  it('déplace sans muter', () => {
    const list = ['a', 'b', 'c', 'd']
    expect(moveItem(list, 0, 2)).toEqual(['b', 'c', 'a', 'd'])
    expect(moveItem(list, 0, -1)).toEqual(['a', 'b', 'c', 'd'])
    expect(moveItem(list, 3, 9)).toEqual(['a', 'b', 'c', 'd'])
    expect(list).toEqual(['a', 'b', 'c', 'd'])
  })
})

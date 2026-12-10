import { describe, expect, it } from 'vitest'
import { emptyHistory, LIMIT, record, redo, undo } from './history'
import type { Edits } from './queue'

const e = (start: number): Edits => ({ range: { start, end: 100 }, fadeIn: 0, fadeOut: 0, meta: null, match: null })

describe('historique', () => {
  it('annule puis rétablit', () => {
    let h = record(emptyHistory(), e(0), 'push', 1000)
    const undone = undo(h, e(5))!
    expect(undone.edits).toEqual(e(0))
    h = undone.history
    const redone = redo(h, e(0))!
    expect(redone.edits).toEqual(e(5))
  })
  it('regroupe une même modification continue (glisser une poignée) en une seule étape', () => {
    let h = record(emptyHistory(), e(0), 'range', 1000)
    h = record(h, e(1), 'range', 1100)
    h = record(h, e(2), 'range', 1250)
    expect(h.past).toEqual([e(0)])
    h = record(h, e(3), 'range', 3000) // après une pause : nouvelle étape
    expect(h.past.length).toBe(2)
  })
  it('« push » n’est jamais regroupé, et toute nouvelle modification efface le futur', () => {
    let h = record(emptyHistory(), e(0), 'push', 1000)
    h = record(h, e(1), 'push', 1001)
    expect(h.past.length).toBe(2)
    h = undo(h, e(2))!.history
    expect(h.future.length).toBe(1)
    h = record(h, e(1), 'push', 2000)
    expect(h.future).toEqual([])
  })
  it('rien à annuler ou rétablir', () => {
    expect(undo(emptyHistory(), e(0))).toBeNull()
    expect(redo(emptyHistory(), e(0))).toBeNull()
  })
  it(`garde au plus ${LIMIT} étapes`, () => {
    let h = emptyHistory()
    for (let i = 0; i < LIMIT + 20; i++) h = record(h, e(i), 'push', i * 10_000)
    expect(h.past.length).toBe(LIMIT)
    expect(h.past[0]).toEqual(e(20))
  })
})

describe('un glissement = une étape', () => {
  it('regroupe tout un glissement, même avec des pauses, et sépare deux glissements', () => {
    let h = record(emptyHistory(), e(0), 'drag-1', 1000)
    h = record(h, e(1), 'drag-1', 5000) // pause de 4 s pendant le même glissement
    expect(h.past).toEqual([e(0)])
    h = record(h, e(2), 'drag-2', 5100) // nouveau glissement, même très rapproché
    expect(h.past).toEqual([e(0), e(2)])
  })
})

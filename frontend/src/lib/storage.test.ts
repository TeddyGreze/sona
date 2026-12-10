import { describe, expect, it } from 'vitest'
import { readFirst } from './storage'

function store(items: Record<string, string>): Pick<Storage, 'getItem'> {
  return { getItem: (k: string) => items[k] ?? null }
}

describe('readFirst', () => {
  it('lit la nouvelle clé en priorité', () => {
    expect(readFirst(store({ 'sona.settings': 'neuf', 'musique.settings': 'ancien' }), ['sona.settings', 'musique.settings'])).toBe('neuf')
  })
  it("reprend les réglages enregistrés sous l'ancien nom", () => {
    expect(readFirst(store({ 'musique.settings': 'ancien' }), ['sona.settings', 'musique.settings'])).toBe('ancien')
  })
  it('renvoie null sans rien trouver', () => {
    expect(readFirst(store({}), ['sona.settings'])).toBeNull()
  })
})

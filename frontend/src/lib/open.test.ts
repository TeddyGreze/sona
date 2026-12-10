import { describe, expect, it } from 'vitest'
import { openDecision } from './open'
import { newItem } from './queue'

const url = 'https://www.youtube.com/watch?v=new'

describe('openDecision', () => {
  it('file vide : on ajoute', () => {
    expect(openDecision([], url)).toEqual({ kind: 'add' })
  })
  it('déjà dans la file : on l’ouvre sans doublon', () => {
    const existing = newItem('https://youtu.be/new')
    expect(openDecision([newItem('https://x.com/a'), existing], url)).toEqual({ kind: 'select', uid: existing.uid })
  })
  it('une seule piste non retouchée : remplacée', () => {
    const current = newItem('https://x.com/a')
    expect(openDecision([current], url)).toEqual({ kind: 'replace', uid: current.uid })
  })
  it('une seule piste retouchée : conservée, le résultat rejoint la file', () => {
    const current = newItem('https://x.com/a')
    current.edits = { ...current.edits, range: { start: 3, end: 60 } }
    expect(openDecision([current], url)).toEqual({ kind: 'add-select' })
  })
  it('en mode file : ajout puis ouverture', () => {
    expect(openDecision([newItem('https://x.com/a'), newItem('https://x.com/b')], url)).toEqual({ kind: 'add-select' })
  })
})

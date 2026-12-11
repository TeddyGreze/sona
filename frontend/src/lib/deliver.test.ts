import { describe, expect, it } from 'vitest'
import { zipName } from './deliver'

describe('zipName', () => {
  it('reprend le nom de l’archive du serveur', () => {
    expect(zipName(1)).toBe('Sona (1 piste).zip')
    expect(zipName(12)).toBe('Sona (12 pistes).zip')
  })
})

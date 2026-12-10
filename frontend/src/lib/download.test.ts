import { describe, expect, it } from 'vitest'
import { freeName, type DirectoryHandle } from './download'

function fakeDir(existing: string[]): DirectoryHandle {
  return {
    name: 'x',
    getFileHandle: async (name: string) => {
      if (!existing.includes(name)) throw new Error('NotFoundError')
      return { createWritable: async () => ({ write: async () => {}, close: async () => {} }) }
    },
  }
}

describe('freeName', () => {
  it('garde le nom s’il est libre', async () => {
    expect(await freeName(fakeDir([]), 'A - B.mp3')).toBe('A - B.mp3')
  })
  it('ajoute (2), (3)… sans écraser', async () => {
    expect(await freeName(fakeDir(['A - B.mp3', 'A - B (2).mp3']), 'A - B.mp3')).toBe('A - B (3).mp3')
  })
})

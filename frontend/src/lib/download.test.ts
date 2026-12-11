import { describe, expect, it } from 'vitest'
import { folderName, freeName, saveToDirectory, type DirectoryHandle } from './download'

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

describe('enregistrement d’un lot dans un dossier', () => {
  function memoryDir(existing: string[]): DirectoryHandle & { files: string[] } {
    const files = [...existing]
    return {
      name: 'Musique',
      files,
      getFileHandle: async (name: string, options?: { create?: boolean }) => {
        if (!files.includes(name)) {
          if (!options?.create) throw new Error('NotFoundError')
          files.push(name)
        }
        return { createWritable: async () => ({ write: async () => {}, close: async () => {} }) }
      },
    }
  }

  it('numérote une seule fois face au dossier : (2), (3), jamais (2) (2)', async () => {
    globalThis.fetch = (async () => new Response('audio')) as typeof fetch
    const dir = memoryDir(['Daft Punk - One More Time.mp3'])
    const items = [
      { filename: 'Daft Punk - One More Time.mp3', baseName: 'Daft Punk - One More Time.mp3' },
      { filename: 'Daft Punk - One More Time (2).mp3', baseName: 'Daft Punk - One More Time.mp3' },
    ]
    const names = []
    for (const item of items) names.push(await saveToDirectory(dir, '/x', folderName(item)))
    expect(names).toEqual(['Daft Punk - One More Time (2).mp3', 'Daft Punk - One More Time (3).mp3'])
  })

  it('se contente du nom numéroté face à un serveur qui ne donne pas le nom de base', () => {
    expect(folderName({ filename: 'a (2).mp3' })).toBe('a (2).mp3')
  })
})

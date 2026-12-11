import { describe, expect, it } from 'vitest'
import { desktopFolder, externalHref, pickDesktopFolder, saveNative } from './desktop'

type Call = { cmd: string; args?: Record<string, unknown> }
function fakeInvoke(answers: Record<string, unknown>) {
  const calls: Call[] = []
  const call = async (cmd: string, args?: Record<string, unknown>) => {
    calls.push({ cmd, args })
    return answers[cmd]
  }
  return { call, calls }
}

describe('externalHref', () => {
  const origin = 'http://127.0.0.1:51234'
  it('repère les liens vers un autre site', () => {
    expect(externalHref('https://www.youtube.com/watch?v=x', origin)).toBe('https://www.youtube.com/watch?v=x')
    expect(externalHref('http://example.com/a', origin)).toBe('http://example.com/a')
  })
  it('laisse les liens de l’application et les protocoles non web', () => {
    expect(externalHref('/api/exports/x/file', origin)).toBeNull()
    expect(externalHref('http://127.0.0.1:51234/', origin)).toBeNull()
    expect(externalHref('javascript:alert(1)', origin)).toBeNull()
    expect(externalHref('mailto:a@b.c', origin)).toBeNull()
  })
})

describe('enregistrement natif', () => {
  it('demande à l’enveloppe d’ouvrir la boîte « Enregistrer » sans jamais voir le chemin', async () => {
    const { call, calls } = fakeInvoke({ save_file: 'One More Time.mp3' })
    expect(await saveNative('export', 'abc', 'One More Time.mp3', undefined, call)).toBe('One More Time.mp3')
    expect(calls).toEqual([{ cmd: 'save_file', args: { kind: 'export', id: 'abc', index: null, suggestedName: 'One More Time.mp3' } }])
  })
  it('renvoie null quand la boîte est fermée', async () => {
    const { call } = fakeInvoke({ save_file: null })
    expect(await saveNative('zip', 'b', 'Sona.zip', undefined, call)).toBeNull()
  })
})

describe('dossier natif', () => {
  it('ne connaît que l’identifiant opaque et le nom affiché du dossier', async () => {
    const { call, calls } = fakeInvoke({ pick_folder: { id: 'f1', name: 'Musique' }, save_to_folder: ['A (2).mp3', 'A (2).lrc'] })
    const folder = await pickDesktopFolder(call)
    expect(folder.name).toBe('Musique')
    expect(await folder.save('batch1', 3, { filename: 'A.mp3' })).toBe('A (2).mp3')
    expect(calls[1]).toEqual({ cmd: 'save_to_folder', args: { folderId: 'f1', batchId: 'batch1', index: 3 } })
  })
  it('rejette quand la boîte est fermée, comme le sélecteur du navigateur', async () => {
    const { call } = fakeInvoke({ pick_folder: null })
    await expect(pickDesktopFolder(call)).rejects.toThrow()
  })
  it('construit un dossier depuis un identifiant', async () => {
    const { call } = fakeInvoke({ save_to_folder: ['x.mp3'] })
    expect(await desktopFolder({ id: 'f', name: 'n' }, call).save('b', 0, { filename: 'x.mp3' })).toBe('x.mp3')
  })
})

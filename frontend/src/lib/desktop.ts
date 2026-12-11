/**
 * Pont vers l'enveloppe de bureau (Tauri). Dans un navigateur, rien de tout cela n'est utilisé.
 *
 * Les écritures sur disque passent par des boîtes de dialogue natives ouvertes par l'enveloppe : la page ne voit
 * jamais un chemin, seulement le nom final du fichier ou du dossier, et un identifiant opaque pour un dossier choisi.
 */
import { invoke } from '@tauri-apps/api/core'
import type { Folder } from './download'

export type Invoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>
export type SaveKind = 'export' | 'exportLrc' | 'batchFile' | 'batchLrc' | 'zip'

const tauri: Invoke = (cmd, args) => invoke(cmd, args)

export const isDesktop = () => typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window

/** Boîte « Enregistrer » native : nom du fichier écrit, ou null si l'utilisateur a fermé la boîte. */
export async function saveNative(kind: SaveKind, id: string, suggestedName: string, index?: number, call: Invoke = tauri) {
  return (await call('save_file', { kind, id, index: index ?? null, suggestedName })) as string | null
}

export function desktopFolder(handle: { id: string; name: string }, call: Invoke = tauri): Folder {
  return {
    name: handle.name,
    save: async (batchId, index) => {
      const names = (await call('save_to_folder', { folderId: handle.id, batchId, index })) as string[]
      return names[0]
    },
  }
}

/** Sélecteur de dossier natif ; rejette si la boîte est fermée, comme `showDirectoryPicker`. */
export async function pickDesktopFolder(call: Invoke = tauri): Promise<Folder> {
  const handle = (await call('pick_folder')) as { id: string; name: string } | null
  if (!handle) throw new DOMException('Sélection annulée.', 'AbortError')
  return desktopFolder(handle, call)
}

export async function pasteText(call: Invoke = tauri): Promise<string> {
  return (await call('read_clipboard')) as string
}

export async function openExternal(url: string, call: Invoke = tauri): Promise<void> {
  await call('open_external', { url })
}

/** Lien vers un autre site (à ouvrir dans le navigateur du système), ou null pour un lien de l'application. */
export function externalHref(href: string, origin: string): string | null {
  try {
    const url = new URL(href, origin)
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return null
    return url.origin === origin ? null : url.href
  } catch {
    return null
  }
}

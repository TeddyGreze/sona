import { batchFileUrl, batchLrcUrl } from '../api'
import { isDesktop, pickDesktopFolder } from './desktop'

/** Déclenche le téléchargement d'une URL locale (réponse « attachment ») sans quitter la page. */
export function triggerDownload(url: string) {
  const a = document.createElement('a')
  a.href = url
  a.download = ''
  document.body.appendChild(a)
  a.click()
  a.remove()
}

type FileHandle = { createWritable: () => Promise<{ write: (data: Blob) => Promise<void>; close: () => Promise<void> }> }
export type DirectoryHandle = {
  name: string
  getFileHandle: (name: string, options?: { create?: boolean }) => Promise<FileHandle>
}

/** Dossier choisi pour un lot : chaque fichier y est écrit dès qu'il est prêt. Renvoie le nom réellement écrit. */
export type Folder = {
  name: string
  save: (batchId: string, index: number, item: BatchFileInfo) => Promise<string>
}
type BatchFileInfo = { filename: string; baseName?: string; lrcName?: string | null }

export const canPickDirectory = () =>
  isDesktop() || (typeof window !== 'undefined' && 'showDirectoryPicker' in window)

/** Ouvre le sélecteur de dossier ; à appeler directement dans le gestionnaire du clic (activation utilisateur). */
export function pickDirectory(): Promise<Folder> {
  if (isDesktop()) return pickDesktopFolder()
  const picker = (window as unknown as { showDirectoryPicker: (o: object) => Promise<DirectoryHandle> }).showDirectoryPicker
  return picker({ id: 'sona', mode: 'readwrite', startIn: 'music' }).then(browserFolder)
}

/** Dossier du navigateur (Chrome, Edge) : le fichier est téléchargé puis écrit par l'API File System Access. */
export function browserFolder(dir: DirectoryHandle): Folder {
  return {
    name: dir.name,
    save: async (batchId, index, item) => {
      const name = await saveToDirectory(dir, batchFileUrl(batchId, index), folderName(item))
      // Le .lrc prend le même nom de base que l'audio réellement écrit.
      if (item.lrcName) await saveToDirectory(dir, batchLrcUrl(batchId, index), name.replace(/\.[^.]+$/, '.lrc'))
      return name
    },
  }
}

async function exists(dir: DirectoryHandle, name: string): Promise<boolean> {
  try {
    await dir.getFileHandle(name)
    return true
  } catch {
    return false
  }
}

/** Nom libre dans le dossier : « x.mp3 », sinon « x (2).mp3 »… — on n'écrase jamais un fichier existant. */
export async function freeName(dir: DirectoryHandle, name: string): Promise<string> {
  const dot = name.lastIndexOf('.')
  const stem = dot > 0 ? name.slice(0, dot) : name
  const ext = dot > 0 ? name.slice(dot) : ''
  let candidate = name
  for (let n = 2; await exists(dir, candidate); n++) candidate = `${stem} (${n})${ext}`
  return candidate
}

/** Nom à demander au dossier : le nom de base du lot, numéroté ensuite une seule fois face au dossier réel. */
export function folderName(item: { filename: string; baseName?: string }): string {
  return item.baseName || item.filename
}

/** Télécharge `url` et l'écrit dans le dossier choisi. Renvoie le nom réellement utilisé. */
export async function saveToDirectory(dir: DirectoryHandle, url: string, name: string): Promise<string> {
  const res = await fetch(url)
  if (!res.ok) throw new Error('Fichier indisponible sur le serveur.')
  const blob = await res.blob()
  const finalName = await freeName(dir, name)
  const handle = await dir.getFileHandle(finalName, { create: true })
  const writable = await handle.createWritable()
  await writable.write(blob)
  await writable.close()
  return finalName
}

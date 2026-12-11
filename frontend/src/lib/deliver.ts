import { isDesktop, saveNative, type SaveKind } from './desktop'
import { triggerDownload } from './download'

export type Deliverable = { kind: SaveKind; id: string; index?: number; name: string; url: string }

/**
 * Remet un fichier à l'utilisateur. Navigateur : téléchargement classique. Application de bureau : boîte
 * « Enregistrer » native. Renvoie le nom écrit, null si la boîte a été fermée, undefined dans un navigateur.
 */
export async function deliverFile(file: Deliverable): Promise<string | null | undefined> {
  if (isDesktop()) return saveNative(file.kind, file.id, file.name, file.index)
  triggerDownload(file.url)
  return undefined
}

/** Même nom que l'archive du serveur. */
export const zipName = (count: number) => `Sona (${count} piste${count > 1 ? 's' : ''}).zip`

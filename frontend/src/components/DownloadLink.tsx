import type { ReactNode } from 'react'
import { deliverFile, type Deliverable } from '../lib/deliver'
import { isDesktop } from '../lib/desktop'

/** Lien de téléchargement dans un navigateur ; bouton « Enregistrer » natif dans l'application de bureau. */
export function DownloadLink({ file, children, onError }: { file: Deliverable; children: ReactNode; onError?: (m: string) => void }) {
  if (!isDesktop()) {
    return (
      <a className="button is-quiet" href={file.url} download>
        {children}
      </a>
    )
  }
  return (
    <button type="button" className="button is-quiet" onClick={() => deliverFile(file).catch((e: Error) => onError?.(String(e.message ?? e)))}>
      {children}
    </button>
  )
}

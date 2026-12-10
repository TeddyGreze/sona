import type { ExportState, FormatId, Meta, TrackState } from './types'

async function post<T>(path: string, body: unknown): Promise<T> {
  let res: Response
  try {
    res = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  } catch {
    throw new Error('Le serveur local ne répond pas. Est-il toujours lancé ?')
  }
  if (!res.ok) {
    let detail = 'Une erreur inattendue est survenue.'
    try {
      detail = (await res.json()).detail ?? detail
    } catch {
      /* corps non JSON */
    }
    throw new Error(detail)
  }
  return res.json() as Promise<T>
}

export const createTrack = (url: string) => post<{ id: string }>('/api/tracks', { url })

export type ExportBody = {
  start: number
  end: number
  fadeIn: number
  fadeOut: number
  format: FormatId
  quality: string
  squareCover: boolean
  includeCover: boolean
} & Meta

export const createExport = (trackId: string, body: ExportBody) =>
  post<{ id: string }>(`/api/tracks/${trackId}/export`, body)

export const audioUrl = (id: string) => `/api/tracks/${id}/audio`
export const coverUrl = (id: string) => `/api/tracks/${id}/cover`
export const exportFileUrl = (id: string) => `/api/exports/${id}/file`

const FINAL = new Set(['ready', 'playlist', 'error', 'done'])

/** S'abonne au flux d'état d'une tâche ; se ferme seul à l'état final. */
function watch<T extends { status: string }>(
  path: string,
  onState: (state: T) => void,
  onLost: (message: string) => void,
): () => void {
  const source = new EventSource(path)
  let closed = false
  source.onmessage = (event) => {
    const state = JSON.parse(event.data) as T
    onState(state)
    if (FINAL.has(state.status)) {
      closed = true
      source.close()
    }
  }
  source.onerror = () => {
    if (closed) return
    closed = true
    source.close()
    onLost('La connexion avec le serveur local a été perdue. Relancez-le puis réessayez.')
  }
  return () => {
    closed = true
    source.close()
  }
}

export const watchTrack = (id: string, onState: (s: TrackState) => void, onLost: (m: string) => void) =>
  watch<TrackState>(`/api/tracks/${id}/events`, onState, onLost)

export const watchExport = (id: string, onState: (s: ExportState) => void, onLost: (m: string) => void) =>
  watch<ExportState>(`/api/exports/${id}/events`, onState, onLost)

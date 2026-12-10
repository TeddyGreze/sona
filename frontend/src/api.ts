import type { BatchState, Candidate, ExportState, FormatId, Meta, TrackState } from './types'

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

export type SearchResult = {
  id: string
  title: string
  url: string
  duration: number | null
  uploader: string
  thumbnail: string | null
}

/** Recherche YouTube côté serveur ; `signal` permet d'abandonner une recherche dépassée. */
export async function searchTracks(q: string, signal?: AbortSignal): Promise<SearchResult[]> {
  let res: Response
  try {
    res = await fetch(`/api/search?q=${encodeURIComponent(q)}`, { signal })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new Error('Le serveur local ne répond pas. Est-il toujours lancé ?')
  }
  if (!res.ok) {
    let detail = 'La recherche a échoué.'
    try {
      detail = (await res.json()).detail ?? detail
    } catch {
      /* corps non JSON */
    }
    throw new Error(detail)
  }
  return ((await res.json()) as { results: SearchResult[] }).results
}

export const createTrack = (url: string, playlist = false) => post<{ id: string }>('/api/tracks', { url, playlist })

/** Annule la préparation d'une piste et libère ses fichiers ; sans effet si elle a déjà expiré. */
export const deleteTrack = (id: string) => fetch(`/api/tracks/${id}`, { method: 'DELETE' }).catch(() => undefined)

type LyricsMode = 'off' | 'embed' | 'lrc'
type Loudness = 'off' | 'replaygain' | 'normalize'

export type BatchBody = {
  items: ({ trackId: string; start: number; end: number; fadeIn: number; fadeOut: number; coverUrl: string | null } & Meta)[]
  format: FormatId
  quality: string
  squareCover: boolean
  includeCover: boolean
  numbered: boolean
  lyrics: LyricsMode
  loudness: Loudness
}

export const createBatch = (body: BatchBody) => post<{ id: string }>('/api/batches', body)
export const cancelBatch = (id: string) => fetch(`/api/batches/${id}`, { method: 'DELETE' }).catch(() => undefined)
export const batchFileUrl = (id: string, index: number) => `/api/batches/${id}/files/${index}`
export const batchZipUrl = (id: string) => `/api/batches/${id}/zip`

export type ExportBody = {
  start: number
  end: number
  fadeIn: number
  fadeOut: number
  format: FormatId
  quality: string
  squareCover: boolean
  includeCover: boolean
  coverUrl: string | null
  lyrics: LyricsMode
  loudness: Loudness
} & Meta

export const createExport = (trackId: string, body: ExportBody) =>
  post<{ id: string }>(`/api/tracks/${trackId}/export`, body)

export const audioUrl = (id: string) => `/api/tracks/${id}/audio`
export const coverUrl = (id: string) => `/api/tracks/${id}/cover`
export const exportFileUrl = (id: string) => `/api/exports/${id}/file`
export const exportLrcUrl = (id: string) => `/api/exports/${id}/lrc`
export const batchLrcUrl = (id: string, index: number) => `/api/batches/${id}/files/${index}/lrc`

export async function getMatches(
  trackId: string,
  params: { title: string; artist: string; start: number; end: number; q?: string },
): Promise<Candidate[]> {
  const qs = new URLSearchParams({ ...params, start: String(params.start), end: String(params.end), q: params.q ?? '' })
  const res = await fetch(`/api/tracks/${trackId}/matches?${qs}`).catch(() => null)
  if (!res) throw new Error('Le serveur local ne répond pas.')
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? 'Recherche impossible.')
  return ((await res.json()) as { candidates: Candidate[] }).candidates
}

export const fingerprintMatches = (trackId: string, body: { start: number; end: number; title: string; artist: string }) =>
  post<{ candidates: Candidate[] }>(`/api/tracks/${trackId}/fingerprint`, body).then((r) => r.candidates)

const FINAL = new Set(['ready', 'playlist', 'error', 'done', 'cancelled'])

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

export const watchBatch = (id: string, onState: (s: BatchState) => void, onLost: (m: string) => void) =>
  watch<BatchState>(`/api/batches/${id}/events`, onState, onLost)

export const watchExport = (id: string, onState: (s: ExportState) => void, onLost: (m: string) => void) =>
  watch<ExportState>(`/api/exports/${id}/events`, onState, onLost)

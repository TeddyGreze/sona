import { useCallback, useEffect, useReducer, useRef } from 'react'
import { createTrack, deleteTrack, watchTrack } from '../api'
import { emptyHistory, record, redo, undo } from '../lib/history'
import { moveItem, newItem, type Edits, type QueueItem } from '../lib/queue'
import type { Lookup, TrackState } from '../types'

type State = { items: QueueItem[]; selected: string | null }

type Action =
  | { type: 'insert'; items: QueueItem[]; at: number }
  | { type: 'patch'; uid: string; patch: Partial<QueueItem> }
  | { type: 'track'; trackId: string; state: TrackState }
  | { type: 'remove'; uid: string }
  | { type: 'clear' }
  | { type: 'move'; uid: string; to: number }
  | { type: 'order'; uids: string[] }
  | { type: 'select'; uid: string | null }
  | { type: 'edits'; uid: string; patch: Partial<Edits>; key: string; at: number }
  | { type: 'undo' | 'redo'; uid: string }
  | { type: 'lookup'; uid: string; lookup: Lookup }

function reducer(state: State, action: Action): State {
  const map = (fn: (i: QueueItem) => QueueItem) => ({ ...state, items: state.items.map(fn) })
  switch (action.type) {
    case 'insert': {
      const items = state.items.slice()
      items.splice(action.at, 0, ...action.items)
      return { ...state, items }
    }
    case 'patch':
      return map((i) => (i.uid === action.uid ? { ...i, ...action.patch } : i))
    case 'track':
      return map((i) => (i.trackId === action.trackId ? { ...i, state: action.state, error: null } : i))
    case 'remove':
      return {
        items: state.items.filter((i) => i.uid !== action.uid),
        selected: state.selected === action.uid ? null : state.selected,
      }
    case 'clear':
      return { items: [], selected: null }
    case 'move': {
      const from = state.items.findIndex((i) => i.uid === action.uid)
      return { ...state, items: moveItem(state.items, from, action.to) }
    }
    case 'order': {
      const byUid = new Map(state.items.map((i) => [i.uid, i]))
      const items = action.uids.map((u) => byUid.get(u)).filter((i): i is QueueItem => !!i)
      return items.length === state.items.length ? { ...state, items } : state
    }
    case 'select':
      return { ...state, selected: action.uid }
    case 'edits':
      return map((i) => {
        if (i.uid !== action.uid) return i
        const edits = { ...i.edits, ...action.patch }
        // 'skip' : ajustement automatique (ex. fondus bornés après une coupe), pas une étape à part.
        const history = action.key === 'skip' ? i.history : record(i.history ?? emptyHistory(), i.edits, action.key, action.at)
        return { ...i, edits, history }
      })
    case 'undo':
    case 'redo':
      return map((i) => {
        if (i.uid !== action.uid) return i
        const step = (action.type === 'undo' ? undo : redo)(i.history ?? emptyHistory(), i.edits)
        return step ? { ...i, edits: step.edits, history: step.history } : i
      })
    case 'lookup':
      return map((i) => (i.uid === action.uid ? { ...i, lookup: action.lookup } : i))
  }
}

const STORAGE_KEY = 'musique.queue'

function loadInitial(): State {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY)
    if (raw) {
      const items = (JSON.parse(raw) as QueueItem[]).map((i) => ({
        ...i,
        state: null,
        lookup: undefined,
        history: undefined,
        edits: { ...i.edits, match: i.edits.match ?? null },
      }))
      return { items, selected: null }
    }
  } catch {
    /* file illisible : on repart de zéro */
  }
  return { items: [], selected: null }
}

export type AddResult = { added: number; skipped: number; uids: string[] }

/**
 * La file d'attente : chaque élément est un lien soumis au serveur, suivi en temps réel,
 * avec ses retouches locales (coupe, fondus, métadonnées). Survit à un rechargement de la page.
 */
export function useQueue() {
  const [state, dispatch] = useReducer(reducer, undefined, loadInitial)
  const itemsRef = useRef(state.items)
  itemsRef.current = state.items
  const subscriptions = useRef(new Map<string, () => void>())

  // Persistance (sans l'état serveur, retrouvé à la reconnexion).
  useEffect(() => {
    const light = state.items.map((i) => ({ ...i, state: null, lookup: undefined, history: undefined }))
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(light))
  }, [state.items])

  // Un flux SSE par piste présente dans la file.
  useEffect(() => {
    const present = new Set(state.items.map((i) => i.trackId).filter((id): id is string => !!id))
    for (const id of present) {
      if (subscriptions.current.has(id)) continue
      subscriptions.current.set(
        id,
        watchTrack(
          id,
          (s) => dispatch({ type: 'track', trackId: id, state: s }),
          (message) => {
            const item = itemsRef.current.find((i) => i.trackId === id)
            if (item && !(item.state && ['ready', 'playlist'].includes(item.state.status))) {
              dispatch({ type: 'patch', uid: item.uid, patch: { error: message } })
            }
          },
        ),
      )
    }
    for (const [id, stop] of subscriptions.current) {
      if (!present.has(id)) {
        stop()
        subscriptions.current.delete(id)
      }
    }
  }, [state.items])

  useEffect(() => {
    const subs = subscriptions.current
    return () => {
      for (const stop of subs.values()) stop()
      subs.clear()
    }
  }, [])

  const submit = useCallback((item: QueueItem) => {
    createTrack(item.url, item.asPlaylist)
      .then(({ id }) => dispatch({ type: 'patch', uid: item.uid, patch: { trackId: id, error: null } }))
      .catch((e: Error) => dispatch({ type: 'patch', uid: item.uid, patch: { error: e.message } }))
  }, [])

  /** Ajoute des liens (en ignorant ceux déjà présents) ; `at` : position d'insertion. */
  const add = useCallback(
    (urls: string[], opts: { playlist?: boolean; at?: number; except?: string } = {}): AddResult => {
      const known = new Set(itemsRef.current.filter((i) => i.uid !== opts.except).map((i) => i.key))
      const fresh: QueueItem[] = []
      let skipped = 0
      for (const url of urls) {
        const item = newItem(url, opts.playlist)
        if (known.has(item.key)) {
          skipped++
          continue
        }
        known.add(item.key)
        fresh.push(item)
      }
      if (fresh.length) {
        const at = opts.at ?? itemsRef.current.length
        dispatch({ type: 'insert', items: fresh, at })
        // Visible tout de suite pour un second ajout avant le prochain rendu.
        itemsRef.current = [...itemsRef.current.slice(0, at), ...fresh, ...itemsRef.current.slice(at)]
        fresh.forEach(submit)
      }
      return { added: fresh.length, skipped, uids: fresh.map((i) => i.uid) }
    },
    [submit],
  )

  const remove = useCallback((uid: string) => {
    const item = itemsRef.current.find((i) => i.uid === uid)
    if (item?.trackId) void deleteTrack(item.trackId)
    dispatch({ type: 'remove', uid })
  }, [])

  const clear = useCallback(() => {
    for (const i of itemsRef.current) if (i.trackId) void deleteTrack(i.trackId)
    dispatch({ type: 'clear' })
  }, [])

  const retry = useCallback(
    (uid: string) => {
      const item = itemsRef.current.find((i) => i.uid === uid)
      if (!item) return
      if (item.trackId) void deleteTrack(item.trackId)
      const reset = { trackId: null, state: null, error: null, lookup: undefined }
      dispatch({ type: 'patch', uid, patch: reset })
      submit({ ...item, ...reset })
    },
    [submit],
  )

  /** Après un redémarrage du serveur : relance chaque élément (les retouches locales sont conservées). */
  const retryAll = useCallback(() => {
    for (const item of itemsRef.current) retry(item.uid)
  }, [retry])

  /** Remplace un élément « playlist » par les pistes choisies, à la même position. */
  const expandPlaylist = useCallback(
    (uid: string, urls: string[]): AddResult => {
      const index = itemsRef.current.findIndex((i) => i.uid === uid)
      const result = add(urls, { at: Math.max(0, index), except: uid })
      remove(uid)
      return result
    },
    [add, remove],
  )

  return {
    items: state.items,
    selected: state.selected,
    add,
    remove,
    clear,
    retry,
    expandPlaylist,
    retryAll,
    move: useCallback((uid: string, to: number) => dispatch({ type: 'move', uid, to }), []),
    setOrder: useCallback((uids: string[]) => dispatch({ type: 'order', uids }), []),
    select: useCallback((uid: string | null) => dispatch({ type: 'select', uid }), []),
    /** `key` : 'push' (une étape), 'range' / 'fades' / 'meta' (regroupées si continues) ou 'skip'. */
    setEdits: useCallback(
      (uid: string, patch: Partial<Edits>, key = 'push') => dispatch({ type: 'edits', uid, patch, key, at: Date.now() }),
      [],
    ),
    undo: useCallback((uid: string) => dispatch({ type: 'undo', uid }), []),
    redo: useCallback((uid: string) => dispatch({ type: 'redo', uid }), []),
    setLookup: useCallback((uid: string, lookup: Lookup) => dispatch({ type: 'lookup', uid, lookup }), []),
  }
}

export type Queue = ReturnType<typeof useQueue>

export type ItemStatus = TrackState['status'] | 'submitting'

export function itemStatus(item: QueueItem): ItemStatus {
  if (item.error) return 'error'
  if (!item.trackId) return 'submitting'
  return item.state?.status ?? 'queued'
}

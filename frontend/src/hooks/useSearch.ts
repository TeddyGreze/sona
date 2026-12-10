import { useCallback, useRef, useState } from 'react'
import { searchTracks, type SearchResult } from '../api'

export type SearchState = {
  query: string
  results: SearchResult[]
  loading: boolean
  error: string | null
  open: boolean
}

const CLOSED: SearchState = { query: '', results: [], loading: false, error: null, open: false }

/** Recherche lancée sur Entrée ; une nouvelle recherche annule la précédente. */
export function useSearch() {
  const [state, setState] = useState<SearchState>(CLOSED)
  const controller = useRef<AbortController | null>(null)

  const run = useCallback((query: string) => {
    controller.current?.abort()
    const ctrl = new AbortController()
    controller.current = ctrl
    setState((s) => ({ ...s, query, loading: true, error: null, open: true }))
    searchTracks(query, ctrl.signal).then(
      (results) => {
        if (!ctrl.signal.aborted) setState({ query, results, loading: false, error: null, open: true })
      },
      (e: Error) => {
        if (e.name === 'AbortError') return
        setState({ query, results: [], loading: false, error: e.message, open: true })
      },
    )
  }, [])

  const close = useCallback(() => {
    controller.current?.abort()
    setState(CLOSED)
  }, [])

  return { ...state, run, close }
}

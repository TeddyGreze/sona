import { motion } from 'motion/react'
import { useRef, type KeyboardEvent } from 'react'
import type { SearchResult } from '../api'
import type { SearchState } from '../hooks/useSearch'
import { formatDuration } from '../lib/time'
import { AlertIcon, CheckIcon, PlusIcon } from './Icons'

type Props = {
  search: SearchState
  inQueue: (url: string) => boolean
  onOpen: (r: SearchResult) => void
  onAdd: (r: SearchResult) => void
  onClose: () => void
}

/** Résultats de recherche sous la barre : clic pour ouvrir, « + » ou Ctrl+Entrée pour ajouter à la file. */
export function SearchResults({ search, inQueue, onOpen, onAdd, onClose }: Props) {
  const listRef = useRef<HTMLUListElement>(null)

  const focusAt = (index: number) => {
    const rows = listRef.current?.querySelectorAll<HTMLButtonElement>('.sresult-main')
    if (!rows?.length) return
    rows[Math.max(0, Math.min(rows.length - 1, index))].focus()
  }

  const onKeyDown = (r: SearchResult, index: number) => (e: KeyboardEvent<HTMLButtonElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      focusAt(index + 1)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      if (index === 0) document.getElementById('url')?.focus()
      else focusAt(index - 1)
    } else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
      e.preventDefault()
      onAdd(r)
    } else if (e.key === 'Escape') {
      e.preventDefault()
      onClose()
      document.getElementById('url')?.focus()
    }
  }

  return (
    <motion.div
      className="search-panel"
      id="search-results"
      initial={{ opacity: 0, y: -6 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -6, transition: { duration: 0.15 } }}
      transition={{ duration: 0.25, ease: [0.32, 0.72, 0, 1] }}
      aria-busy={search.loading}
    >
      {search.error ? (
        <p className="search-message is-error" role="alert">
          <AlertIcon width={15} height={15} /> {search.error}
        </p>
      ) : search.loading && !search.results.length ? (
        <ul className="sresults" aria-hidden>
          {[0, 1, 2].map((i) => (
            <li key={i} className="sresult is-skeleton">
              <span className="sresult-thumb" />
              <span className="sresult-text">
                <span className="skeleton-text" />
                <span className="skeleton-text is-short" />
              </span>
            </li>
          ))}
        </ul>
      ) : !search.results.length ? (
        <p className="search-message">Aucun résultat pour « {search.query} ».</p>
      ) : (
        <ul ref={listRef} className={`sresults${search.loading ? ' is-stale' : ''}`} aria-label={`Résultats pour « ${search.query} »`}>
          {search.results.map((r, i) => {
            const queued = inQueue(r.url)
            return (
              <li key={r.id ?? r.url} className="sresult">
                <button type="button" className="sresult-main" onClick={() => onOpen(r)} onKeyDown={onKeyDown(r, i)}>
                  <span className="sresult-thumb">{r.thumbnail ? <img src={r.thumbnail} alt="" loading="lazy" /> : null}</span>
                  <span className="sresult-text">
                    <span className="sresult-title">{r.title}</span>
                    <span className="sresult-sub">{queued ? 'Déjà dans la file' : r.uploader}</span>
                  </span>
                  <span className="sresult-duration">{r.duration ? formatDuration(r.duration) : ''}</span>
                </button>
                <button
                  type="button"
                  className={`sresult-add${queued ? ' is-done' : ''}`}
                  onClick={() => onAdd(r)}
                  disabled={queued}
                  aria-label={queued ? `${r.title} est déjà dans la file` : `Ajouter ${r.title} à la file`}
                  title={queued ? 'Déjà dans la file' : 'Ajouter à la file (Ctrl+Entrée)'}
                >
                  {queued ? <CheckIcon width={14} height={14} /> : <PlusIcon width={16} height={16} />}
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </motion.div>
  )
}

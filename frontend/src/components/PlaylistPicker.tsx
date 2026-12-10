import { useMemo, useState } from 'react'
import { formatDuration } from '../lib/time'
import type { PlaylistEntry } from '../types'
import { CheckIcon } from './Icons'

type Props = {
  title: string
  entries: PlaylistEntry[]
  isMix?: boolean
  /** Vrai si cette piste est déjà dans la file (elle ne peut pas être ajoutée deux fois). */
  inQueue: (url: string) => boolean
  onAdd: (urls: string[]) => void
}

export function PlaylistPicker({ title, entries, isMix, inQueue, onAdd }: Props) {
  const available = useMemo(() => entries.filter((e) => !inQueue(e.url)), [entries, inQueue])
  const [picked, setPicked] = useState<Set<string>>(() => new Set())
  const allPicked = available.length > 0 && available.every((e) => picked.has(e.url))

  const toggle = (url: string) =>
    setPicked((s) => {
      const next = new Set(s)
      if (next.has(url)) next.delete(url)
      else next.add(url)
      return next
    })
  const toggleAll = () => setPicked(allPicked ? new Set() : new Set(available.map((e) => e.url)))
  const chosen = entries.filter((e) => picked.has(e.url)).map((e) => e.url)

  return (
    <section className="playlist" aria-labelledby="playlist-title">
      <header className="playlist-header">
        <h2 id="playlist-title">{title}</h2>
        <p>
          {isMix
            ? `Mix YouTube : les ${entries.length} premières pistes (un Mix est sans fin).`
            : `${entries.length} ${entries.length > 1 ? 'pistes' : 'piste'}.`}{' '}
          Cochez celles à ajouter à la file.
        </p>
      </header>

      <div className="playlist-toolbar">
        <label className="check">
          <input type="checkbox" checked={allPicked} disabled={!available.length} onChange={toggleAll} />
          <span className="check-box" aria-hidden>
            <CheckIcon width={12} height={12} />
          </span>
          Tout sélectionner
        </label>
        <button type="button" className="button is-primary" disabled={!chosen.length} onClick={() => onAdd(chosen)}>
          {chosen.length
            ? `Ajouter ${chosen.length} ${chosen.length > 1 ? 'pistes' : 'piste'} à la file`
            : 'Ajouter à la file'}
        </button>
      </div>

      <ol className="playlist-list">
        {entries.map((e, i) => {
          const already = inQueue(e.url)
          return (
            <li key={`${e.id}-${i}`}>
              <label className={`playlist-row${already ? ' is-disabled' : ''}${picked.has(e.url) ? ' is-picked' : ''}`}>
                <input type="checkbox" checked={already || picked.has(e.url)} disabled={already} onChange={() => toggle(e.url)} />
                <span className="check-box" aria-hidden>
                  <CheckIcon width={12} height={12} />
                </span>
                <span className="playlist-thumb">{e.thumbnail ? <img src={e.thumbnail} alt="" loading="lazy" /> : null}</span>
                <span className="playlist-text">
                  <span className="playlist-name">{e.title}</span>
                  <span className="playlist-uploader">{already ? 'Déjà dans la file' : e.uploader}</span>
                </span>
                <span className="playlist-duration">{e.duration ? formatDuration(e.duration) : ''}</span>
              </label>
            </li>
          )
        })}
      </ol>
    </section>
  )
}

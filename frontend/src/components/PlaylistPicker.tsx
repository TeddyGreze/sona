import { formatDuration } from '../lib/time'
import type { PlaylistEntry } from '../types'

type Props = { title: string; entries: PlaylistEntry[]; onPick: (url: string) => void }

export function PlaylistPicker({ title, entries, onPick }: Props) {
  return (
    <section className="playlist" aria-labelledby="playlist-title">
      <header className="playlist-header">
        <h2 id="playlist-title">{title}</h2>
        <p>
          {entries.length} {entries.length > 1 ? 'pistes' : 'piste'}. Choisissez celle à récupérer.
        </p>
      </header>
      <ol className="playlist-list">
        {entries.map((e, i) => (
          <li key={`${e.id}-${i}`}>
            <button type="button" className="playlist-row" onClick={() => onPick(e.url)}>
              <span className="playlist-index">{i + 1}</span>
              <span className="playlist-thumb">{e.thumbnail ? <img src={e.thumbnail} alt="" loading="lazy" /> : null}</span>
              <span className="playlist-text">
                <span className="playlist-name">{e.title}</span>
                {e.uploader ? <span className="playlist-uploader">{e.uploader}</span> : null}
              </span>
              <span className="playlist-duration">{e.duration ? formatDuration(e.duration) : ''}</span>
            </button>
          </li>
        ))}
      </ol>
    </section>
  )
}

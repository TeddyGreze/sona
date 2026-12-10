import { useEffect, useRef, useState } from 'react'
import { fingerprintMatches, getMatches } from '../api'
import { coverProxyUrl, metaDiff, type AppliedMatch } from '../lib/match'
import type { Range } from '../lib/queue'
import { getSettings } from '../settingsApi'
import type { Candidate, Lookup, Meta } from '../types'
import { AlertIcon, CheckIcon, CloseIcon, SparkleIcon } from './Icons'

type Props = {
  trackId: string
  lookup: Lookup | undefined
  applied: AppliedMatch | null
  /** Métadonnées actuelles (avant application) pour l'aperçu avant/après. */
  meta: Meta
  /** Pochette affichée actuellement (miniature ou HD). */
  currentCover: string | null
  selection: Range
  onApply: (c: Candidate) => void
  onRevert: () => void
  onRetry: () => void
}

const CONFIDENCE = { sure: 'Correspondance sûre', likely: 'Correspondance probable', weak: 'Correspondance incertaine' }

/** Pastille discrète sous le titre : correspondance trouvée, appliquée, ou rien de sûr. */
export function MatchPill(p: Props) {
  const [open, setOpen] = useState(false)
  const top = p.lookup?.candidates[0]

  let body
  if (p.applied) {
    const c = p.applied.candidate
    body = (
      <>
        <Thumb url={c.cover} />
        <span className="match-text">
          <strong>Infos {c.sourceLabel} appliquées</strong>
          <span>{[c.album, c.year].filter(Boolean).join(', ')}</span>
        </span>
        <button type="button" className="button is-quiet is-small" onClick={() => setOpen(true)}>
          Changer…
        </button>
        <button type="button" className="button is-quiet is-small" onClick={p.onRevert}>
          Annuler
        </button>
      </>
    )
  } else if (!p.lookup || p.lookup.status === 'loading') {
    body = (
      <span className="match-text is-muted">
        <span className="spinner is-small" aria-hidden /> Recherche des infos du morceau…
      </span>
    )
  } else if (p.lookup.status === 'error') {
    body = (
      <>
        <span className="match-text is-muted">
          <AlertIcon width={13} height={13} /> {p.lookup.error ?? 'Recherche indisponible.'}
        </span>
        <button type="button" className="button is-quiet is-small" onClick={p.onRetry}>
          Réessayer
        </button>
      </>
    )
  } else if (top && top.confidence !== 'weak') {
    body = (
      <>
        <Thumb url={top.cover} />
        <span className="match-text">
          <strong>
            {top.title} · {top.album}
            {top.year ? ` (${top.year})` : ''}
          </strong>
          <span>
            {CONFIDENCE[top.confidence]} sur {top.sourceLabel}
          </span>
        </span>
        <button type="button" className="button is-quiet is-small" onClick={() => setOpen(true)}>
          Voir
        </button>
        <button type="button" className="button is-secondary is-small" onClick={() => p.onApply(top)}>
          Appliquer
        </button>
      </>
    )
  } else {
    body = (
      <>
        <span className="match-text is-muted">
          <SparkleIcon width={13} height={13} /> Aucune correspondance sûre pour ce morceau.
        </span>
        <button type="button" className="button is-quiet is-small" onClick={() => setOpen(true)}>
          Chercher…
        </button>
      </>
    )
  }

  return (
    <>
      <div className={`match-pill${p.applied ? ' is-applied' : ''}`} role="status" aria-live="polite">
        {body}
      </div>
      {open ? <MatchDialog {...p} onClose={() => setOpen(false)} /> : null}
    </>
  )
}

function Thumb({ url }: { url: string | null }) {
  return <span className="match-thumb">{url ? <img src={coverProxyUrl(url)} alt="" /> : null}</span>
}

function MatchDialog(p: Props & { onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  const [candidates, setCandidates] = useState<Candidate[]>(p.lookup?.candidates ?? [])
  const [selected, setSelected] = useState(0)
  const [query, setQuery] = useState(`${p.meta.artist} ${p.meta.title}`.trim())
  const [busy, setBusy] = useState<null | 'search' | 'fingerprint'>(null)
  const [error, setError] = useState<string | null>(null)
  const [acoustid, setAcoustid] = useState<boolean | null>(null)

  useEffect(() => {
    ref.current?.showModal()
    getSettings().then((s) => setAcoustid(s.metadata.acoustid.configured), () => setAcoustid(false))
  }, [])

  const run = async (kind: 'search' | 'fingerprint') => {
    setBusy(kind)
    setError(null)
    try {
      const found =
        kind === 'search'
          ? await getMatches(p.trackId, { title: p.meta.title, artist: p.meta.artist, ...p.selection, q: query })
          : await fingerprintMatches(p.trackId, { ...p.selection, title: p.meta.title, artist: p.meta.artist })
      setCandidates(found)
      setSelected(0)
      if (!found.length) setError(kind === 'search' ? 'Aucun résultat pour cette recherche.' : 'L’empreinte n’a rien reconnu.')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  const chosen = candidates[selected]
  const before = p.applied ? (p.applied.previousMeta ?? p.meta) : p.meta

  return (
    <dialog ref={ref} className="settings match-dialog" onClose={p.onClose} aria-labelledby="match-title">
      <div className="settings-body">
        <header className="match-header">
          <h2 id="match-title">Infos du morceau</h2>
          <button type="button" className="icon-button" onClick={() => ref.current?.close()} aria-label="Fermer">
            <CloseIcon width={16} height={16} />
          </button>
        </header>
        <div className="settings-content">
          <form
            className="match-search"
            onSubmit={(e) => {
              e.preventDefault()
              void run('search')
            }}
          >
            <input value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Rechercher un titre" placeholder="Artiste et titre" />
            <button type="submit" className="button is-secondary is-small" disabled={busy !== null}>
              {busy === 'search' ? 'Recherche…' : 'Rechercher'}
            </button>
          </form>
          <div className="match-fingerprint">
            <button
              type="button"
              className="button is-quiet is-small"
              disabled={!acoustid || busy !== null}
              onClick={() => run('fingerprint')}
            >
              {busy === 'fingerprint' ? 'Écoute de la sélection…' : 'Identifier par l’empreinte audio'}
            </button>
            <span className="settings-note">
              {acoustid === false
                ? 'Ajoutez une clé AcoustID dans Réglages, onglet Métadonnées.'
                : 'Compare le son de la zone sélectionnée (intro coupée comprise) à la base AcoustID.'}
            </span>
          </div>
          {error ? (
            <p className="settings-status is-error" role="alert">
              <AlertIcon width={14} height={14} /> {error}
            </p>
          ) : null}

          {candidates.length ? (
            <ul className="candidates" role="radiogroup" aria-label="Correspondances">
              {candidates.map((c, i) => (
                <li key={`${c.source}-${c.id}`}>
                  <label className={`candidate${i === selected ? ' is-selected' : ''}`}>
                    <input type="radio" name="candidate" checked={i === selected} onChange={() => setSelected(i)} />
                    <Thumb url={c.cover} />
                    <span className="candidate-text">
                      <strong>{c.title}</strong>
                      <span>
                        {c.artist} · {c.album}
                        {c.year ? ` (${c.year})` : ''}
                      </span>
                    </span>
                    <span className={`candidate-badge is-${c.confidence}`}>{c.sourceLabel}</span>
                  </label>
                </li>
              ))}
            </ul>
          ) : null}

          {chosen ? (
            <div className="diff">
              <div className="diff-covers">
                <span className="diff-cover">{p.currentCover ? <img src={p.currentCover} alt="Pochette actuelle" /> : null}</span>
                <span aria-hidden>→</span>
                <span className="diff-cover">{chosen.cover ? <img src={coverProxyUrl(chosen.cover)} alt="Nouvelle pochette" /> : null}</span>
              </div>
              <table className="diff-table">
                <tbody>
                  {metaDiff(before, chosen).map((r) => (
                    <tr key={r.label} className={r.changed ? 'is-changed' : ''}>
                      <th scope="row">{r.label}</th>
                      <td className="diff-before">{r.before || '—'}</td>
                      <td className="diff-after">{r.after || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}

          <div className="settings-actions">
            <button type="button" className="button is-quiet is-small" onClick={() => ref.current?.close()}>
              Fermer
            </button>
            <button
              type="button"
              className="button is-primary is-small"
              disabled={!chosen}
              onClick={() => {
                if (chosen) p.onApply(chosen)
                ref.current?.close()
              }}
            >
              <CheckIcon width={14} height={14} /> Appliquer
            </button>
          </div>
        </div>
      </div>
    </dialog>
  )
}

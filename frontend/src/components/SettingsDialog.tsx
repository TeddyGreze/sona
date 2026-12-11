import { useCallback, useEffect, useRef, useState, type ChangeEvent } from 'react'
import { buildReport, cookieLine, dateLabel, relativeTime } from '../lib/settingsFormat'
import {
  clearCache,
  deleteCookies,
  getSettings,
  getSystem,
  getHealth,
  getUpdate,
  importCookies,
  putMetadata,
  putSettings,
  restartAndWait,
  startUpdate,
  testCookies,
  type CookieMode,
  type CookieUsage,
  type Health,
  type ServerSettings,
  type SystemInfo,
  type UpdateStatus,
} from '../settingsApi'
import { revealScroll } from '../lib/reveal'
import { sizeLabel } from './ExportPanel'
import { AlertIcon, CheckIcon, CloseIcon } from './Icons'

type Tab = 'accounts' | 'metadata' | 'updates' | 'diagnostic'
const TABS: { id: Tab; label: string }[] = [
  { id: 'accounts', label: 'Comptes' },
  { id: 'metadata', label: 'Métadonnées' },
  { id: 'updates', label: 'Mises à jour' },
  { id: 'diagnostic', label: 'Diagnostic' },
]

type Props = {
  open: boolean
  onClose: () => void
  /** La file contient des pistes : vider le cache les rendrait inutilisables. */
  queueBusy: boolean
  /** Appelé quand le serveur a redémarré (la file relance ses pistes). */
  onRestarted: () => void
}

export function SettingsDialog({ open, onClose, queueBusy, onRestarted }: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  const [tab, setTab] = useState<Tab>('accounts')
  const tabsRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  }, [open])

  // Fenêtre étroite : la barre d'onglets défile. Un fondu signale les onglets cachés de chaque côté
  // et l'onglet actif reste entièrement visible, hors du fondu.
  const markTabEdges = useCallback(() => {
    const bar = tabsRef.current
    if (!bar) return
    bar.dataset.moreStart = String(bar.scrollLeft > 1)
    bar.dataset.moreEnd = String(bar.scrollLeft < bar.scrollWidth - bar.clientWidth - 1)
  }, [])

  useEffect(() => {
    const bar = tabsRef.current
    const active = bar?.querySelector<HTMLElement>('[aria-selected="true"]')
    if (!bar || !active) return
    markTabEdges()
    const left = revealScroll(bar, { left: active.offsetLeft, width: active.offsetWidth }, 32)
    if (left === null) return
    const smooth = !window.matchMedia('(prefers-reduced-motion: reduce)').matches
    bar.scrollTo({ left, behavior: smooth ? 'smooth' : 'auto' })
  }, [open, tab, markTabEdges])

  useEffect(() => {
    if (!open) return
    window.addEventListener('resize', markTabEdges)
    return () => window.removeEventListener('resize', markTabEdges)
  }, [open, markTabEdges])

  return (
    <dialog
      ref={ref}
      className="settings"
      aria-labelledby="settings-title"
      onClose={onClose}
      onClick={(e) => {
        if (e.target === ref.current) onClose() // clic sur le fond
      }}
    >
      {open ? (
        <div className="settings-body">
          <header className="settings-header">
            <span aria-hidden />
            <h2 id="settings-title" className="sr-only">
              Réglages
            </h2>
            <div
              ref={tabsRef}
              className="segmented settings-tabs"
              role="tablist"
              aria-label="Réglages"
              onScroll={markTabEdges}
            >
              {TABS.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  aria-selected={tab === t.id}
                  className={tab === t.id ? 'is-selected' : ''}
                  onClick={() => setTab(t.id)}
                >
                  {t.label}
                </button>
              ))}
            </div>
            <button type="button" className="icon-button settings-close" onClick={onClose} aria-label="Fermer les réglages">
              <CloseIcon width={16} height={16} />
            </button>
          </header>
          <div className="settings-content" role="tabpanel">
            {tab === 'accounts' ? <Accounts /> : null}
            {tab === 'metadata' ? <Metadata /> : null}
            {tab === 'updates' ? <Updates onRestarted={onRestarted} /> : null}
            {tab === 'diagnostic' ? <Diagnostic queueBusy={queueBusy} /> : null}
          </div>
        </div>
      ) : null}
    </dialog>
  )
}

/* ───────────── Comptes (cookies) ───────────── */

function Accounts() {
  const [settings, setSettings] = useState<ServerSettings | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [test, setTest] = useState<{ ok: boolean; message: string } | null>(null)
  const [dataDir, setDataDir] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    getSettings().then(setSettings, (e: Error) => setError(e.message))
    getSystem().then((s) => setDataDir(s.dataDir), () => undefined)
  }, [])

  const run = async (fn: () => Promise<unknown>) => {
    setError(null)
    setTest(null)
    try {
      await fn()
      setSettings(await getSettings())
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const onFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (file) await run(async () => importCookies(await file.text()))
  }

  if (!settings) return <p className="settings-note">{error ?? 'Chargement…'}</p>
  const { mode, usage, file } = settings.cookies

  return (
    <div className="settings-section">
      <h3>Cookies</h3>
      <p className="settings-note">
        Certaines vidéos (limite d’âge, contenus réservés, Instagram…) demandent d’être connecté. L’outil peut réutiliser
        votre session.
      </p>
      <div className="segmented" role="radiogroup" aria-label="Source des cookies">
        {(
          [
            ['none', 'Aucun'],
            ['firefox', 'Firefox'],
            ['file', 'Fichier'],
          ] as [CookieMode, string][]
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="radio"
            aria-checked={mode === id}
            className={mode === id ? 'is-selected' : ''}
            onClick={() => run(() => putSettings({ mode: id }))}
          >
            {label}
          </button>
        ))}
      </div>

      {mode === 'firefox' ? (
        <div className="settings-row">
          <span className="settings-note">
            Lus dans votre profil Firefox au moment du téléchargement. Chrome et Edge chiffrent leurs cookies sous Windows :
            utilisez plutôt un fichier.
          </span>
          <button type="button" className="button is-secondary is-small" onClick={() => testCookies().then(setTest, (e: Error) => setError(e.message))}>
            Tester
          </button>
        </div>
      ) : null}

      {mode === 'file' ? (
        file ? (
          <div className={`cookie-card${file.expired ? ' is-expired' : ''}`}>
            <span className="cookie-text">
              <strong>{cookieLine(file)}</strong>
              <span>
                {file.expired ? 'Expirés : exportez-les à nouveau.' : file.expires ? `Valables jusqu’au ${dateLabel(file.expires)}.` : ''}
              </span>
            </span>
            <button type="button" className="button is-quiet is-small" onClick={() => fileRef.current?.click()}>
              Remplacer…
            </button>
            <button type="button" className="button is-quiet is-small is-danger" onClick={() => run(deleteCookies)}>
              Supprimer
            </button>
          </div>
        ) : (
          <div className="cookie-empty">
            <button type="button" className="button is-secondary" onClick={() => fileRef.current?.click()}>
              Importer un fichier cookies.txt…
            </button>
            <span className="settings-note">Exporté depuis votre navigateur au format Netscape.</span>
          </div>
        )
      ) : null}
      <input ref={fileRef} type="file" accept=".txt,text/plain" hidden onChange={onFile} />

      {mode !== 'none' ? (
        <div className="field is-inline">
          <label className="field-label" htmlFor="cookie-usage">
            Utiliser les cookies
          </label>
          <div className="select is-small">
            <select id="cookie-usage" value={usage} onChange={(e) => run(() => putSettings({ usage: e.target.value as CookieUsage }))}>
              <option value="needed">Seulement si nécessaire (recommandé)</option>
              <option value="always">Toujours</option>
            </select>
          </div>
        </div>
      ) : null}
      {mode !== 'none' && usage === 'always' ? (
        <p className="settings-note">
          Utile pour les flux réservés aux abonnés (par exemple l’audio 256 kb/s de YouTube Premium). Un compte utilisé
          pour beaucoup de téléchargements peut être signalé par YouTube.
        </p>
      ) : null}

      {test ? <Status ok={test.ok} message={test.message} /> : null}
      {error ? <Status ok={false} message={error} /> : null}
      <p className="settings-footnote">
        Stockés uniquement sur cet ordinateur{dataDir ? `, dans ${dataDir}` : ''}. Le contenu n’est jamais réaffiché.
      </p>
    </div>
  )
}

/* ───────────── Métadonnées ───────────── */

function Metadata() {
  const [settings, setSettings] = useState<ServerSettings | null>(null)
  const [key, setKey] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState<string | null>(null)

  useEffect(() => {
    getSettings().then(setSettings, (e: Error) => setError(e.message))
  }, [])

  const save = async (patch: Parameters<typeof putMetadata>[0], message?: string) => {
    setError(null)
    setSaved(null)
    try {
      setSettings(await putMetadata(patch))
      if (message) setSaved(message)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  if (!settings) return <p className="settings-note">{error ?? 'Chargement…'}</p>
  const m = settings.metadata

  return (
    <div className="settings-section">
      <h3>Sources</h3>
      <p className="settings-note">
        Pour proposer le vrai titre, l’album, l’année et une pochette HD, l’outil envoie le titre et l’artiste aux
        services cochés. Rien n’est appliqué sans votre accord.
      </p>
      <div className="toggles is-column">
        <SwitchRow checked={m.itunes} onChange={(v) => save({ itunes: v })} label="Apple Music (iTunes)" hint="Tags complets et pochettes jusqu’à 1200 px." />
        <SwitchRow checked={m.deezer} onChange={(v) => save({ deezer: v })} label="Deezer" hint="Deuxième avis, code ISRC." />
        <SwitchRow checked={m.lrclib} onChange={(v) => save({ lrclib: v })} label="LRCLIB" hint="Paroles, synchronisées quand la version correspond." />
      </div>

      <h3>Empreinte audio (AcoustID)</h3>
      <p className="settings-note">
        Reconnaît un morceau à son son, même quand le titre de la vidéo ne dit rien. Demande une clé d’application
        gratuite, à créer sur acoustid.org.
      </p>
      {m.acoustid.configured ? (
        <div className="cookie-card">
          <span className="cookie-text">
            <strong>Clé enregistrée</strong>
            <span>Se termine par {m.acoustid.hint.replace('…', '')}.</span>
          </span>
          <button type="button" className="button is-quiet is-small is-danger" onClick={() => save({ acoustidKey: '' }, 'Clé supprimée.')}>
            Supprimer
          </button>
        </div>
      ) : (
        <form
          className="match-search"
          onSubmit={(e) => {
            e.preventDefault()
            if (key.trim()) void save({ acoustidKey: key.trim() }, 'Clé enregistrée.').then(() => setKey(''))
          }}
        >
          <input
            type="password"
            autoComplete="off"
            value={key}
            onChange={(e) => setKey(e.target.value)}
            placeholder="Clé d’application AcoustID"
            aria-label="Clé d’application AcoustID"
          />
          <button type="submit" className="button is-secondary is-small" disabled={!key.trim()}>
            Enregistrer
          </button>
        </form>
      )}
      {saved ? <Status ok message={saved} /> : null}
      {error ? <Status ok={false} message={error} /> : null}
      <p className="settings-footnote">La clé reste sur cet ordinateur et n’est jamais réaffichée en entier.</p>
    </div>
  )
}

function SwitchRow(p: { checked: boolean; onChange: (v: boolean) => void; label: string; hint: string }) {
  return (
    <label className="switch is-row">
      <input type="checkbox" role="switch" checked={p.checked} onChange={(e) => p.onChange(e.target.checked)} />
      <span className="switch-track" aria-hidden />
      <span className="switch-text">
        {p.label}
        <span>{p.hint}</span>
      </span>
    </label>
  )
}

/* ───────────── Mises à jour ───────────── */

function Updates({ onRestarted }: { onRestarted: () => void }) {
  const [status, setStatus] = useState<UpdateStatus | null>(null)
  const [checking, setChecking] = useState(false)
  const [restarting, setRestarting] = useState<'idle' | 'running' | 'done'>('idle')
  const [error, setError] = useState<string | null>(null)
  const [health, setHealth] = useState<Health | null>(null)

  useEffect(() => {
    getHealth().then(setHealth, () => undefined)
  }, [])

  const load = useCallback((refresh = false) => {
    setChecking(refresh)
    getUpdate(refresh).then(
      (s) => {
        setStatus(s)
        setChecking(false)
      },
      (e: Error) => {
        setError(e.message)
        setChecking(false)
      },
    )
  }, [])

  useEffect(() => load(false), [load])

  // Suivi pendant l'installation.
  useEffect(() => {
    if (status?.state !== 'running') return
    const t = window.setInterval(() => getUpdate().then(setStatus, () => undefined), 1000)
    return () => window.clearInterval(t)
  }, [status?.state])

  const update = () => {
    setError(null)
    startUpdate().then(setStatus, (e: Error) => setError(e.message))
  }

  const restart = async () => {
    setError(null)
    setRestarting('running')
    try {
      await restartAndWait()
      setRestarting('done')
      onRestarted()
      load(false)
    } catch (e) {
      setRestarting('idle')
      setError((e as Error).message)
    }
  }

  if (!status) return <p className="settings-note">{error ?? 'Chargement…'}</p>

  return (
    <div className="settings-section">
      <h3>yt-dlp</h3>
      <p className="settings-note">
        Le moteur qui lit YouTube, SoundCloud et les autres sites. Les plateformes changent souvent : une version récente
        évite la plupart des erreurs.
      </p>
      <div className="update-card">
        <span className="update-text">
          <strong>Version {status.installed}</strong>
          <span>
            {status.state === 'running'
              ? status.message
              : status.latest
                ? status.updateAvailable
                  ? `Version ${status.latest} disponible.`
                  : 'À jour.'
                : 'Dernière version inconnue (hors ligne ?).'}
          </span>
        </span>
        {status.state === 'running' ? (
          <span className="spinner" aria-label="Mise à jour en cours" />
        ) : status.updateAvailable && status.supported ? (
          <button type="button" className="button is-primary is-small" onClick={update}>
            Mettre à jour
          </button>
        ) : (
          <button type="button" className="button is-quiet is-small" onClick={() => load(true)} disabled={checking}>
            {checking ? 'Recherche…' : 'Rechercher'}
          </button>
        )}
      </div>

      {!status.supported ? <p className="settings-note">{status.reason}</p> : null}
      {status.state === 'failed' ? <Status ok={false} message={status.message} /> : null}
      {status.state === 'done' && !status.restartRequired ? <Status ok message={status.message} /> : null}

      {status.restartRequired && restarting !== 'done' ? (
        <div className="restart-card">
          <span>
            <strong>{status.message}</strong>
            <span>Les pistes de la file seront relancées automatiquement, avec vos retouches.</span>
          </span>
          <button type="button" className="button is-primary is-small" onClick={restart} disabled={restarting === 'running'}>
            {restarting === 'running' ? 'Redémarrage…' : 'Redémarrer maintenant'}
          </button>
        </div>
      ) : null}
      {restarting === 'done' ? <Status ok message={`Serveur redémarré avec yt-dlp ${status.running}.`} /> : null}
      {error ? <Status ok={false} message={error} /> : null}

      <h3>Serveur</h3>
      {health?.supervised ? (
        <div className="settings-row">
          <span className="settings-note">
            Utile après une mise à jour faite à la main. Les pistes de la file sont relancées avec vos retouches.
          </span>
          <button type="button" className="button is-quiet is-small" onClick={restart} disabled={restarting === 'running'}>
            {restarting === 'running' ? 'Redémarrage…' : 'Redémarrer le serveur'}
          </button>
        </div>
      ) : (
        <p className="settings-note">
          Redémarrage automatique indisponible dans ce mode de lancement : arrêtez le serveur (Ctrl+C) puis relancez
          « uv run sona ».
        </p>
      )}
    </div>
  )
}

/* ───────────── Diagnostic ───────────── */

function Diagnostic({ queueBusy }: { queueBusy: boolean }) {
  const [info, setInfo] = useState<SystemInfo | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [cleared, setCleared] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

  const load = useCallback(() => getSystem().then(setInfo, (e: Error) => setError(e.message)), [])
  useEffect(() => {
    void load()
  }, [load])

  if (!info) return <p className="settings-note">{error ?? 'Analyse de l’installation…'}</p>
  const v = info.versions

  return (
    <div className="settings-section">
      <h3>Dépendances</h3>
      <ul className="checks">
        {info.checks.map((c) => (
          <li key={c.name} className={c.ok ? (c.warning ? 'is-warning' : 'is-ok') : 'is-error'}>
            <span className="check-mark">{c.ok && !c.warning ? <CheckIcon width={13} height={13} /> : <AlertIcon width={13} height={13} />}</span>
            <span className="check-name">{c.name}</span>
            <span className="check-version">{c.version || 'absent'}</span>
            {(!c.ok || c.warning) && c.hint ? <span className="check-hint">{c.hint}</span> : null}
          </li>
        ))}
      </ul>
      <p className="settings-footnote">
        Sona {v.app}, Python {v.python}, yt-dlp-ejs {v.ytdlpEjs}.
      </p>

      <h3>Cache</h3>
      <div className="settings-row">
        <span className="settings-note">
          {sizeLabel(info.cache.bytes)} de fichiers temporaires, effacés automatiquement après 2 h.
          {queueBusy ? ' Videz d’abord la file pour tout effacer maintenant.' : ''}
        </span>
        <button
          type="button"
          className="button is-quiet is-small"
          disabled={queueBusy || info.cache.bytes === 0}
          onClick={() =>
            clearCache().then(
              (r) => {
                setCleared(`${sizeLabel(r.freed)} libérés.`)
                void load()
              },
              (e: Error) => setError(e.message),
            )
          }
        >
          Vider le cache
        </button>
      </div>
      {cleared ? <Status ok message={cleared} /> : null}

      <h3>Erreurs récentes</h3>
      {info.errors.length ? (
        <ul className="errors">
          {info.errors.map((e, i) => (
            <li key={i}>
              <span className="error-when">{relativeTime(e.time)}</span>
              <span className="error-what">
                <strong>{e.message}</strong>
                <span>{e.context}</span>
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="settings-note">Aucune erreur récente.</p>
      )}

      <div className="settings-actions">
        <button
          type="button"
          className="button is-quiet is-small"
          onClick={() =>
            navigator.clipboard.writeText(buildReport(info)).then(() => {
              setCopied(true)
              window.setTimeout(() => setCopied(false), 2000)
            })
          }
        >
          {copied ? 'Rapport copié' : 'Copier le rapport'}
        </button>
      </div>
      {error ? <Status ok={false} message={error} /> : null}
    </div>
  )
}

function Status({ ok, message }: { ok: boolean; message: string }) {
  return (
    <p className={`settings-status ${ok ? 'is-ok' : 'is-error'}`} role={ok ? 'status' : 'alert'}>
      {ok ? <CheckIcon width={14} height={14} /> : <AlertIcon width={14} height={14} />} {message}
    </p>
  )
}

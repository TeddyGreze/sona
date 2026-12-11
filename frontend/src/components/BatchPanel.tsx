import { batchZipUrl } from '../api'
import type { BatchController } from '../hooks/useBatch'
import type { ExportSettings } from '../hooks/useSettings'
import { batchQualities, buildBatch } from '../lib/batch'
import { canPickDirectory, pickDirectory } from '../lib/download'
import { zipName } from '../lib/deliver'
import { isDesktop } from '../lib/desktop'
import { DownloadLink } from './DownloadLink'
import type { AutoTrim, QueueItem } from '../lib/queue'
import type { FormatId } from '../types'
import { LoudnessSelect, LyricsSelect, shortFormatLabel, sizeLabel, Switch } from './ExportPanel'
import { bestSure } from '../lib/match'
import { AlertIcon, CheckIcon, DownloadIcon, FolderIcon } from './Icons'

type Props = {
  items: QueueItem[]
  settings: ExportSettings
  onSettings: (patch: Partial<ExportSettings>) => void
  batch: BatchController
  /** Applique toutes les correspondances sûres non encore appliquées. */
  onApplySure: () => void
}

const plural = (n: number, one: string, many: string) => `${n} ${n > 1 ? many : one}`

export function BatchPanel({ items, settings, onSettings, batch, onApplySure }: Props) {
  const readyItems = items.filter((i) => i.state?.status === 'ready')
  const formats = readyItems.find((i) => i.state?.formats)?.state?.formats ?? []
  const format = formats.find((f) => f.id === settings.format) ?? formats[0]
  const { options, defaultId } = batchQualities(readyItems, settings.format)
  const quality = settings.quality[settings.format] ?? defaultId
  const { body, uids, pending, failed } = buildBatch(items, settings)
  const hasCover = readyItems.some((i) => i.state?.hasCover)
  const run = batch.run
  const state = run?.state
  const folderSupported = canPickDirectory()
  const sureCount = items.filter((i) => !i.edits.match && bestSure(i.lookup)).length
  const lookingUp = items.some((i) => i.lookup?.status === 'loading')

  const startZip = () => {
    if (body) void batch.start(body, uids, 'zip')
  }

  const startFolder = () => {
    if (!body) return
    // Le sélecteur s'ouvre immédiatement, dans le clic : Chrome et Edge le refusent après expiration
    // de l'activation utilisateur. L'export serveur ne démarre qu'une fois le dossier choisi.
    const picking = pickDirectory()
    picking.then(
      (dir) => void batch.start(body, uids, 'folder', dir),
      () => undefined, // fenêtre fermée : rien à faire
    )
  }

  const savedCount = Object.values(batch.rows).filter((r) => r.saved?.status === 'written').length
  const writing = Object.values(batch.rows).some((r) => r.saved?.status === 'writing')
  const totalSize = state?.items.reduce((acc, i) => acc + (i.size ?? 0), 0) ?? 0
  const loudFallbacks = state?.items.filter((i) => i.loudness && !i.loudness.applied).length ?? 0

  return (
    <section className="batch" aria-labelledby="batch-title">
      <h2 id="batch-title" className="section-title">
        Exporter la file
      </h2>

      {format ? (
        <div className="export-grid">
          <div className="field">
            <span className="field-label" id="batch-format">
              Format
            </span>
            <div className="segmented" role="radiogroup" aria-labelledby="batch-format">
              {formats.map((f) => (
                <button
                  key={f.id}
                  type="button"
                  role="radio"
                  aria-checked={f.id === format.id}
                  className={f.id === format.id ? 'is-selected' : ''}
                  onClick={() => onSettings({ format: f.id as FormatId })}
                >
                  {shortFormatLabel(f)}
                </button>
              ))}
            </div>
          </div>
          <div className="field">
            <label className="field-label" htmlFor="batch-quality">
              Qualité
            </label>
            <div className="select">
              <select
                id="batch-quality"
                value={quality}
                disabled={options.length < 2}
                onChange={(e) => onSettings({ quality: { ...settings.quality, [settings.format]: e.target.value } })}
              >
                {options.map((q) => (
                  <option key={q.id} value={q.id}>
                    {q.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>
      ) : (
        <p className="batch-wait">Les réglages apparaîtront dès qu’une piste sera prête.</p>
      )}

      {format?.note || (settings.loudness === 'normalize' && quality === 'original') ? (
        <ul className="notes">
          {format?.note ? <li>{format.note}</li> : null}
          {settings.loudness === 'normalize' && quality === 'original' ? (
            <li>La normalisation impose un ré-encodage : « Original » sera remplacé par la qualité par défaut du format.</li>
          ) : null}
        </ul>
      ) : null}

      <div className="batch-match">
        <span className="settings-note">
          {lookingUp
            ? 'Recherche des vraies infos des morceaux…'
            : sureCount
              ? `${sureCount} ${sureCount > 1 ? 'correspondances sûres trouvées' : 'correspondance sûre trouvée'} (titre, album, année, pochette HD).`
              : 'Les infos des morceaux se règlent piste par piste.'}
        </span>
        {sureCount ? (
          <button type="button" className="button is-secondary is-small" onClick={onApplySure}>
            Appliquer les correspondances sûres
          </button>
        ) : null}
      </div>

      <div className="batch-options">
        <div className="field is-inline">
          <label className="field-label" htmlFor="auto-trim">
            Couper automatiquement
          </label>
          <div className="select is-small">
            <select id="auto-trim" value={settings.autoTrim} onChange={(e) => onSettings({ autoTrim: e.target.value as AutoTrim })}>
              <option value="none">Non, garder tout</option>
              <option value="silence">Les silences</option>
              <option value="smart">Intro et outro (SponsorBlock), sinon silences</option>
            </select>
          </div>
        </div>
        <div className="toggles">
          <Switch
            checked={settings.includeCover && hasCover}
            disabled={!hasCover}
            onChange={(v) => onSettings({ includeCover: v })}
            label="Intégrer les pochettes"
          />
          <Switch
            checked={settings.square}
            disabled={!(settings.includeCover && hasCover)}
            onChange={(v) => onSettings({ square: v })}
            label="Recadrer en carré"
          />
          <Switch checked={settings.numbered} onChange={(v) => onSettings({ numbered: v })} label="Numéroter selon l’ordre" />
        </div>
        <LyricsSelect value={settings.lyrics} onChange={(lyrics) => onSettings({ lyrics })} />
        <LoudnessSelect value={settings.loudness} onChange={(loudness) => onSettings({ loudness })} />
      </div>

      {pending > 0 || failed > 0 ? (
        <p className="batch-note">
          {[
            pending > 0 ? `${plural(pending, 'piste encore en préparation sera ignorée', 'pistes encore en préparation seront ignorées')}` : '',
            failed > 0 ? `${plural(failed, 'lien en erreur', 'liens en erreur')} hors du lot` : '',
          ]
            .filter(Boolean)
            .join(', ')}
          .
        </p>
      ) : null}

      {batch.running && state ? (
        <div className="batch-progress" role="status">
          <div className="batch-progress-line">
            <span>
              Conversion {state.done + state.failed} / {state.total}
              {run?.delivery === 'folder' && run.dir ? ` vers « ${run.dir.name} »` : ''}
            </span>
            <button type="button" className="button is-quiet is-small" onClick={batch.cancel}>
              Annuler
            </button>
          </div>
          <div className="progress">
            <span style={{ width: `${state.progress * 100}%` }} />
          </div>
        </div>
      ) : (
        <div className="batch-actions">
          <button type="button" className="button is-primary is-large" disabled={!body} onClick={startZip}>
            <DownloadIcon width={18} height={18} />
            {isDesktop()
              ? uids.length > 1 ? `Enregistrer ${uids.length} pistes (.zip)…` : 'Enregistrer la piste prête…'
              : uids.length > 1 ? `Télécharger ${uids.length} pistes (.zip)` : 'Télécharger la piste prête'}
          </button>
          {folderSupported ? (
            <button type="button" className="button is-secondary is-large" disabled={!body} onClick={startFolder}>
              <FolderIcon width={18} height={18} /> Enregistrer dans un dossier…
            </button>
          ) : null}
        </div>
      )}

      {state && state.status !== 'running' ? (
        <div className={`done${state.done === 0 ? ' is-failed' : ''}`} role="status">
          <span className="done-check">{state.done > 0 ? <CheckIcon width={16} height={16} /> : <AlertIcon width={16} height={16} />}</span>
          <span className="done-text">
            <strong>
              {state.status === 'cancelled'
                ? 'Export annulé'
                : run?.delivery === 'folder'
                  ? writing
                    ? `Enregistrement dans « ${run.dir?.name} »…`
                    : `${plural(savedCount, 'fichier enregistré', 'fichiers enregistrés')} dans « ${run.dir?.name} »`
                  : state.done > 1
                    ? `Archive de ${state.done} fichiers téléchargée`
                    : state.done === 1
                      ? 'Fichier téléchargé'
                      : 'Aucun fichier exporté'}
            </strong>
            <span>
              {totalSize ? sizeLabel(totalSize) : ''}
              {state.failed > 0 ? `${totalSize ? ', ' : ''}${plural(state.failed, 'échec', 'échecs')} : voir les lignes concernées` : ''}
              {loudFallbacks > 0
                ? `. ${plural(loudFallbacks, 'piste trop courte ou silencieuse gardée telle quelle', 'pistes trop courtes ou silencieuses gardées telles quelles')} pour le volume`
                : ''}
            </span>
          </span>
          {run?.delivery === 'zip' && state.done > 1 ? (
            <DownloadLink file={{ kind: 'zip', id: run.id, name: zipName(state.done), url: batchZipUrl(run.id) }}>
              {isDesktop() ? 'Enregistrer…' : 'Télécharger à nouveau'}
            </DownloadLink>
          ) : null}
        </div>
      ) : null}

      {batch.error ? (
        <p className="inline-error" role="alert">
          <AlertIcon width={15} height={15} /> {batch.error}
        </p>
      ) : null}
    </section>
  )
}

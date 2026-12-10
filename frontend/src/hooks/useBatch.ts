import { useCallback, useEffect, useRef, useState } from 'react'
import { batchFileUrl, batchLrcUrl, batchZipUrl, cancelBatch, createBatch, watchBatch, type BatchBody } from '../api'
import { saveToDirectory, triggerDownload, type DirectoryHandle } from '../lib/download'
import type { BatchItemState, BatchState } from '../types'

export type Delivery = 'zip' | 'folder'

export type RowExport = BatchItemState & {
  /** Écriture dans le dossier choisi : en cours, faite (nom final) ou en échec. */
  saved?: { status: 'writing' } | { status: 'written'; name: string } | { status: 'failed'; message: string }
}

type Run = {
  id: string
  uids: string[]
  delivery: Delivery
  dir: DirectoryHandle | null
  state: BatchState | null
}

/**
 * Un export de lot côté serveur, suivi en temps réel. En mode dossier, chaque fichier est écrit
 * dès qu'il est prêt ; en mode zip, l'archive est téléchargée à la fin.
 * Une piste en échec peut être relancée seule sans toucher au reste.
 */
export function useBatch() {
  const [run, setRun] = useState<Run | null>(null)
  const [retries, setRetries] = useState<Record<string, Run>>({})
  const [saved, setSaved] = useState<Record<string, RowExport['saved']>>({})
  const [error, setError] = useState<string | null>(null)
  const stops = useRef<(() => void)[]>([])
  const handled = useRef(new Set<string>())
  const writes = useRef<Promise<void>>(Promise.resolve())

  useEffect(() => () => stops.current.forEach((s) => s()), [])

  const deliver = useCallback((r: Run, state: BatchState) => {
    state.items.forEach((item, index) => {
      const uid = r.uids[index]
      const key = `${r.id}:${index}`
      if (item.status !== 'done' || handled.current.has(key)) return
      if (r.delivery === 'folder' && r.dir) {
        handled.current.add(key)
        const dir = r.dir
        setSaved((s) => ({ ...s, [uid]: { status: 'writing' } }))
        writes.current = writes.current.then(() =>
          saveToDirectory(dir, batchFileUrl(r.id, index), item.filename)
            .then(async (name) => {
              // Le .lrc prend le même nom de base que l'audio réellement écrit.
              if (item.lrcName) await saveToDirectory(dir, batchLrcUrl(r.id, index), name.replace(/\.[^.]+$/, '.lrc'))
              return name
            })
            .then(
              (name) => setSaved((s) => ({ ...s, [uid]: { status: 'written', name } })),
              (e: Error) => setSaved((s) => ({ ...s, [uid]: { status: 'failed', message: e.message } })),
            ),
        )
      } else if (r.uids.length === 1 && state.status !== 'running') {
        // Relance d'une seule piste : le fichier lui-même plutôt qu'une archive d'un fichier.
        handled.current.add(key)
        triggerDownload(batchFileUrl(r.id, index))
      }
    })
    if (r.delivery === 'zip' && r.uids.length > 1 && state.status === 'done' && state.done > 0 && !handled.current.has(r.id)) {
      handled.current.add(r.id)
      triggerDownload(batchZipUrl(r.id))
    }
  }, [])

  const launch = useCallback(
    async (body: BatchBody, uids: string[], delivery: Delivery, dir: DirectoryHandle | null, asRetry: boolean) => {
      setError(null)
      const { id } = await createBatch(body)
      const base: Run = { id, uids, delivery, dir, state: null }
      const store = (state: BatchState) => {
        const next = { ...base, state }
        if (asRetry) setRetries((r) => ({ ...r, [uids[0]]: next }))
        else setRun(next)
        deliver(next, state)
      }
      if (asRetry) setRetries((r) => ({ ...r, [uids[0]]: base }))
      else {
        setRun(base)
        setRetries({})
        setSaved({})
      }
      stops.current.push(watchBatch(id, store, (message) => setError(message)))
    },
    [deliver],
  )

  /** `dir` doit avoir été obtenu dans le gestionnaire du clic, avant tout appel réseau. */
  const start = useCallback(
    (body: BatchBody, uids: string[], delivery: Delivery, dir: DirectoryHandle | null = null) =>
      launch(body, uids, delivery, dir, false).catch((e: Error) => setError(e.message)),
    [launch],
  )

  const retry = useCallback(
    (body: BatchBody, uid: string) =>
      launch(body, [uid], run?.delivery ?? 'zip', run?.dir ?? null, true).catch((e: Error) => setError(e.message)),
    [launch, run],
  )

  const cancel = useCallback(() => {
    if (run) void cancelBatch(run.id)
    Object.values(retries).forEach((r) => void cancelBatch(r.id))
  }, [run, retries])

  const reset = useCallback(() => {
    setRun(null)
    setRetries({})
    setSaved({})
    setError(null)
  }, [])

  /** État d'export de chaque ligne (la relance la plus récente l'emporte). */
  const rows: Record<string, RowExport> = {}
  run?.state?.items.forEach((item, i) => {
    rows[run.uids[i]] = { ...item, saved: saved[run.uids[i]] }
  })
  for (const [uid, r] of Object.entries(retries)) {
    const item = r.state?.items[0]
    rows[uid] = item ? { ...item, saved: saved[uid] } : { trackId: '', status: 'queued', progress: 0, error: null, filename: '' }
  }

  const running = run?.state?.status === 'running' || (!!run && !run.state) || Object.values(retries).some((r) => r.state?.status !== 'done' && r.state?.status !== 'cancelled')
  return { run, rows, running, error, start, retry, cancel, reset }
}

export type BatchController = ReturnType<typeof useBatch>

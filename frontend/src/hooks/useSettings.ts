import { useCallback, useEffect, useState } from 'react'
import type { Loudness } from '../lib/quality'
import type { AutoTrim } from '../lib/queue'
import type { FormatId } from '../types'
import { readFirst } from '../lib/storage'

export type ExportSettings = {
  format: FormatId
  /** Qualité choisie par format. */
  quality: Partial<Record<FormatId, string>>
  includeCover: boolean
  square: boolean
  autoTrim: AutoTrim
  numbered: boolean
  /** Paroles LRCLIB : aucune, intégrées, ou intégrées + fichier .lrc. */
  lyrics: LyricsMode
  /** Volume homogène : rien, tags (sans ré-encodage) ou normalisation à -14 LUFS. */
  loudness: Loudness
}

export type LyricsMode = 'off' | 'embed' | 'lrc'

const KEY = 'sona.settings'
/** Noms d'avant Sona : les réglages déjà enregistrés sont repris au premier chargement. */
const LEGACY_KEYS = ['musique.settings', 'musique.export']
const DEFAULTS: ExportSettings = {
  format: 'mp3',
  quality: {},
  includeCover: true,
  square: true,
  autoTrim: 'none',
  numbered: false,
  lyrics: 'embed',
  loudness: 'off',
}

function load(): ExportSettings {
  try {
    const raw = readFirst(localStorage, [KEY, ...LEGACY_KEYS])
    if (raw) return { ...DEFAULTS, ...JSON.parse(raw) }
  } catch {
    /* réglages illisibles : valeurs par défaut */
  }
  return DEFAULTS
}

/** Réglages d'export partagés entre la piste seule et le lot, mémorisés d'une visite à l'autre. */
export function useSettings() {
  const [settings, setSettings] = useState<ExportSettings>(load)
  useEffect(() => {
    localStorage.setItem(KEY, JSON.stringify(settings))
  }, [settings])
  const update = useCallback((patch: Partial<ExportSettings>) => setSettings((s) => ({ ...s, ...patch })), [])
  return [settings, update] as const
}

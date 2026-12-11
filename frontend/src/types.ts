export type Meta = {
  title: string
  artist: string
  album: string
  year?: string
  track?: number | null
  trackTotal?: number | null
  disc?: number | null
  genre?: string
  isrc?: string
}

export type Candidate = {
  source: 'itunes' | 'deezer' | 'musicbrainz'
  sourceLabel: string
  id: string
  title: string
  artist: string
  album: string
  year: string
  track: number | null
  trackTotal: number | null
  disc: number | null
  genre: string
  isrc: string
  duration: number | null
  cover: string | null
  score: number
  confidence: 'sure' | 'likely' | 'weak'
}

export type Lookup = {
  status: 'loading' | 'done' | 'error'
  candidates: Candidate[]
  error?: string
}

export type SuggestionKind = 'sponsorblock' | 'music' | 'silence' | 'chapter'
export type Suggestion = { kind: SuggestionKind; label: string; start: number; end: number }

export type Quality = { id: string; label: string }
export type FormatId = 'mp3' | 'm4a' | 'opus' | 'ogg' | 'flac' | 'wav'
export type FormatOption = {
  id: FormatId
  label: string
  ext: string
  lossless: boolean
  note: string
  default: string
  qualities: Quality[]
}

export type SourceInfo = { codec: string; bitrate: number; sampleRate: number; mime?: string }

export type PlaylistEntry = {
  id: string
  title: string
  url: string
  duration: number | null
  uploader: string
  thumbnail: string | null
}

export type TrackStatus =
  | 'queued'
  | 'resolving'
  | 'downloading'
  | 'processing'
  | 'ready'
  | 'playlist'
  | 'error'
  | 'cancelled'

export type TrackState = {
  status: TrackStatus
  progress: number
  error: string | null
  preview: { title: string; uploader: string; thumbnail: string | null } | null
  title?: string
  uploader?: string
  webpageUrl?: string
  extractor?: string
  thumbnail?: string | null
  duration?: number | null
  meta?: Meta
  playlistUrl?: string | null
  waitUntil?: number | null
  source?: SourceInfo
  peaks?: number[]
  suggestions?: Suggestion[]
  hasCover?: boolean
  formats?: FormatOption[]
  entries?: PlaylistEntry[]
  isMix?: boolean
}

export type ExportState = {
  status: 'encoding' | 'done' | 'error' | 'cancelled'
  progress: number
  error: string | null
  filename?: string
  size?: number
  lyrics?: 'synced' | 'plain' | 'none'
  lrc?: boolean
  loudness?: LoudnessResult | null
}

export type LoudnessResult = {
  mode: 'replaygain' | 'normalize'
  applied: boolean
  lufs?: number
  gainDb?: number
  before?: number
  note?: string
}

export type BatchItemState = {
  trackId: string
  status: 'queued' | 'encoding' | 'done' | 'error' | 'cancelled'
  progress: number
  error: string | null
  filename: string
  /** Nom avant la numérotation des doublons du lot : l'enregistrement dans un dossier numérote une seule fois. */
  baseName?: string
  size?: number
  lrcName?: string | null
  loudness?: LoudnessResult | null
}

export type BatchState = {
  status: 'running' | 'done' | 'cancelled'
  progress: number
  done: number
  failed: number
  total: number
  items: BatchItemState[]
}

export type Meta = { title: string; artist: string; album: string }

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

export type SourceInfo = { codec: string; bitrate: number; sampleRate: number }

export type PlaylistEntry = {
  id: string
  title: string
  url: string
  duration: number | null
  uploader: string
  thumbnail: string | null
}

export type TrackStatus = 'resolving' | 'downloading' | 'processing' | 'ready' | 'playlist' | 'error'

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
}

export type ExportState = {
  status: 'encoding' | 'done' | 'error'
  progress: number
  error: string | null
  filename?: string
  size?: number
}

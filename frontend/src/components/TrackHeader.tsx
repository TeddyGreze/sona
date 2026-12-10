import { safeHttpUrl } from '../lib/safeUrl'
import { formatDuration } from '../lib/time'
import type { Meta, SourceInfo } from '../types'
import { ExternalIcon, ListIcon } from './Icons'

type Props = {
  cover: string | null
  square: boolean
  meta: Meta
  fallback?: { title: string; uploader: string } | null
  editable: boolean
  onMeta: (meta: Meta) => void
  platform: string
  duration: number | null | undefined
  source: SourceInfo | undefined
  webpageUrl: string | undefined
  playlistUrl: string | null | undefined
  onOpenPlaylist: (url: string) => void
  children?: React.ReactNode
}

const PLATFORM_NAMES: Record<string, string> = {
  Youtube: 'YouTube',
  YoutubeTab: 'YouTube',
  Soundcloud: 'SoundCloud',
  Bandcamp: 'Bandcamp',
  TikTok: 'TikTok',
  Instagram: 'Instagram',
  Twitter: 'X',
  Vimeo: 'Vimeo',
  TwitchVod: 'Twitch',
  TwitchClips: 'Twitch',
  Generic: 'Lien direct',
}

const CODEC_NAMES: Record<string, string> = { opus: 'Opus', aac: 'AAC', mp3: 'MP3', vorbis: 'Vorbis', flac: 'FLAC' }

export function TrackHeader(p: Props) {
  const set = (key: keyof Meta) => (e: React.ChangeEvent<HTMLInputElement>) => p.onMeta({ ...p.meta, [key]: e.target.value })
  const platform = PLATFORM_NAMES[p.platform] ?? p.platform
  const kbps = p.source?.bitrate ? Math.round(p.source.bitrate / 1000) : 0

  return (
    <header className="track-header">
      <div className={`cover${p.square ? ' is-square' : ''}`}>
        {p.cover ? <img src={p.cover} alt="" draggable={false} /> : <div className="cover-placeholder" />}
      </div>
      <div className="track-meta">
        {p.editable ? (
          <>
            <input className="meta-title" aria-label="Titre" value={p.meta.title} onChange={set('title')} placeholder="Titre" />
            <input className="meta-artist" aria-label="Artiste" value={p.meta.artist} onChange={set('artist')} placeholder="Artiste" />
            <input className="meta-album" aria-label="Album" value={p.meta.album} onChange={set('album')} placeholder="Album (facultatif)" />
          </>
        ) : (
          <>
            <p className="meta-title is-static">{p.meta.title || p.fallback?.title || <span className="skeleton-text" />}</p>
            <p className="meta-artist is-static">
              {p.meta.artist || p.fallback?.uploader || <span className="skeleton-text is-short" />}
            </p>
          </>
        )}
        <p className="track-facts">
          {platform ? <span>{platform}</span> : null}
          {p.duration ? <span>{formatDuration(p.duration)}</span> : null}
          {p.source ? (
            <span>
              {CODEC_NAMES[p.source.codec] ?? p.source.codec.toUpperCase()}
              {kbps ? ` ${kbps} kb/s` : ''}
            </span>
          ) : null}
          {safeHttpUrl(p.webpageUrl) ? (
            <a href={safeHttpUrl(p.webpageUrl)!} target="_blank" rel="noreferrer noopener">
              Source <ExternalIcon width={12} height={12} />
            </a>
          ) : null}
          {p.playlistUrl ? (
            <button type="button" className="link-button" onClick={() => p.onOpenPlaylist(p.playlistUrl!)}>
              <ListIcon width={13} height={13} /> Voir la playlist
            </button>
          ) : null}
        </p>
      </div>
      {p.children ? <div className="track-extra">{p.children}</div> : null}
    </header>
  )
}

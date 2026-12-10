import { useEffect, useRef, useState, type FormEvent } from 'react'
import { LinkIcon } from './Icons'

type Props = {
  compact: boolean
  busy: boolean
  error: string | null
  current?: string
  onSubmit: (url: string) => void
}

const looksLikeUrl = (text: string) => /^(https?:\/\/)?[\w-]+(\.[\w-]+)+(\/\S*)?$/i.test(text.trim())
const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform)

export function UrlBar({ compact, busy, error, current, onSubmit }: Props) {
  const [value, setValue] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)
  const canPasteButton = typeof navigator !== 'undefined' && !!navigator.clipboard?.readText

  const submit = (url: string) => {
    const clean = url.trim()
    if (!clean || busy) return
    setValue(clean)
    onSubmit(clean)
  }

  // Le champ reflète toujours le lien ouvert (y compris une piste choisie dans une playlist).
  useEffect(() => {
    if (current) setValue(current)
  }, [current])

  // Coller n'importe où dans la page lance l'analyse : pas besoin de viser le champ.
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const target = e.target as HTMLElement | null
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) return
      const text = e.clipboardData?.getData('text') ?? ''
      if (!looksLikeUrl(text)) return
      e.preventDefault()
      submit(text)
    }
    const onDrop = (e: DragEvent) => {
      const text = e.dataTransfer?.getData('text/uri-list') || e.dataTransfer?.getData('text') || ''
      if (!looksLikeUrl(text.split('\n')[0])) return
      e.preventDefault()
      submit(text.split('\n')[0])
    }
    const onDragOver = (e: DragEvent) => e.preventDefault()
    window.addEventListener('paste', onPaste)
    window.addEventListener('drop', onDrop)
    window.addEventListener('dragover', onDragOver)
    return () => {
      window.removeEventListener('paste', onPaste)
      window.removeEventListener('drop', onDrop)
      window.removeEventListener('dragover', onDragOver)
    }
  })

  // Ctrl/⌘ K ou « / » ramène au champ, comme Spotlight.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const field = (e.target as HTMLElement | null)?.closest?.('input, textarea, [contenteditable="true"]')
      if (((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') || (e.key === '/' && !field)) {
        e.preventDefault()
        inputRef.current?.focus()
        inputRef.current?.select()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const pasteFromClipboard = async () => {
    try {
      const text = await navigator.clipboard.readText()
      if (text.trim()) submit(text)
      else inputRef.current?.focus()
    } catch {
      inputRef.current?.focus()
    }
  }

  const onFormSubmit = (e: FormEvent) => {
    e.preventDefault()
    submit(value)
  }

  return (
    <div className={`urlbar-wrap${compact ? ' is-compact' : ''}`}>
      <form className={`urlbar${busy ? ' is-busy' : ''}${error ? ' has-error' : ''}`} onSubmit={onFormSubmit} role="search">
        <LinkIcon className="urlbar-icon" width={compact ? 18 : 22} height={compact ? 18 : 22} />
        <label htmlFor="url" className="sr-only">
          Lien à analyser
        </label>
        <input
          id="url"
          ref={inputRef}
          type="url"
          inputMode="url"
          autoComplete="off"
          spellCheck={false}
          autoFocus
          placeholder="Collez un lien YouTube, SoundCloud, Bandcamp…"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          aria-invalid={!!error}
          aria-describedby={error ? 'url-error' : 'url-hint'}
        />
        {value.trim() && value.trim() !== current ? (
          <button type="submit" className="urlbar-action is-primary" disabled={busy}>
            {busy ? <span className="spinner" aria-hidden /> : null}
            {busy ? 'Analyse…' : 'Analyser'}
          </button>
        ) : canPasteButton && !value.trim() ? (
          <button type="button" className="urlbar-action" onClick={pasteFromClipboard}>
            Coller
          </button>
        ) : null}
      </form>
      {error ? (
        <p id="url-error" className="urlbar-error" role="alert">
          {error}
        </p>
      ) : !compact ? (
        <p id="url-hint" className="urlbar-hint">
          Fonctionne aussi avec TikTok, Instagram, X, Vimeo, Twitch et la plupart des sites. Collez n’importe où avec{' '}
          <kbd>{isMac ? '⌘' : 'Ctrl'}</kbd> <kbd>V</kbd>.
        </p>
      ) : null}
    </div>
  )
}

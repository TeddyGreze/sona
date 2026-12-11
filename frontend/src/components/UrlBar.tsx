import { useEffect, useRef, useState, type ClipboardEvent as ReactClipboardEvent, type FormEvent } from 'react'
import { extractUrls } from '../lib/urls'
import { isDesktop, pasteText } from '../lib/desktop'
import { LinkIcon } from './Icons'

type Props = {
  compact: boolean
  error: string | null
  /** Retour discret (doublons ignorés…). */
  notice: string | null
  /** Recherche texte en cours : indicateur discret dans la barre. */
  searching?: boolean
  /** Échap dans le champ : fermer les résultats. */
  onEscape?: () => void
  /** Masque le texte d'aide (résultats de recherche affichés). */
  quiet?: boolean
  /** Renvoie vrai si le texte a été pris en compte (le champ est alors vidé). */
  onSubmit: (text: string) => boolean
}
const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform)

export function UrlBar({ compact, error, notice, searching = false, onEscape, quiet = false, onSubmit }: Props) {
  const [value, setValue] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)
  // WKWebView et WebKitGTK ne permettent pas toujours de lire le presse-papiers : l'enveloppe s'en charge.
  const canPasteButton = isDesktop() || (typeof navigator !== 'undefined' && !!navigator.clipboard?.readText)

  const submit = (text: string) => {
    const clean = text.trim()
    if (!clean) return
    if (onSubmit(clean)) setValue('')
    else setValue(clean)
  }

  // Un collage de plusieurs liens dans le champ part directement (le champ, d'une seule ligne, les fusionnerait).
  const onInputPaste = (e: ReactClipboardEvent<HTMLInputElement>) => {
    const text = e.clipboardData.getData('text')
    if (extractUrls(text).length > 1) {
      e.preventDefault()
      submit(text)
    }
  }

  // Coller n'importe où dans la page lance l'analyse : pas besoin de viser le champ.
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const target = e.target as HTMLElement | null
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) return
      const text = e.clipboardData?.getData('text') ?? ''
      if (!extractUrls(text).length) return
      e.preventDefault()
      submit(text)
    }
    const onDrop = (e: DragEvent) => {
      const text = e.dataTransfer?.getData('text/uri-list') || e.dataTransfer?.getData('text') || ''
      if (!extractUrls(text).length) return
      e.preventDefault()
      submit(text)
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
      const text = isDesktop() ? await pasteText() : await navigator.clipboard.readText()
      if (text.trim()) submit(text)
      else inputRef.current?.focus()
    } catch {
      inputRef.current?.focus()
    }
  }

  const onInputKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      const first = document.querySelector<HTMLButtonElement>('#search-results .sresult-main')
      if (first) {
        e.preventDefault()
        first.focus()
      }
    } else if (e.key === 'Escape') {
      onEscape?.()
    }
  }

  const onFormSubmit = (e: FormEvent) => {
    e.preventDefault()
    submit(value)
  }

  return (
    <div className={`urlbar-wrap${compact ? ' is-compact' : ''}`}>
      <form
        className={`urlbar${error ? ' has-error' : ''}`}
        onSubmit={onFormSubmit}
        role="search"
        noValidate
        aria-busy={searching}
      >
        {searching ? (
          <span className={`urlbar-icon spinner${compact ? '' : ' is-large'}`} aria-hidden />
        ) : (
          <LinkIcon className="urlbar-icon" width={compact ? 18 : 22} height={compact ? 18 : 22} />
        )}
        <label htmlFor="url" className="sr-only">
          Lien à analyser ou recherche
        </label>
        <input
          id="url"
          ref={inputRef}
          type="text"
          inputMode="url"
          autoComplete="off"
          spellCheck={false}
          autoFocus
          placeholder={compact ? 'Ajouter un lien ou chercher un titre…' : 'Collez un lien ou cherchez un titre…'}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onPaste={onInputPaste}
          onKeyDown={onInputKeyDown}
          aria-invalid={!!error}
          aria-describedby={error ? 'url-error' : 'url-hint'}
        />
        {value.trim() ? (
          <button type="submit" className="urlbar-action is-primary" disabled={searching}>
            {searching ? 'Recherche…' : extractUrls(value).length ? (compact ? 'Ajouter' : 'Analyser') : 'Rechercher'}
          </button>
        ) : canPasteButton ? (
          <button type="button" className="urlbar-action" onClick={pasteFromClipboard}>
            Coller
          </button>
        ) : null}
      </form>
      {error ? (
        <p id="url-error" className="urlbar-error" role="alert">
          {error}
        </p>
      ) : notice ? (
        <p className="urlbar-notice" role="status">
          {notice}
        </p>
      ) : !compact && !quiet ? (
        <p id="url-hint" className="urlbar-hint">
          Un lien, plusieurs liens ou un titre à chercher. Collez n’importe où avec{' '}
          <kbd>{isMac ? '⌘' : 'Ctrl'}</kbd> <kbd>V</kbd>.
        </p>
      ) : null}
    </div>
  )
}

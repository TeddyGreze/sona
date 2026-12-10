import { useEffect, useState, type KeyboardEvent } from 'react'
import { formatTime, parseTime } from '../lib/time'

type Props = {
  id: string
  label: string
  value: number
  onCommit: (seconds: number) => boolean
}

/** Saisie précise d'un timecode ; ↑/↓ ajustent de 0,1 s (Maj : 1 s, Alt : 0,01 s). */
export function TimeField({ id, label, value, onCommit }: Props) {
  const [text, setText] = useState(formatTime(value))
  const [invalid, setInvalid] = useState(false)
  const [editing, setEditing] = useState(false)

  useEffect(() => {
    if (!editing) setText(formatTime(value))
  }, [value, editing])

  const commit = () => {
    const parsed = parseTime(text)
    const ok = parsed !== null && onCommit(parsed)
    setInvalid(!ok)
    if (!ok) {
      setText(formatTime(value))
      window.setTimeout(() => setInvalid(false), 600)
    }
  }

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      e.currentTarget.blur()
    } else if (e.key === 'Escape') {
      setText(formatTime(value))
      e.currentTarget.blur()
    } else if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
      e.preventDefault()
      const step = (e.shiftKey ? 1 : e.altKey ? 0.01 : 0.1) * (e.key === 'ArrowUp' ? 1 : -1)
      const next = Math.max(0, Math.round((value + step) * 100) / 100)
      if (onCommit(next)) setText(formatTime(next))
    }
  }

  return (
    <label className="timefield" htmlFor={id}>
      <span className="timefield-label">{label}</span>
      <input
        id={id}
        className={`timefield-input${invalid ? ' is-invalid' : ''}`}
        value={text}
        inputMode="decimal"
        spellCheck={false}
        autoComplete="off"
        onFocus={(e) => {
          setEditing(true)
          e.currentTarget.select()
        }}
        onBlur={() => {
          setEditing(false)
          commit()
        }}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={onKeyDown}
      />
    </label>
  )
}

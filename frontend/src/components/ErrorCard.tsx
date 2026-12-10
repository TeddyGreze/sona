import { AlertIcon } from './Icons'

type Props = { message: string; onRetry: () => void; onRemove?: () => void }

export function ErrorCard({ message, onRetry, onRemove }: Props) {
  return (
    <div className="error-card" role="alert">
      <span className="error-icon">
        <AlertIcon width={20} height={20} />
      </span>
      <div>
        <p className="error-message">{message}</p>
        <p className="error-hint">Vérifiez le lien, ou collez-en un autre ci-dessus.</p>
      </div>
      <div className="error-actions">
        {onRemove ? (
          <button type="button" className="button is-quiet" onClick={onRemove}>
            Retirer
          </button>
        ) : null}
        <button type="button" className="button is-secondary" onClick={onRetry}>
          Réessayer
        </button>
      </div>
    </div>
  )
}

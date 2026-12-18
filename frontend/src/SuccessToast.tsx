
import { useEffect } from 'react'

interface SuccessToastProps {
  title?: string
  duration?: number
  message: string
  onClose: () => void
}

function SuccessToast({
  title = 'Expense saved successfully!',
  duration = 3500,
  message,
  onClose,
}: SuccessToastProps) {

  useEffect(() => {
    const timer = window.setTimeout(() => {
      onClose()
    }, duration)

    return () => window.clearTimeout(timer)
  }, [duration, onClose])

  return (
    <div className="success-toast">

      <div className="toast-icon">
        ✓
      </div>

      <div className="toast-content" role="status">
        <strong>{title}</strong>
        <p>{message}</p>
      </div>

      <button
        className="toast-close"
        onClick={onClose}
        aria-label="Close notification"
      >
        ×
      </button>

    </div>
  )
}

export default SuccessToast

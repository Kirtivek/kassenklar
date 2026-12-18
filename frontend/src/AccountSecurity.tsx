import { useEffect, useId, useRef, useState } from 'react'

const titles = {
  email: 'Change password',
  otp: 'Verify your email',
  password: 'Create new password',
  confirmation: 'Password changed successfully',
}

type Screen = keyof typeof titles

function PasswordPreview({ label }: { label: string }) {
  const [visible, setVisible] = useState(false)
  const id = useId()
  return (
    <div>
      <label htmlFor={id}>{label}</label>
      <div className="password-preview">
        <input
          id={id} disabled type={visible ? 'text' : 'password'} autoComplete="off"
          placeholder={visible ? 'Preview only' : '••••••••'}
        />
        <button type="button" aria-controls={id} aria-label={`${visible ? 'Hide' : 'Show'} ${label.toLowerCase()}`}
          onClick={() => setVisible(!visible)}>
          {visible ? 'Hide' : 'Show'}
        </button>
      </div>
    </div>
  )
}

// Visual example only. No verification code or account is associated with this timer.
function ExampleCountdown() {
  const [remaining, setRemaining] = useState(300)
  useEffect(() => {
    const end = Date.now() + 300_000
    const timer = window.setInterval(() => {
      const seconds = Math.max(0, Math.ceil((end - Date.now()) / 1000))
      setRemaining(seconds)
      if (!seconds) window.clearInterval(timer)
    }, 1000)
    return () => window.clearInterval(timer)
  }, [])

  const minutes = String(Math.floor(remaining / 60)).padStart(2, '0')
  const seconds = String(remaining % 60).padStart(2, '0')
  return <span role="timer">Expires in {minutes}:{seconds}</span>
}

function PreviewFields({ screen }: { screen: Screen }) {
  switch (screen) {
    case 'email':
      return (
        <>
          <label>
            Email address
            <input disabled type="email" autoComplete="off" placeholder="Verified account email" />
          </label>
          <button type="button" className="reset-primary" disabled>Send OTP</button>
        </>
      )
    case 'otp':
      return (
        <>
          <label>
            Six-digit OTP
            <input disabled inputMode="numeric" maxLength={6} placeholder="– – – – – –" />
          </label>
          <button type="button" className="reset-primary" disabled>Verify OTP</button>
          <div className="otp-options">
            <button type="button" className="reset-link" disabled>Resend OTP</button>
            <ExampleCountdown />
          </div>
        </>
      )
    case 'password':
      return (
        <>
          <PasswordPreview label="New password" />
          <PasswordPreview label="Confirm password" />
          <button type="button" className="reset-primary" disabled>Change password</button>
        </>
      )
    case 'confirmation':
      return null
  }
}

export default function AccountSecurity() {
  const dialog = useRef<HTMLDialogElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const [screen, setScreen] = useState<Screen>('email')
  const confirmation = screen === 'confirmation'

  useEffect(() => {
    if (dialog.current?.open) heading.current?.focus()
  }, [screen])

  return (
    <section className="account-security" aria-labelledby="security-heading">
      <h3 id="security-heading">Account security</h3>
      <button type="button" className="reset-link" aria-haspopup="dialog"
        onClick={() => dialog.current?.showModal()}>
        Change password
      </button>

      <dialog ref={dialog} className="reset-dialog" aria-labelledby="reset-heading"
        aria-describedby="reset-note" onClose={() => setScreen('email')}>
        <button type="button" className="reset-close" aria-label="Close password preview"
          onClick={() => dialog.current?.close()}>×</button>
        <span className="settings-status">Design preview</span>
        {confirmation && <span className="reset-success" aria-hidden="true">✓</span>}
        <h2 id="reset-heading" ref={heading} tabIndex={-1}>{titles[screen]}</h2>
        <p id="reset-note">
          {confirmation
            ? 'Sample confirmation only. Your password has not changed.'
            : 'Preview only. No emails are sent or passwords changed.'}
        </p>
        <PreviewFields screen={screen} />
        {confirmation ? (
          <button type="button" className="reset-primary" onClick={() => dialog.current?.close()}>Done</button>
        ) : (
          <button type="button" className="reset-next"
            onClick={() => setScreen(screen === 'email' ? 'otp' : screen === 'otp' ? 'password' : 'confirmation')}>
            Preview next screen →
          </button>
        )}
      </dialog>
    </section>
  )
}

import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { createPortal } from 'react-dom'
import SuccessToast from './SuccessToast'
import Icon from './Icon'
import ProfileAvatar from './ProfileAvatar'
import AccountSecurity from './AccountSecurity'
import { genders, localToday, type Profile, type SettingsState } from './useSettings'
import { maxPhotoMB, photoTypes, preparePhoto } from './profilePhoto'

interface ProfileEditorProps {
  settings: SettingsState
  title: string
  onClose: (saved: boolean) => void
}

function ProfileEditor({ settings, title, onClose }: ProfileEditorProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [edits, setEdits] = useState<Partial<Profile>>({})
  const [savingError, setSavingError] = useState('')
  const [photoError, setPhotoError] = useState('')
  const [processing, setProcessing] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  const draft = { ...settings.profile, ...edits }

  useEffect(() => {
    const modal = dialog.current
    if (modal && !modal.open) modal.showModal()
  }, [])

  function edit(changes: Partial<Profile>) {
    setSavingError('')
    setEdits(previous => ({ ...previous, ...changes }))
  }

  async function upload(file: File) {
    setProcessing(true)
    setPhotoError('')
    try {
      edit({ photo: await preparePhoto(file) })
    } catch (error) {
      setPhotoError(error instanceof Error && !(error instanceof DOMException)
        ? error.message
        : 'Could not read this photo. Try a different image.')
    } finally {
      setProcessing(false)
    }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (processing) return
    const error = settings.saveProfile(draft)
    if (error) {
      setSavingError(error)
      return
    }
    dialog.current?.close('saved')
  }

  return (
    <dialog
      ref={dialog}
      className="profile-dialog"
      aria-labelledby="profile-editor-heading"
      onClose={event => onClose(event.currentTarget.returnValue === 'saved')}
    >
      <form className="profile-form" onSubmit={save}>
        <h2 id="profile-editor-heading">{title}</h2>
        <div className="settings-avatar-row">
          <ProfileAvatar profile={draft} large />
          <div>
            <h3>Profile photo</h3>
            <p>JPEG, PNG or WebP up to {maxPhotoMB} MB.</p>
          </div>
          <div className="photo-actions">
            <input
              hidden ref={fileInput} type="file" accept={photoTypes.join(',')}
              aria-label="Profile photo"
              onChange={event => {
                const file = event.target.files?.[0]
                event.target.value = ''
                if (file) void upload(file)
              }}
            />
            <button type="button" disabled={processing} onClick={() => fileInput.current?.click()}>
              <Icon name="upload" size={16} />
              {processing ? 'Preparing…' : draft.photo ? 'Replace photo' : 'Upload photo'}
            </button>
            {draft.photo && (
              <button type="button" disabled={processing} onClick={() => {
                edit({ photo: '' })
                setPhotoError('')
              }}>Remove photo</button>
            )}
          </div>
        </div>
        {photoError && <p className="profile-error" role="alert">{photoError} Photo unchanged.</p>}

        <div className="settings-fields">
          <label>
            First name
            <span>
              <Icon name="profile" size={17} />
              <input required autoComplete="given-name" maxLength={80} placeholder="First name"
                value={draft.firstName} onChange={event => edit({ firstName: event.target.value })} />
            </span>
          </label>
          <label>
            Last name
            <span>
              <Icon name="profile" size={17} />
              <input required autoComplete="family-name" maxLength={80} placeholder="Last name"
                value={draft.lastName} onChange={event => edit({ lastName: event.target.value })} />
            </span>
          </label>
          <label className="profile-email">
            Email address
            <span>
              <Icon name="mail" size={17} />
              <input type="email" required autoComplete="email" maxLength={254} placeholder="Your email address"
                value={draft.email} onChange={event => edit({ email: event.target.value })} />
            </span>
          </label>
          <label>
            Date of birth (optional)
            <span>
              <input type="date" autoComplete="bday" max={localToday()}
                value={draft.dateOfBirth} onChange={event => edit({ dateOfBirth: event.target.value })} />
            </span>
          </label>
          <label>
            Gender (optional)
            <span>
              <select value={draft.gender} onChange={event => {
                const gender = genders.find(option => option === event.target.value)
                edit({ gender: gender ?? '' })
              }}>
                <option value="">Select gender</option>
                {genders.map(option => <option key={option}>{option}</option>)}
              </select>
            </span>
          </label>
        </div>
        <p className="profile-disclosure">
          Saved only in this browser. Your email is unverified and cannot be used for account recovery.
        </p>
        {savingError && <p className="profile-error" role="alert">{savingError}</p>}
        <div className="profile-save">
          <button type="button" onClick={() => dialog.current?.close()}>Cancel</button>
          <button type="submit" className="add-button" disabled={processing}>Save changes</button>
        </div>
      </form>
    </dialog>
  )
}

export default function ProfileSettings({ settings }: { settings: SettingsState }) {
  const [editing, setEditing] = useState(false)
  const [saved, setSaved] = useState(false)
  const dismissToast = useCallback(() => setSaved(false), [])
  const { firstName, lastName } = settings.profile
  const fullName = `${firstName} ${lastName}`.trim()
  const action = fullName ? 'Edit profile' : 'Complete profile'

  return (
    <>
      <div className="settings-avatar-row profile-summary">
        <ProfileAvatar profile={settings.profile} large />
        <div>
          <h2 id="settings-heading">{fullName || 'Personal workspace'}</h2>
          {fullName && <p>Personal workspace</p>}
        </div>
        <button type="button" aria-haspopup="dialog" onClick={() => {
          dismissToast()
          setEditing(true)
        }}>
          <Icon name="pencil" size={16} /> {action}
        </button>
      </div>
      <AccountSecurity />

      {editing && (
        <ProfileEditor settings={settings} title={action} onClose={success => {
          setEditing(false)
          setSaved(success)
        }} />
      )}
      {saved && createPortal(
        <SuccessToast
          title="Profile saved"
          message="Your personal workspace is up to date."
          duration={3000}
          onClose={dismissToast}
        />,
        document.body
      )}
    </>
  )
}

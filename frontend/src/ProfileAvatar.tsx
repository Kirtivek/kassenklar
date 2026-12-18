import { useState } from 'react'
import Icon from './Icon'
import type { Profile } from './useSettings'

export default function ProfileAvatar({ profile, large = false }: { profile: Profile; large?: boolean }) {
  const [failedPhoto, setFailedPhoto] = useState('')
  const initials = [profile.firstName, profile.lastName]
    .map(name => Array.from(name.trim())[0])
    .join('').toUpperCase()

  return (
    <span className={large ? 'settings-avatar' : 'profile-avatar'} aria-hidden="true">
      {profile.photo && profile.photo !== failedPhoto
        ? <img src={profile.photo} alt="" onError={() => setFailedPhoto(profile.photo)} />
        : initials || <Icon name="profile" size={large ? 30 : 18} />}
    </span>
  )
}

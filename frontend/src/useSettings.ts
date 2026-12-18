import { useState } from 'react'

export const genders = ['Female', 'Male', 'Non-binary', 'Other', 'Prefer not to say'] as const

export interface Profile {
  firstName: string
  lastName: string
  email: string
  dateOfBirth: string
  gender: typeof genders[number] | ''
  photo: string
}

const profileKey = 'kassenklar.profile.v1'
const emptyProfile: Profile = {
  firstName: '', lastName: '', email: '', dateOfBirth: '', gender: '', photo: '',
}

export function localToday() {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}

export function validateProfile(profile: Profile): string | undefined {
  if (!profile.firstName.trim() || !profile.lastName.trim()) {
    return 'Enter your first and last names.'
  }
  if (!/^[^\s@.]+(?:\.[^\s@.]+)*@[^\s@.]+(?:\.[^\s@.]+)+$/.test(profile.email.trim())) {
    return 'Enter a valid email address.'
  }
  if (profile.dateOfBirth) {
    const date = new Date(profile.dateOfBirth)
    if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== profile.dateOfBirth) {
      return 'Enter a valid date of birth.'
    }
    if (profile.dateOfBirth > localToday()) return 'Date of birth cannot be in the future.'
  }
}

function loadProfile(): Profile {
  try {
    const raw = window.localStorage.getItem(profileKey)
    if (!raw) return emptyProfile
    const stored = JSON.parse(raw)
    const { firstName, lastName, email, dateOfBirth, gender, photo } = stored
    if (![firstName, lastName, email, dateOfBirth, gender].every(value => typeof value === 'string')) {
      return emptyProfile
    }
    return {
      firstName, lastName, email, dateOfBirth,
      gender: genders.includes(gender) ? gender : '',
      photo: typeof photo === 'string' && /^data:image\/jpeg;base64,[A-Za-z0-9+/]+=*$/.test(photo)
        ? photo : '',
    }
  } catch {
    // Storage may be disabled or contain an unreadable record.
    return emptyProfile
  }
}

export function useSettings() {
  const [profile, setProfile] = useState(loadProfile)

  function saveProfile(draft: Profile): string | undefined {
    const error = validateProfile(draft)
    if (error) return error

    const next: Profile = {
      firstName: draft.firstName.trim(),
      lastName: draft.lastName.trim(),
      email: draft.email.trim(),
      dateOfBirth: draft.dateOfBirth,
      gender: draft.gender,
      photo: draft.photo,
    }
    try {
      window.localStorage.setItem(profileKey, JSON.stringify(next))
    } catch {
      return 'Could not save your profile. Check browser storage permissions and available space.'
    }
    setProfile(next)
  }

  return { profile, saveProfile }
}

export type SettingsState = ReturnType<typeof useSettings>

import { version } from '../package.json'
import Icon from './Icon'
import ProfileSettings from './ProfileSettings'
import type { SettingsState } from './useSettings'
import './Settings.css'

const sections = [
  { id: 'profile', title: 'Profile & Account' },
  { id: 'regional', title: 'Regional Preferences', description: 'How KassenKlar displays dates, amounts and language.' },
  { id: 'expenses', title: 'Expense Preferences', description: 'Starting values for new expenses, transactions and reports.' },
  { id: 'appearance', title: 'Appearance', description: 'Color themes for your workspace.' },
  { id: 'notifications', title: 'Notifications', description: 'Updates about your expenses and spending habits.' },
  { id: 'privacy', title: 'Privacy & Data', description: 'Tools for managing your personal expense records.' },
  { id: 'about', title: 'About KassenKlar', description: 'Application information and technology.' },
] as const

const preferences = {
  regional: [
    ['Country or region', 'Select a country or region'],
    ['Preferred currency', 'Select a currency'],
    ['Language', 'Select a language'],
    ['Date format', 'Select a date format'],
    ['Number formatting', 'Select a number format'],
  ],
  expenses: [
    ['Default expense category', 'Select a category'],
    ['Default transaction sorting', 'Select a sort order'],
    ['Default analytics period', 'Select month or year'],
  ],
}

const actions = {
  notifications: [
    ['Expense confirmation', 'Show a confirmation after saving an expense.'],
    ['Monthly spending summary', 'Receive a recap of spending by category each month.'],
    ['Budget alerts', 'Get a reminder when spending approaches a future budget limit.'],
  ],
  privacy: [
    ['Export transactions as CSV', 'Download your transaction history for a spreadsheet.', 'Export CSV'],
    ['Backup data', 'Save a copy of your expense records.', 'Create backup'],
    ['Data management', 'Review and manage the records stored in your workspace.', 'Manage data'],
  ],
} as const

function SectionContent({ id }: { id: Exclude<typeof sections[number]['id'], 'profile'> }) {
  switch (id) {
    case 'regional':
    case 'expenses':
      return (
        <div className="settings-options">
          {preferences[id].map(([label, placeholder]) => (
            <label key={label}>
              {label}
              <select disabled><option>{placeholder}</option></select>
            </label>
          ))}
        </div>
      )
    case 'appearance':
      return (
        <div className="settings-themes">
          {['Light mode', 'Dark mode', 'System theme'].map((theme) => (
            <button disabled type="button" key={theme}>
              <span className="settings-theme-sample" aria-hidden="true" />
              {theme}
            </button>
          ))}
        </div>
      )
    case 'notifications':
    case 'privacy':
      return (
        <div className="settings-options">
          {actions[id].map(([title, detail, action]) => (
            <div className="settings-row" key={title}>
              <div><h3>{title}</h3><p>{detail}</p></div>
              {action ? (
                <button disabled type="button">{action}</button>
              ) : (
                <input type="checkbox" role="switch" disabled aria-label={title} />
              )}
            </div>
          ))}
        </div>
      )
    case 'about':
      return (
        <>
          <div className="settings-avatar-row">
            <span className="brand-icon">K</span>
            <div>
              <h3>KassenKlar</h3>
              <p>A personal expense tracker for recording purchases and understanding spending habits.</p>
            </div>
          </div>
          <dl className="settings-options">
            <div className="settings-row"><dt>Frontend version</dt><dd>{version}</dd></div>
            <div className="settings-row"><dt>Technology stack</dt><dd>React, TypeScript, Vite, Axios and Recharts</dd></div>
            <div className="settings-row"><dt>Backend and storage</dt><dd>FastAPI, SQLAlchemy and SQLite</dd></div>
          </dl>
        </>
      )
  }
}

export default function Settings({ section, settings }: { section?: string; settings: SettingsState }) {
  const current = sections.find(({ id }) => id === section) ?? sections[0]
  const preview = current.id !== 'about' && current.id !== 'profile'

  return (
    <main className="main-content settings-page">
      <header className="topbar">
        <div>
          <p className="eyebrow">YOUR WORKSPACE</p>
          <h1>Settings</h1>
          <p className="subtitle">Explore your profile, preferences and data options.</p>
        </div>
      </header>
      <div className="settings-layout">
        <nav className="panel settings-menu" aria-label="Settings sections">
          {sections.map(({ id, title }) => (
            <a
              key={id}
              href={id === 'profile' ? '#settings' : `#settings/${id}`}
              aria-current={current.id === id ? 'location' : undefined}
            >
              <span className={`settings-icon settings-${id}`}><Icon name={id} size={18} /></span>
              {title}
              <Icon name="next" size={15} />
            </a>
          ))}
        </nav>

        <section className="panel settings-content" aria-labelledby="settings-heading">
          {current.id === 'profile' ? (
            <ProfileSettings settings={settings} />
          ) : (
            <>
              <header>
                <div aria-live="polite">
                  <h2 id="settings-heading">{current.title}</h2>
                  <p>{current.description}</p>
                </div>
                {preview && <span className="settings-status"><Icon name="clock" size={15} /> Planned</span>}
              </header>
              <SectionContent id={current.id} />
            </>
          )}
          {preview && (
            <p className="settings-notice">
              <Icon name="about" size={17} />
              Preview only. These controls are disabled and no changes will be saved.
            </p>
          )}
        </section>
      </div>
    </main>
  )
}

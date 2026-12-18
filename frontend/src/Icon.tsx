const paths = {
  pencil: 'M4 16 16.5 3.5a2.83 2.83 0 0 1 4 4L8 20l-5 1z M14.5 5.5l4 4',
  dashboard: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  transactions: 'M3 7h17l-4-4 M21 17H4l4 4',
  analytics: 'M4 20V10m8 10V4m8 16v-6',
  categories: 'M3 4h9l9 9-8 8-10-10z M8 8h.1',
  settings: 'M10 2h4l.7 2.8 1.8 1 2.8-.7 2 3.5-2 2v2.8l2 2-2 3.5-2.8-.7-1.8 1L14 22h-4l-.7-2.8-1.8-1-2.8.7-2-3.5 2-2v-2.8l-2-2 2-3.5 2.8.7 1.8-1z M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0',
  profile: 'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21v-1a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v1',
  regional: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M2 12h20 M12 2c-5.5 5-5.5 15 0 20 5.5-5 5.5-15 0-20',
  expenses: 'M19 8V4H6a3 3 0 0 0 0 6h15v10H6a3 3 0 0 1-3-3V7 M21 13h-4a2 2 0 0 0 0 4h4',
  appearance: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 2v20 M16 6v12 M19 9v6',
  notifications: 'M4 17h16l-2-4V9a6 6 0 1 0-12 0v4z M10 20a2.3 2.3 0 0 0 4 0 M12 2v1',
  privacy: 'M12 2 4 5v6c0 5 4 9 8 11 4-2 8-6 8-11V5z M8.5 12l2.5 2.5 5-5',
  about: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 11v5 M12 7.5v.1',
  next: 'M9 6l6 6-6 6',
  mail: 'M3 5h18v14H3z M3 6l9 7 9-7',
  upload: 'M12 16V3m-5 5 5-5 5 5 M4 15v5h16v-5',
  clock: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l4 2',
}

export default function Icon({ name, size = 20 }: { name: keyof typeof paths; size?: number }) {
  return (
    <svg
      aria-hidden="true" width={size} height={size} viewBox="0 0 24 24"
      fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round"
    >
      <path d={paths[name]} />
    </svg>
  )
}

# KassenKlar frontend

The React and TypeScript client provides expense entry, transaction search, monthly and yearly analytics, category details and a local profile. See the [project overview and backend setup](../README.md#run-locally) before starting Vite.

## Development

From this directory with Node.js 24 and npm installed, run the following commands.

```sh
npm ci
npm run dev -- --host 127.0.0.1
```

Open [the dashboard](http://127.0.0.1:5173/#dashboard). The [Axios client](src/api/client.ts) uses `/api` by default. The [Vite proxy](vite.config.ts) forwards development requests to FastAPI on port 8000. Only use `VITE_API_BASE_URL` for a public backend URL. Never supply secrets through Vite configuration.

- [App.tsx](src/App.tsx) handles hash navigation and shares expense data between views.
- [Settings.tsx](src/Settings.tsx) separates active profile and About views from planned preferences.
- [useSettings.ts](src/useSettings.ts) persists the local profile. [profilePhoto.ts](src/profilePhoto.ts) validates and resizes avatars before storage.
- [AccountSecurity.tsx](src/AccountSecurity.tsx) previews password recovery. It cannot change credentials.

The browser profile is independent of backend registration. Use fictional names and expenses when capturing portfolio images.

## Checks

```sh
npm run lint
npm run build
```

Oxlint checks the source. The build runs TypeScript project checks and writes a Vite bundle to `dist/`. The frontend has no automated browser test suite yet.

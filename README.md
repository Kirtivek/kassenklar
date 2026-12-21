# KassenKlar

A full-stack personal expense tracker built with **React, TypeScript, FastAPI and SQLite**. Record a purchase, find it in transaction history and see how it changes spending by category, month and year.

[Features](#features) · [Architecture](#architecture) · [Run locally](#run-locally) · [Testing](#testing) · [Registration API](docs/registration.md) · [Login and sessions](docs/authentication.md) · [Roadmap](#roadmap)

> **Development status** — The expense tracker currently uses a single shared ledger. The backend supports registration, login and session management. The frontend has no login flow yet. Expense and analytics endpoints still lack per-user authorization. Keep the application on loopback and use synthetic data.

## Features

| Area | Available today |
| --- | --- |
| Dashboard | Review total spending, transaction count, monthly spending, category distribution and the five most recent transactions. |
| Transactions | Add expenses, search descriptions, filter by category and sort by date or amount. |
| Analytics | Compare monthly and yearly totals, category shares, transaction counts and average spending per transaction. |
| Categories | Explore spending by category and open a category's transaction history. |
| Navigation | Use the horizontal menu and shareable hash routes. Browser back and forward work for main pages and Settings sections. |
| Profile | Edit personal details and upload, replace or remove an avatar. The navigation updates after saving. |

The six expense categories are **Food & Drinks**, **Education**, **Health**, **Home & Bills**, **Transport** and **Other**.

KassenKlar records the total paid for each new expense. Historical VAT fields remain available for existing records. New entries mark VAT as unknown. Currency display currently uses euros, and international formatting preferences are planned.

### Try a sample purchase

After [starting both services](#run-locally), add a fictional notebook purchase for 12.50 under **Education**. Search for the notebook in Transactions, open Education in Categories and check the current month's total in Analytics. This exercises the write path, transaction list and spending summaries without using personal financial data.

### What remains a preview

- **Settings** includes seven sections. Profile editing and About are available. Regional and expense preferences, themes, notifications, CSV export, backups and data management are planned.
- **Profile & Account** stores details and a resized JPEG avatar in browser local storage. The profile email is unverified and separate from the registration API. Clearing site data removes this profile.
- **Change password** is a design preview with disabled credential submission. Password recovery and the registration interface are future frontend work.

## Architecture

```mermaid
flowchart LR
    UI[React and TypeScript] -->|Axios /api| Proxy[Vite development proxy]
    Proxy -->|Expense and analytics requests| API[FastAPI routers]
    Swagger[Swagger UI] -->|Registration and sessions| API
    API --> Sessions[Session service]
    Sessions --> ORM
    API --> ORM[SQLAlchemy]
    API --> Registration[Registration service]
    Registration --> ORM
    Registration --> Mail[In-memory development inbox]
    ORM --> DB[(SQLite)]
    Alembic[Alembic] -->|Schema revisions| DB
    UI -->|Local profile only| Browser[Browser storage]
```

| Layer | Technologies | Source |
| --- | --- | --- |
| User interface | React 19, TypeScript, CSS, SVG icons, Recharts | [Frontend components](frontend/src/) |
| API integration | Axios, Vite | [API client](frontend/src/api/client.ts), [proxy](frontend/vite.config.ts) |
| HTTP API | Python 3.12, FastAPI, Pydantic, Uvicorn | [Application](app/main.py), [routers](app/routers/) |
| Account registration and login | Argon2id, HMAC-SHA-256, email-validator, memory and SMTP providers | [Services](app/services/) |
| Persistence | SQLite, SQLAlchemy, Alembic | [Models](app/models.py), [migration revisions](migrations/versions/) |
| Validation | pytest, HTTPX, Oxlint, TypeScript, Vite, GitHub Actions | [Tests](tests/), [CI workflow](.github/workflows/ci.yml) |

### Database design

An expense can reference a user through nullable `expenses.user_id`. Historical rows stay unassigned. The expense and analytics routers currently query the shared ledger. The presence of an ownership column alone does not provide access control.

Users have a one-to-one profile. The schema also defines photo metadata, sessions, email challenges and password reset tokens. Pending registrations hold temporary authorizations and the registration rate-event table tracks distinct registration and login limits. Account timestamps use UTC. Historical expense timestamps retain their existing representation.

| Alembic revision | Purpose |
| --- | --- |
| `0001` | Create the expense baseline or adopt a compatible legacy ledger. |
| `0002` | Introduce the account schema and nullable expense ownership. |
| `0003` | Introduce pending registrations and rate-limit storage. |
| `0004` | Retire pre-verification password hashes and require a verified registration authorization. Unfinished legacy registrations must restart. |

### Verification-first registration

1. Submit first name, last name and email address. The backend rejects passwords at this stage.
2. Verify a six-digit email code within five minutes. Each challenge allows five incorrect attempts. A replacement can be requested after 60 seconds.
3. Use the single-use authorization within ten minutes to create and confirm a password. The backend hashes it with Argon2id and activates the account without starting a session.

Only keyed digests of codes and registration tokens are stored. See the [API contract and macOS Swagger walkthrough](docs/registration.md) for request fields, response codes, rate limits and the private test inbox.

### Phase 4 login and sessions

Verified customers can use the [session API](docs/authentication.md#api-contract) to sign in, check their identity, confirm their password again and sign out on one or all devices. The server stores keyed session digests and sends an opaque session identifier in an HttpOnly cookie. Session changes require an approved origin and a CSRF proof. Sessions expire after 30 minutes of inactivity or 12 hours in total.

The [password policy](docs/authentication.md#password-policy) accepts 8–128 characters in development and 15–128 in production for new passwords. It rejects common and predictable choices. Existing credentials continue to work.

The isolated macOS demo supports [private request history](docs/authentication.md#private-development-history) and [separate cookie names for ports 8001 and 8002](docs/authentication.md#demo-cookie-isolation). See the [Phase 4 validation results](docs/authentication.md#phase-4-validation) for the automated and manual checks.

**Keep this build on loopback.** Login does not restrict access to the shared expense and analytics APIs. Frontend authentication and password recovery remain unimplemented.

## Run locally

Use Git, Python 3.12 with SQLite 3.38 or newer, Node.js 24 and npm. The commands below use a macOS or Linux shell.

### 1. Install the backend

`main` is the stable branch. These instructions use `develop`, which contains the latest published development milestones.

```sh
git clone --branch develop https://github.com/Kirtivek/kassenklar.git
cd kassenklar
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

For runtime dependencies alone, use `requirements.txt`. The development manifest includes the runtime packages and test tools.

### 2. Create an isolated development ledger and start FastAPI

Run in the same terminal from the project root. Each invocation creates a new, empty database in a private temporary directory. Reuse the same directory to keep the sample ledger across restarts.

```sh
export APP_ENV=development
export EMAIL_PROVIDER=memory
DEMO_DIR="$(mktemp -d)"
export DATABASE_URL="sqlite:///${DEMO_DIR:?}/development.db"
python -m alembic upgrade head
python -m alembic check
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Check [API health](http://127.0.0.1:8000/health) or explore [Swagger UI](http://127.0.0.1:8000/docs). Starting FastAPI does not migrate tables. Alembic refuses the original project ledger `kassenklar.db` and aliases to it. Avoid running historical database scripts against personal data.

For a reusable setup, see [.env.example](.env.example). Shell variables override the optional root `.env` file. Relative SQLite paths resolve from the project root. Use independent OTP, session and CSRF keys for authentication. The [standalone demo](docs/authentication.md) generates all three automatically and uses a fresh database and private inbox.

For the [Swagger authentication walkthrough](docs/authentication.md#isolated-swagger-walkthrough-on-macos), run `python registration_demo.py --port 8002` from the project root in a separate activated terminal. Open [the demo on 8002](http://127.0.0.1:8002/docs). The port 8000 setup above does not generate authentication keys.

### 3. Start the frontend

Open another terminal at the project root.

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Open [KassenKlar](http://127.0.0.1:5173/). Vite forwards `/api` requests to FastAPI on port 8000 and strips that prefix. An alternative API base can be supplied through `VITE_API_BASE_URL`. Values exposed by Vite are public, so keep credentials in backend configuration.

## Testing

From the repository root with the Python environment activated, run the backend suite and frontend checks.

```sh
python -m pip check
python -m pytest -q -W error
cd frontend
npm run lint
npm run build
```

- **Backend** tests use HTTPX in-process, synthetic data and isolated in-memory SQLite databases. The root pytest configuration blocks file-backed SQLite connections, generates temporary keys and selects the memory inbox. SMTP transport tests mock both network clients.
- **Migrations** are tested through real Alembic upgrades, rollback guards, schema comparisons and preservation of historical expense fields.
- **Frontend** checks run Oxlint, TypeScript project compilation and the Vite production build. Automated browser tests remain planned.
- **Continuous integration** is configured for pushes and pull requests targeting `main` or `develop`, with manual runs available. The [workflow](.github/workflows/ci.yml) needs no database file, email credentials or production secrets.

### Privacy when contributing

Keep personal ledgers, exports, photos and screenshots outside the published source. Only include reviewed screenshots created with synthetic data in `docs/images/`. Never share credentials, OTPs, registration tokens or Swagger request histories.

Review the index locally **before committing**. Ignore rules cannot remove previously staged files. The first command below should return no paths. The CI check runs after changes reach GitHub, so it cannot prevent initial disclosure.

```sh
git ls-files --cached --ignored --exclude-standard
git diff --cached --stat
```

## Roadmap

- Require authentication and enforce customer ownership across expense and analytics endpoints.
- Integrate registration, login, logout, verified profiles, profile photo storage and password recovery into the frontend.
- Improve international currency, date and number formatting, using the device time zone automatically.
- Implement remaining preferences, themes, export, backup and notification controls.
- Add browser regression tests and resolve known issues with expense updates, the dashboard date and the monthly trend interval.

## Author

[Kirti Vivek Tarsariya](https://github.com/Kirtivek) · [Project repository](https://github.com/Kirtivek/kassenklar)

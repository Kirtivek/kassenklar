# Login and session management

Phase 4 provides a backend API for verified accounts. **The expense and analytics APIs still share a ledger without customer authorization.** Keep the application private on loopback. Use synthetic data only. The React profile remains separate from the verified account. There is no login interface, password recovery, automatic login at registration or Remember Me option.

## Isolated Swagger walkthrough on macOS

Use the [backend installation instructions](../README.md#1-install-the-backend) first. From the project root in a fresh terminal, run

```sh
source .venv/bin/activate
python registration_demo.py --port 8002
```

The launcher creates an empty temporary database, applies Alembic through revision 0004 and checks schema parity. It generates independent process-local keys, forces the private memory inbox, disables proxy headers and access logs, and binds only to 127.0.0.1. It never uses SMTP. Port 8001 remains the default without the flag.

1. Open [Swagger UI](http://127.0.0.1:8002/docs) in a dedicated test browser profile. Stay on the same host and port throughout this walkthrough. Swagger shows inputs, responses and generated curl commands. Never use a real password, export request histories, paste generated commands into a terminal or share screenshots of these panels.
2. Follow [registration steps 1–5](registration.md#local-swagger-walkthrough-on-macos) **on 8002**. Use a fresh address such as `alex.phase4@example.org`. Type `inbox` in the new launcher's terminal to display the code privately. Complete registration with a unique, disposable passphrase. Enter `status` and expect an active account with a verified timestamp, a password, no pending attempt and zero active sessions.
3. In **Sessions**, execute `GET /auth/me` and expect 401. Execute `GET /auth/csrf`. Copy only the value of `csrf_token` into the **X-CSRF-Token** header field of the next POST using **Try it out**. The browser manages the HttpOnly cookies. Never enter a cookie into Swagger. Get a fresh proof before each POST for simplicity.
4. Execute `POST /auth/login` with the following shape, replacing the placeholder with a deliberately incorrect disposable value first. Expect 401 and zero active sessions. Repeat with the correct password and expect 200 and one active session.

   ```json
   {
     "email": "alex.phase4@example.org",
     "password": "<disposable password created in step 2>"
   }
   ```

5. Refresh Swagger and execute `GET /auth/me`. Expect 200 and only the account ID, verified email, verification flag and profile names. In a separate browser profile, expect 401 before login.
6. Obtain a fresh proof. Execute `POST /auth/reauthenticate` with `{"password":"<same disposable password>"}`. Expect 200. The earlier session is revoked and one new session remains active. An old CSRF proof should now give 403. The original 12-hour deadline remains unchanged.
7. Get a new proof and execute `POST /auth/logout` without a body. Expect 204, then 401 from `/auth/me` and zero active sessions. Repeat logout with a fresh signed-out proof and expect 204. Reusing an old proof should give 403.
8. Sign into the same customer in two separate browser profiles, each using its own CSRF proof. Expect two active sessions. Obtain a new proof in one browser and execute `POST /auth/logout-all`. Expect 204 and 401 from `/auth/me` in both browsers. After 15 minutes, reauthenticate first, then obtain a new proof. A different customer's sessions must stay active.
9. For an optional account-switch check, register a second synthetic customer in a different profile. While signed into the first, use a current session-bound proof to log in as the second. A failed switch preserves the original account. Success replaces only the presenting browser's session and `/auth/me` returns the second account.
10. Enter `status` to see per-customer counts. Revoked rows take priority over expiry. Expired includes idle and absolute expiry. Ineligible means the account state or password timestamp prevents authentication. Close the private browser context and enter `quit` **only in the new terminal** when finished. Normal shutdown removes the disposable database. Each new launch requires fresh registration.

A 403 can mean an invalid proof or origin. Refresh the proof in the same browser and verify the host and port. A 429 includes a Retry-After interval in seconds. Wait for the interval. A 503 indicates unavailable capacity, storage or configuration. Keep credentials and token values private when reporting failures.

## Phase 4 validation

The Phase 4 release check passed all 163 backend tests with warnings treated as errors. Dependency checks, frontend lint, TypeScript compilation and the production build succeeded. Lint reported five existing warnings and Vite flagged a large JavaScript bundle.

Manual Swagger testing confirmed verification-first registration, login, session persistence across a refresh, reauthentication, logout and logout-all. An incorrect registration ID caused a verification failure and suppressed resends on the second demo. Using the ID for the current attempt resolved the issue without backend changes. See [registration troubleshooting](registration.md#checking-the-registration-id).

Two simultaneous loopback demos also passed a shared-cookie-jar test. Each rejected a predictable password and accepted a valid eight-character development password. Each terminal displayed its own request history. A proof from the other demo failed verification, and rotating or ending a session on 8001 left the session on 8002 active.

These checks cover the local authentication API. The application still requires per-customer expense authorization before public deployment.

## Demo cookie isolation

The launcher selects cookie names from its configured port at startup. Running a normal backend on a demo port does not enable these names. A demo requires development mode, the memory inbox and both origins set to its exact loopback URL.

| Backend | Session cookie | Pre-authentication cookie |
| --- | --- | --- |
| Normal development | `kk_dev_session` | `kk_dev_preauth` |
| Demo on 8001 | `kk_demo_8001_session` | `kk_demo_8001_preauth` |
| Demo on 8002 | `kk_demo_8002_session` | `kk_demo_8002_preauth` |
| Production | `__Host-kk_session` | `__Host-kk_preauth` |

Browsers can send cookies to other ports on the same host. Each demo reads, replaces and clears only its own pair. This prevents accidental overwrites. Other services on that host may still receive the cookies, so use only trusted local services and synthetic accounts. Use separate browser profiles to simulate two devices on **one** port.

To check both demos, run `python registration_demo.py --port 8001` in a second activated terminal alongside 8002. Open both Swagger tabs in the same test profile. Register and log in separately on each port using its own inbox and CSRF proof. After logout or logout-all on 8001, expect `GET /auth/me` to return 401 on 8001 and 200 on 8002. Logout-all applies only to the account in that demo's database.

Restarting a demo reuses its cookie names but creates a new database and keys. Register again and request a fresh proof. A demo ignores the normal development cookies left by earlier launcher versions.

## Private development history

Type `history` at the isolated demo's terminal prompt and press Enter. It works alongside `inbox`, `status` and `quit`. The table shows the latest 20 authentication requests in response order, oldest first. Each row has a UTC timestamp, server-generated request ID, operation, HTTP status and any CSRF rejection or committed revocations. Entries for the four registration and six session operations share a thread-safe buffer of 100 rows per application process. Older rows fall out automatically. Restarting the process discards the history.

The backend installs this diagnostic middleware only for `APP_ENV=development`. There is no history endpoint, database table or file output. The middleware ignores supplied correlation IDs and stores no bodies, query strings, header values, cookies, account or session identifiers, email addresses, passwords, OTPs, proofs, tokens, digests, keys or exception messages. The history does not identify a customer or browser. The separate `status` command displays synthetic account information and `inbox` displays private verification mail. Keep those outputs private.

### Investigating an authentication failure

1. Enter `history` immediately after a failure. Match the operation, HTTP status and time. If needed, match the development response's `X-Request-ID` in the browser's Network panel. This ID identifies one request and grants no access. Unexpected errors before a response starts can appear as 500 without the header. Each entry describes server processing. It cannot confirm delivery to the browser.
2. Check the first failed verification step in the table below. Public error messages remain generic. A recent-authentication requirement can also cause a 403 without a CSRF classification.
3. For logout, look for a 204 with `current_device_logout` followed by a separate 403. That sequence indicates a committed logout followed by a rejected request. A 403 alone cannot establish what happened to another request. Use `status` for current session counts and `GET /auth/me` for the current browser.
4. After login, account switching or reauthentication, fetch a new proof in the same browser profile on the same port. Submit logout once and expect an empty 204. To repeat logout after signing out, obtain another proof first. Check the matching terminal's history if multiple demos are running.
5. For troubleshooting, share only the relevant history rows if needed. Avoid screenshots of Swagger, HAR files, request headers, curl commands and terminal scrollback. Never copy a cookie into Swagger.

### CSRF classifications

| History detail | Check |
| --- | --- |
| `cookie_missing` | No usable session or pre-login cookie was supplied. Check whether the browser accepted the cookie and sent it back. |
| `cookie_invalid` | The pre-login cookie has an invalid format. Request a fresh proof in a clean browser context. |
| `session_invalid` | The presented session was unusable and there was no pre-login cookie. Check for expiration, revocation or a different demo. |
| `header_missing` | Supply the nonempty proof in the X-CSRF-Token field. |
| `header_duplicate` | Send only one proof header. |
| `format_invalid` | Use only the proof value without JSON quotes, prefixes or extra text. |
| `expired` | The supplied proof timestamp has elapsed. Fetch another proof. |
| `origin_missing` | Use Swagger from the launcher URL and check whether the browser sent the required Origin. |
| `origin_mismatch` | Check the exact scheme, hostname and port and ensure there is only one Origin. |
| `signature_mismatch` | The proof does not match the current binding. Refresh it after rotation or switching accounts. |
| `content_type` | Send credential bodies as application/json. |
| `transport` | HTTP development requests require a loopback host and peer. |

### Revocation reasons

The history reports counts of newly revoked database rows grouped by reason. The server publishes these counts only after commit. A failed check, rollback or already-signed-out logout cannot produce a successful revocation entry.

| Reason | Meaning |
| --- | --- |
| `current_device_logout` | The presented session was revoked. |
| `logout_all` | The customer's previously unrevoked rows were revoked together. |
| `reauthentication` | Password confirmation replaced the current session. |
| `account_switch` | Successful login as a different customer replaced the browser's previous session. |
| `same_account_login` | Successful login to the current account replaced its existing browser session. |
| `session_limit` | A new session displaced the oldest excess active session. |

One login can record multiple reasons, such as an account switch and enforcement of the destination account's session limit. Counts describe database updates and may differ from the change in active sessions if some rows had already expired.

## API contract

| Route | Request | Success |
| --- | --- | --- |
| GET /auth/csrf | Browser cookies if present | 200 with a proof and its 900-second lifetime |
| POST /auth/login | Email and password | 200 and a fresh session cookie |
| GET /auth/me | Session cookie | 200 with the signed-in customer |
| POST /auth/reauthenticate | Current password | 200 and a rotated cookie |
| POST /auth/logout | No body | 204 and cleared cookies |
| POST /auth/logout-all | No body, recent authentication | 204 and account-wide revocation |

Every session POST requires an approved Origin and X-CSRF-Token. Send credential bodies as application/json. A proof is bound to the current session digest or a random pre-login HttpOnly cookie. The HMAC includes a purpose, random nonce and deadline. Refresh after any login, logout, switch or rotation. Proofs may be reused within their lifetime while the binding remains valid. Session cookies and proofs must stay out of URLs, logs and local storage. Responses use Cache-Control no-store.

The existing four registration routes preserve their Phase 3 contract. They do not use a session to authorize registration or issue one on completion. Adding CSRF requirements there is deferred until the registration clients, tests and instructions can move together. Future cookie-authorized mutations must enforce CSRF and customer ownership.

## Password policy

The [shared password service](../app/services/passwords.py) applies these limits when setting a new password. The backend selects the policy from `APP_ENV`.

| Environment | Minimum | Maximum |
| --- | ---: | ---: |
| Local development and isolated demo (`development`) | 8 | 128 |
| Isolated automated tests (`test`) | 8 | 128 |
| Production password-only authentication (`production`) | 15 | 128 |

The launcher selects development automatically. Set `APP_ENV=production` explicitly for production. The automated suite also checks the production policy using isolated test storage.

Length and confirmation use Unicode NFC normalization. Spaces, Unicode and password managers are supported. Login and reauthentication verify existing passwords without applying the new minimum or blocklist. A rejected new password leaves the unexpired registration authorization available for another choice. Future password recovery should call `validate_new_password` before hashing a replacement.

The [offline seed list](../app/services/password_blocklist.txt) is an original, manually curated KassenKlar collection of synthetic examples, version 2, provided under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). The dedication covers the seed list only. It contains common phrases, published example passphrases, product-specific choices, keyboard walks and predictable defaults. It contains no customer records, imported breach dump or third-party password dataset. Review changes for provenance, licensing, personal information, duplicates and false positives, and update the policy tests with each revision.

For screening only, the service checks normalized variants against the offline list and detects repeated characters, repeated groups, forward and reverse sequences, keyboard walks and repeated digit padding at either end. Numeric-only choices are allowed if they pass these checks. There are no mandatory uppercase, lowercase or symbol rules. Argon2id receives the NFC-normalized password with its case, punctuation and spaces preserved. This targeted blocklist has limited coverage of compromised passwords. No password is sent to a lookup service. See [NIST SP 800-63B](https://pages.nist.gov/800-63-4/sp800-63b.html) for blocklist guidance.

## Operational boundaries

- Use separate, private 32-byte random hex keys for OTP_HMAC_SECRET, SESSION_HMAC_SECRET and CSRF_HMAC_SECRET. Keep each consistent across workers. Session key rotation invalidates session lookups and resets login rate buckets. CSRF key rotation invalidates outstanding proofs. Use an isolated, migrated DATABASE_URL. Authentication refuses the original project ledger and aliases to it.
- Set AUTH_ORIGIN to the exact Swagger/API origin and FRONTEND_ORIGIN to the trusted browser origin. Production requires HTTPS and uses Secure, HttpOnly, SameSite=Lax, host-only cookies named `__Host-kk_session` and `__Host-kk_preauth` with path `/`. Normal development uses `kk_dev_session` and `kk_dev_preauth`. HTTP cookies are allowed only for a loopback host and peer. Trust proxy headers only from explicitly configured reverse proxies. Disable sensitive request logging in any hosting layer.
- Tokens use 32 random bytes. Only HMAC-SHA-256 session digests are stored. No persistent session cookie is requested. Server limits are 30 minutes idle, 12 hours absolute and five live sessions per customer. Login revokes the oldest excess session. Authenticated identity reads refresh activity at most once per minute. Fetching CSRF proofs alone cannot keep a session alive. Revoked rows are retained for seven days and pruned on subsequent successful session issuance.
- Successful reauthentication replaces the current session while preserving its original deadline. Logout-all requires a login or reauthentication less than 15 minutes ago. Email, disabled, pending and incorrect-password failures share a generic credential response. Never rely on session counts alone to establish authentication.
- Login reserves five failure slots per normalized email and per email/IP pair over 15 minutes. Reauthentication uses five per customer over 15 minutes. Both share IP limits of 30 requests in 15 minutes and 100 per hour. This uses keyed, purpose-separated buckets in registration_rate_events. Outstanding attempts count until success or expiry. Infrastructure failures may conservatively consume a slot.
- Up to four Argon2id operations run concurrently per process with bounded admission. Registration and login share this capacity. Budget memory across workers. SQLite serializes short writes while Argon2 runs outside the write transaction.
- Run `python -m pytest -q -W error` and `python -m pip check` in the virtual environment. Tests enforce in-memory databases, private generated keys and mock delivery. The demo is for manual testing only.

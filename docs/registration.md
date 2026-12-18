# Registration API and local testing

Use a development database migrated through `0004`. Registration refuses the original ledger. Revision `0004` invalidates open registration OTPs and removes all legacy pending password hashes and registration references. Customers with incomplete attempts must restart. Existing active accounts, expenses, other challenge purposes and rate history are preserved. Downgrading refuses to discard pending attempts and cannot restore retired credentials.

## Local Swagger walkthrough on macOS

Complete the [backend installation](../README.md#run-locally) first. Run these commands from the project root in a fresh terminal.

```sh
source .venv/bin/activate
python registration_demo.py
```

This standalone launcher creates a temporary SQLite database, applies Alembic migrations, generates a process-local signing key and forces the in-memory email provider. It binds to 127.0.0.1 on port 8001 with access logs disabled. No SMTP account or environment file changes are needed. Keep this terminal open. Only use synthetic details. Swagger displays request bodies and generated curl commands, so keep the browser private.

1. Open [Swagger UI](http://127.0.0.1:8001/docs) and expand Registration. For each endpoint choose **Try it out**, paste the JSON body, replace placeholders and click **Execute**.
2. Send `POST /auth/register` with `{"first_name":"Alex","last_name":"Taylor","email":"alex@example.org"}`. Keep the returned `registration_id`. Enter `status` at the launcher prompt to confirm a pending account with no password.
3. Enter `inbox` in the same terminal. Read the six digits in the private macOS dialog. Each message is retrieved once. If needed, wait 60 seconds and send `POST /auth/resend-verification` with `{"email":"alex@example.org","registration_id":"<id>"}`. Use the latest code.
4. Send `POST /auth/verify-email` with `{"email":"alex@example.org","registration_id":"<id>","otp":"<six digits>"}`. Preserve leading zeros. Keep the returned `registration_token` private. Run `status` to see a verification timestamp, pending status and no password.
5. Within 600 seconds send `POST /auth/complete-registration` with `{"email":"alex@example.org","registration_id":"<id>","registration_token":"<token>","password":"<disposable test passphrase>","confirm_password":"<same passphrase>"}`. Enter `status` again. Expect active status, a password, no pending attempt and zero sessions.
6. Repeating verification or completion returns 400. Close the Swagger tab and enter `quit` to stop the server and remove the temporary database.

## API contract

| POST route | JSON fields | Response |
| --- | --- | --- |
| `/auth/register` | `first_name`, `last_name`, `email` | 202 with a generic message and `registration_id` |
| `/auth/resend-verification` | `email`, `registration_id` | 202 even when delivery is suppressed |
| `/auth/verify-email` | `email`, `registration_id`, `otp` (six ASCII digits as a string) | 200 with a single-use `registration_token` and `expires_in` in seconds |
| `/auth/complete-registration` | `email`, `registration_id`, `registration_token`, `password`, `confirm_password` | 200 on activation, no session |

Invalid or expired credentials return 400, invalid request bodies return 422, IP throttling returns 429 and missing configuration or unavailable storage returns 503. A 202 acknowledges the request without revealing whether the address exists or delivery succeeded. While a challenge is valid, duplicates cannot replace its registration. Only the original registration reference can request a resend. Restart after the challenge expires if the reference is lost. After successful verification, a lost token requires waiting for the authorization to expire and then restarting.

Names are trimmed. Email uses normalized case-insensitive lookup without stripping dots or plus tags. Registration rejects all password fields. Email verification consumes the OTP and records the verification time while the user stays pending. Only the verifying client receives a random 256-bit bearer token. SQLite stores its HMAC-SHA-256 digest bound to the user, normalized email and registration ID. Keep codes, tokens and passwords out of URLs, logs and browser storage. Use TLS outside a private loopback demo.

Passwords are NFC-normalized, 15–128 characters, excluding blanks and single-character repetitions. Password confirmation must match. The server checks authorization before Argon2id hashing (19 MiB, two iterations, parallelism one) and rechecks under the SQLite write lock before activating the account and deleting the grant atomically. Unverified attempts expire after 24 hours. Once verified, the attempt expires after ten minutes. Subsequent registration traffic clears expired attempts and their pending verification state. The pending user and profile remain available for a fresh attempt. No login session is issued.

Codes expire after five minutes, allow five guesses and can be replaced after 60 seconds. The database holds HMAC-SHA-256 digests bound to the challenge. One-hour rolling limits allow five sends and 15 verification attempts per normalized email. Per IP the limits are 20 send requests, 60 verification requests and 30 completion requests. Register and resend share send limits. Rate buckets are keyed digests. Configure trusted proxy boundaries before deploying so request.client identifies the real peer.

Run `python -m pytest -q -W error` in a fresh process for the isolated regression suite. SMTP clients are mocked and the memory inbox is private to the application process.

## Email configuration

For persistent local development, set `DATABASE_URL` to an isolated database, migrate it with `python -m alembic upgrade head`, and set `OTP_HMAC_SECRET` to 32 random bytes encoded as 64 hex characters. Store it privately outside Git and share it across workers. Rotation invalidates outstanding codes and registration tokens and changes the rate buckets. Keep `EMAIL_PROVIDER=memory` in development. Its bounded inbox is private to one process. Production registration fails closed without SMTP.

The development demo and tests never require live delivery. For a separately authorized SMTP environment, configure `EMAIL_PROVIDER=smtp`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_TLS` (starttls on 587 or implicit on 465), `SMTP_USERNAME`, `SMTP_PASSWORD` and an authorized `EMAIL_FROM` sender. Use the provider's secret manager or an ignored local environment file. Do not put credentials in the frontend. Background delivery is best effort. Failures produce a redacted log entry and customers can request another code after the cooldown. There is no durable delivery queue.

Login, sessions and recovery remain future work. The planned recovery flow uses a six-digit code sent to the verified address and a short-lived reset authorization. It will not require the old password. The local browser profile remains unverified and is never imported by registration.

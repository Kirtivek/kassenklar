"""Private macOS Swagger test launcher. Run as a standalone process from the project root."""

import argparse
import json
import os
import secrets
import sqlite3
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config


def show_email(mailbox):
    message = mailbox.take()
    if message is None:
        print("No new mail. Wait for delivery or request another code after 60 seconds.")
        return
    # The generated email body is passed via stdin, never as a process argument or log.
    script = (
        f'display dialog {json.dumps(message.body)} with title "KassenKlar test inbox" '
        'buttons {"Close"} default button "Close" giving up after 300'
    )
    result = subprocess.run(
        ["/usr/bin/osascript", "-"], input=script, text=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    if result.returncode:
        print("Could not display the macOS dialog. Request a replacement after the cooldown.")


def status_rows(db, now):
    # Compare against the same naive UTC representation used by SQLAlchemy on SQLite.
    timestamp = now.astimezone(timezone.utc).replace(tzinfo=None).isoformat(" ", timespec="microseconds")
    return db.execute("""
        WITH states AS (
            SELECT s.user_id, CASE
                WHEN s.revoked_at IS NOT NULL THEN 'revoked'
                WHEN s.expires_at <= :now OR s.idle_expires_at <= :now THEN 'expired'
                WHEN u.status != 'active' OR u.email_verified_at IS NULL OR u.password_hash IS NULL
                     OR u.password_changed_at > s.created_at THEN 'ineligible'
                ELSE 'active' END AS state
            FROM sessions s JOIN users u ON u.id = s.user_id
        )
        SELECT u.email, u.status, u.email_verified_at, u.password_hash IS NOT NULL,
               EXISTS(SELECT 1 FROM pending_registrations p WHERE p.user_id = u.id AND p.expires_at > :now),
               count(*) FILTER (WHERE state = 'active'), count(*) FILTER (WHERE state = 'revoked'),
               count(*) FILTER (WHERE state = 'expired'), count(*) FILTER (WHERE state = 'ineligible'),
               count(states.user_id)
        FROM users u LEFT JOIN states ON states.user_id = u.id GROUP BY u.id ORDER BY u.email
    """, {"now": timestamp}).fetchall()


def show_status(path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        rows = status_rows(db, datetime.now(timezone.utc))
        if not rows:
            print("No registrations yet.")
        for email, state, verified, password, pending, active, revoked, expired, ineligible, total in rows:
            print(f"{email} | {state} | verified UTC={verified} | password set={bool(password)}"
                  f" | pending attempt={bool(pending)} | active sessions={active} | revoked={revoked}"
                  f" | expired={expired} | ineligible={ineligible} | total={total}")
    finally:
        db.close()


def show_history(history):
    rows = history.snapshot()[-20:]
    if not rows:
        print("No authentication requests yet.")
        return
    print(f"{'UTC':23}  {'Request ID':16}  {'Operation':21}  HTTP  Details")
    for row in rows:
        details = []
        if row.csrf_failure:
            details.append(f"CSRF {row.csrf_failure.value}")
        for reason, count in row.revocations:
            details.append(f"revoked {count} ({reason.value})")
        stamp = row.timestamp.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        print(f"{stamp}  {row.request_id}  {row.operation:21}  {row.status:>4}  {', '.join(details) or '-'}")


def run(path, port=8001):
    # Configure the temporary database before importing any application modules.
    origin = f"http://127.0.0.1:{port}"
    os.environ.update(AUTH_ORIGIN=origin, FRONTEND_ORIGIN=origin,
                      SESSION_HMAC_SECRET=secrets.token_hex(32), CSRF_HMAC_SECRET=secrets.token_hex(32),
                      APP_ENV="development", DATABASE_URL=f"sqlite:///{path}",
                      EMAIL_PROVIDER="memory", OTP_HMAC_SECRET=secrets.token_hex(32),
                      SMTP_HOST="", SMTP_USERNAME="", SMTP_PASSWORD="", EMAIL_FROM="")
    from app.core.config import PROJECT_ROOT, settings
    from app.database import engine
    from app.main import create_app
    from app.services.email import MemoryMailer

    app = create_app(demo_port=port)
    if (path.exists() or path.is_symlink() or engine.url.database != str(path)
            or settings.sqlite_url().database != str(path)
            or not isinstance(app.state.mailer, MemoryMailer)):
        raise SystemExit("Expected a fresh isolated database and private memory inbox.")
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "head")
    command.check(config)

    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=port, proxy_headers=False, access_log=False, log_level="warning",
    ))
    worker = threading.Thread(target=server.run)
    worker.start()
    try:
        while worker.is_alive() and not server.started:
            time.sleep(0.05)
        if not server.started:
            raise SystemExit(f"Could not start the demo. Check whether port {port} is in use.")
        print(f"Temporary database: {path}\nSwagger: {origin}/docs")
        while worker.is_alive():
            choice = input("Enter inbox, status, history or quit > ").strip()
            if choice == "inbox":
                show_email(app.state.mailer)
            elif choice == "status":
                show_status(path)
            elif choice == "history":
                show_history(app.state.auth_history)
            elif choice == "quit":
                break
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        server.should_exit = True
        worker.join()
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8001, choices=(8001, 8002))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="kassenklar-demo-") as directory:
        run(Path(directory).resolve() / "registration-dev.db", args.port)

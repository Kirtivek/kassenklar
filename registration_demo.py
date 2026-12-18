"""Private macOS Swagger test launcher. Run as a standalone process from the project root."""

import json
import os
import secrets
import sqlite3
import subprocess
import tempfile
import threading
import time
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


def show_status(path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        rows = db.execute("""
            SELECT email, status, email_verified_at, password_hash IS NOT NULL,
                   EXISTS(SELECT 1 FROM pending_registrations p WHERE p.user_id = u.id),
                   (SELECT count(*) FROM sessions s WHERE s.user_id = u.id)
            FROM users u ORDER BY email
        """).fetchall()
        if not rows:
            print("No registrations yet.")
        for email, state, verified, password, pending, sessions in rows:
            print(f"{email} | {state} | verified UTC={verified} | password set={bool(password)}"
                  f" | pending attempt={bool(pending)} | sessions={sessions}")
    finally:
        db.close()


def run(path):
    # Configure the temporary database before importing any application modules.
    os.environ.update(APP_ENV="development", DATABASE_URL=f"sqlite:///{path}",
                      EMAIL_PROVIDER="memory", OTP_HMAC_SECRET=secrets.token_hex(32),
                      SMTP_HOST="", SMTP_USERNAME="", SMTP_PASSWORD="", EMAIL_FROM="")
    from app.core.config import PROJECT_ROOT, settings
    from app.database import engine
    from app.main import app
    from app.services.email import MemoryMailer

    if (path.exists() or path.is_symlink() or engine.url.database != str(path)
            or settings.sqlite_url().database != str(path)
            or not isinstance(app.state.mailer, MemoryMailer)):
        raise SystemExit("Expected a fresh isolated database and private memory inbox.")
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "head")
    command.check(config)

    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=8001, proxy_headers=False, access_log=False, log_level="warning",
    ))
    worker = threading.Thread(target=server.run)
    worker.start()
    try:
        while worker.is_alive() and not server.started:
            time.sleep(0.05)
        if not server.started:
            raise SystemExit("Could not start the demo. Check whether port 8001 is in use.")
        print(f"Temporary database: {path}\nSwagger: http://127.0.0.1:8001/docs")
        while worker.is_alive():
            choice = input("Enter inbox, status or quit > ").strip()
            if choice == "inbox":
                show_email(app.state.mailer)
            elif choice == "status":
                show_status(path)
            elif choice == "quit":
                break
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        server.should_exit = True
        worker.join()
        engine.dispose()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="kassenklar-demo-") as directory:
        run(Path(directory).resolve() / "registration-dev.db")

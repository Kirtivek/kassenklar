"""Transactional email delivery. No provider exposes a mailbox over HTTP."""

import logging
import smtplib
import ssl
from collections import deque
from dataclasses import dataclass
from email.message import EmailMessage
from threading import Lock
from time import monotonic
from typing import Protocol

from app.core.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, repr=False)
class Message:
    recipient: str
    subject: str
    body: str


class Mailer(Protocol):
    def send(self, message: Message) -> None: ...


class MemoryMailer:
    """Bounded, process-local development inbox. Readable only in the same process."""

    def __init__(self):
        self._messages = deque(maxlen=50)
        self._lock = Lock()

    def send(self, message: Message) -> None:
        with self._lock:
            self._messages.append((monotonic(), message))

    def take(self) -> Message | None:
        with self._lock:
            while self._messages:
                sent, message = self._messages.popleft()
                if monotonic() - sent < 300:
                    return message
        return None


class SMTPMailer:
    def __init__(self, config: Settings):
        if config.app_env == "test" or config.email_provider != "smtp":
            raise ValueError("SMTP delivery is disabled")
        if not (config.smtp_host and config.email_from and config.smtp_username and config.smtp_password):
            raise ValueError("SMTP configuration is incomplete")
        self.config = config

    def send(self, message: Message) -> None:
        config = self.config
        mail = EmailMessage()
        mail["From"] = config.email_from
        mail["To"] = message.recipient
        mail["Subject"] = message.subject
        mail.set_content(message.body)
        tls = ssl.create_default_context()
        if config.smtp_tls == "implicit":
            connection = smtplib.SMTP_SSL(config.smtp_host, config.smtp_port, timeout=10, context=tls)
        else:
            connection = smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=10)
        with connection:
            if config.smtp_tls == "starttls":
                connection.starttls(context=tls)
            connection.login(
                config.smtp_username.get_secret_value(), config.smtp_password.get_secret_value()
            )
            connection.send_message(mail)


def create_mailer(config: Settings) -> Mailer:
    if config.app_env == "test":
        return MemoryMailer()
    if config.email_provider == "smtp":
        return SMTPMailer(config)
    return MemoryMailer()


def deliver(mailer: Mailer, message: Message) -> None:
    try:
        mailer.send(message)
    except Exception:
        # SMTP errors can contain the message body or address. Never log the exception.
        logger.error("Verification email delivery failed. A new code can be requested after cooldown.")

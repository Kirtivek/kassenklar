import secrets
from unittest.mock import patch

import pytest

from app.core.config import Settings
from app.services.email import MemoryMailer, Message, SMTPMailer, create_mailer


def test_test_provider_forces_memory():
    config = Settings(app_env="test", email_provider="smtp")
    assert isinstance(create_mailer(config), MemoryMailer)
    with pytest.raises(ValueError, match="disabled"):
        SMTPMailer(config)


def test_incomplete_smtp_config_fails_closed():
    with pytest.raises(ValueError, match="incomplete"):
        create_mailer(Settings(email_provider="smtp"))


@pytest.mark.parametrize("tls", ["starttls", "implicit"])
def test_smtp_transport_without_network(tls):
    secret = secrets.token_urlsafe(24)
    config = Settings(
        email_provider="smtp", smtp_host="smtp.example.org", smtp_tls=tls,
        smtp_username="test@example.org", smtp_password=secret,
        email_from="mail@example.org", smtp_port=465 if tls == "implicit" else 587,
    )
    assert secret not in repr(config)
    with patch("smtplib.SMTP") as plain, patch("smtplib.SMTP_SSL") as encrypted:
        create_mailer(config).send(Message("test@example.org", "Test", "Content"))
        transport = (plain if tls == "starttls" else encrypted).return_value
        assert transport.starttls.called == (tls == "starttls")
        if tls == "starttls":
            assert transport.method_calls[0][0] == "starttls"
        transport.login.assert_called_once()
        transport.send_message.assert_called_once()

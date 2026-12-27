"""Réglages propres à la production : adresse IP derrière le proxy, envoi SMTP."""

from email.message import EmailMessage
from typing import Any

import pytest
from industria_api import mail
from industria_api.config import Settings
from industria_api.deps import client_ip
from starlette.requests import Request


def _settings(**values: Any) -> Settings:
    return Settings(database_url="inutilisee", **values)


@pytest.mark.parametrize(
    ("secret", "sent", "expected"),
    [
        ("s3cret", "s3cret", "203.0.113.7"),
        ("s3cret", "faux", "10.0.0.1"),  # en-tête falsifié : ignoré
        ("s3cret", None, "10.0.0.1"),
        (None, "", "10.0.0.1"),  # pas de secret configuré : jamais cru
    ],
)
def test_client_ip_needs_the_shared_secret(
    monkeypatch: pytest.MonkeyPatch, secret: str | None, sent: str | None, expected: str
) -> None:
    monkeypatch.setattr("industria_api.deps.get_settings", lambda: _settings(proxy_secret=secret))
    headers = [(b"x-client-ip", b"203.0.113.7")]
    if sent is not None:
        headers.append((b"x-proxy-secret", sent.encode()))
    request = Request({"type": "http", "headers": headers, "client": ("10.0.0.1", 1234)})
    assert client_ip(request) == expected


def test_smtp_mailer_encrypts_then_sends(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    class FakeSmtp:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            calls.append((host, port))

        def __enter__(self) -> FakeSmtp:
            return self

        def __exit__(self, *_: object) -> None: ...

        def starttls(self, context: object) -> None:
            calls.append("tls")

        def login(self, user: str, password: str) -> None:
            calls.append((user, password))

        def send_message(self, message: EmailMessage) -> None:
            calls.append(message)

    settings = _settings(
        mail_outbox=None,
        smtp_host="smtp.test",
        smtp_port=2525,
        smtp_user="u",
        smtp_password="p",
        mail_from="Matprocess <no-reply@example.com>",
    )
    monkeypatch.setattr(mail, "get_settings", lambda: settings)
    monkeypatch.setattr(mail, "_mailer", None)
    monkeypatch.setattr("smtplib.SMTP", FakeSmtp)
    mail.get_mailer().send(mail.Email("ada@example.com", "Rejoindre\r\nBcc: x@y.z", "Lien é"))

    assert calls[:3] == [("smtp.test", 2525), "tls", ("u", "p")]
    assert calls[3]["Subject"] == "Rejoindre Bcc: x@y.z"
    assert calls[3]["Bcc"] is None
    assert calls[3].get_content() == "Lien é\n"

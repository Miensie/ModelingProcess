"""Envoi des e-mails transactionnels : SMTP si un serveur est configuré, sinon journal seulement."""

import json
import logging
import smtplib
import ssl
import time
from dataclasses import asdict, dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol

from industria_api.config import get_settings

log = logging.getLogger("industria.mail")


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    body: str


class Mailer(Protocol):
    def send(self, email: Email) -> None: ...


class LogMailer:
    def send(self, email: Email) -> None:
        # WARNING pour être visible dans la console uvicorn (niveau par défaut).
        log.warning("E-mail à %s : %s\n%s", email.to, email.subject, email.body)


class OutboxMailer(LogMailer):
    """Journalise et dépose chaque e-mail dans un dossier (tests de bout en bout uniquement)."""

    def __init__(self, folder: str) -> None:
        self.folder = Path(folder)

    def send(self, email: Email) -> None:
        super().send(email)
        self.folder.mkdir(parents=True, exist_ok=True)
        name = f"{time.time_ns()}.json"
        (self.folder / name).write_text(json.dumps(asdict(email)), encoding="utf-8")


class SmtpMailer:
    def send(self, email: Email) -> None:
        s = get_settings()
        message = EmailMessage()
        message["From"], message["To"] = s.mail_from, email.to
        message["Subject"] = " ".join(email.subject.split())  # un nom d'organisation peut couper
        message.set_content(email.body)
        with smtplib.SMTP(s.smtp_host or "", s.smtp_port, timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(message)


_mailer: Mailer | None = None


def get_mailer() -> Mailer:
    global _mailer  # choisi une fois, d'après la configuration
    if _mailer is None:
        s = get_settings()
        if s.mail_outbox:
            _mailer = OutboxMailer(s.mail_outbox)
        else:
            _mailer = SmtpMailer() if s.smtp_host else LogMailer()
    return _mailer

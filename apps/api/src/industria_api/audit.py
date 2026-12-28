"""Journal d'audit en ajout seul (le rôle applicatif n'a ni UPDATE ni DELETE sur la table)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from industria_api.tables import AuditEvent


def record(
    db: Session,
    action: str,
    *,
    org_id: uuid.UUID | None = None,
    actor: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: object = None,
    subject: str | None = None,
    ip: str | None = None,
    **meta: Any,
) -> None:
    db.add(
        AuditEvent(
            organization_id=org_id,
            actor_user_id=actor,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            subject=subject,
            ip=ip,
            meta=meta,
        )
    )


def allow(
    db: Session,
    action: str,
    subject: str,
    *,
    minutes: int,
    max_subject: int,
    ip: str | None = None,
    max_ip: int = 1,  # sans ip, le compte reste à 0 : jamais atteint
) -> bool:
    """Compte une demande de plus, sauf si la limite est atteinte (migration 0009).

    Valide la transaction : la demande compte même si la suite échoue, et le verrou est rendu.
    Le contexte RLS est donc à redéclarer ensuite (db.set_tenant)."""
    allowed = db.scalar(
        text("SELECT register_attempt(:action, :subject, :ip, :since, :max_subject, :max_ip)"),
        {
            "action": action,
            "subject": subject,
            "ip": ip,
            "since": datetime.now(UTC) - timedelta(minutes=minutes),
            "max_subject": max_subject,
            "max_ip": max_ip,
        },
    )
    db.commit()
    return bool(allowed)

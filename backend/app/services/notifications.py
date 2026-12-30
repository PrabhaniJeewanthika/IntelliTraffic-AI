"""Notification outbox. Rows are written with the change that caused them and
delivered later by the worker, so a slow mail server never blocks a request."""

import logging
import smtplib
import ssl
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.models import Fine, Notification, User
from app.models.enums import Channel, DeliveryStatus

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


def notify(db: Session, user: User, title: str, body: str, fine: Fine | None = None) -> None:
    channels = [Channel.IN_APP, Channel.EMAIL]
    if user.phone:
        channels.append(Channel.SMS)
    for channel in channels:
        db.add(
            Notification(
                user_id=user.id,
                fine_id=fine.id if fine else None,
                channel=channel,
                title=title,
                body=body,
                status=DeliveryStatus.SENT if channel == Channel.IN_APP else DeliveryStatus.QUEUED,
            )
        )


def _send_email(item: Notification) -> DeliveryStatus:
    settings = get_settings()
    if not settings.smtp_host:
        return DeliveryStatus.SIMULATED
    message = EmailMessage()
    message["Subject"] = item.title
    message["From"] = settings.smtp_from
    message["To"] = item.user.email
    message.set_content(item.body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_user and settings.smtp_password:
            smtp.login(settings.smtp_user, settings.smtp_password.get_secret_value())
        smtp.send_message(message)
    return DeliveryStatus.SENT


def deliver_queued(db: Session, batch: int = 20) -> int:
    items = db.scalars(
        select(Notification)
        .options(joinedload(Notification.user))
        .where(Notification.status == DeliveryStatus.QUEUED)
        .order_by(Notification.id)
        .limit(batch)
    ).all()
    for item in items:
        item.attempts += 1
        try:
            # No SMS provider is connected in the prototype.
            item.status = (
                _send_email(item) if item.channel == Channel.EMAIL else DeliveryStatus.SIMULATED
            )
        except (OSError, smtplib.SMTPException) as exc:
            log.warning("notification %s failed: %s", item.id, type(exc).__name__)
            if item.attempts >= MAX_ATTEMPTS:
                item.status = DeliveryStatus.FAILED
        db.commit()
    return len(items)

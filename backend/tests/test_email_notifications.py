from __future__ import annotations

from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.alert import Alert
from app.models.enums import AlertType
from app.models.project import Project
from app.services import alert_service, auth_service
from tests.helpers import create_project


def _shift_project_age(db: Session, project_id: str, *, days: int, now: datetime) -> None:
    project = db.get(Project, UUID(project_id))
    assert project is not None
    project.status_changed_at = now - timedelta(days=days)
    db.commit()


def test_password_change_notifications_cover_self_service_and_admin_reset(
    client: TestClient, auth_headers, standard_users, monkeypatch
):
    sent: list[tuple[str, str]] = []

    def capture_email(*, recipient: str, changed_via: str) -> None:
        sent.append((recipient, changed_via))

    monkeypatch.setattr(auth_service, "email_configured", lambda: True)
    monkeypatch.setattr(auth_service, "send_password_changed_email", capture_email)

    changed = client.post(
        "/api/v1/auth/change-password",
        headers=auth_headers["user"],
        json={"current_password": "MemberPass@123", "new_password": "MemberNewPass@456"},
    )
    assert changed.status_code == 200, changed.text
    assert sent == [("member@jatayues.com", "self")]

    reset = client.post(
        f"/api/v1/users/{standard_users['user'].id}/reset-password",
        headers=auth_headers["super"],
        json={"new_password": "TempReset@789"},
    )
    assert reset.status_code == 200, reset.text
    assert sent[-1] == ("member@jatayues.com", "admin")


def test_reset_link_sends_password_changed_notification(
    client: TestClient, standard_users, monkeypatch
):
    auth_service.password_reset_limiter.clear()
    reset_urls: list[str] = []
    sent: list[tuple[str, str]] = []

    def capture_reset_email(*, recipient: str, reset_url: str) -> None:
        reset_urls.append(reset_url)

    def capture_changed_email(*, recipient: str, changed_via: str) -> None:
        sent.append((recipient, changed_via))

    monkeypatch.setattr(auth_service, "email_configured", lambda: True)
    monkeypatch.setattr(auth_service, "send_password_reset_email", capture_reset_email)
    monkeypatch.setattr(auth_service, "send_password_changed_email", capture_changed_email)

    requested = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "super@jatayues.com"},
    )
    assert requested.status_code == 202
    assert len(reset_urls) == 1
    token = parse_qs(urlparse(reset_urls[0]).query)["token"][0]

    reset = client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": "NewSecurePass@456"},
    )
    assert reset.status_code == 200, reset.text
    assert sent == [("super@jatayues.com", "reset_link")]
    auth_service.password_reset_limiter.clear()


def test_alert_digest_emails_only_escalated_alerts_once(
    client: TestClient, auth_headers, standard_users, db: Session, monkeypatch
):
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    member_id = str(standard_users["user"].id)
    standard = create_project(
        client, auth_headers["admin"], name="Standard Delay", member_ids=[member_id], bom=[]
    )
    escalated = create_project(
        client, auth_headers["admin"], name="Escalated Delay", member_ids=[member_id], bom=[]
    )
    severe = create_project(
        client, auth_headers["admin"], name="Severe Delay", member_ids=[member_id], bom=[]
    )
    _shift_project_age(db, standard["id"], days=5, now=now)
    _shift_project_age(db, escalated["id"], days=10, now=now)
    _shift_project_age(db, severe["id"], days=20, now=now)

    alert_service.run_time_counter(db, now=now)

    sent: list[dict] = []

    def capture_digest(**kwargs) -> None:
        sent.append(kwargs)

    monkeypatch.setattr(alert_service, "email_configured", lambda: True)
    monkeypatch.setattr(alert_service, "send_alert_digest_email", capture_digest)

    assert alert_service.deliver_alert_emails(db, now=now) == 3
    recipients = sorted(item["recipient"] for item in sent)
    assert recipients == ["admin@jatayues.com", "super@jatayues.com"]
    admin_digest = next(item for item in sent if item["recipient"] == "admin@jatayues.com")
    assert len(admin_digest["alerts"]) == 2

    member_alerts = db.scalars(
        select(Alert).where(Alert.user_id == standard_users["user"].id)
    ).all()
    assert member_alerts
    assert all(alert.notified_at is None for alert in member_alerts)

    escalated_alerts = db.scalars(
        select(Alert).where(Alert.type == AlertType.ESCALATED)
    ).all()
    assert escalated_alerts
    assert all(alert.notified_at is not None for alert in escalated_alerts)

    sent.clear()
    assert alert_service.deliver_alert_emails(db, now=now) == 0
    assert sent == []


def test_alert_digest_retries_after_delivery_failure(
    client: TestClient, auth_headers, standard_users, db: Session, monkeypatch
):
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    project = create_project(
        client,
        auth_headers["admin"],
        name="Retry Delay",
        member_ids=[str(standard_users["user"].id)],
        bom=[],
    )
    _shift_project_age(db, project["id"], days=10, now=now)
    alert_service.run_time_counter(db, now=now)

    monkeypatch.setattr(alert_service, "email_configured", lambda: True)

    def failing_digest(**kwargs) -> None:
        raise RuntimeError("SMTP relay unavailable")

    monkeypatch.setattr(alert_service, "send_alert_digest_email", failing_digest)
    assert alert_service.deliver_alert_emails(db, now=now) == 0
    assert all(alert.notified_at is None for alert in db.scalars(select(Alert)).all())

    delivered: list[dict] = []

    def working_digest(**kwargs) -> None:
        delivered.append(kwargs)

    monkeypatch.setattr(alert_service, "send_alert_digest_email", working_digest)
    assert alert_service.deliver_alert_emails(db, now=now) == 1
    assert len(delivered) == 1
    assert all(alert.notified_at is not None for alert in db.scalars(select(Alert)).all())

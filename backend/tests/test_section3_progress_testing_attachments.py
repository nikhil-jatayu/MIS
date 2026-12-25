from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import settings
from tests.helpers import (
    create_inventory_item,
    create_project,
    record_stage_progress,
    start_production,
)


def _ready_project(client, auth_headers, standard_users, *, name="Flow Project", tester=False):
    item = create_inventory_item(
        client, auth_headers["super"], sku=f"FLOW-{name[:4].upper()}", quantity=20
    )
    members = [str(standard_users["user"].id)]
    if tester:
        members.append(str(standard_users["tester"].id))
    return create_project(
        client,
        auth_headers["admin"],
        name=name,
        member_ids=members,
        bom=[(item["id"], 2)],
        allocate=True,
    )


def test_progress_logs_are_append_only_and_restricted(
    client: TestClient, auth_headers, standard_users
):
    project = _ready_project(client, auth_headers, standard_users, name="Progress Build")

    manual = client.post(
        f"/api/v1/projects/{project['id']}/progress-logs",
        headers=auth_headers["user"],
        json={"note": "Completed schematic capture", "progress_percent": 20},
    )
    assert manual.status_code == 422
    assert manual.json()["error"]["code"] == "STAGE_PROGRESS_REQUIRED"

    start_production(client, auth_headers["admin"], project["id"])

    unassigned = client.post(
        f"/api/v1/projects/{project['id']}/stage-progress",
        headers=auth_headers["other"],
        json={"stage": "STORE", "quantity_completed": 1},
    )
    assert unassigned.status_code == 403

    progressed = record_stage_progress(
        client,
        auth_headers["admin"],
        project["id"],
        "STORE",
        1,
        note="Stock verified and handed to production",
    )
    assert progressed["status"] == "IN_PRODUCTION"
    store_stage = next(stage for stage in progressed["stages"] if stage["stage"] == "STORE")
    production_stage = next(
        stage for stage in progressed["stages"] if stage["stage"] == "PRODUCTION"
    )
    assert store_stage["quantity_completed"] == 1
    assert store_stage["progress_percent"] == 100.0
    assert store_stage["completed_at"] is not None
    assert production_stage["quantity_received"] == 1

    decrease = client.post(
        f"/api/v1/projects/{project['id']}/stages/PRODUCTION/progress",
        headers=auth_headers["admin"],
        json={"stage": "PRODUCTION", "quantity_completed": 5},
    )
    assert decrease.status_code == 422
    assert decrease.json()["error"]["code"] == "QUANTITY_EXCEEDS_RECEIVED"

    logs = client.get(
        f"/api/v1/projects/{project['id']}/progress-logs", headers=auth_headers["other"]
    )
    assert logs.status_code == 200
    assert logs.json()["total"] == 1
    log = logs.json()["items"][0]
    assert log["stage"] == "STORE"
    assert log["quantity_completed"] == 1
    assert log["quantity_received"] == 1
    assert log["progress_percent"] == 100
    assert log["user"]["email"] == "admin@jatayues.com"

    edit = client.put(
        f"/api/v1/projects/{project['id']}/progress-logs/{log['id']}",
        headers=auth_headers["admin"],
        json={"note": "tampered"},
    )
    assert edit.status_code in {404, 405}


def test_stage_progress_alias_route_generates_default_note(
    client: TestClient, auth_headers, standard_users
):
    project = _ready_project(client, auth_headers, standard_users, name="Alias Note Build")
    start_production(client, auth_headers["admin"], project["id"])

    # The alias route takes the stage in the body (as the frontend does) and the
    # note is optional — the service must generate the default note from the
    # enum even though Pydantic delivers the stage as a plain string.
    response = client.post(
        f"/api/v1/projects/{project['id']}/stage-progress",
        headers=auth_headers["store"],
        json={"stage": "STORE", "quantity_completed": 1},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "IN_PRODUCTION"

    logs = client.get(
        f"/api/v1/projects/{project['id']}/progress-logs",
        headers=auth_headers["user"],
    )
    assert logs.status_code == 200
    assert logs.json()["total"] == 1
    assert logs.json()["items"][0]["note"] == "Store completed 1 of 1"


def test_production_pipeline_stages_and_signoff(client: TestClient, auth_headers, standard_users):
    project = _ready_project(
        client, auth_headers, standard_users, name="Testing Build", tester=True
    )
    assert project["status"] == "READY_FOR_PRODUCTION"

    user_start = client.post(
        f"/api/v1/projects/{project['id']}/start-production",
        headers=auth_headers["user"],
    )
    assert user_start.status_code == 403

    started = client.post(
        f"/api/v1/projects/{project['id']}/start-production",
        headers=auth_headers["admin"],
    )
    assert started.status_code == 200
    assert started.json()["status"] == "IN_PRODUCTION"
    assert [stage["stage"] for stage in started.json()["stages"]] == [
        "STORE",
        "PRODUCTION",
        "TESTING",
        "QUALITY",
        "DISPATCH",
    ]

    # Tester assignment is no longer required: testing/quality are pipeline stages.
    assert started.json()["assigned_tester_id"] is None

    early_admin_complete = client.post(
        f"/api/v1/projects/{project['id']}/complete",
        headers=auth_headers["admin"],
        json={"note": "Too early"},
    )
    assert early_admin_complete.status_code == 409

    user_complete = client.post(
        f"/api/v1/projects/{project['id']}/complete",
        headers=auth_headers["user"],
        json={"note": "Done"},
    )
    assert user_complete.status_code == 403

    expected_statuses = {
        "STORE": "IN_PRODUCTION",
        "PRODUCTION": "TESTING",
        "TESTING": "QUALITY",
        "QUALITY": "DISPATCH",
    }
    for stage, expected_status in expected_statuses.items():
        progressed = record_stage_progress(client, auth_headers["admin"], project["id"], stage, 1)
        assert progressed["status"] == expected_status

    completed = record_stage_progress(
        client,
        auth_headers["admin"],
        project["id"],
        "DISPATCH",
        1,
        note="Dispatched and documentation archived",
    )
    assert completed["status"] == "COMPLETED"
    assert completed["progress_percent"] == 100

    fetched = client.get(f"/api/v1/projects/{project['id']}", headers=auth_headers["admin"])
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "COMPLETED"
    assert fetched.json()["progress_percent"] == 100

    already_complete = client.post(
        f"/api/v1/projects/{project['id']}/complete",
        headers=auth_headers["admin"],
        json={"note": "Duplicate sign-off"},
    )
    assert already_complete.status_code == 409

    after_complete = client.post(
        f"/api/v1/projects/{project['id']}/progress-logs",
        headers=auth_headers["user"],
        json={"note": "Late update", "progress_percent": 100},
    )
    assert after_complete.status_code == 409
    assert after_complete.json()["error"]["code"] == "PROJECT_COMPLETED"

    after_stage = client.post(
        f"/api/v1/projects/{project['id']}/stages/STORE/progress",
        headers=auth_headers["admin"],
        json={"stage": "STORE", "quantity_completed": 1},
    )
    assert after_stage.status_code == 409
    assert after_stage.json()["error"]["code"] == "PROJECT_COMPLETED"


def test_cannot_start_production_with_shortage(client: TestClient, auth_headers, standard_users):
    item = create_inventory_item(client, auth_headers["super"], sku="SHORT-001", quantity=0)
    project = create_project(
        client,
        auth_headers["admin"],
        name="Shortage Build",
        member_ids=[str(standard_users["user"].id)],
        bom=[(item["id"], 2)],
    )
    start = client.post(
        f"/api/v1/projects/{project['id']}/start-production",
        headers=auth_headers["admin"],
    )
    assert start.status_code == 409
    assert start.json()["error"]["code"] == "INVENTORY_NOT_READY"


def test_attachment_upload_download_and_limits(
    client: TestClient, auth_headers, standard_users, monkeypatch, tmp_path
):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    project = _ready_project(client, auth_headers, standard_users, name="Attachment Build")

    upload = client.post(
        f"/api/v1/projects/{project['id']}/attachments",
        headers=auth_headers["user"],
        files={"file": ("design-notes.txt", b"JES design notes", "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    attachment = upload.json()
    assert attachment["filename"] == "design-notes.txt"
    assert attachment["size_bytes"] == len(b"JES design notes")
    assert attachment["uploader"]["email"] == "member@jatayues.com"
    assert attachment["download_url"].endswith("/download")

    listing = client.get(
        f"/api/v1/projects/{project['id']}/attachments", headers=auth_headers["user"]
    )
    assert listing.status_code == 200
    assert len(listing.json()) == 1

    download = client.get(attachment["download_url"], headers=auth_headers["user"])
    assert download.status_code == 200
    assert download.content == b"JES design notes"

    denied = client.get(attachment["download_url"], headers=auth_headers["other"])
    assert denied.status_code == 403

    bad_type = client.post(
        f"/api/v1/projects/{project['id']}/attachments",
        headers=auth_headers["user"],
        files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
    )
    assert bad_type.status_code == 415
    assert bad_type.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"

    monkeypatch.setattr(settings, "max_upload_size_mb", 0)
    too_large = client.post(
        f"/api/v1/projects/{project['id']}/attachments",
        headers=auth_headers["user"],
        files={"file": ("large.txt", b"too large", "text/plain")},
    )
    assert too_large.status_code == 413
    assert too_large.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_department_users_can_log_their_own_stage(client: TestClient, auth_headers, standard_users):
    project = _ready_project(client, auth_headers, standard_users, name="Department Access Build")

    started = client.post(
        f"/api/v1/projects/{project['id']}/start-production",
        headers=auth_headers["admin"],
    )
    assert started.status_code == 200

    # Store department user is not a project member but owns the Store stage.
    store_progress = record_stage_progress(client, auth_headers["store"], project["id"], "STORE", 1)
    assert store_progress["status"] == "IN_PRODUCTION"

    # The same user cannot update a different department's stage.
    wrong_stage = client.post(
        f"/api/v1/projects/{project['id']}/stages/PRODUCTION/progress",
        headers=auth_headers["store"],
        json={"stage": "PRODUCTION", "quantity_completed": 1},
    )
    assert wrong_stage.status_code == 403

    # Project membership does not confer permission to log another department's work.
    for route in ("stage-progress", "stages/PRODUCTION/progress"):
        denied_member = client.post(
            f"/api/v1/projects/{project['id']}/{route}",
            headers=auth_headers["user"],
            json={"stage": "PRODUCTION", "quantity_completed": 1},
        )
        assert denied_member.status_code == 403

    # A user without a matching department and not on the team is denied.
    denied = client.post(
        f"/api/v1/projects/{project['id']}/stages/PRODUCTION/progress",
        headers=auth_headers["other"],
        json={"stage": "PRODUCTION", "quantity_completed": 1},
    )
    assert denied.status_code == 403

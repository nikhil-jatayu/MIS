from __future__ import annotations

from datetime import date, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient


def create_inventory_item(
    client: TestClient,
    headers: dict[str, str],
    *,
    sku: str,
    quantity: int,
    name: str | None = None,
) -> dict:
    response = client.post(
        "/api/v1/inventory",
        headers=headers,
        json={"name": name or f"Item {sku}", "sku": sku, "quantity_available": quantity},
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_bom(
    client: TestClient,
    headers: dict[str, str],
    *,
    name: str | None = None,
    components: list[tuple[str, int]] | None = None,
) -> dict:
    response = client.post(
        "/api/v1/boms",
        headers=headers,
        json={
            "name": name or f"BOM {uuid4().hex[:8]}",
            "components": [
                {"item_id": item_id, "quantity_per_unit": quantity}
                for item_id, quantity in (components or [])
            ],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_project(
    client: TestClient,
    headers: dict[str, str],
    *,
    name: str,
    member_ids: list[str],
    bom: list[tuple[str, int]] | None = None,
    project_type: str = "PRODUCTION",
    priority: str = "HIGH",
    start_date: date | None = None,
    end_date: date | None = None,
    estimated_completion_date: date | None = None,
    quantity: int = 1,
    bom_id: str | None = None,
    assignee_id: str | None = None,
    allocate: bool = False,
) -> dict:
    is_production = project_type == "PRODUCTION"
    resolved_bom_id = bom_id
    components: list[dict] = []

    if bom:
        if is_production and resolved_bom_id is None:
            template = create_bom(
                client,
                headers,
                name=f"BOM {name} {uuid4().hex[:8]}"[:200],
                components=bom,
            )
            resolved_bom_id = template["id"]
        elif not is_production and resolved_bom_id is None:
            components = [
                {"item_id": item_id, "quantity_required": required} for item_id, required in bom
            ]

    payload: dict = {
        "name": name,
        "description": "Project created by the automated test suite",
        "type": project_type,
        "priority": priority,
        "start_date": (start_date or date.today()).isoformat(),
        "end_date": (end_date or (date.today() + timedelta(days=30))).isoformat(),
        "estimated_completion_date": (
            estimated_completion_date.isoformat() if estimated_completion_date else None
        ),
        "members": [{"user_id": member_id} for member_id in member_ids],
        "quantity": quantity,
    }
    if resolved_bom_id is not None:
        payload["bom_id"] = resolved_bom_id
    if components:
        payload["components"] = components
    if assignee_id is not None:
        payload["assignee_id"] = assignee_id

    response = client.post("/api/v1/projects", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    project = response.json()
    if allocate and is_production and resolved_bom_id is not None:
        project = allocate_project_stock(client, headers, project["id"])
    return project


def allocate_project_stock(client: TestClient, headers: dict[str, str], project_id: str) -> dict:
    response = client.post(f"/api/v1/projects/{project_id}/allocate-inventory", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def create_shortage_purchase_request(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    reason: str | None = "Stock shortage",
) -> dict:
    response = client.post(
        f"/api/v1/projects/{project_id}/purchase-requests/shortages",
        headers=headers,
        json={"reason": reason},
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_purchase_request(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    item_id: str,
    quantity: int | None = None,
    reason: str = "Stock shortage",
) -> dict:
    body: dict = {"item_id": item_id, "reason": reason}
    if quantity is not None:
        body["quantity"] = quantity
    response = client.post(
        f"/api/v1/projects/{project_id}/purchase-requests", headers=headers, json=body
    )
    assert response.status_code == 201, response.text
    return response.json()


def auth_only(headers: dict[str, str]) -> dict[str, str]:
    return {"Authorization": headers["Authorization"]}


def start_production(client: TestClient, headers: dict[str, str], project_id: str) -> dict:
    response = client.post(f"/api/v1/projects/{project_id}/start-production", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def record_stage_progress(
    client: TestClient,
    headers: dict[str, str],
    project_id: str,
    stage: str,
    quantity_completed: int,
    *,
    note: str | None = None,
    expect_status: int = 200,
):
    body: dict = {"stage": stage, "quantity_completed": quantity_completed}
    if note is not None:
        body["note"] = note
    response = client.post(
        f"/api/v1/projects/{project_id}/stages/{stage}/progress",
        headers=headers,
        json=body,
    )
    assert response.status_code == expect_status, response.text
    return response.json()

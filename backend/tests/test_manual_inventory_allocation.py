from __future__ import annotations

from fastapi.testclient import TestClient

from tests.helpers import (
    create_inventory_item,
    create_project,
    create_shortage_purchase_request,
    record_stage_progress,
    start_production,
)


def _get_project(client: TestClient, headers: dict[str, str], project_id: str) -> dict:
    response = client.get(f"/api/v1/projects/{project_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _stock(client: TestClient, headers: dict[str, str], item_id: str) -> int:
    response = client.get(f"/api/v1/inventory/{item_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["quantity_available"]


def test_manual_partial_allocation_and_partial_production_example(
    client: TestClient, auth_headers, standard_users
):
    """The documented 10-unit / 5-each / 60-30-40 example works end to end."""
    resistor = create_inventory_item(client, auth_headers["super"], sku="EX-RES", quantity=60)
    capacitor = create_inventory_item(client, auth_headers["super"], sku="EX-CAP", quantity=30)
    inductor = create_inventory_item(client, auth_headers["super"], sku="EX-IND", quantity=40)
    project = create_project(
        client,
        auth_headers["admin"],
        name="Manual allocation example",
        member_ids=[str(standard_users["user"].id)],
        bom=[
            (resistor["id"], 5),
            (capacitor["id"], 5),
            (inductor["id"], 5),
        ],
        quantity=10,
    )
    project_id = project["id"]
    assert project["status"] == "PENDING_INVENTORY"
    assert project["allocated_units"] == 0
    assert project["max_producible_quantity"] == 6
    required = {line["item"]["sku"]: line["quantity_required"] for line in project["bom_lines"]}
    assert required == {"EX-RES": 50, "EX-CAP": 50, "EX-IND": 50}
    assert all(line["quantity_allocated"] == 0 for line in project["bom_lines"])

    # Only Store personnel or Admins may allocate; an assigned member cannot.
    forbidden = client.post(
        f"/api/v1/projects/{project_id}/allocate-inventory",
        headers=auth_headers["user"],
    )
    assert forbidden.status_code == 403

    # No body allocates the maximum producible quantity: the limiting capacitor
    # stock supports 6 units, so 30 of every component is reserved.
    allocated = client.post(
        f"/api/v1/projects/{project_id}/allocate-inventory",
        headers=auth_headers["store"],
    )
    assert allocated.status_code == 200, allocated.text
    allocated = allocated.json()
    assert allocated["status"] == "PENDING_INVENTORY"
    assert allocated["is_inventory_ready"] is False
    assert allocated["allocated_units"] == 6
    assert allocated["max_producible_quantity"] == 6
    lines = {line["item"]["sku"]: line for line in allocated["bom_lines"]}
    assert lines["EX-RES"]["quantity_allocated"] == 30
    assert lines["EX-CAP"]["quantity_allocated"] == 30
    assert lines["EX-IND"]["quantity_allocated"] == 30
    assert _stock(client, auth_headers["super"], resistor["id"]) == 30
    assert _stock(client, auth_headers["super"], capacitor["id"]) == 0
    assert _stock(client, auth_headers["super"], inductor["id"]) == 10

    # Production can start immediately for the allocated 6 units.
    started = start_production(client, auth_headers["admin"], project_id)
    assert started["status"] == "IN_PRODUCTION"
    store_stage = next(stage for stage in started["stages"] if stage["stage"] == "STORE")
    assert store_stage["quantity_received"] == 6

    # Procurement is raised only for the net remaining shortages: the 30 free
    # resistors cover the remaining 20 resistor requirement, so only 20 capacitors
    # and 10 inductors are requested.
    request = create_shortage_purchase_request(
        client, auth_headers["store"], project_id, reason="Remaining components"
    )
    requested = {line["item"]["sku"]: line["quantity"] for line in request["items"]}
    assert requested == {"EX-CAP": 20, "EX-IND": 10}

    # Duplicate or unnecessary requests are prevented.
    duplicate = client.post(
        f"/api/v1/projects/{project_id}/purchase-requests/shortages",
        headers=auth_headers["store"],
        json={"reason": "Duplicate"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "NO_SHORTAGE"
    resistor_request = client.post(
        f"/api/v1/projects/{project_id}/purchase-requests",
        headers=auth_headers["user"],
        json={"item_id": resistor["id"], "reason": "Not needed"},
    )
    assert resistor_request.status_code == 409
    assert resistor_request.json()["error"]["code"] == "NO_SHORTAGE"

    approved = client.post(
        f"/api/v1/purchase-requests/{request['id']}/approve",
        headers=auth_headers["admin"],
    )
    assert approved.status_code == 200, approved.text
    ordered = client.post(
        f"/api/v1/purchase-requests/{request['id']}/order",
        headers=auth_headers["admin"],
        json={"delay_reason": "Waiting for capacitor and inductor delivery"},
    )
    assert ordered.status_code == 200, ordered.text
    # Ordering more stock for remaining units must not pause work already in progress.
    still_started = _get_project(client, auth_headers["user"], project_id)
    assert still_started["status"] == "IN_PRODUCTION"
    assert still_started["delay_reason"] == "Waiting for capacitor and inductor delivery"

    # Produce the first batch of 6 units.
    record_stage_progress(client, auth_headers["store"], project_id, "STORE", 6)
    record_stage_progress(client, auth_headers["admin"], project_id, "PRODUCTION", 6)
    record_stage_progress(client, auth_headers["admin"], project_id, "TESTING", 6)
    record_stage_progress(client, auth_headers["admin"], project_id, "QUALITY", 6)
    first_batch = record_stage_progress(client, auth_headers["admin"], project_id, "DISPATCH", 6)
    assert first_batch["status"] == "DISPATCH"
    assert first_batch["completed_quantity"] == 6
    assert first_batch["progress_percent"] == 60
    premature_signoff = client.post(
        f"/api/v1/projects/{project_id}/complete",
        headers=auth_headers["admin"],
        json={"note": "Premature"},
    )
    assert premature_signoff.status_code == 409
    assert premature_signoff.json()["error"]["code"] == "INVALID_STATUS_TRANSITION"

    # Delivery adds stock to free inventory but does not auto-allocate it.
    delivered = client.post(
        f"/api/v1/purchase-requests/{request['id']}/deliver",
        headers=auth_headers["admin"],
    )
    assert delivered.status_code == 200, delivered.text
    waiting = _get_project(client, auth_headers["user"], project_id)
    assert waiting["status"] == "DISPATCH"
    assert waiting["allocated_units"] == 6
    assert waiting["max_producible_quantity"] == 10
    assert _stock(client, auth_headers["super"], resistor["id"]) == 30
    assert _stock(client, auth_headers["super"], capacitor["id"]) == 20
    assert _stock(client, auth_headers["super"], inductor["id"]) == 20
    assert all(line["quantity_allocated"] == 30 for line in waiting["bom_lines"])

    # Manual Store allocation now covers the remaining 4 units; production resumes
    # with the Store stage reopened for the additional batch.
    completed_allocation = client.post(
        f"/api/v1/projects/{project_id}/allocate-inventory",
        headers=auth_headers["store"],
    )
    assert completed_allocation.status_code == 200, completed_allocation.text
    completed_allocation = completed_allocation.json()
    assert completed_allocation["allocated_units"] == 10
    assert completed_allocation["is_inventory_ready"] is True
    assert completed_allocation["status"] == "IN_PRODUCTION"
    assert all(
        line["quantity_allocated"] == line["quantity_required"]
        for line in completed_allocation["bom_lines"]
    )
    assert _stock(client, auth_headers["super"], resistor["id"]) == 10
    assert _stock(client, auth_headers["super"], capacitor["id"]) == 0
    assert _stock(client, auth_headers["super"], inductor["id"]) == 0
    store_stage = next(
        stage for stage in completed_allocation["stages"] if stage["stage"] == "STORE"
    )
    assert store_stage["quantity_received"] == 10
    assert store_stage["quantity_completed"] == 6
    production_stage = next(
        stage for stage in completed_allocation["stages"] if stage["stage"] == "PRODUCTION"
    )
    assert production_stage["quantity_received"] == 6
    assert production_stage["quantity_completed"] == 6

    # Produce the remaining 4 units; the project completes once all 10 are dispatched.
    record_stage_progress(client, auth_headers["store"], project_id, "STORE", 10)
    record_stage_progress(client, auth_headers["admin"], project_id, "PRODUCTION", 10)
    record_stage_progress(client, auth_headers["admin"], project_id, "TESTING", 10)
    record_stage_progress(client, auth_headers["admin"], project_id, "QUALITY", 10)
    final = record_stage_progress(client, auth_headers["admin"], project_id, "DISPATCH", 10)
    assert final["status"] == "COMPLETED"
    assert final["completed_quantity"] == 10
    assert final["progress_percent"] == 100


def test_stock_updates_never_auto_allocate_and_explicit_allocation_is_capped(
    client: TestClient, auth_headers, standard_users
):
    item = create_inventory_item(client, auth_headers["super"], sku="MANUAL-ONLY", quantity=2)
    project = create_project(
        client,
        auth_headers["admin"],
        name="Manual allocation only",
        member_ids=[str(standard_users["user"].id)],
        bom=[(item["id"], 4)],
        quantity=2,
    )
    project_id = project["id"]
    assert project["bom_lines"][0]["quantity_required"] == 8
    assert project["bom_lines"][0]["quantity_allocated"] == 0

    # Inventory restock must not allocate anything automatically.
    restocked = client.put(
        f"/api/v1/inventory/{item['id']}",
        headers=auth_headers["super"],
        json={"quantity_available": 50},
    )
    assert restocked.status_code == 200, restocked.text
    assert restocked.json()["quantity_available"] == 50
    unchanged = _get_project(client, auth_headers["user"], project_id)
    assert unchanged["status"] == "PENDING_INVENTORY"
    assert unchanged["allocated_units"] == 0
    assert unchanged["bom_lines"][0]["quantity_allocated"] == 0

    # Explicit quantity cannot over-allocate past the remaining requirement.
    explicit = client.post(
        f"/api/v1/projects/{project_id}/allocate-inventory",
        headers=auth_headers["admin"],
        json={"lines": [{"item_id": item["id"], "quantity": 999}]},
    )
    assert explicit.status_code == 200, explicit.text
    explicit = explicit.json()
    assert explicit["status"] == "READY_FOR_PRODUCTION"
    assert explicit["allocated_units"] == 2
    assert explicit["bom_lines"][0]["quantity_allocated"] == 8
    assert _stock(client, auth_headers["super"], item["id"]) == 42

    # Allocating more after the requirement is fully covered is rejected.
    over_again = client.post(
        f"/api/v1/projects/{project_id}/allocate-inventory",
        headers=auth_headers["admin"],
        json={"lines": [{"item_id": item["id"], "quantity": 5}]},
    )
    assert over_again.status_code == 409
    assert _stock(client, auth_headers["super"], item["id"]) == 42


def test_units_allocation_and_authorization_for_outsider(
    client: TestClient, auth_headers, standard_users
):
    item = create_inventory_item(client, auth_headers["super"], sku="UNITS-ALLOC", quantity=20)
    project = create_project(
        client,
        auth_headers["admin"],
        name="Units allocation",
        member_ids=[str(standard_users["user"].id)],
        bom=[(item["id"], 2)],
        quantity=4,
    )
    project_id = project["id"]
    outsider = client.post(
        f"/api/v1/projects/{project_id}/allocate-inventory",
        headers=auth_headers["other"],
        json={"units": 1},
    )
    assert outsider.status_code == 403

    # Requesting an explicit unit count allocates proportionally for that batch.
    partial = client.post(
        f"/api/v1/projects/{project_id}/allocate-inventory",
        headers=auth_headers["admin"],
        json={"units": 2},
    )
    assert partial.status_code == 200, partial.text
    partial = partial.json()
    assert partial["status"] == "PENDING_INVENTORY"
    assert partial["allocated_units"] == 2
    assert partial["bom_lines"][0]["quantity_allocated"] == 4
    assert _stock(client, auth_headers["super"], item["id"]) == 16

    # Starting production with zero allocation is rejected.
    empty_item = create_inventory_item(client, auth_headers["super"], sku="UNITS-EMPTY", quantity=0)
    empty_project = create_project(
        client,
        auth_headers["admin"],
        name="Empty allocation",
        member_ids=[str(standard_users["user"].id)],
        bom=[(empty_item["id"], 1)],
        quantity=1,
    )
    start_empty = client.post(
        f"/api/v1/projects/{empty_project['id']}/start-production",
        headers=auth_headers["admin"],
    )
    assert start_empty.status_code == 409
    assert start_empty.json()["error"]["code"] == "INVENTORY_NOT_READY"

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

from tests.helpers import (
    create_inventory_item,
    create_project,
    create_shortage_purchase_request,
)


def test_store_user_allocates_and_raises_consolidated_shortage_request(
    client: TestClient, auth_headers, standard_users
):
    item_a = create_inventory_item(client, auth_headers["super"], sku="STORE-A", quantity=5)
    item_b = create_inventory_item(client, auth_headers["super"], sku="STORE-B", quantity=0)
    project = create_project(
        client,
        auth_headers["admin"],
        name="Store Consolidated Build",
        member_ids=[str(standard_users["user"].id)],
        bom=[(item_a["id"], 8), (item_b["id"], 4)],
    )
    assert project["status"] == "PENDING_INVENTORY"
    assert all(line["quantity_allocated"] == 0 for line in project["bom_lines"])

    # A user outside Store and outside the project cannot run Store actions.
    outsider_allocate = client.post(
        f"/api/v1/projects/{project['id']}/allocate-inventory",
        headers=auth_headers["other"],
    )
    assert outsider_allocate.status_code == 403
    outsider_shortage = client.post(
        f"/api/v1/projects/{project['id']}/purchase-requests/shortages",
        headers=auth_headers["other"],
        json={"reason": "Not allowed"},
    )
    assert outsider_shortage.status_code == 403

    # No-body allocation is limited by the limiting component; here STORE-B has no
    # stock, so maximum producible is zero and nothing is allocated automatically.
    nothing = client.post(
        f"/api/v1/projects/{project['id']}/allocate-inventory",
        headers=auth_headers["store"],
    )
    assert nothing.status_code == 409, nothing.text
    assert nothing.json()["error"]["code"] == "NO_ALLOCATABLE_STOCK"

    # The Store team can instead allocate explicitly for the components that have
    # stock, enabling partial production.
    allocated = client.post(
        f"/api/v1/projects/{project['id']}/allocate-inventory",
        headers=auth_headers["store"],
        json={"lines": [{"item_id": item_a["id"], "quantity": 5}]},
    )
    assert allocated.status_code == 200, allocated.text
    assert allocated.json()["status"] == "PENDING_INVENTORY"
    lines = {line["item"]["sku"]: line for line in allocated.json()["bom_lines"]}
    assert lines["STORE-A"]["quantity_allocated"] == 5
    assert lines["STORE-A"]["quantity_shortage"] == 3
    assert lines["STORE-B"]["quantity_allocated"] == 0
    assert lines["STORE-B"]["quantity_shortage"] == 4
    stock_a = client.get(f"/api/v1/inventory/{item_a['id']}", headers=auth_headers["super"])
    assert stock_a.json()["quantity_available"] == 0

    request = create_shortage_purchase_request(
        client,
        auth_headers["store"],
        project["id"],
        reason="All BOM shortages",
    )
    assert request["status"] == "PENDING"
    assert request["item_id"] is None
    assert request["quantity"] is None
    assert request["reason"] == "All BOM shortages"
    assert request["requested_by"] == str(standard_users["store"].id)
    quantities = {line["item"]["sku"]: line["quantity"] for line in request["items"]}
    assert quantities == {"STORE-A": 3, "STORE-B": 4}

    duplicate = client.post(
        f"/api/v1/projects/{project['id']}/purchase-requests/shortages",
        headers=auth_headers["store"],
        json={"reason": "Duplicate"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "NO_SHORTAGE"

    # Store department users can see all purchase requests, even for projects they are not on.
    store_list = client.get("/api/v1/purchase-requests", headers=auth_headers["store"])
    assert store_list.status_code == 200
    assert store_list.json()["total"] == 1
    assert store_list.json()["items"][0]["id"] == request["id"]
    assert len(store_list.json()["items"][0]["items"]) == 2

    approved = client.post(
        f"/api/v1/purchase-requests/{request['id']}/approve",
        headers=auth_headers["admin"],
        json={"review_note": "Validated against the production plan"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["review_note"] == "Validated against the production plan"
    ordered = client.post(
        f"/api/v1/purchase-requests/{request['id']}/order",
        headers=auth_headers["admin"],
        json={"delay_reason": "Waiting for both shortage components"},
    )
    assert ordered.status_code == 200, ordered.text
    assert ordered.json()["review_note"] == "Validated against the production plan"
    paused = client.get(f"/api/v1/projects/{project['id']}", headers=auth_headers["store"])
    assert paused.json()["status"] == "AWAITING_DELIVERY"
    assert paused.json()["delay_reason"] == "Waiting for both shortage components"

    delivered = client.post(
        f"/api/v1/purchase-requests/{request['id']}/deliver",
        headers=auth_headers["admin"],
    )
    assert delivered.status_code == 200, delivered.text
    assert delivered.json()["status"] == "DELIVERED"
    # Delivery adds stock to free inventory but does not auto-allocate it.
    stock_a = client.get(f"/api/v1/inventory/{item_a['id']}", headers=auth_headers["super"])
    stock_b = client.get(f"/api/v1/inventory/{item_b['id']}", headers=auth_headers["super"])
    assert stock_a.json()["quantity_available"] == 3
    assert stock_b.json()["quantity_available"] == 4

    # The Store team manually allocates the received stock to complete the project.
    ready = client.post(
        f"/api/v1/projects/{project['id']}/allocate-inventory",
        headers=auth_headers["store"],
    ).json()
    assert ready["status"] == "READY_FOR_PRODUCTION"
    assert ready["is_inventory_ready"] is True
    assert all(
        line["quantity_allocated"] == line["quantity_required"] for line in ready["bom_lines"]
    )
    for item in (item_a, item_b):
        stock = client.get(f"/api/v1/inventory/{item['id']}", headers=auth_headers["super"])
        assert stock.json()["quantity_available"] == 0

    # Reporting expands the consolidated request into one row per component.
    report = client.get(
        "/api/v1/operations/reports/summary",
        params={
            "date_from": (date.today() - timedelta(days=1)).isoformat(),
            "date_to": date.today().isoformat(),
        },
        headers=auth_headers["store"],
    )
    assert report.status_code == 200, report.text
    purchase_report = report.json()["purchases"]
    assert purchase_report["total_requests"] == 1
    assert len(purchase_report["items"]) == 2
    reported = {row["sku"]: row["quantity"] for row in purchase_report["items"]}
    assert reported == {"STORE-A": 3, "STORE-B": 4}
    by_item = {row["sku"]: row["requested_quantity"] for row in purchase_report["by_item"]}
    assert by_item == {"STORE-A": 3, "STORE-B": 4}

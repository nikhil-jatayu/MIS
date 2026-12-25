from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from tests.helpers import (
    allocate_project_stock,
    create_bom,
    create_inventory_item,
    create_project,
    create_purchase_request,
    record_stage_progress,
    start_production,
)


def test_bom_template_crud_components_and_delete_guard(
    client: TestClient, auth_headers, standard_users
):
    item_one = create_inventory_item(client, auth_headers["super"], sku="BOM-CRUD-01", quantity=0)
    item_two = create_inventory_item(client, auth_headers["super"], sku="BOM-CRUD-02", quantity=0)
    user_id = str(standard_users["user"].id)

    forbidden = client.post(
        "/api/v1/boms",
        headers=auth_headers["user"],
        json={"name": "Not Allowed", "components": []},
    )
    assert forbidden.status_code == 403

    created = client.post(
        "/api/v1/boms",
        headers=auth_headers["admin"],
        json={
            "name": "Widget Template",
            "description": "Initial template",
            "components": [{"item_id": item_one["id"], "quantity_per_unit": 2}],
        },
    )
    assert created.status_code == 201, created.text
    template = created.json()
    assert template["name"] == "Widget Template"
    assert template["creator"]["email"] == "admin@jatayues.com"
    assert len(template["components"]) == 1
    first_component = template["components"][0]
    assert first_component["item"]["id"] == item_one["id"]
    assert first_component["quantity_per_unit"] == 2

    duplicate_name = client.post(
        "/api/v1/boms",
        headers=auth_headers["admin"],
        json={"name": "widget template", "components": []},
    )
    assert duplicate_name.status_code == 409
    assert duplicate_name.json()["error"]["code"] == "BOM_NAME_EXISTS"

    invalid_item = client.post(
        "/api/v1/boms",
        headers=auth_headers["admin"],
        json={
            "name": "Invalid Item Template",
            "components": [{"item_id": str(uuid4()), "quantity_per_unit": 1}],
        },
    )
    assert invalid_item.status_code == 422
    assert invalid_item.json()["error"]["code"] == "INVALID_BOM_ITEMS"

    duplicate_component = client.post(
        "/api/v1/boms",
        headers=auth_headers["admin"],
        json={
            "name": "Duplicate Component Template",
            "components": [
                {"item_id": item_one["id"], "quantity_per_unit": 1},
                {"item_id": item_one["id"], "quantity_per_unit": 2},
            ],
        },
    )
    assert duplicate_component.status_code == 422

    listing = client.get("/api/v1/boms?q=widget&sort=name&order=asc", headers=auth_headers["user"])
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == template["id"]

    added = client.post(
        f"/api/v1/boms/{template['id']}/components",
        headers=auth_headers["admin"],
        json={"item_id": item_two["id"], "quantity_per_unit": 3},
    )
    assert added.status_code == 201, added.text
    assert len(added.json()["components"]) == 2
    second_component = next(
        component
        for component in added.json()["components"]
        if component["item"]["id"] == item_two["id"]
    )

    duplicate_add = client.post(
        f"/api/v1/boms/{template['id']}/components",
        headers=auth_headers["admin"],
        json={"item_id": item_two["id"], "quantity_per_unit": 4},
    )
    assert duplicate_add.status_code == 409
    assert duplicate_add.json()["error"]["code"] == "DUPLICATE_BOM_COMPONENT"

    updated_component = client.patch(
        f"/api/v1/boms/{template['id']}/components/{second_component['id']}",
        headers=auth_headers["admin"],
        json={"quantity_per_unit": 5},
    )
    assert updated_component.status_code == 200, updated_component.text
    updated_second = next(
        component
        for component in updated_component.json()["components"]
        if component["id"] == second_component["id"]
    )
    assert updated_second["quantity_per_unit"] == 5

    conflicting_swap = client.patch(
        f"/api/v1/boms/{template['id']}/components/{first_component['id']}",
        headers=auth_headers["admin"],
        json={"item_id": item_two["id"]},
    )
    assert conflicting_swap.status_code == 409
    assert conflicting_swap.json()["error"]["code"] == "DUPLICATE_BOM_COMPONENT"

    missing_component = client.patch(
        f"/api/v1/boms/{template['id']}/components/{uuid4()}",
        headers=auth_headers["admin"],
        json={"quantity_per_unit": 2},
    )
    assert missing_component.status_code == 404

    removed_component = client.delete(
        f"/api/v1/boms/{template['id']}/components/{second_component['id']}",
        headers=auth_headers["admin"],
    )
    assert removed_component.status_code == 200, removed_component.text
    assert len(removed_component.json()["components"]) == 1

    patched = client.patch(
        f"/api/v1/boms/{template['id']}",
        headers=auth_headers["admin"],
        json={
            "name": "Widget Template v2",
            "description": "Updated template",
            "components": [{"item_id": item_one["id"], "quantity_per_unit": 4}],
        },
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Widget Template v2"
    assert patched.json()["components"][0]["quantity_per_unit"] == 4

    project_response = client.post(
        "/api/v1/projects",
        headers=auth_headers["admin"],
        json={
            "name": "BOM CRUD Project",
            "type": "PRODUCTION",
            "members": [{"user_id": user_id}],
            "bom_id": template["id"],
            "quantity": 2,
        },
    )
    assert project_response.status_code == 201, project_response.text
    project = project_response.json()
    assert project["status"] == "PENDING_INVENTORY"
    assert project["bom_lines"][0]["quantity_required"] == 8

    delete_item = client.delete(
        f"/api/v1/inventory/{item_one['id']}", headers=auth_headers["super"]
    )
    assert delete_item.status_code == 422
    assert delete_item.json()["error"]["code"] == "ITEM_IN_USE"

    delete_in_use = client.delete(f"/api/v1/boms/{template['id']}", headers=auth_headers["admin"])
    assert delete_in_use.status_code == 409
    assert delete_in_use.json()["error"]["code"] == "BOM_IN_USE"

    unused = create_bom(client, auth_headers["admin"], name="Unused Template")
    deleted = client.delete(f"/api/v1/boms/{unused['id']}", headers=auth_headers["admin"])
    assert deleted.status_code == 200, deleted.text
    deleted_get = client.get(f"/api/v1/boms/{unused['id']}", headers=auth_headers["user"])
    assert deleted_get.status_code == 404


def test_bom_csv_import_creates_and_reuses_components(client: TestClient, auth_headers):
    existing = create_inventory_item(
        client,
        auth_headers["super"],
        sku="CSV-EXIST",
        quantity=5,
        name="Existing Component",
    )
    csv_content = (
        "sku,quantity_per_unit,item_name\n"
        "CSV-EXIST,3,Ignored Rename\n"
        "CSV-NEW,7,New Imported Component\n"
    )
    imported = client.post(
        "/api/v1/boms/import",
        headers=auth_headers["admin"],
        files={"file": ("Panel BOM.csv", csv_content.encode(), "text/csv")},
    )
    assert imported.status_code == 201, imported.text
    template = imported.json()
    assert template["name"] == "Panel BOM"
    by_sku = {component["item"]["sku"]: component for component in template["components"]}
    assert set(by_sku) == {"CSV-EXIST", "CSV-NEW"}
    assert by_sku["CSV-EXIST"]["item"]["id"] == existing["id"]
    assert by_sku["CSV-EXIST"]["quantity_per_unit"] == 3
    assert by_sku["CSV-NEW"]["quantity_per_unit"] == 7
    assert by_sku["CSV-NEW"]["item"]["name"] == "New Imported Component"
    assert by_sku["CSV-NEW"]["item"]["quantity_available"] == 0

    created_item_delete = client.delete(
        f"/api/v1/inventory/{by_sku['CSV-NEW']['item']['id']}",
        headers=auth_headers["super"],
    )
    assert created_item_delete.status_code == 422
    assert created_item_delete.json()["error"]["code"] == "ITEM_IN_USE"

    update_csv = "component_sku,qty\nCSV-EXIST,9\nCSV-ADDED,2\n"
    merged = client.post(
        f"/api/v1/boms/{template['id']}/import",
        headers=auth_headers["admin"],
        files={"file": ("update.csv", update_csv.encode(), "text/csv")},
    )
    assert merged.status_code == 200, merged.text
    merged_map = {
        component["item"]["sku"]: component["quantity_per_unit"]
        for component in merged.json()["components"]
    }
    assert merged_map == {"CSV-EXIST": 9, "CSV-NEW": 7, "CSV-ADDED": 2}

    missing_quantity = client.post(
        "/api/v1/boms/import",
        headers=auth_headers["admin"],
        files={"file": ("bad.csv", b"sku,description\nCSV-EXIST,foo\n", "text/csv")},
    )
    assert missing_quantity.status_code == 422
    assert missing_quantity.json()["error"]["code"] == "INVALID_BOM_CSV"

    invalid_quantity = client.post(
        "/api/v1/boms/import",
        headers=auth_headers["admin"],
        files={"file": ("bad.csv", b"sku,quantity\nCSV-EXIST,-2\n", "text/csv")},
    )
    assert invalid_quantity.status_code == 422
    assert invalid_quantity.json()["error"]["code"] == "INVALID_BOM_CSV"

    duplicate_sku = client.post(
        "/api/v1/boms/import",
        headers=auth_headers["admin"],
        files={"file": ("bad.csv", b"sku,quantity\nCSV-EXIST,1\ncsv-exist,2\n", "text/csv")},
    )
    assert duplicate_sku.status_code == 422
    assert duplicate_sku.json()["error"]["code"] == "INVALID_BOM_CSV"

    empty_rows = client.post(
        "/api/v1/boms/import",
        headers=auth_headers["admin"],
        files={"file": ("empty.csv", b"sku,quantity\n", "text/csv")},
    )
    assert empty_rows.status_code == 422
    assert empty_rows.json()["error"]["code"] == "INVALID_BOM_CSV"

    forbidden = client.post(
        "/api/v1/boms/import",
        headers=auth_headers["user"],
        files={"file": ("forbidden.csv", csv_content.encode(), "text/csv")},
    )
    assert forbidden.status_code == 403


def test_bom_excel_import_parses_fixed_bom_format_in_memory(client: TestClient, auth_headers):
    import io

    from openpyxl import Workbook

    existing = create_inventory_item(
        client,
        auth_headers["super"],
        sku="JES-PART-01",
        quantity=4,
        name="Existing IC",
    )
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "A+C Charger PCBA"
    sheet.append(["BILL OF MATERIAL"])
    sheet.append([])
    sheet.append(["Part Name-: GCONA00275-PCBA", None, "Customer : Example"])
    sheet.append(["Part No. -: DP A+C V1.02", None, "BOM No: JES-002"])
    sheet.append([])
    sheet.append([])
    sheet.append([])
    sheet.append(
        [
            "Sr No",
            "Part Description",
            "Manufacturer Part number",
            "Reference Designator",
            "QTY/PCB",
            "Jes Part No.",
            "UOM",
            "REMARKS",
            "Component body mark",
        ]
    )
    sheet.append([1, "IC", "ESOP8", "U1,U2", 2, None, "NOS", None, None])
    sheet.append([2, "DIODE", "SMA", "D1,D3,D4", 3, None, "NOS", None, None])
    sheet.append([3, "RESISTOR", "5K1, 0603, 5%", "R1,R2", 6, "JES-PART-01", "NOS", None, None])
    sheet.append(["Prepared By:", None, "Verified By:", None])
    buffer = io.BytesIO()
    workbook.save(buffer)
    content = buffer.getvalue()

    imported = client.post(
        "/api/v1/boms/import",
        headers=auth_headers["admin"],
        files={
            "file": (
                "Dual ports A+C BOM customer.xlsx",
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert imported.status_code == 201, imported.text
    template = imported.json()
    assert template["name"] == "Dual ports A+C BOM customer"
    by_sku = {component["item"]["sku"]: component for component in template["components"]}
    assert set(by_sku) == {"IC-ESOP8", "DIODE-SMA", "JES-PART-01"}
    assert by_sku["IC-ESOP8"]["quantity_per_unit"] == 2
    assert by_sku["IC-ESOP8"]["item"]["name"] == "IC - ESOP8"
    assert by_sku["IC-ESOP8"]["item"]["quantity_available"] == 0
    assert by_sku["DIODE-SMA"]["quantity_per_unit"] == 3
    assert by_sku["JES-PART-01"]["quantity_per_unit"] == 6
    assert by_sku["JES-PART-01"]["item"]["id"] == existing["id"]

    invalid = client.post(
        "/api/v1/boms/import",
        headers=auth_headers["admin"],
        files={"file": ("broken.xlsx", b"not-a-workbook", "application/octet-stream")},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_BOM_EXCEL"


def test_bom_excel_import_preview_confirm_and_revision_history(client: TestClient, auth_headers):
    import io

    from openpyxl import Workbook

    existing = create_inventory_item(
        client,
        auth_headers["super"],
        sku="PREVIEW-EXIST",
        quantity=4,
        name="Existing Preview Item",
    )

    def workbook_bytes(rows: list[list[object]]) -> bytes:
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["BILL OF MATERIAL"])
        sheet.append(
            [
                "Sr No",
                "Part Description",
                "Manufacturer Part number",
                "QTY/PCB",
                "Jes Part No.",
            ]
        )
        for row in rows:
            sheet.append(row)
        sheet.append(["Prepared By:", None, "Verified By:"])
        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()

    content = workbook_bytes(
        [
            [1, "IC", "ESOP8", 3, "PREVIEW-EXIST"],
            [2, "DIODE", "SMA", 5, None],
        ]
    )
    preview = client.post(
        "/api/v1/boms/import/preview",
        headers=auth_headers["admin"],
        files={"file": ("Preview BOM.xlsx", content, "application/octet-stream")},
    )
    assert preview.status_code == 200, preview.text
    preview_body = preview.json()
    assert preview_body["bom_id"] is None
    assert preview_body["name"] == "Preview BOM"
    preview_by_sku = {component["sku"]: component for component in preview_body["components"]}
    assert set(preview_by_sku) == {"PREVIEW-EXIST", "DIODE-SMA"}
    assert preview_by_sku["PREVIEW-EXIST"]["item_id"] == existing["id"]
    assert preview_by_sku["PREVIEW-EXIST"]["quantity_available"] == 4
    assert preview_by_sku["PREVIEW-EXIST"]["creates_inventory_item"] is False
    assert preview_by_sku["DIODE-SMA"]["item_id"] is None
    assert preview_by_sku["DIODE-SMA"]["creates_inventory_item"] is True
    assert client.get("/api/v1/boms", headers=auth_headers["user"]).json()["total"] == 0
    inventory_after_preview = client.get(
        "/api/v1/inventory?q=DIODE-SMA", headers=auth_headers["super"]
    )
    assert inventory_after_preview.json()["total"] == 0
    forbidden_preview = client.post(
        "/api/v1/boms/import/preview",
        headers=auth_headers["user"],
        files={"file": ("Preview BOM.xlsx", content, "application/octet-stream")},
    )
    assert forbidden_preview.status_code == 403

    confirmed = client.post(
        "/api/v1/boms/import/confirm",
        headers=auth_headers["admin"],
        json={
            "name": "Preview Confirmed BOM",
            "description": "Confirmed after preview",
            "components": [
                {
                    "sku": component["sku"],
                    "name": component["name"],
                    "quantity_per_unit": 7
                    if component["sku"] == "DIODE-SMA"
                    else component["quantity_per_unit"],
                }
                for component in preview_body["components"]
            ],
        },
    )
    assert confirmed.status_code == 201, confirmed.text
    template = confirmed.json()
    confirmed_by_sku = {component["item"]["sku"]: component for component in template["components"]}
    assert set(confirmed_by_sku) == {"PREVIEW-EXIST", "DIODE-SMA"}
    assert confirmed_by_sku["PREVIEW-EXIST"]["quantity_per_unit"] == 3
    assert confirmed_by_sku["DIODE-SMA"]["quantity_per_unit"] == 7
    assert confirmed_by_sku["DIODE-SMA"]["item"]["quantity_available"] == 0

    history = client.get(f"/api/v1/boms/{template['id']}/history", headers=auth_headers["user"])
    assert history.status_code == 200, history.text
    history_body = history.json()
    assert history_body["total"] == 1
    assert history_body["items"][0]["action"] == "IMPORT"
    assert history_body["items"][0]["summary"] == "Imported 2 components"
    assert history_body["items"][0]["actor"]["email"] == "admin@jatayues.com"
    assert history_body["items"][0]["changes"] == []

    update_content = workbook_bytes(
        [
            [1, "IC", "ESOP8", 5, "PREVIEW-EXIST"],
            [2, "CAP", "0603", 2, None],
        ]
    )
    update_preview = client.post(
        f"/api/v1/boms/{template['id']}/import/preview",
        headers=auth_headers["admin"],
        files={"file": ("Updated.xlsx", update_content, "application/octet-stream")},
    )
    assert update_preview.status_code == 200, update_preview.text
    update_body = update_preview.json()
    assert update_body["bom_id"] == template["id"]
    assert update_body["name"] == "Preview Confirmed BOM"
    assert {component["sku"] for component in update_body["components"]} == {
        "PREVIEW-EXIST",
        "CAP-0603",
    }

    confirmed_update = client.post(
        f"/api/v1/boms/{template['id']}/import/confirm",
        headers=auth_headers["admin"],
        json={
            "name": update_body["name"],
            "description": "Updated description",
            "components": [
                {
                    "sku": component["sku"],
                    "name": component["name"],
                    "quantity_per_unit": component["quantity_per_unit"],
                }
                for component in update_body["components"]
            ],
        },
    )
    assert confirmed_update.status_code == 200, confirmed_update.text
    updated_by_sku = {
        component["item"]["sku"]: component["quantity_per_unit"]
        for component in confirmed_update.json()["components"]
    }
    assert updated_by_sku == {"PREVIEW-EXIST": 5, "CAP-0603": 2}

    history_after_update = client.get(
        f"/api/v1/boms/{template['id']}/history", headers=auth_headers["user"]
    )
    assert history_after_update.status_code == 200
    latest = history_after_update.json()["items"][0]
    assert latest["action"] == "IMPORT"
    assert latest["summary"] == "Re-imported components from Excel"
    changes = {(change["change_type"], change["sku"]): change for change in latest["changes"]}
    assert set(changes) == {
        ("ADDED", "CAP-0603"),
        ("REMOVED", "DIODE-SMA"),
        ("QUANTITY_CHANGED", "PREVIEW-EXIST"),
    }
    assert changes[("QUANTITY_CHANGED", "PREVIEW-EXIST")]["previous_quantity"] == 3
    assert changes[("QUANTITY_CHANGED", "PREVIEW-EXIST")]["quantity_per_unit"] == 5
    assert changes[("REMOVED", "DIODE-SMA")]["previous_quantity"] == 7
    assert changes[("ADDED", "CAP-0603")]["quantity_per_unit"] == 2

    component_id = next(
        component["id"]
        for component in confirmed_update.json()["components"]
        if component["item"]["sku"] == "PREVIEW-EXIST"
    )
    manual_edit = client.patch(
        f"/api/v1/boms/{template['id']}/components/{component_id}",
        headers=auth_headers["admin"],
        json={"quantity_per_unit": 9},
    )
    assert manual_edit.status_code == 200, manual_edit.text
    history_after_manual = client.get(
        f"/api/v1/boms/{template['id']}/history?page=1&page_size=2",
        headers=auth_headers["user"],
    )
    assert history_after_manual.status_code == 200
    manual_history = history_after_manual.json()
    assert manual_history["total"] == 3
    assert manual_history["pages"] == 2
    assert len(manual_history["items"]) == 2
    assert manual_history["items"][0]["action"] == "BOM_COMPONENT_UPDATED"
    assert manual_history["items"][0]["changes"][0]["change_type"] == "QUANTITY_CHANGED"
    assert manual_history["items"][0]["changes"][0]["previous_quantity"] == 5
    assert manual_history["items"][0]["changes"][0]["quantity_per_unit"] == 9


def test_production_creation_validation_and_bom_scaling(
    client: TestClient, auth_headers, standard_users
):
    item_one = create_inventory_item(client, auth_headers["super"], sku="SCALE-01", quantity=7)
    item_two = create_inventory_item(client, auth_headers["super"], sku="SCALE-02", quantity=0)
    template = create_bom(
        client,
        auth_headers["admin"],
        name="Scaled Template",
        components=[(item_one["id"], 2), (item_two["id"], 3)],
    )
    user_id = str(standard_users["user"].id)
    base_payload = {
        "name": "Scaled Production Build",
        "type": "PRODUCTION",
        "priority": "HIGH",
        "members": [{"user_id": user_id}],
    }

    missing_quantity = client.post(
        "/api/v1/projects",
        headers=auth_headers["admin"],
        json={**base_payload, "bom_id": template["id"]},
    )
    assert missing_quantity.status_code == 422

    direct_components = client.post(
        "/api/v1/projects",
        headers=auth_headers["admin"],
        json={
            **base_payload,
            "quantity": 1,
            "components": [{"item_id": item_one["id"], "quantity_required": 1}],
        },
    )
    assert direct_components.status_code == 422

    no_members = client.post(
        "/api/v1/projects",
        headers=auth_headers["admin"],
        json={
            "name": "No Members Build",
            "type": "PRODUCTION",
            "members": [],
            "quantity": 1,
            "bom_id": template["id"],
        },
    )
    assert no_members.status_code == 422

    empty_template = create_bom(client, auth_headers["admin"], name="Empty Template", components=[])
    empty_bom = client.post(
        "/api/v1/projects",
        headers=auth_headers["admin"],
        json={**base_payload, "quantity": 1, "bom_id": empty_template["id"]},
    )
    assert empty_bom.status_code == 422
    assert empty_bom.json()["error"]["code"] == "BOM_EMPTY"

    missing_bom = client.post(
        "/api/v1/projects",
        headers=auth_headers["admin"],
        json={**base_payload, "quantity": 1, "bom_id": str(uuid4())},
    )
    assert missing_bom.status_code == 404

    created = client.post(
        "/api/v1/projects",
        headers=auth_headers["admin"],
        json={**base_payload, "quantity": 4, "bom_id": template["id"]},
    )
    assert created.status_code == 201, created.text
    project = created.json()
    assert project["status"] == "PENDING_INVENTORY"
    assert project["quantity"] == 4
    assert project["completed_quantity"] == 0
    assert project["bom_id"] == template["id"]
    assert project["bom"]["name"] == "Scaled Template"
    assert project["shortage_count"] == 2
    assert project["is_inventory_ready"] is False
    lines = {line["item"]["sku"]: line for line in project["bom_lines"]}
    assert lines["SCALE-01"]["quantity_required"] == 8
    assert lines["SCALE-01"]["quantity_allocated"] == 0
    assert lines["SCALE-01"]["quantity_shortage"] == 8
    assert lines["SCALE-02"]["quantity_required"] == 12
    assert lines["SCALE-02"]["quantity_allocated"] == 0
    assert lines["SCALE-02"]["quantity_shortage"] == 12

    # Store allocation is explicit and limited by the limiting component: SCALE-02
    # has no stock, so maximum producible quantity is zero and nothing is allocated.
    nothing = client.post(
        f"/api/v1/projects/{project['id']}/allocate-inventory",
        headers=auth_headers["store"],
    )
    assert nothing.status_code == 409, nothing.text
    assert nothing.json()["error"]["code"] == "NO_ALLOCATABLE_STOCK"

    cannot_start = client.post(
        f"/api/v1/projects/{project['id']}/start-production",
        headers=auth_headers["admin"],
    )
    assert cannot_start.status_code == 409

    # The Store team can still allocate explicitly for the components that have
    # stock, enabling partial allocation.
    allocated = client.post(
        f"/api/v1/projects/{project['id']}/allocate-inventory",
        headers=auth_headers["store"],
        json={"lines": [{"item_id": item_one["id"], "quantity": 7}]},
    )
    assert allocated.status_code == 200, allocated.text
    allocated_body = allocated.json()
    assert allocated_body["status"] == "PENDING_INVENTORY"
    allocated_lines = {line["item"]["sku"]: line for line in allocated_body["bom_lines"]}
    assert allocated_lines["SCALE-01"]["quantity_allocated"] == 7
    assert allocated_lines["SCALE-01"]["quantity_shortage"] == 1
    assert allocated_lines["SCALE-02"]["quantity_allocated"] == 0
    assert allocated_lines["SCALE-02"]["quantity_shortage"] == 12
    stock = client.get(f"/api/v1/inventory/{item_one['id']}", headers=auth_headers["user"])
    assert stock.json()["quantity_available"] == 0


def test_production_without_bom_attach_and_verify(client: TestClient, auth_headers, standard_users):
    item_one = create_inventory_item(client, auth_headers["super"], sku="ATTACH-01", quantity=0)
    item_two = create_inventory_item(client, auth_headers["super"], sku="ATTACH-02", quantity=5)
    user_id = str(standard_users["user"].id)

    created = client.post(
        "/api/v1/projects",
        headers=auth_headers["admin"],
        json={
            "name": "Prepare BOM Build",
            "type": "PRODUCTION",
            "members": [{"user_id": user_id}],
            "quantity": 3,
        },
    )
    assert created.status_code == 201, created.text
    project = created.json()
    assert project["status"] == "BOM_PREPARATION"
    assert project["bom_lines"] == []

    manual_bom = client.put(
        f"/api/v1/projects/{project['id']}/bom",
        headers=auth_headers["admin"],
        json={"components": [{"item_id": item_one["id"], "quantity_required": 6}]},
    )
    assert manual_bom.status_code == 200, manual_bom.text
    assert manual_bom.json()["status"] == "PENDING_INVENTORY"
    assert manual_bom.json()["bom_lines"][0]["quantity_allocated"] == 0
    assert manual_bom.json()["bom_lines"][0]["quantity_shortage"] == 6

    verified = client.post(
        f"/api/v1/projects/{project['id']}/verify-bom", headers=auth_headers["admin"]
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "PENDING_INVENTORY"
    assert verified.json()["bom_lines"][0]["quantity_allocated"] == 0
    assert verified.json()["bom_lines"][0]["quantity_shortage"] == 6

    # Newly received stock is NOT auto-allocated; the Store team must allocate it.
    restocked = client.put(
        f"/api/v1/inventory/{item_one['id']}",
        headers=auth_headers["super"],
        json={"quantity_available": 10},
    )
    assert restocked.status_code == 200, restocked.text
    assert restocked.json()["quantity_available"] == 10

    still_pending = client.get(f"/api/v1/projects/{project['id']}", headers=auth_headers["store"])
    assert still_pending.json()["status"] == "PENDING_INVENTORY"
    assert still_pending.json()["bom_lines"][0]["quantity_allocated"] == 0

    allocated = allocate_project_stock(client, auth_headers["store"], project["id"])
    assert allocated["status"] == "READY_FOR_PRODUCTION"
    assert allocated["bom_lines"][0]["quantity_allocated"] == 6
    assert allocated["bom_lines"][0]["quantity_shortage"] == 0
    stock = client.get(f"/api/v1/inventory/{item_one['id']}", headers=auth_headers["super"])
    assert stock.json()["quantity_available"] == 4

    verify_again = client.post(
        f"/api/v1/projects/{project['id']}/verify-bom", headers=auth_headers["admin"]
    )
    assert verify_again.status_code == 409
    assert verify_again.json()["error"]["code"] == "INVALID_STATUS_TRANSITION"

    locked_bom = client.put(
        f"/api/v1/projects/{project['id']}/bom",
        headers=auth_headers["admin"],
        json={"components": []},
    )
    assert locked_bom.status_code == 409
    assert locked_bom.json()["error"]["code"] == "BOM_LOCKED"

    template = create_bom(
        client,
        auth_headers["admin"],
        name="Attach Template",
        components=[(item_two["id"], 2)],
    )
    second_create = client.post(
        "/api/v1/projects",
        headers=auth_headers["admin"],
        json={
            "name": "Attach BOM Build",
            "type": "PRODUCTION",
            "members": [{"user_id": user_id}],
            "quantity": 2,
        },
    )
    assert second_create.status_code == 201, second_create.text
    second = second_create.json()
    assert second["status"] == "BOM_PREPARATION"

    attached = client.post(
        f"/api/v1/projects/{second['id']}/bom/attach",
        headers=auth_headers["admin"],
        json={"bom_id": template["id"]},
    )
    assert attached.status_code == 200, attached.text
    attached_body = attached.json()
    assert attached_body["bom_id"] == template["id"]
    assert attached_body["status"] == "PENDING_INVENTORY"
    assert attached_body["bom_lines"][0]["quantity_required"] == 4
    assert attached_body["bom_lines"][0]["quantity_allocated"] == 0

    attached_allocated = client.post(
        f"/api/v1/projects/{second['id']}/allocate-inventory",
        headers=auth_headers["store"],
    )
    assert attached_allocated.status_code == 200, attached_allocated.text
    assert attached_allocated.json()["status"] == "READY_FOR_PRODUCTION"
    assert attached_allocated.json()["bom_lines"][0]["quantity_allocated"] == 4

    attach_again = client.post(
        f"/api/v1/projects/{second['id']}/bom/attach",
        headers=auth_headers["admin"],
        json={"bom_id": template["id"]},
    )
    assert attach_again.status_code == 409
    assert attach_again.json()["error"]["code"] == "BOM_LOCKED"

    started = start_production(client, auth_headers["admin"], second["id"])
    assert started["status"] == "IN_PRODUCTION"
    assert len(started["stages"]) == 5
    assert started["stages"][0]["quantity_received"] == 2
    second_start = client.post(
        f"/api/v1/projects/{second['id']}/start-production",
        headers=auth_headers["admin"],
    )
    assert second_start.status_code == 409
    assert second_start.json()["error"]["code"] == "INVALID_STATUS_TRANSITION"


def test_department_progress_aggregates_raw_quantities_and_stage_rules(
    client: TestClient, auth_headers, standard_users
):
    item_a = create_inventory_item(client, auth_headers["super"], sku="DEPT-A", quantity=100)
    item_b = create_inventory_item(client, auth_headers["super"], sku="DEPT-B", quantity=200)
    user_id = str(standard_users["user"].id)
    project_a = create_project(
        client,
        auth_headers["admin"],
        name="Department Project A",
        member_ids=[user_id],
        bom=[(item_a["id"], 1)],
        quantity=10,
        allocate=True,
    )
    project_b = create_project(
        client,
        auth_headers["admin"],
        name="Department Project B",
        member_ids=[user_id],
        bom=[(item_b["id"], 1)],
        quantity=90,
        allocate=True,
    )
    start_production(client, auth_headers["admin"], project_a["id"])
    start_production(client, auth_headers["admin"], project_b["id"])

    stages = client.get(f"/api/v1/projects/{project_a['id']}/stages", headers=auth_headers["user"])
    assert stages.status_code == 200
    ordered = stages.json()
    assert [row["stage"] for row in ordered] == [
        "STORE",
        "PRODUCTION",
        "TESTING",
        "QUALITY",
        "DISPATCH",
    ]
    assert [row["sequence"] for row in ordered] == [1, 2, 3, 4, 5]
    assert ordered[0]["quantity_received"] == 10
    assert ordered[0]["department"] == "store"
    assert ordered[2]["department"] == "testing"
    assert ordered[3]["department"] == "quality"
    assert ordered[4]["department"] == "dispatch"

    unassigned = client.post(
        f"/api/v1/projects/{project_a['id']}/stage-progress",
        headers=auth_headers["other"],
        json={"stage": "STORE", "quantity_completed": 10},
    )
    assert unassigned.status_code == 403

    mismatch = client.post(
        f"/api/v1/projects/{project_a['id']}/stages/PRODUCTION/progress",
        headers=auth_headers["user"],
        json={"stage": "TESTING", "quantity_completed": 0},
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["code"] == "STAGE_MISMATCH"

    too_early = record_stage_progress(
        client,
        auth_headers["admin"],
        project_a["id"],
        "PRODUCTION",
        1,
        expect_status=422,
    )
    assert too_early["error"]["code"] == "QUANTITY_EXCEEDS_RECEIVED"

    store_a = record_stage_progress(client, auth_headers["admin"], project_a["id"], "STORE", 10)
    assert store_a["status"] == "IN_PRODUCTION"
    record_stage_progress(client, auth_headers["admin"], project_b["id"], "STORE", 90)

    partial = record_stage_progress(client, auth_headers["admin"], project_a["id"], "PRODUCTION", 5)
    assert partial["status"] == "IN_PRODUCTION"
    assert partial["bom_lines"][0]["quantity_required"] == 10
    decrease = record_stage_progress(
        client,
        auth_headers["admin"],
        project_a["id"],
        "PRODUCTION",
        4,
        expect_status=422,
    )
    assert decrease["error"]["code"] == "PROGRESS_DECREASE"

    production_complete = record_stage_progress(
        client, auth_headers["admin"], project_a["id"], "PRODUCTION", 10
    )
    assert production_complete["status"] == "TESTING"
    testing_stage = next(
        stage for stage in production_complete["stages"] if stage["stage"] == "TESTING"
    )
    assert testing_stage["quantity_received"] == 10

    department = client.get("/api/v1/projects/department-progress", headers=auth_headers["user"])
    assert department.status_code == 200
    rows = {row["department"]: row for row in department.json()}
    assert rows["store"]["quantity_received"] == 100
    assert rows["store"]["quantity_completed"] == 100
    assert rows["store"]["progress_percent"] == 100.0
    assert rows["store"]["project_count"] == 2
    # Raw quantities: 10 completed of 100 received, not the average of 100% and 0%.
    assert rows["production"]["quantity_received"] == 100
    assert rows["production"]["quantity_completed"] == 10
    assert rows["production"]["progress_percent"] == 10.0
    assert rows["production"]["project_count"] == 2
    assert rows["testing"]["quantity_received"] == 10
    assert rows["testing"]["quantity_completed"] == 0
    assert rows["testing"]["progress_percent"] == 0.0

    dashboard = client.get("/api/v1/dashboard", headers=auth_headers["user"])
    assert dashboard.status_code == 200, dashboard.text
    summary = dashboard.json()
    assert summary["stats"]["in_production"] == 1
    assert summary["stats"]["testing"] == 1
    dashboard_rows = {row["department"]: row for row in summary["department_progress"]}
    assert dashboard_rows["production"]["progress_percent"] == 10.0
    assert dashboard_rows["production"]["quantity_completed"] == 10
    assert dashboard_rows["production"]["quantity_received"] == 100


def test_rnd_assignee_manual_progress_and_signoff(client: TestClient, auth_headers, standard_users):
    user_id = str(standard_users["user"].id)
    other_id = str(standard_users["other"].id)

    missing_assignee = client.post(
        "/api/v1/projects",
        headers=auth_headers["admin"],
        json={
            "name": "Ambiguous R&D",
            "type": "RND",
            "members": [{"user_id": user_id}, {"user_id": other_id}],
        },
    )
    assert missing_assignee.status_code == 422

    created = client.post(
        "/api/v1/projects",
        headers=auth_headers["admin"],
        json={
            "name": "R&D Prototype",
            "type": "RND",
            "members": [],
            "assignee_id": user_id,
        },
    )
    assert created.status_code == 201, created.text
    project = created.json()
    assert project["status"] == "IN_PROGRESS"
    assert project["assignee"]["id"] == user_id
    assert [member["user"]["id"] for member in project["members"]] == [user_id]
    assert project["quantity"] == 1
    assert project["stages"] == []

    add_member = client.put(
        f"/api/v1/projects/{project['id']}/members",
        headers=auth_headers["admin"],
        json={"members": [{"user_id": user_id}, {"user_id": other_id}]},
    )
    assert add_member.status_code == 200, add_member.text

    first_log = client.post(
        f"/api/v1/projects/{project['id']}/progress-logs",
        headers=auth_headers["user"],
        json={"note": "Prototype assembled on the bench", "progress_percent": 30},
    )
    assert first_log.status_code == 201, first_log.text
    assert first_log.json()["stage"] is None
    assert first_log.json()["quantity_completed"] is None
    assert first_log.json()["progress_percent"] == 30

    admin_log = client.post(
        f"/api/v1/projects/{project['id']}/progress-logs",
        headers=auth_headers["admin"],
        json={"note": "Design review completed", "progress_percent": 45},
    )
    assert admin_log.status_code == 201, admin_log.text

    milestone_log = client.post(
        f"/api/v1/projects/{project['id']}/progress-logs",
        headers=auth_headers["user"],
        json={"note": "Enclosure prototype received from vendor"},
    )
    assert milestone_log.status_code == 201, milestone_log.text
    assert milestone_log.json()["progress_percent"] is None

    project_now = client.get(f"/api/v1/projects/{project['id']}", headers=auth_headers["user"])
    assert project_now.json()["progress_percent"] == 45

    other_member_log = client.post(
        f"/api/v1/projects/{project['id']}/progress-logs",
        headers=auth_headers["other"],
        json={"note": "Not the assigned person", "progress_percent": 60},
    )
    assert other_member_log.status_code == 403

    unassigned_log = client.post(
        f"/api/v1/projects/{project['id']}/progress-logs",
        headers=auth_headers["tester"],
        json={"note": "Not on the project", "progress_percent": 60},
    )
    assert unassigned_log.status_code == 403

    decrease = client.post(
        f"/api/v1/projects/{project['id']}/progress-logs",
        headers=auth_headers["user"],
        json={"note": "Rollback", "progress_percent": 40},
    )
    assert decrease.status_code == 422
    assert decrease.json()["error"]["code"] == "PROGRESS_DECREASE"

    full_progress = client.post(
        f"/api/v1/projects/{project['id']}/progress-logs",
        headers=auth_headers["user"],
        json={"note": "Finished", "progress_percent": 100},
    )
    assert full_progress.status_code == 422
    assert full_progress.json()["error"]["code"] == "PROGRESS_SIGN_OFF_REQUIRED"

    stage_attempt = client.post(
        f"/api/v1/projects/{project['id']}/progress-logs",
        headers=auth_headers["user"],
        json={"note": "Stage log", "stage": "STORE", "quantity_completed": 1},
    )
    assert stage_attempt.status_code == 422
    assert stage_attempt.json()["error"]["code"] == "STAGE_NOT_SUPPORTED"

    stage_progress_endpoint = client.post(
        f"/api/v1/projects/{project['id']}/stage-progress",
        headers=auth_headers["user"],
        json={"stage": "STORE", "quantity_completed": 1},
    )
    assert stage_progress_endpoint.status_code == 422
    assert stage_progress_endpoint.json()["error"]["code"] == "STAGE_NOT_SUPPORTED"

    user_complete = client.post(
        f"/api/v1/projects/{project['id']}/complete",
        headers=auth_headers["user"],
        json={"note": "Done"},
    )
    assert user_complete.status_code == 403

    completed = client.post(
        f"/api/v1/projects/{project['id']}/complete",
        headers=auth_headers["admin"],
        json={"note": "Signed off by R&D lead"},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "COMPLETED"
    assert completed.json()["progress_percent"] == 100

    late_log = client.post(
        f"/api/v1/projects/{project['id']}/progress-logs",
        headers=auth_headers["admin"],
        json={"note": "Too late", "progress_percent": 50},
    )
    assert late_log.status_code == 409
    assert late_log.json()["error"]["code"] == "PROJECT_COMPLETED"


def test_rnd_bom_attach_direct_components_and_purchase_status_preserved(
    client: TestClient, auth_headers, standard_users
):
    item_a = create_inventory_item(client, auth_headers["super"], sku="RND-DIRECT", quantity=5)
    item_b = create_inventory_item(client, auth_headers["super"], sku="RND-BOM", quantity=10)
    item_c = create_inventory_item(client, auth_headers["super"], sku="RND-PURCHASE", quantity=0)
    user_id = str(standard_users["user"].id)

    project = create_project(
        client,
        auth_headers["admin"],
        name="R&D Direct Components",
        member_ids=[user_id],
        bom=[(item_a["id"], 3)],
        project_type="RND",
    )
    assert project["status"] == "IN_PROGRESS"
    assert project["assignee"]["id"] == user_id
    assert len(project["bom_lines"]) == 1
    assert project["bom_lines"][0]["quantity_required"] == 3
    assert project["bom_lines"][0]["quantity_allocated"] == 3

    duplicate_template = create_bom(
        client,
        auth_headers["admin"],
        name="Duplicate R&D Template",
        components=[(item_a["id"], 1), (item_b["id"], 2)],
    )
    duplicate_attach = client.post(
        f"/api/v1/projects/{project['id']}/bom/attach",
        headers=auth_headers["admin"],
        json={"bom_id": duplicate_template["id"]},
    )
    assert duplicate_attach.status_code == 422
    assert duplicate_attach.json()["error"]["code"] == "DUPLICATE_BOM_ITEMS"

    template = create_bom(
        client,
        auth_headers["admin"],
        name="R&D Add-on Template",
        components=[(item_b["id"], 2), (item_c["id"], 4)],
    )
    attached = client.post(
        f"/api/v1/projects/{project['id']}/bom/attach",
        headers=auth_headers["admin"],
        json={"bom_id": template["id"]},
    )
    assert attached.status_code == 200, attached.text
    attached_body = attached.json()
    assert attached_body["status"] == "IN_PROGRESS"
    assert attached_body["bom_id"] == template["id"]
    lines = {line["item"]["sku"]: line for line in attached_body["bom_lines"]}
    assert set(lines) == {"RND-DIRECT", "RND-BOM", "RND-PURCHASE"}
    assert lines["RND-DIRECT"]["quantity_required"] == 3
    assert lines["RND-DIRECT"]["quantity_allocated"] == 3
    assert lines["RND-BOM"]["quantity_required"] == 2
    assert lines["RND-BOM"]["quantity_allocated"] == 2
    assert lines["RND-PURCHASE"]["quantity_required"] == 4
    assert lines["RND-PURCHASE"]["quantity_allocated"] == 0
    assert lines["RND-PURCHASE"]["quantity_shortage"] == 4

    attach_again = client.post(
        f"/api/v1/projects/{project['id']}/bom/attach",
        headers=auth_headers["admin"],
        json={"bom_id": template["id"]},
    )
    assert attach_again.status_code == 409
    assert attach_again.json()["error"]["code"] == "BOM_ALREADY_ATTACHED"

    combined_template = create_bom(
        client,
        auth_headers["admin"],
        name="R&D Combined Template",
        components=[(item_b["id"], 1)],
    )
    combined = client.post(
        "/api/v1/projects",
        headers=auth_headers["admin"],
        json={
            "name": "R&D Combined Sources",
            "type": "RND",
            "members": [{"user_id": user_id}],
            "bom_id": combined_template["id"],
            "components": [
                {"item_id": item_a["id"], "quantity_required": 2},
            ],
        },
    )
    assert combined.status_code == 201, combined.text
    combined_lines = {line["item"]["sku"]: line for line in combined.json()["bom_lines"]}
    assert set(combined_lines) == {"RND-DIRECT", "RND-BOM"}
    assert combined_lines["RND-DIRECT"]["quantity_required"] == 2
    assert combined_lines["RND-DIRECT"]["quantity_allocated"] == 2
    assert combined_lines["RND-BOM"]["quantity_allocated"] == 1

    duplicate_combined = client.post(
        "/api/v1/projects",
        headers=auth_headers["admin"],
        json={
            "name": "R&D Duplicate Combined",
            "type": "RND",
            "members": [{"user_id": user_id}],
            "bom_id": combined_template["id"],
            "components": [
                {"item_id": item_b["id"], "quantity_required": 2},
            ],
        },
    )
    assert duplicate_combined.status_code == 422
    assert duplicate_combined.json()["error"]["code"] == "DUPLICATE_BOM_ITEMS"

    request = create_purchase_request(client, auth_headers["user"], project["id"], item_c["id"])
    assert request["quantity"] == 4
    approved = client.post(
        f"/api/v1/purchase-requests/{request['id']}/approve",
        headers=auth_headers["admin"],
    )
    assert approved.status_code == 200, approved.text
    ordered = client.post(
        f"/api/v1/purchase-requests/{request['id']}/order",
        headers=auth_headers["admin"],
        json={"delay_reason": "Waiting for the PCB fab slot"},
    )
    assert ordered.status_code == 200, ordered.text

    paused = client.get(f"/api/v1/projects/{project['id']}", headers=auth_headers["user"])
    assert paused.status_code == 200
    assert paused.json()["status"] == "IN_PROGRESS"
    assert paused.json()["delay_reason"] == "Waiting for the PCB fab slot"
    assert paused.json()["paused_from_status"] is None

    delivered = client.post(
        f"/api/v1/purchase-requests/{request['id']}/deliver",
        headers=auth_headers["admin"],
    )
    assert delivered.status_code == 200, delivered.text
    assert delivered.json()["status"] == "DELIVERED"

    after_delivery = client.get(f"/api/v1/projects/{project['id']}", headers=auth_headers["user"])
    assert after_delivery.status_code == 200
    final_project = after_delivery.json()
    assert final_project["status"] == "IN_PROGRESS"
    assert final_project["paused_from_status"] is None
    final_lines = {line["item"]["sku"]: line for line in final_project["bom_lines"]}
    # Delivery adds stock to free inventory but does not auto-allocate it.
    assert final_lines["RND-PURCHASE"]["quantity_allocated"] == 0
    assert final_lines["RND-PURCHASE"]["quantity_shortage"] == 4
    stock = client.get(f"/api/v1/inventory/{item_c['id']}", headers=auth_headers["super"])
    assert stock.json()["quantity_available"] == 4

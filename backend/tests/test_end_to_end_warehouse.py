from datetime import datetime, timedelta, timezone
from io import BytesIO

from openpyxl import Workbook

from app.main import app
from app.crud.pallet_item_line import get_qc_summary_for_line
from app.models.location import Location
from app.models.pallet import Pallet, PalletStatus
from app.models.pallet_item_line import PalletItemLine
from app.models.qc_release import QCAllocation, QCReversal
from app.models.transaction import Transaction


def dashboard(client, headers):
    response = client.get("/dashboard/", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def assert_reconciled(snapshot):
    assert snapshot["reconciliation"]["status_counts_reconcile"] is True
    assert snapshot["rack_reconciliation"]["reconciles"] is True


def qc_workbook(rows):
    workbook = Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(row)
    stream = BytesIO()
    workbook.save(stream)
    workbook.close()
    return stream.getvalue()


def test_receiving_to_transfer_full_multiline_workflow(client, auth):
    warehouse = auth("warehouse")
    forklift = auth("forklift")
    qc = auth("qc")
    supervisor = auth("supervisor")

    initial = dashboard(client, supervisor)
    assert_reconciled(initial)
    initial_transactions = client.get("/transactions/", headers=supervisor)
    assert initial_transactions.status_code == 200

    registration = client.post("/pallets/", headers=warehouse, json={
        "pallet_id": "E2E-MULTI-01",
        "load_number": "E2E-LOAD-01",
        "load_type": "STORAGE",
        "item_lines": [
            {"item_code": "SKU-STERILE", "control_number": "411001", "batch_number": "B-A", "quantity": 30},
            {"item_code": "SKU-STERILE", "control_number": "411001", "batch_number": "B-A2", "quantity": 20},
            {"item_code": "SKU-NONSTERILE", "control_number": "311002", "batch_number": "B-B", "quantity": 20},
        ],
    })
    assert registration.status_code == 200, registration.text
    pallet_id = registration.json()["id"]
    received_dashboard = dashboard(client, supervisor)
    assert_reconciled(received_dashboard)
    assert received_dashboard["metrics"]["total_pallets"] == initial["metrics"]["total_pallets"] + 1
    duplicate_id = client.post("/pallets/", headers=warehouse, json={"pallet_id": "E2E-MULTI-01", "load_type": "STORAGE"})
    assert duplicate_id.status_code == 400
    invalid_scan = client.post("/pallets/scan", headers=warehouse, json={"pallet_id": "E2E-NOT-FOUND"})
    assert invalid_scan.status_code == 404

    assert client.post("/pallets/scan", headers=warehouse, json={"pallet_id": "E2E-MULTI-01"}).status_code == 200
    assert client.post("/pallets/wrap", headers=warehouse, json={"pallet_id": "E2E-MULTI-01"}).status_code == 200
    ready = client.post("/pallets/ready-putaway", headers=warehouse, json={"pallet_id": "E2E-MULTI-01"})
    assert ready.status_code == 200, ready.text
    assigned_qr = ready.json()["assigned_location"]["qr_code_value"]
    invalid_putaway_scan = client.post("/pallets/putaway", headers=forklift, json={"pallet_id": "E2E-MULTI-01", "scanned_location_qr": "INVALID-QR"})
    assert invalid_putaway_scan.status_code == 404
    putaway = client.post("/pallets/putaway", headers=forklift, json={"pallet_id": "E2E-MULTI-01", "scanned_location_qr": assigned_qr})
    assert putaway.status_code == 200, putaway.text
    location_id = putaway.json()["current_location_id"]
    putaway_dashboard = dashboard(client, supervisor)
    assert_reconciled(putaway_dashboard)
    assert putaway_dashboard["metrics"]["occupied_racks"] == received_dashboard["metrics"]["occupied_racks"] + 1

    incomplete_qc = client.post("/qc/import", headers=qc, params={
        "data": "Control Number,Product Code,Release Code,Quantity\n411001,SKU-STERILE,REL-BAD,not-a-number",
    })
    assert incomplete_qc.status_code == 200
    assert incomplete_qc.json()["skipped_records"] == 1
    assert incomplete_qc.json()["errors"]

    partial_xlsx = qc_workbook([
        ["Control Number", "Product Code", "Release Code", "Quantity"],
        [411001, "SKU-STERILE", "REL-A", 50],
        [311002, "SKU-NONSTERILE", "REL-B", 10],
    ])
    imported = client.post("/qc/import/csv", headers=qc, files={"file": ("qc.xlsx", partial_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert imported.status_code == 200, imported.text
    assert imported.json()["allocated_records"] == 3
    partial_dashboard = dashboard(client, supervisor)
    assert_reconciled(partial_dashboard)
    assert partial_dashboard["metrics"]["partially_released"] == 1

    item_lines = client.get(f"/pallets/{pallet_id}/item-lines", headers=qc)
    assert item_lines.status_code == 200
    assert [line["qc_summary"]["released_qty"] for line in item_lines.json()["item_lines"]] == [30, 20, 10]
    status_after_partial = client.get(f"/pallets/{pallet_id}", headers=supervisor).json()["operational_status"]
    assert status_after_partial == "PARTIALLY RELEASED"
    premature = client.post("/pallets/dispatch", headers=warehouse, json={"pallet_id": "E2E-MULTI-01"})
    assert premature.status_code == 400

    duplicate_import = client.post("/qc/import/csv", headers=qc, files={"file": ("qc.xlsx", partial_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert duplicate_import.status_code == 200, duplicate_import.text
    with app.state.testing_session() as db:
        assert db.query(QCAllocation).join(PalletItemLine).filter(PalletItemLine.pallet_id == pallet_id).count() == 3

    complete_xlsx = qc_workbook([
        ["Control Number", "Product Code", "Release Code", "Quantity"],
        [311002, "SKU-NONSTERILE", "REL-B", 20],
    ])
    completed_import = client.post("/qc/import/csv", headers=qc, files={"file": ("qc.xlsx", complete_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert completed_import.status_code == 200, completed_import.text
    qc_complete_dashboard = dashboard(client, supervisor)
    assert_reconciled(qc_complete_dashboard)
    assert qc_complete_dashboard["metrics"]["waiting_hold"] == 1
    with app.state.testing_session() as db:
        pallet = db.query(Pallet).filter_by(pallet_id="E2E-MULTI-01").one()
        pallet.received_datetime = datetime.now(timezone.utc) - timedelta(hours=47)
        db.commit()
    status_waiting = client.get(f"/pallets/{pallet_id}", headers=supervisor)
    assert status_waiting.status_code == 200
    assert status_waiting.json()["operational_status"] == "WAITING FOR HOLD TIME"
    premature_hold = client.post("/pallets/dispatch", headers=warehouse, json={"pallet_id": "E2E-MULTI-01"})
    assert premature_hold.status_code == 400

    with app.state.testing_session() as db:
        pallet = db.query(Pallet).filter_by(pallet_id="E2E-MULTI-01").one()
        pallet.received_datetime = datetime.now(timezone.utc) - timedelta(hours=49)
        db.commit()
    status_ready = client.get(f"/pallets/{pallet_id}", headers=supervisor)
    assert status_ready.status_code == 200
    assert status_ready.json()["operational_status"] == "READY TO TRANSFER"
    before_dispatch = dashboard(client, supervisor)
    assert_reconciled(before_dispatch)
    assert before_dispatch["metrics"]["occupied_racks"] == initial["metrics"]["occupied_racks"] + 1

    dispatched = client.post("/pallets/dispatch", headers=warehouse, json={"pallet_id": "E2E-MULTI-01"})
    assert dispatched.status_code == 200, dispatched.text
    assert dispatched.json()["status"] == "DISPATCHED"
    duplicate_dispatch = client.post("/pallets/dispatch", headers=warehouse, json={"pallet_id": "E2E-MULTI-01"})
    assert duplicate_dispatch.status_code == 400

    with app.state.testing_session() as db:
        pallet = db.query(Pallet).filter_by(pallet_id="E2E-MULTI-01").one()
        location = db.get(Location, location_id)
        assert pallet.current_location_id is None
        assert location.occupied is False
        dispatch_events = db.query(Transaction).filter_by(pallet_id=pallet.id, action="DISPATCHED").all()
        assert len(dispatch_events) == 1
        assert dispatch_events[0].from_location_id == location_id
        assert dispatch_events[0].user_id is not None
        action_count_before_refresh = db.query(Transaction).filter_by(pallet_id=pallet.id).count()

    after_dispatch = dashboard(client, supervisor)
    refreshed_pallets = client.get("/pallets/", headers=supervisor)
    refreshed_transactions = client.get("/transactions/", headers=supervisor)
    assert refreshed_pallets.status_code == refreshed_transactions.status_code == 200
    assert after_dispatch["metrics"]["transferred"] == 1
    assert after_dispatch["metrics"]["occupied_racks"] == initial["metrics"]["occupied_racks"]
    assert_reconciled(after_dispatch)
    with app.state.testing_session() as db:
        pallet = db.query(Pallet).filter_by(pallet_id="E2E-MULTI-01").one()
        assert db.query(Transaction).filter_by(pallet_id=pallet.id).count() == action_count_before_refresh


def test_missing_control_number_cannot_be_transferred(client, auth):
    warehouse = auth("warehouse")
    response = client.post("/pallets/", headers=warehouse, json={
        "pallet_id": "E2E-MISSING-CONTROL",
        "load_type": "STORAGE",
        "item_lines": [{"item_code": "SKU-INVALID", "control_number": "", "quantity": 5}],
    })
    assert response.status_code == 200, response.text
    blocked = client.post("/pallets/dispatch", headers=warehouse, json={"pallet_id": "E2E-MISSING-CONTROL"})
    assert blocked.status_code == 400


def test_qc_operator_can_reverse_and_correct_an_allocation(client, auth):
    warehouse = auth("warehouse")
    qc = auth("qc")
    registration = client.post("/pallets/", headers=warehouse, json={
        "pallet_id": "E2E-QC-REVERSAL-01",
        "load_type": "STORAGE",
        "item_lines": [{"item_code": "SKU-REVERSAL", "control_number": "311901", "quantity": 100}],
    })
    assert registration.status_code == 200, registration.text
    pallet = registration.json()
    imported = client.post("/qc/import", headers=qc, params={
        "data": "Control Number,Product Code,Release Code,Quantity\n311901,SKU-REVERSAL,REL-REVERSAL-01,100",
    })
    assert imported.status_code == 200, imported.text
    assert imported.json()["allocated_records"] == 1

    line_response = client.get(f"/pallets/{pallet['id']}/item-lines", headers=qc)
    line = line_response.json()["item_lines"][0]
    allocation = line["allocations"][0]
    reversed_response = client.post(
        f"/pallets/{pallet['id']}/item-lines/{line['id']}/allocations/{allocation['id']}/reverse",
        headers=qc,
        json={"quantity": 30, "reason": "Correct received quantity"},
    )
    assert reversed_response.status_code == 200, reversed_response.text
    assert reversed_response.json()["qc_summary"]["released_qty"] == 70
    assert reversed_response.json()["operational_status"] == "PARTIALLY RELEASED"

    excessive = client.post(
        f"/pallets/{pallet['id']}/item-lines/{line['id']}/allocations/{allocation['id']}/reverse",
        headers=qc,
        json={"quantity": 71, "reason": "Must not exceed allocation"},
    )
    assert excessive.status_code == 409

    corrected = client.post("/qc/import", headers=qc, params={
        "data": "Control Number,Product Code,Release Code,Quantity\n311901,SKU-REVERSAL,REL-REVERSAL-01,100",
    })
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["allocated_records"] == 1
    with app.state.testing_session() as db:
        item_line = db.query(PalletItemLine).filter_by(pallet_id=pallet["id"]).one()
        summary = get_qc_summary_for_line(db, item_line)
        assert summary["released_qty"] == 100
        assert db.query(QCAllocation).filter_by(pallet_item_line_id=item_line.id).count() == 2
        reversal = db.query(QCReversal).join(QCAllocation).filter(QCAllocation.pallet_item_line_id == item_line.id).one()
        assert reversal.quantity == 30
        audit = db.query(Transaction).filter_by(pallet_id=pallet["id"], action="QC_ALLOCATION_REVERSED").one()
        assert audit.notes == "Correct received quantity"

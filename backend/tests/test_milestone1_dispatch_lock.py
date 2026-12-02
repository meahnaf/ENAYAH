from datetime import datetime, timedelta, timezone
from app.models.pallet import Pallet, PalletStatus
from app.models.pallet_item_line import PalletItemLine
from app.models.qc_release import QCRelease, QCAllocation
from sqlalchemy import text


def test_dispatch_concurrent_prevention(client, auth, db_session):
    """Test: Two concurrent dispatch requests - only one should succeed."""
    # Create pallet with completed QC and hold
    fifty_hours_ago = datetime.now(timezone.utc) - timedelta(hours=50)
    
    pallet = Pallet(
        pallet_id="PAL-CONCURRENT-1",
        load_type="STORAGE",
        received_datetime=fifty_hours_ago,
        status=PalletStatus.RELEASED
    )
    db_session.add(pallet)
    db_session.flush()
    line = PalletItemLine(pallet_id=pallet.id, control_number="311010", item_code="ITEM-A", quantity=1)
    db_session.add(line)
    db_session.flush()
    release = QCRelease(control_number="311010", item_code="ITEM-A", released_quantity=1)
    db_session.add(release)
    db_session.flush()
    db_session.add(QCAllocation(qc_release_id=release.id, pallet_item_line_id=line.id, quantity=1))
    db_session.commit()
    
    # First dispatch
    headers = auth("warehouse")
    dispatch1 = client.post("/pallets/dispatch", headers=headers, json={"pallet_id": "PAL-CONCURRENT-1"})
    assert dispatch1.status_code == 200
    assert dispatch1.json()["status"] == "DISPATCHED"
    
    # Second dispatch (should fail due to DISPATCHED status)
    dispatch2 = client.post("/pallets/dispatch", headers=headers, json={"pallet_id": "PAL-CONCURRENT-1"})
    assert dispatch2.status_code == 400
    assert "already been dispatched" in dispatch2.json()["detail"]


def test_dispatch_blocks_incomplete_qc(client, auth, db_session):
    """Test: Dispatch blocked when item line is not fully QC released."""
    # Create pallet with completed hold
    fifty_hours_ago = datetime.now(timezone.utc) - timedelta(hours=50)
    
    pallet = Pallet(
        pallet_id="PAL-INCOMPLETE-QC-1",
        load_type="STORAGE",
        received_datetime=fifty_hours_ago,
        status=PalletStatus.RELEASED
    )
    db_session.add(pallet)
    db_session.flush()
    
    # Add item line
    line = PalletItemLine(
        pallet_id=pallet.id,
        control_number="411010",
        item_code="ITEM-A",
        quantity=46
    )
    db_session.add(line)
    
    # Add partial QC release (only 23 of 46)
    qc = QCRelease(control_number="411010", item_code="ITEM-A", released_quantity=23)
    db_session.add(qc)
    db_session.commit()
    
    # Attempt dispatch (should fail due to incomplete QC)
    headers = auth("warehouse")
    dispatch = client.post("/pallets/dispatch", headers=headers, json={"pallet_id": "PAL-INCOMPLETE-QC-1"})
    assert dispatch.status_code == 400
    assert "not eligible for dispatch" in dispatch.json()["detail"]


def test_dispatch_blocks_incomplete_hold(client, auth, db_session):
    """Test: Dispatch blocked when hold period not complete."""
    # Create pallet only 1 hour ago (hold not complete)
    one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
    
    pallet = Pallet(
        pallet_id="PAL-INCOMPLETE-HOLD-1",
        load_type="STORAGE",
        received_datetime=one_hour_ago,
        status=PalletStatus.RELEASED
    )
    db_session.add(pallet)
    db_session.flush()
    
    # Add item line
    line = PalletItemLine(
        pallet_id=pallet.id,
        control_number="411010",
        item_code="ITEM-A",
        quantity=23
    )
    db_session.add(line)
    
    # Add full QC release
    qc = QCRelease(control_number="411010", item_code="ITEM-A", released_quantity=23)
    db_session.add(qc)
    db_session.commit()
    
    # Attempt dispatch (should fail due to incomplete hold)
    headers = auth("warehouse")
    dispatch = client.post("/pallets/dispatch", headers=headers, json={"pallet_id": "PAL-INCOMPLETE-HOLD-1"})
    assert dispatch.status_code == 400
    assert "not eligible for dispatch" in dispatch.json()["detail"]

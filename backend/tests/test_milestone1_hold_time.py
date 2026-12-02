from datetime import datetime, timedelta, timezone
from app.models.pallet import Pallet, PalletStatus
from app.models.pallet_item_line import PalletItemLine
from app.models.qc_release import QCRelease, QCAllocation
from app.crud.pallet import check_dispatch_eligibility, get_hold_period_hours


def test_sterile_control_48_hour_hold(db_session):
    """Test: Control number starting with 4 requires 48 hours."""
    # Verify hold period function
    assert get_hold_period_hours("411010") == 48
    assert get_hold_period_hours("412345") == 48
    assert get_hold_period_hours("400000") == 48


def test_non_sterile_control_12_hour_hold(db_session):
    """Test: Control number not starting with 4 requires 12 hours."""
    assert get_hold_period_hours("311010") == 12
    assert get_hold_period_hours("511010") == 12
    assert get_hold_period_hours("111010") == 12
    assert get_hold_period_hours("") is None


def test_mixed_pallet_hold_time(db_session):
    """Test: Mixed pallet requires longest hold period (48 hours for any sterile line)."""
    # Create pallet with mixed controls
    pallet = Pallet(
        pallet_id="PAL-MIXED-1",
        load_type="STORAGE",
        received_datetime=datetime.now(timezone.utc)
    )
    db_session.add(pallet)
    db_session.flush()
    
    # Add sterile line (48 hours)
    line1 = PalletItemLine(
        pallet_id=pallet.id,
        control_number="411010",
        item_code="ITEM-A",
        quantity=23
    )
    db_session.add(line1)
    
    # Add non-sterile line (12 hours)
    line2 = PalletItemLine(
        pallet_id=pallet.id,
        control_number="311010",
        item_code="ITEM-B",
        quantity=19
    )
    db_session.add(line2)
    
    # Add QC releases
    qc1 = QCRelease(control_number="411010", item_code="ITEM-A", released_quantity=23)
    qc2 = QCRelease(control_number="311010", item_code="ITEM-B", released_quantity=19)
    db_session.add_all([qc1, qc2])
    db_session.commit()
    db_session.add_all([
        QCAllocation(qc_release_id=qc1.id, pallet_item_line_id=line1.id, quantity=23),
        QCAllocation(qc_release_id=qc2.id, pallet_item_line_id=line2.id, quantity=19),
    ])
    db_session.commit()
    
    # Check eligibility immediately (should fail due to hold time)
    eligibility = check_dispatch_eligibility(db_session, pallet)
    assert eligibility["eligible"] == False
    assert "Hold period not complete" in eligibility["reason"]
    assert len(eligibility["hold_incomplete_lines"]) == 2  # Both lines incomplete


def test_dispatch_eligibility_with_control_based_hold(db_session):
    """Test: Dispatch eligibility uses per-line hold periods based on control numbers."""
    # Create pallet 47 hours ago (almost past sterile hold)
    forty_seven_hours_ago = datetime.now(timezone.utc) - timedelta(hours=47)
    
    pallet = Pallet(
        pallet_id="PAL-HOLD-TEST-1",
        load_type="STORAGE",
        received_datetime=forty_seven_hours_ago
    )
    db_session.add(pallet)
    db_session.flush()
    
    # Add sterile line (needs 48 hours, still incomplete)
    line = PalletItemLine(
        pallet_id=pallet.id,
        control_number="411010",
        item_code="ITEM-A",
        quantity=23
    )
    db_session.add(line)
    
    # Add QC release
    qc = QCRelease(control_number="411010", item_code="ITEM-A", released_quantity=23)
    db_session.add(qc)
    db_session.commit()
    db_session.add(QCAllocation(qc_release_id=qc.id, pallet_item_line_id=line.id, quantity=23))
    db_session.commit()
    
    # Check eligibility - should fail due to 1 hour remaining on sterile hold
    eligibility = check_dispatch_eligibility(db_session, pallet)
    assert eligibility["eligible"] == False
    assert eligibility["hold_incomplete_lines"][0]["hours_required"] == 48
    assert eligibility["hold_incomplete_lines"][0]["hours_elapsed"] >= 47


def test_non_sterile_eligible_after_12_hours(db_session):
    """Test: Non-sterile pallet eligible after 12 hours."""
    # Create pallet 13 hours ago (past non-sterile hold)
    thirteen_hours_ago = datetime.now(timezone.utc) - timedelta(hours=13)
    
    pallet = Pallet(
        pallet_id="PAL-HOLD-TEST-2",
        load_type="STORAGE",
        status=PalletStatus.IN_RACK_HOLD,
        received_datetime=thirteen_hours_ago
    )
    db_session.add(pallet)
    db_session.flush()
    
    # Add non-sterile line (needs 12 hours)
    line = PalletItemLine(
        pallet_id=pallet.id,
        control_number="311010",
        item_code="ITEM-A",
        quantity=23
    )
    db_session.add(line)
    
    # Add QC release
    qc = QCRelease(control_number="311010", item_code="ITEM-A", released_quantity=23)
    db_session.add(qc)
    db_session.commit()
    db_session.add(QCAllocation(qc_release_id=qc.id, pallet_item_line_id=line.id, quantity=23))
    db_session.commit()
    
    # Check eligibility - should pass (12 hour hold complete)
    eligibility = check_dispatch_eligibility(db_session, pallet)
    assert eligibility["eligible"] == True
    assert eligibility["hold_complete"] == True

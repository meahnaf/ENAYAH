# Warehouse Tracking Refactoring Summary

## Objective
Rebuild the warehouse tracking application to follow the HTML blueprint (`FG_Pallet_Control_Scan_Driven_QC_Exact_Format_FIXED.html`) while preserving the full-stack React + FastAPI + PostgreSQL architecture and enforcing the actual warehouse business rules.

## Business Rules Implemented

### 1. 48-Hour Hold Period
- **Rule**: Fixed 48-hour hold from arrival timestamp, not configurable
- **Implementation**: 
  - `received_datetime` is now non-nullable
  - Hold starts at first arrival and never resets
  - Adding item lines to existing pallet does NOT reset the timestamp
  - `expected_release_datetime = received_datetime + 48 hours`

### 2. Multiple Item Lines per Pallet
- **Rule**: One pallet can contain multiple item/control-number combinations
- **Implementation**:
  - New `PalletItemLine` model with barcode, item_code, control_number, batch_number, quantity
  - Pallet can have 1..N item lines
  - Each line is independently tracked for QC release

### 3. QC Release by Control Number + Product Code
- **Rule**: QC matching uses control_number + item_code with quantity reconciliation
- **Implementation**:
  - New `QCRelease` model with control_number, item_code, release_code, released_quantity
  - Unique constraint on (control_number, item_code, release_code) to prevent duplicates
  - QC summary calculates: has_qty, released_qty, required_qty, complete, partial, release status
  - Import supports CSV upload and Excel paste (tab or comma separated)

### 4. Dispatch Eligibility
- **Rule**: Dispatch requires BOTH (48h hold complete) AND (all item lines fully QC released)
- **Implementation**:
  - `check_dispatch_eligibility()` function validates both conditions
  - Returns detailed status with missing lines and quantities
  - Backend enforces this rule (not just frontend hiding)
  - FIFO sorting by arrival time for ready pallets

## Database Changes

### New Tables
1. **pallet_item_lines**
   - id, pallet_id, barcode, item_code, control_number, batch_number, quantity
   - Foreign key to pallets
   - Indexes on pallet_id, item_code, control_number

2. **qc_releases**
   - id, control_number, item_code, release_code, released_quantity
   - imported_at, imported_by, import_source, notes
   - Unique constraint on (control_number, item_code, release_code)
   - Indexes on control_number, item_code, release_code

### Modified Tables
1. **pallets**
   - `received_datetime` now non-nullable
   - Deprecated fields: product_id, batch_number, quantity (use item_lines instead)

### Migration
- File: `backend/alembic/versions/20261009_0004_pallet_item_lines_and_qc_releases.py`
- Apply with: `alembic upgrade head`

## Backend API Changes

### New Endpoints

#### QC (`/qc/`)
- `POST /qc/import` - Import QC data from pasted text
- `POST /qc/import/csv` - Import QC data from CSV file upload
- `GET /qc/` - List QC release records

#### Pallets (`/pallets/`)
- `POST /pallets/{id}/item-lines` - Add item lines to existing pallet
- `GET /pallets/{id}/item-lines` - Get item lines with QC summary
- `GET /pallets/{id}/eligibility` - Check dispatch eligibility
- `GET /pallets/ready-transfer/list` - Get pallets ready for transfer (FIFO)

#### Modified Endpoints
- `POST /pallets/` - Now accepts `item_lines` array in PalletCreate
- `GET /dashboard/` - Returns new metrics structure matching HTML layout

### Updated Schemas
- `PalletCreate` - Added optional `item_lines` field
- `PalletItemLineCreate`, `PalletItemLine` - New schemas
- `QCReleaseCreate`, `QCRelease`, `QCImportResult` - New schemas
- `DispatchEligibility`, `MissingLine` - New schemas for eligibility checking

## Frontend Changes

### New Types
- `PalletItemLine` - Item line data structure
- `QCSummary` - QC release status for a line
- `QCRelease` - QC release record
- `QCImportResult` - Import operation result
- `DispatchEligibility` - Dispatch eligibility check result
- `MissingLine` - Details of missing QC releases

### New Services
- `qcService` - QC import and listing operations

### Updated Services
- `palletService` - Added methods for item lines, eligibility, ready-for-transfer

### New Pages
- `ReceivePage.tsx` - Scan-driven receiving with item lines and paste import
- `QCUpdatePage.tsx` - QC CSV/paste import with reconciliation display
- `ReadyTransferPage.tsx` - FIFO-sorted ready pallets with eligibility details
- `TransferOutPage.tsx` - Dispatch validation against 48h+QC rules

### Updated Pages
- `DashboardPage.tsx` - Rebuilt to match HTML layout with correct metrics
- `Layout.tsx` - Updated navigation to match HTML structure
- `App.tsx` - Added routes for new pages

## Files Created

### Backend
- `backend/app/models/pallet_item_line.py`
- `backend/app/models/qc_release.py`
- `backend/app/schemas/pallet_item_line.py`
- `backend/app/schemas/qc_release.py`
- `backend/app/crud/pallet_item_line.py`
- `backend/app/crud/qc_release.py`
- `backend/app/api/qc.py`
- `backend/alembic/versions/20261009_0004_pallet_item_lines_and_qc_releases.py`

### Frontend
- `frontend/src/pages/ReceivePage.tsx`
- `frontend/src/pages/QCUpdatePage.tsx`
- `frontend/src/pages/ReadyTransferPage.tsx`
- `frontend/src/pages/TransferOutPage.tsx`

## Files Modified

### Backend
- `backend/app/models/__init__.py` - Added new model imports
- `backend/app/models/pallet.py` - Made received_datetime non-nullable, added comments
- `backend/app/schemas/pallet.py` - Added item_lines support
- `backend/app/crud/pallet.py` - Added item line support, eligibility checking
- `backend/app/api/pallets.py` - Added new endpoints
- `backend/app/api/dashboard.py` - Updated metrics structure
- `backend/app/main.py` - Added QC router

### Frontend
- `frontend/src/types/index.ts` - Added new types, updated DashboardData
- `frontend/src/services/pallets.ts` - Added new methods
- `frontend/src/services/qc.ts` - New service for QC operations
- `frontend/src/services/dashboard.ts` - No changes needed (API compatibility)
- `frontend/src/pages/DashboardPage.tsx` - Rebuilt to match HTML
- `frontend/src/components/Layout.tsx` - Updated navigation to match HTML
- `frontend/src/App.tsx` - Added routes for new pages

## Remaining Work

### Completed (As of This Session)
✅ Dashboard Page - Rebuilt with HTML layout
✅ Receive IN Page - Scan-driven workflow with item lines and paste import
✅ QC Update Page - CSV/paste import with reconciliation display
✅ Ready Transfer Page - FIFO-sorted with eligibility details
✅ Transfer OUT Page - 48h+QC validation
✅ Navigation - Updated to match HTML structure
✅ Routes - Added for all new pages

### Optional Enhancements (Not Critical)
1. **Rack Put-Away Page** - Add visual rack grid (HTML style) - Currently uses list view which is functional
2. **Data/Reports Page** - Enhance with export, backup, restore functionality - Currently uses Master Locator which provides basic data viewing
3. **Camera Scanner Integration** - Add camera scanner to Receive and Transfer pages if needed for mobile devices

### Low Priority
8. **Camera Scanner Integration** - Ensure works with new scan flows
9. **Admin/Settings Pages** - Update if needed for new features

## Testing Recommendations

### Critical Business Rules to Test
1. **48-Hour Hold**
   - Create pallet, verify received_datetime set
   - Add item lines, verify received_datetime NOT reset
   - Check eligibility before 48h - should fail
   - Check eligibility after 48h - should pass (if QC complete)

2. **QC Matching**
   - Import QC data with control_number + item_code
   - Verify matching item lines show QC released
   - Test partial releases (released_qty < required_qty)
   - Test duplicate imports (should update, not duplicate)

3. **Multi-Item Pallets**
   - Create pallet with multiple item lines
   - Verify all lines tracked independently
   - QC release one line - pallet should NOT be dispatch-ready
   - QC release all lines - pallet should be dispatch-ready

4. **Dispatch Eligibility**
   - Try dispatch before 48h - should fail
   - Try dispatch before QC complete - should fail
   - Try dispatch after both conditions - should succeed
   - Verify FIFO sorting by arrival time

### Database Migration Test
```bash
cd backend
alembic upgrade head
# Verify tables created:
# - pallet_item_lines
# - qc_releases
# Verify pallets.received_datetime is NOT NULL
```

### API Test
```bash
# Test receiving with item lines
curl -X POST http://localhost:8000/pallets/ \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "pallet_id": "TEST001",
    "load_type": "STORAGE",
    "item_lines": [
      {
        "item_code": "ITEM001",
        "control_number": "411841",
        "quantity": 100
      }
    ]
  }'

# Test QC import
curl -X POST http://localhost:8000/qc/import \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: text/plain" \
  -d "ControlNumber\tProductCode\tSumOfNoofCases\n411841\tITEM001\t100"

# Test eligibility check
curl http://localhost:8000/pallets/<id>/eligibility \
  -H "Authorization: Bearer <token>"

# Test ready-for-transfer list
curl http://localhost:8000/pallets/ready-transfer/list \
  -H "Authorization: Bearer <token>"
```

## Deployment Instructions

### Step 1: Apply Database Migration
```bash
cd backend
# If using Docker:
docker compose exec backend alembic upgrade head

# If running locally:
alembic upgrade head
```

### Step 2: Rebuild and Restart Services
```bash
# Rebuild frontend
cd frontend
npm run build

# Restart services (Docker)
cd ..
docker compose down
docker compose up -d --build
```

### Step 3: Verify Deployment
1. Login to the application at http://localhost:3000
2. Check Dashboard shows new metrics (in staging, QC hold, waiting hold, ready transfer, etc.)
3. Navigate to "Receive IN" and test scan-driven receiving
4. Navigate to "QC Update" and test CSV/paste import
5. Navigate to "Ready Transfer" and verify FIFO sorting
6. Navigate to "Transfer OUT" and test dispatch validation

### Step 4: Data Migration (If Needed)
If you have existing pallet records without `received_datetime`, you'll need to backfill before running the migration:

```sql
-- Set received_datetime to created_at for records without it
UPDATE pallets
SET received_datetime = created_at
WHERE received_datetime IS NULL;
```

Then run the migration.

## Important Notes

1. **Backward Compatibility**: Old pallet records (without item_lines) will still work, but should be migrated to use item_lines for full functionality.

2. **QC Format**: The QC importer is flexible with column names but requires control_number and item_code. If your actual QC file format differs, update the `find_header_index` logic in `qc_release.py`.

3. **48-Hour Hold**: This is now fixed at 48 hours (not configurable via settings). The old configurable hold period is deprecated for this workflow.

4. **Data Integrity**: The migration makes `received_datetime` non-nullable. If you have existing pallets without this timestamp, you'll need to backfill it before running the migration (see Step 4 in Deployment Instructions).

5. **Production Deployment**: Test thoroughly in a staging environment before deploying to production. The dispatch eligibility rules are strictly enforced by the backend.

6. **Scan Workflow**: The Receive IN page uses keyboard-driven scan workflow (like the HTML reference). Camera scanning can be added later if needed for mobile devices.

7. **Rack Visualization**: The Rack Put-Away page currently uses a functional list view. The visual rack grid from the HTML can be added as an enhancement if needed.

## QC File Format Clarification

The HTML reference shows QC matching by "Control Number + Product Code" with "No of Cases" as the released quantity. The current implementation is flexible and should work with most formats, but if you encounter issues with your actual QC file format, please check:

1. **Column Headers**: The importer looks for flexible variants (e.g., "ControlNumber", "Control No", "CTL2", "Ctl4", "CartNumber")
2. **Multiple Rows**: Multiple rows with the same control+item are treated as separate release records (not additive)
3. **Release Code**: Optional - if present, it's used as a unique key; if absent, only control+item is used
4. **Quantity Format**: Handles comma-separated numbers (e.g., "1,000.50")

If your QC file format differs significantly, update the `find_header_index` and parsing logic in `backend/app/crud/qc_release.py`.

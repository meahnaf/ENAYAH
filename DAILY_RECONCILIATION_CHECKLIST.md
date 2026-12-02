# Daily Warehouse Reconciliation Checklist

**Date/shift:** ____________________  **Warehouse:** ____________________  **Supervisor:** ____________________

Record counts from the application and the corresponding source/physical check. Investigate and document every difference before shift close. Do not edit database rows or delete history to make totals match.

## Start of shift

- [ ] Confirm application health and sign in with an individual account.
- [ ] Check dashboard totals and exceptions; note unresolved items and carry-over pallets.
- [ ] Compare active rack occupancy in **Master Locator** with a physical walk of occupied slots. Check that one pallet maps to one active location and each location to at most one pallet.
- [ ] Check that active rack/location labels are legible and scan to the displayed location.
- [ ] Confirm receiving, QC, forklift and supervisor coverage for this shift.

## During operations

- [ ] For each received pallet, compare pallet ID, every item line, quantity and Control Number to source paperwork.
- [ ] Verify each put-away/move/removal in Master Locator and confirm operator, reason and movement history.
- [ ] For each QC upload, record source filename, uploader and import result. Check duplicate/error/pending rows and review allocation against the correct active pallet lines.
- [ ] For partial releases and reversals, confirm the effective allocation, required reason and preserved original/reversal history.
- [ ] Review **WAITING FOR HOLD TIME**, **PARTIALLY RELEASED**, **QC HOLD**, and exception pallets. Do not alter original receiving times or bypass controls.
- [ ] Before dispatch, confirm **READY TO TRANSFER**; after dispatch, confirm **TRANSFERRED OUT**, a single dispatch transaction, and released rack occupancy.

## Shift close reconciliation

- [ ] Dashboard pallet count equals the count of in-scope pallet records, with mutually exclusive operational status categories and documented exceptions.
- [ ] Ready-to-transfer list equals pallets shown as ready by the dashboard/API; investigate any mismatch before dispatch.
- [ ] Rack occupancy total equals active pallet locations and the physical occupied-slot count. Record vacant/occupied discrepancies by location and pallet ID.
- [ ] Dispatch count from transaction history equals the shift dispatch log/source documents. Check for duplicate attempts and confirm each dispatched pallet has no active rack occupancy.
- [ ] QC imports, allocations, pending quantities and reversals reconcile to QC source files and corrections. Keep original source files in the approved quality record location.
- [ ] Confirm no inactive line received new QC allocation and no inactive/invalid-control line was used to make a pallet transferable.
- [ ] Review duplicate IDs/barcodes, invalid scans, missing controls, incomplete QC, occupied-slot conflicts, and failed operations. Assign an owner and disposition for each exception.
- [ ] Refresh dashboard and lists; confirm read-only viewing did not create business transactions. Sign out shared workstations.
- [ ] Record backup completion/status according to the administrator’s retention procedure; escalate any failed or overdue backup.

## Exceptions / handover

| Pallet / location / source | Difference or exception | Action/owner | Status / handover |
|---|---|---|---|
| | | | |
| | | | |
| | | | |

**Operator:** ____________________  **Supervisor review:** ____________________  **Time:** ____________________

If a count does not reconcile, stop the affected transaction, preserve labels/source records, and escalate to the supervisor and the responsible QC/warehouse owner. Correct through the approved application workflow with a reason; retain all audit history.

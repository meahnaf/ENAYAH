# Warehouse Operator SOP

Use your own account. Scan the printed pallet ID and rack/location QR; check the displayed ID before confirming. If a value, control number, quantity, or location is uncertain, stop and contact the supervisor. Do not edit receiving timestamps, bypass a blocked transfer, or use another employee’s account.

## Receiving

1. Open **Scan Pallet** and enter or scan the unique pallet ID.
2. Enter the approved item code, printed Control Number, batch (if used), and quantity for **each** item line. Mixed pallets need a separate line for each item/control combination.
3. Confirm the physical pallet and screen show the same ID and item lines, then create/receive the pallet.
4. Scan the pallet once, wrap it, and mark it ready for put-away as the receiving workflow requires.
5. The system records the original received timestamp. It anchors the hold calculation and must not be changed to make a pallet eligible.
6. Duplicate pallet ID, invalid scan, or missing line data: do not invent a replacement ID or reuse a different pallet record. Stop and ask the supervisor to reconcile the label/source paperwork.

## Rack put-away

1. Open **Ready for Put-away**. Select the pallet and verify its assigned rack.
2. Scan the pallet barcode, then scan the assigned rack QR label. The scanner should send one Enter between fields if configured.
3. Confirm the displayed pallet and location before submitting.
4. If the system reports wrong, occupied, inactive, or unassigned rack, stop. Do not choose a different slot unless the authorized assignment/movement workflow is used.
5. Confirm the pallet appears at that rack in **Master Locator**. Rack occupancy and the put-away event are recorded together.

## QC import, release, and reversal

QC users own the Excel/CSV upload and quantity decisions; operators should not change a QC file or re-import it to clear an error. See [QC User Guide](QC_USER_GUIDE.md). Operators may view the dashboard and pallet history. Report a mismatch to QC and the supervisor; do not dispatch based on a paper “released” note if the system says otherwise.

## Hold-time monitoring

- A valid Control Number beginning with `4` is sterile and requires 48 hours.
- Any other valid numeric Control Number is non-sterile and requires 12 hours.
- Time starts at original pallet receiving, not put-away or QC import.
- The system checks every active line. On mixed pallets, all lines must satisfy their own period; one sterile line can keep the pallet waiting after the non-sterile line reaches 12 hours.
- Missing/invalid Control Number, no active verified lines, or incomplete QC blocks transfer. Do not alter timestamps or labels to bypass the block.

## Ready to Transfer and dispatch

1. Check the Dashboard’s **Ready to Transfer** status/list. Confirm the pallet ID and that all lines show complete QC in the QC ledger if you have permission to view it.
2. Open **Direct Out** (dispatch screen), scan or enter the pallet ID, and read the server-returned status.
3. Only confirm when the screen enables dispatch and shows the expected pallet. The backend rechecks active lines, effective QC allocations/reversals, hold deadlines, and workflow state at dispatch time.
4. On success, verify `TRANSFERRED OUT`, the rack slot is released, and transaction history contains one dispatch event. If a second scan/attempt says already dispatched, do not retry or make a second pallet record.

## Movement and removal

Authorized forklift/supervisor/admin users may move or remove rack stock using **Master Locator**. Select the pallet, enter the required reason, verify the destination before confirming, and check the movement event. Transferred-out pallets cannot be moved. A move must not change QC quantities or hold time.

## Exception handling

Stop work on the affected pallet and notify the supervisor/QC lead for:

- unknown/duplicate pallet barcode, duplicate registration, or a label that does not match the screen;
- missing/invalid control, item code, quantity, or line;
- duplicate/failed QC import, pending allocation, over-allocation, partial QC, or reversal question;
- dashboard/ready-list mismatch, premature/late hold, blocked dispatch, or duplicate dispatch;
- occupied/incorrect rack, failed movement, or rack reconciliation discrepancy.

Preserve the original label, source paperwork, and system history. Corrections must use the approved record correction or QC reversal workflow with a reason. Never delete records or ask someone to edit database rows directly.

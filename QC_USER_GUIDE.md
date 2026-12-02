# QC User Guide

QC users are responsible for matching imported release evidence to the correct active pallet item lines and for recording corrections transparently. Use your own QC account. Do not alter source QC files to make the application accept a row.

## Prepare the QC workbook

The first worksheet is imported. Include one header row and at least these columns:

| Required field | Accepted header examples | Guidance |
|---|---|---|
| Control Number | `Control Number`, `Ctl No`, `Ctl2`, `Ctl4`, `Cart Number` | Preserve the printed numeric control. A leading `4` means sterile. |
| Product Code | `Product Code`, `Item Code`, `Item` | Must match the received item line. |
| Quantity | `Quantity`, `No of Cases`, `Released Quantity`, `Qty` | Positive numeric released quantity. |
| Release Code | `Release Code`, `Release`, `QC Release` | Optional in import parsing; include the source release identifier when available for reliable duplicate recognition. |

Save the workbook as `.xlsx`, or export CSV as UTF-8. Remove totals/notes rows that are not release rows. Confirm each control/product/release-code/quantity against the approved QC source before upload.

## Import

1. Open **QC** → **Import QC release data**.
2. Select the `.xlsx` or `.csv` file and choose **Import and allocate QC**. Pasted tab/comma-separated rows are also supported.
3. Review processed rows, errors, allocated records, and pending allocations. A successful upload does not mean every pallet line is fully released.
4. Open the affected pallet in QC pending or on-rack stock and review the per-line ledger: item, control, released quantity/required quantity, allocation amounts, and reversals.
5. Confirm the allocation went to the correct item/control lines. Same item/control may exist on multiple pallets; allocation capacity is tracked by line. Do not manually allocate the same source release a second time.

Re-importing the same release code and total quantity should not create additional effective quantity. A later higher release total can allocate only the newly available amount. If line capacity is exhausted, excess remains pending and must be resolved from source evidence; never use pallet corrections as a general FIFO allocation shortcut.

## Partial and full QC release

- A line is complete only when its effective QC quantity equals its required quantity.
- Example: a line requiring 50 with 20 released remains partial; a later valid release can allocate the remaining 30.
- Every active line must be fully released before transfer. An inactive line receives no new allocations; it remains visible in history.
- Dashboard `PARTIALLY RELEASED`/`WAITING FOR HOLD TIME` is not a QC override. Transfer eligibility is checked by the backend at dispatch.

## Reverse a QC allocation

Only QC, supervisor, or admin roles may reverse. On the selected pallet’s **QC allocation ledger**, enter the quantity to reverse and a specific correction reason, then choose **Record partial reversal**.

The reversal is append-only: the original allocation remains visible and the effective quantity decreases by the reversed amount. The system rejects a reversal above the remaining effective allocation and blocks reversals on transferred pallets. Re-import the corrected source release if additional QC quantity is valid; verify the new allocation and old reversal both remain visible in the ledger and transaction history.

Never delete an allocation/reversal or edit QC tables directly. If the wrong pallet line received quantity, stop and contact the supervisor before correcting; preserve the source spreadsheet and explain the correction in the reason.

## Hold and QC exceptions

- Sterile: a valid control starting with `4`, 48 hours from original receiving.
- Non-sterile: any other valid numeric control, 12 hours from original receiving.
- Mixed pallets wait until **every active line** satisfies its own hold and full QC requirement.
- Missing/invalid controls, no active verified lines, or partial QC block transfer.

If source data is incomplete, report the pallet ID, line, source release, and exact error. Do not invent control numbers or change timestamps.

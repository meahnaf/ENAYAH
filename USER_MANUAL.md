# FG Pallet Control — User Manual and Guided Demo

**Audience:** warehouse, forklift, QC, supervisor, and administrator users  
**Product:** the React web application in `warehouse-tracking`  
**Purpose:** learn the normal operating flow by following one pallet from receipt through storage, QC, release, and dispatch.

> **Which project does this cover?** This guide covers the multi-user web application in the `warehouse-tracking` folder. A separate file named `FG_Pallet_Control_Scan_Driven_QC_Exact_Format_FIXED.html` at the workspace root is a standalone prototype with a different screen layout and behavior. The two are not the same application and do not share data.

## 1. The story of a pallet

FG Pallet Control records who handled each pallet and what happened to it. In the normal **Storage** route, the key sequence is:

```text
Receive → Wrap → Ready for put-away → Put away to assigned rack
       → QC release data imported → 48-hour receipt hold ends
       → Operator confirms release → Transfer out → Dispatched
```

Two controls govern storage dispatch: the configured hold period (48 hours by default, measured from receipt) and complete QC quantity release for every item line. A pallet may be ready for release only after those conditions are satisfied. The separate `DIRECT_OUT` route starts dispatch-ready and bypasses rack storage and the storage hold; it still requires an explicit dispatch confirmation.

The app is shared by all users against one database. Buttons and pages depend on your assigned role. An action such as receiving, scanning, put-away, QC decision, release, or dispatch is recorded in pallet history with the signed-in user and time.

## 2. Quick orientation

After sign-in, the top bar shows **FG Pallet Control**, your name, your role, and **Sign out**. The left navigation is grouped into:

- **Work:** Dashboard, Receive pallets, Scan pallet, QC update, Rack put-away.
- **Inventory & movement:** QC management, Ready to transfer, Transfer out, Release scan, Direct out dispatch.
- **Records & setup:** Master locator, Pallet history, QR location labels, Administration.

Your role determines which links are visible and which operations the server accepts. Use **Find a task…** in the sidebar to filter links. On a narrow screen, use the menu button (☰). If a link is missing, ask an administrator to check your account role rather than using another person’s account.

### Roles at a glance

| Role | Typical work | Main pages |
|---|---|---|
| Warehouse | Receive pallets; scan pallet; transfer released storage stock; dispatch Direct Out | Receive pallets, Scan pallet, Transfer out, Direct out dispatch, Master locator, history |
| Forklift | Put away queued pallets to their assigned rack | Rack put-away, Master locator, history |
| QC | Import QC quantity releases; hold/review stock; scan release | QC update, QC management, Release scan, Master locator, history |
| Supervisor | Monitor operations and eligibility; review queue; help with movement and dispatch | Dashboard, Ready to transfer, Transfer out, Release scan, Direct out dispatch, Master locator, history |
| Admin | Configure users, products, locations, and operating settings; perform operational work | All pages, including QR labels and Administration |

The backend restricts actions as well as the screen. For example, a visible navigation link does not override a server permission check.

## 3. Before the first shift

An administrator or deployment owner should have completed the installation and first sign-in. The application is normally opened at the frontend URL supplied by the site administrator (commonly `http://<server>:3000` on an evaluation network). Do not use a bootstrap credential shared in a document; there are no built-in shared demo credentials. The initial administrator account is set in the protected deployment environment and should be used to create named operator accounts.

Before processing real pallets, ask the administrator to verify:

1. Each operator has an active account with the correct role.
2. Product codes/names and rack locations are configured and active.
3. Warehouse timezone and storage hold target are correct.
4. Rack QR labels have been generated, printed clearly, and attached to the matching physical racks.
5. The receiving and QC teams agree on the source spreadsheet columns and quantities.
6. Mobile camera scanning is being used over HTTPS, or users know how to type/scan with a USB barcode scanner into the focused input field. On plain HTTP, browser camera access may be blocked.

For a safe first walk-through, use a training environment or a clearly designated test pallet and test records. Never create a pretend pallet ID in the live inventory unless the warehouse procedure explicitly allows it.

## 4. Guided demo: follow a Storage pallet end to end

This walkthrough uses one example pallet ID, `DEMO-1001`. Replace it with an authorized training ID in your environment. Each section names the role that normally performs the step. The sample is a tour of the UI; it does not create demo data automatically.

### Step 1 — Receive production (Warehouse)

1. Sign in as a Warehouse user and open **Receive pallets**.
2. In the upper card, enter or scan each field in this order: **Pallet No. → Barcode → Item Code → Control No. (Ctl2) → Batch No. → Quantity**. The page starts with the pallet field focused. Pressing **Enter** advances focus from field to field; pressing Enter in Quantity submits the form.
3. The pallet number and control number are required. Barcode, item code, and batch can be left blank when your local process permits it. Enter the received quantity accurately; the QC comparison depends on it.
4. Select **SAVE / RECEIVE PALLET**. Look for the green success message. A duplicate pallet ID or invalid data is rejected; correct the source and retry rather than inventing a second ID.
5. For a normal single receipt, use this form once per pallet/item line. The form submits one item line as `STORAGE`.

**Bulk receive:** use **Cut & Paste Pallet IN Data from Excel** when loading rows. Include a header row with columns for pallet, barcode, item/product, control/CTL, batch, and quantity. Paste tab-separated rows copied from Excel and select **IMPORT PASTED PALLET DATA**. Inspect the result message and resolve rejected rows. The current page creates a pallet from each row; do not assume repeated pallet numbers will merge into one multi-line pallet. For reliable multi-item pallets, receive the first line, then have the warehouse/admin process add-on item lines through the supported workflow/API or ask the project owner to confirm the site's preferred method.

On successful receipt, the pallet is created as Storage, with a receipt timestamp and the default 48-hour expected-release timestamp. This timer starts at receipt and is not restarted when it is put away.

### Step 2 — Inspect, wrap, and prepare it (Warehouse)

1. Open **Scan pallet**.
2. Allow camera permission and scan the pallet label, or choose **Manual Entry** and type the pallet ID. A USB scanner can also type into the input if the field is focused.
3. Select **Scan**. Confirm the displayed pallet ID, status, load type, batch, quantity, and received time match the physical pallet.
4. For a new pallet, select **Mark as Wrapped** after wrapping the load physically.
5. When it is physically prepared, select **Mark Ready for Put-away**. The server assigns an active, unoccupied rack location; the returned pallet details show the assigned rack. The pallet should now appear in the forklift queue.

Do not use **Create New** on this page for a normal receipt: it creates a basic Storage pallet without the detailed receiving line. Use **Receive pallets** for normal operations.

### Step 3 — Put it away at the assigned rack (Forklift)

1. Open **Rack put-away**. The **Pallet Queue** lists pallets awaiting put-away, including each pallet’s assigned rack. **Available Locations** shows active empty rack locations.
2. Select the pallet in the queue, or use **Scan pallet** and scan its ID. Check the assigned rack printed on the screen.
3. Select **Scan rack** and scan that rack’s QR label. If the camera is unavailable, enter the rack code/QR value in the rack field.
4. Read **Confirm Put-away**. The scanned rack must match the pallet’s assigned rack. Select **Confirm scanned rack and put away** only after physically placing the pallet at that location.
5. A successful move sets the pallet to **IN_RACK_HOLD**, marks the location occupied, and starts the rack/hold tracking. A wrong, inactive, occupied, or assigned-to-someone-else rack is blocked; return the pallet to the queue/warehouse process or scan the expected rack.

### Step 4 — Load QC release quantities (QC)

QC releases are imported from the QC system; importing a record is different from clicking Approve on a pallet.

1. Open **QC update**.
2. Export or prepare QC data with a header row and columns for **Control Number**, **Product Code** (the app calls the matching item code), and **Released Quantity**. A release code column is optional. The screen accepts CSV/TXT upload or pasted tab/comma-separated rows.
3. Paste the rows from Excel in the large box, or select a `.csv`/`.txt` file and choose **IMPORT CSV**. For pasted data choose **PROCESS PASTED EXCEL DATA**.
4. Review the result counts: processed, new, updated, skipped, and any row errors. Correct header, control number, product/item code, or quantity issues at the source and import the corrected report.

QC records match a pallet item line by normalized control number plus item/product code (and release code where supplied). The system compares cumulative released quantity with that line’s received quantity. A partial quantity remains partial; the ready-to-transfer check requires every item line to be fully released. When the QC export has no usable release quantity, the line cannot pass the quantity-complete check.

### Step 5 — Review quality holds (QC)

1. Open **QC management**. **QC Pending** lists pallets in `QC_HOLD`; **On-rack stock** lists stock in `IN_RACK_HOLD`.
2. Select a pending pallet and verify its batch, quantity, location, and hold reason.
3. Select **Approve** to approve a pallet already in QC_HOLD, or enter a reason and select **Reject**. Rejection moves it to quarantine and records the reason. Do not approve as a substitute for importing the item-line QC quantities; pallet approval and QC quantity release are separate records/checks.
4. To put on-rack stock onto QC hold, select it from **On-rack stock**, enter a specific reason, and choose **Place on QC hold**. This blocks normal progression until the hold is handled through the site's QC process.

### Step 6 — Monitor the 48-hour hold and QC completeness (Supervisor)

1. Open **Dashboard** for counts of staging pallets, QC hold/partial, waiting for hold, ready to transfer, transferred, and rack occupancy.
2. Open **Ready to transfer**. This page is a FIFO-oriented queue of storage pallets whose hold and QC quantities are complete. Select a row to inspect elapsed/required hours, hold completion, QC completion, and each item line’s required versus released quantity.
3. If the pallet is absent, the most common blockers are: hold period still running, one or more QC item lines not fully released, or a QC match problem. Use the detail panel and Master Locator to identify which item/control line is missing.

The displayed default is 48 hours from receipt. An administrator can change the configured target; use the current displayed eligibility/settings for site operations. A pallet becoming eligible does not itself mean it has physically left the rack.

### Step 7 — Confirm physical release (QC/Supervisor/Admin)

1. Once eligible, open **Release scan**.
2. Scan or enter the pallet ID and select **Find pallet**. Verify the product, batch, quantity, status, current rack, expected release, and hold duration.
3. When the expected release time has passed, choose an overdue hold reason. If you choose **Other**, explain it in the details box. The application requires a reason for overdue releases.
4. Physically remove the pallet from its rack according to site procedure, then select **Confirm release**. This records the actual release time and frees the rack location. The pallet becomes **RELEASED**.

The application does not automatically ship or dispatch a released Storage pallet. Release and dispatch are two separate recorded events.

### Step 8 — Transfer a released Storage pallet out (Warehouse/Supervisor)

1. Open **Transfer out**.
2. Scan or enter the pallet ID and press **Enter** or select **Scan pallet**. The page checks dispatch eligibility and shows the hold and QC summaries, including blocking item lines.
3. Confirm that the pallet is the one physically leaving and that eligibility is true. Select **Transfer pallet**/the enabled transfer button.
4. The app records **DISPATCHED** and the dispatch timestamp. If blocked, do not bypass the rule: resolve the displayed hold/QC issue first.

Depending on the role and page, supervisors can also use **Ready to transfer** to inspect the FIFO-ready list. Use the actual **Transfer out** page to record the outbound movement.

### Alternate route — Direct Out pallet

Use this only for production loads designated Direct Out by the local operating procedure. The standard **Receive pallets** form creates Storage pallets, so confirm the site's approved method for registering a Direct Out load before using it.

1. A Direct Out pallet is registered with load type `DIRECT_OUT` and appears in **DISPATCH_READY** without rack put-away or a Storage hold.
2. Open **Direct out dispatch**, scan or enter the pallet ID, and select **Find pallet**.
3. Verify it is the correct Direct Out pallet in `DISPATCH_READY`, then select **Confirm dispatch**.
4. The app records **DISPATCHED**. Storage release is not part of this route.

## 5. Finding stock and checking the audit trail

### Master Locator

Open **Master locator** to search/filter the pallet register. Search accepts pallet ID, batch, load number, product code/name, assigned/current location, status, or load type. Use the **Status**, **Load Type**, **Received from/to**, and **Hold age** filters together to narrow results. The table shows ID, state, type, product, batch, quantity, current location, received time, and expected release.

Select **View** to open details. From there you can open full history. Depending on your role and pallet state, the detail panel can offer a shortcut to place eligible stock on QC hold, scan a pallet for release, or dispatch a Direct Out pallet. Supervisors/admins can use **Export CSV** to download the filtered register? The export endpoint currently exports the complete pallet register, not only the on-screen filter.

### Pallet history

Choose **View Full History** from a pallet’s detail panel. The history page shows the current pallet facts and an event timeline: action, time, previous/new status, location IDs, reason/notes, and user ID. Use it to answer “who changed this and when?” A scan is itself an audit event even when it does not change the status.

### QR location labels

Admins can open **QR location labels**, download one location QR or download a PDF of all location QR codes. In **Administration → Locations**, a single location also has a QR link. Print at a size scanners can read, test the label against its location, and replace damaged or mismatched labels. A QR label identifies a location; it does not make an inactive or occupied rack available.

## 6. Administration (Admin)

Open **Administration** and choose a tab:

- **Users:** create an account with Employee ID, username, full name, role, and an initial password of 8–72 characters. Use Edit to change name/role and optionally set a new password. Activate/deactivate accounts as people join or leave the workflow. The last active admin cannot be deactivated or demoted.
- **Products:** add a unique product code, name, and optional description. Edit names/descriptions or deactivate obsolete products. Deactivation preserves historical records.
- **Locations:** add a unique location code and optional zone/rack/level/position, and select a type such as `RACK`, `FLOOR`, `STAGING`, `DISPATCH`, or `QUARANTINE`. Edit metadata, activate/deactivate, and download a location QR. An occupied rack cannot be deactivated.
- **Settings:** set the Storage hold period (1–720 hours), QC target (1–720 hours), and IANA warehouse timezone (for example `Asia/Riyadh`). Save changes. Align changes with the warehouse's approved policy; changing targets affects operational eligibility.

User passwords are not displayed after save. Use individual accounts and sign out when finished, especially on shared floor devices.

## 7. Status words in plain language

| Status | What it tells an operator |
|---|---|
| `RECEIVED` | Registered at inbound receipt; not yet wrapped/put away. |
| `SCANNED` | Scan recorded; status remains at its prior workflow stage. |
| `WRAPPED` | Wrapping step recorded. |
| `READY_FOR_PUTAWAY` | Assigned rack exists; waiting for forklift confirmation. |
| `IN_RACK_HOLD` | Put away to rack; storage hold is running or QC action remains. |
| `RELEASE_ELIGIBLE` | Hold timer reached its target (or a QC approval moved a QC-held pallet here); this is not proof of physical release. |
| `RELEASED` | Authorized operator confirmed removal from storage hold. |
| `DISPATCH_READY` | Direct Out pallet awaiting dispatch confirmation. |
| `DISPATCHED` | Outbound dispatch recorded. |
| `QC_HOLD` | QC has stopped normal flow pending review. |
| `QUARANTINE` | QC rejected the pallet; it must be handled under the quarantine procedure. |
| `CANCELLED` | Cancelled record; consult a supervisor/admin for the site process. |

## 8. Common problems and what to do

| What you see | Check / action |
|---|---|
| “Pallet not found” | Check the full pallet ID, scanner suffixes/spaces, and that receipt was saved. Search Master Locator if permitted. |
| Duplicate pallet ID | Do not alter the ID to get around the warning. Search the existing record and ask a supervisor/admin whether it is the same physical pallet or a data correction. |
| Camera unavailable | Allow permission, retry, use HTTPS on mobile, check that another app is not using the camera, or type the code/use a USB scanner. |
| Rack QR not found | Check the printed label and code; an admin can verify that the location exists and generate a fresh QR. |
| Wrong location | Put the pallet at the assigned rack shown in the queue, or return it through the warehouse assignment process. Do not confirm a different rack. |
| Rack unavailable / occupied | Ask the forklift lead to check physical occupancy against the app. An admin can review location state; do not make a second assignment to work around it. |
| Pallet not ready to transfer | Inspect Ready to transfer/Transfer out details. Complete the required hold and resolve every missing or partial QC line. |
| QC row skipped or unmatched | Check that the header is present, control number has digits, product code exactly matches the received item code, and quantity is numeric. Review import row errors and correct the source. |
| QC shows partial | Compare released quantity with received quantity for that item/control. Import the remaining QC quantity as the QC source of record indicates. |
| Overdue release asks for a reason | Select the accurate reason. If **Other**, enter a clear note. Ask a supervisor if the cause is unknown. |
| Page says access denied or link is absent | Ask an administrator to confirm your active account and correct role. |
| Page cannot load / all data errors | Check the warehouse network and report the time, page, pallet ID, and exact message to the system administrator. Avoid repeating a submit if you are unsure whether it succeeded; search the pallet/history first. |

## 9. Good operating habits

- Scan the physical pallet and rack at the point of work; read the confirmation before committing movement.
- Keep the pallet ID, control number, item code, batch, and quantity consistent with the source labels and records.
- Treat green success messages as confirmations; after an uncertain result, search the pallet and history before submitting again.
- Record meaningful reasons for holds, rejections, and overdue release exceptions.
- Do not share accounts or leave a shared station signed in.
- A timer, QC import, or status label is a control aid. Follow required physical inspection, segregation, and dispatch procedures as well.

## 10. Short operator checklists

### Receiving operator

- [ ] Correct pallet ID and physical label
- [ ] Correct barcode, item, control, batch, and quantity
- [ ] Receipt confirmation shown
- [ ] Pallet wrapped and marked ready only after the physical steps are complete

### Forklift operator

- [ ] Correct pallet selected from queue
- [ ] Assigned rack checked
- [ ] Pallet physically placed in that rack
- [ ] Pallet and rack QR scanned
- [ ] Put-away confirmation shown

### QC operator

- [ ] QC file/paste includes header and correct matching columns
- [ ] Import counts and row errors reviewed
- [ ] Every item line checked for complete quantity release
- [ ] Any hold/reject includes a clear reason

### Release/dispatch operator

- [ ] Correct pallet, status, and location verified
- [ ] Hold and QC conditions complete for Storage
- [ ] Overdue reason recorded when requested
- [ ] Physical removal/movement confirmed before recording it
- [ ] Final state/history checked if confirmation was uncertain

## 11. Scope note for this manual

The manual follows the source code and screens present in the React application at the time it was written. It describes the intended operator sequence and calls out notable page limits where they affect use. The separate root-level HTML prototype has its own Dashboard / Receive IN / rack / QC / transfer interface; consult that file’s built-in labels if you specifically mean that prototype. This guide does not replace local safety, quality, quarantine, or dispatch procedures.

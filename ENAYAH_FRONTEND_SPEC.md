# ENAYAH Warehouse Tracking — Frontend Integration Specification

> **Purpose:** Source-grounded implementation brief for rebuilding the frontend while preserving the existing FastAPI/PostgreSQL product. This document describes the code inspected in this repository; it is not a claim that every existing UI control is correctly wired. Backend behavior is authoritative where frontend assumptions differ.

## 1. Project Overview and Existing Architecture

The product is a warehouse pallet tracking application. The current implementation is a Vite/React/TypeScript single-page app served by Nginx, backed by a FastAPI API and PostgreSQL. SQLAlchemy models and CRUD modules implement persistence and warehouse rules; Alembic applies schema migrations. React uses React Router v6, Axios, browser local storage for session state, and ZXing browser camera scanning.

The API registers these router prefixes in `backend/app/main.py`: `/auth`, `/users`, `/products`, `/locations`, `/pallets`, `/transactions`, `/dashboard`, `/qr`, `/settings`, and `/qc`. It also exposes `GET /` and `GET /health`. FastAPI's docs are exposed at `/docs` by the framework. CORS origins are read from `CORS_ORIGINS`; credentials are disabled, methods and headers are wildcarded. The backend does not serve the frontend.

High-level data flow: user signs in with OAuth2 password form; client receives a bearer JWT; protected requests send `Authorization: Bearer <token>`. API response bodies are generally raw objects or raw arrays, not a common `{data: ...}` envelope. CSV, PNG, and PDF endpoints return binary/file responses.

## 2. Source Files Inspected

Inspected implementation files under:

- `backend/app/main.py`, `backend/app/api/*.py`
- `backend/app/core/{config,database,deps,security}.py`
- `backend/app/schemas/*.py`, `backend/app/models/*.py`, `backend/app/crud/*.py`
- `backend/alembic/versions/*.py`, `backend/alembic/env.py`, `backend/seed_data.py`
- `backend/tests/{conftest,test_workflows,test_admin}.py`
- `backend/requirements.txt`, `backend/Dockerfile`, root `docker-compose.yml`
- `frontend/src/App.tsx`, `components/*`, `contexts/*`, `pages/*`, `services/*`, `types/index.ts`, `main.tsx`
- `frontend/{package.json,vite.config.ts,Dockerfile,nginx.conf,index.html,tsconfig.json}`
- `README.md` and `REFACTORING_SUMMARY.md` for context, checked against executable source

No `.env` values were inspected or copied. No network calls or database connections were made. Build outputs, dependencies, and generated files were not used as source evidence.

## 3. API Contract Reference

### Contract conventions

- All paths below are exact paths after router-prefix registration in `backend/app/main.py`.
- Unless stated otherwise, request bodies use `application/json`; JSON validation errors are FastAPI/Pydantic 422 responses, normally `{"detail":[...]}`. Auth/permission/business errors use `{"detail":"..."}`. The exact 422 detail list is framework-generated.
- All protected endpoints require `Authorization: Bearer <JWT>`. No role is required where the table says “any active user”; role-limited endpoints are enforced by `require_role` in the backend.
- Successful response codes are normally FastAPI's default 200, including POST, except binary endpoints also return 200. No explicit 201 statuses are set.
- Pagination uses `skip` and `limit`, generally defaults `0` and `100`, and returns a sliced raw array with no total/count metadata. Constraints such as nonnegative `skip`, maximum `limit`, or upper bounds are not declared; do not invent them.
- `datetime` values serialize as ISO 8601 strings (timezone-aware where supplied). SQLAlchemy Numeric quantities can serialize as JSON numbers.

### Authentication and service

| Method and path | Access | Request | Response / behavior |
|---|---|---|---|
| `POST /auth/login` | Public | `application/x-www-form-urlencoded` OAuth2 password fields `username` and `password` (form, not JSON) | `200 {"access_token":"…","token_type":"bearer"}`. Wrong credentials or inactive account: `401 {"detail":"Incorrect username or password"}` with `WWW-Authenticate: Bearer`. |
| `GET /auth/me` | Any active user | No body | `200 User` object. Invalid/expired/missing token: 401. Inactive token owner: 403. |
| `GET /` | Public | — | `200 {"message":"Warehouse Pallet Tracking System API","version":"1.0.0","docs":"/docs"}` |
| `GET /health` | Public | — | `200 {"status":"healthy"}` |

### Users — `/users`

`User` response: `{id, employee_id, name, username, role, active, created_at, updated_at}`. Never return or request `password_hash`. `role` is one of `ADMIN`, `WAREHOUSE`, `FORKLIFT`, `QC`, `SUPERVISOR`.

| Method and path | Access | Request | Response / behavior |
|---|---|---|---|
| `GET /users/` | ADMIN | Query `skip=0`, `limit=100` | Raw `User[]`. |
| `GET /users/{user_id}` | ADMIN | Integer path ID | `User`; 404 if absent. |
| `POST /users/` | ADMIN | JSON `{employee_id:string, name:string, username:string, role:UserRole, password:string}`; password length 8–72 | `User`; duplicate username or employee ID returns 400. Password is bcrypt-hashed; not present in response. |
| `PUT /users/{user_id}` | ADMIN | JSON optional subset `{name?,role?,active?,password?}`; password 8–72 when supplied | Updated `User`; 404 absent; 409 if operation deactivates or changes the role of the last active ADMIN. No delete or self-service password-change endpoint exists. |

### Products — `/products`

Product response: `{id, product_code, product_name, description:string|null, active, created_at}`.

| Method and path | Access | Request | Response / behavior |
|---|---|---|---|
| `GET /products/` | Any active user | Query `skip=0`, `limit=100` | Raw `Product[]`. |
| `GET /products/{product_id}` | Any active user | Integer path ID | Product; 404 absent. |
| `POST /products/` | ADMIN | `{product_code:string, product_name:string, description?:string|null}` | Product; duplicate product code returns 400. Model defaults `active=true`. |
| `PUT /products/{product_id}` | ADMIN | Optional `{product_name?,description?,active?}` | Product; 404 absent. No delete endpoint. |

### Locations — `/locations`

Location response: `{id, location_code, zone, rack, level, position, location_type, qr_code_value, active, occupied, created_at, updated_at}`. Nullable coordinates/QR/timestamp fields are nullable. `LocationType`: `RACK`, `FLOOR`, `STAGING`, `DISPATCH`, `QUARANTINE`.

| Method and path | Access | Request | Response / behavior |
|---|---|---|---|
| `GET /locations/` | Any active user | Query `skip=0`, `limit=100` | Raw `Location[]`. |
| `GET /locations/available` | Any active user | Optional enum query `location_type` | Raw `Location[]`; filters active, unoccupied locations with no currently assigned or current pallet; optional type filter. No pagination parameters. |
| `GET /locations/resolve-qr?qr_value=...` | Any active user | Required string query `qr_value` | Location found by QR value or location code if active; 404 otherwise. |
| `GET /locations/{location_id}` | Any active user | Integer path ID | Location; 404 absent. |
| `POST /locations/` | ADMIN | `{location_code:string, zone?:string|null, rack?:string|null, level?:string|null, position?:string|null, location_type?:LocationType}` (default RACK) | Location; duplicate code 400. Created QR value is initialized to location code. |
| `PUT /locations/{location_id}` | ADMIN | Optional `{zone?,rack?,level?,position?,location_type?,active?}` | Location; 404 absent; 409 if attempting to deactivate occupied/assigned location. Code and QR value cannot be changed through this schema. |

### Pallets — `/pallets`

Pallet response fields: `{id,pallet_id,load_number,product_id,batch_number,quantity,load_type,production_datetime,received_datetime,wrapped_datetime,ready_for_putaway_datetime,putaway_datetime,expected_release_datetime,actual_release_datetime,dispatched_datetime,status,hold_reason,hold_reason_details,current_location_id,created_by,released_by,dispatched_by,assigned_location_id,assigned_location,current_location,product,created_at,updated_at,item_lines}`. Optional fields may be null. `product`, `current_location`, and `assigned_location` are nested schema objects when available; `item_lines` may be absent/null in the ordinary response. Pallet IDs are business string IDs; `{pallet_id}` endpoint paths are integer database IDs unless route says otherwise.

Enums: `LoadType`: `STORAGE`, `DIRECT_OUT`. `PalletStatus`: `RECEIVED`, `SCANNED`, `WRAPPED`, `READY_FOR_PUTAWAY`, `IN_RACK_HOLD`, `RELEASE_ELIGIBLE`, `RELEASED`, `DISPATCH_READY`, `DISPATCHED`, `QC_HOLD`, `QUARANTINE`, `CANCELLED`.

| Method and path | Access | Request | Response / behavior |
|---|---|---|---|
| `GET /pallets/` | Any active user | Query `skip=0`, `limit=100`, optional enum `status`, `load_type` | Raw Pallet array. Calls release eligibility refresh. If both filters passed, status wins because CRUD selection branches status first. |
| `GET /pallets/export/csv` | SUPERVISOR, ADMIN | — | CSV attachment `pallet-report.csv` with pallet/load/product/batch/quantity/type/status/location/timestamp columns. Refreshes release eligibility. |
| `GET /pallets/ready-putaway/queue` | FORKLIFT, SUPERVISOR, ADMIN | — | Raw Pallet array in READY_FOR_PUTAWAY, ordered by ready timestamp. |
| `GET /pallets/overdue/list` | SUPERVISOR, ADMIN | — | Raw Pallet array whose expected release is past and status is IN_RACK_HOLD or RELEASE_ELIGIBLE. Refreshes eligibility. |
| `GET /pallets/qc-pending` | QC, SUPERVISOR, ADMIN | — | Raw array with status QC_HOLD. |
| `GET /pallets/ready-transfer/list` | Any active user (backend) | — | Raw array satisfying hold and QC quantity conditions, FIFO by receipt time. Frontend may separately restrict page access. |
| `GET /pallets/{pallet_id}` | Any active user | Integer database ID | Pallet; 404 absent. Refreshes eligibility. |
| `POST /pallets/` | WAREHOUSE, ADMIN | `{pallet_id:string,load_number?:string,product_id?:int,batch_number?:string,quantity?:int,load_type?:LoadType,production_datetime?:datetime,item_lines?:[{barcode?,item_code?,control_number?,batch_number?,quantity:number}]}` | Pallet. Duplicate `pallet_id` and CRUD ValueError -> 400. Receipt time is server-set; storage starts RECEIVED; direct-out starts DISPATCH_READY. Adds RECEIVED transaction. |
| `POST /pallets/scan` | All five roles | `{pallet_id:string}` | Pallet; 404 unknown. Adds SCANNED transaction but does not change pallet status. |
| `POST /pallets/wrap` | WAREHOUSE, ADMIN | `{pallet_id:string}` | Pallet, WRAPPED; only RECEIVED or SCANNED; otherwise 400. Sets `wrapped_datetime`, logs transaction. |
| `POST /pallets/ready-putaway` | WAREHOUSE, ADMIN | `{pallet_id:string}` | Pallet, READY_FOR_PUTAWAY with automatically assigned available active unoccupied RACK. Must be WRAPPED. No rack -> 409. Assignment is row-locked using `FOR UPDATE SKIP LOCKED`; logs transaction. |
| `POST /pallets/putaway` | FORKLIFT, SUPERVISOR, ADMIN | `{pallet_id:string,scanned_location_qr:string}` | Pallet, IN_RACK_HOLD; validates READY_FOR_PUTAWAY, active location, unoccupied/not independently assigned, and exact previously assigned rack. Errors include 400 invalid state/wrong rack, 404 unknown pallet/QR, 409 occupied, assignment conflicts. Marks location occupied and logs transaction. |
| `POST /pallets/release` | SUPERVISOR, QC, ADMIN | `{pallet_id:string,hold_reason?:one of enum below,hold_reason_details?:string}` | Pallet RELEASED; storage only, must be in rack hold/eligible and due. Overdue requires reason; Other requires details. Reasons: `Awaiting QC`, `Documentation Issue`, `Quality Investigation`, `Production Issue`, `Customer Requirement`, `System Issue`, `Other`. Before due -> 400. Direct-out must use dispatch -> 400. Clears rack occupancy and records release/audit; overdue reason adds a separate transaction. |
| `POST /pallets/dispatch` | WAREHOUSE, SUPERVISOR, ADMIN | `{pallet_id:string}` | Pallet DISPATCHED; rejects duplicate dispatch 400. STORAGE must first be RELEASED; DIRECT_OUT must be DISPATCH_READY; otherwise 400. Clears location occupancy if present and logs transaction. |
| `POST /pallets/qc-approve` | QC, SUPERVISOR, ADMIN | `{pallet_id:string}` | Pallet changes QC_HOLD to RELEASE_ELIGIBLE; otherwise 400. Adds QC_APPROVED transaction. This action does not inspect item-line quantities. |
| `POST /pallets/qc-reject` | QC, SUPERVISOR, ADMIN | `{pallet_id:string,reason?:string|null}` | Pallet changes QC_HOLD to QUARANTINE, stores `QC Rejection` and trimmed reason. Nonblank reason required; otherwise 400. Adds audit transaction. |
| `POST /pallets/qc-hold` | QC, ADMIN | `{pallet_id:string,reason?:string|null}` | Pallet changes IN_RACK_HOLD to QC_HOLD and stores `QC Hold` plus reason. Nonblank reason required; otherwise 400. Adds audit transaction. |
| `POST /pallets/{pallet_id}/item-lines` | WAREHOUSE, ADMIN | JSON array of `{barcode?,item_code?,control_number?,batch_number?,quantity:number}`; OpenAPI types this as arbitrary dict array, CRUD expects these keys | Updated Pallet; 404 absent, dispatched pallet 400, value errors 400. Does not reset first-received time; logs item-lines-added transaction. |
| `GET /pallets/{pallet_id}/item-lines` | Any active user | Integer database ID | `{pallet_id:string,item_lines:[{id,barcode,item_code,control_number,batch_number,quantity:number,qc_summary:{control_number,item_code,has_qty,released_qty,required_qty,complete,partial,release,matches_count}}]}`; 404 unknown pallet. |
| `GET /pallets/{pallet_id}/eligibility` | Any active user | Integer database ID | `{eligible,reason,hours_elapsed,hours_required,hold_complete?,qc_complete,missing_lines:[{item_code,control_number,required_qty,released_qty,partial}]}`. `reason` is null or explanatory string. `hold_complete` is omitted on the no-received-time early return. 404 absent. |

### Transactions — `/transactions`

Transaction schema: `{id,pallet_id,user_id,action,timestamp,from_location_id,to_location_id,previous_status,new_status,reason,notes,metadata}`. Optional fields nullable; metadata is JSON object or null.

| Method and path | Access | Query | Response |
|---|---|---|---|
| `GET /transactions/` | ADMIN, SUPERVISOR | `skip=0`, `limit=100` | Raw array newest-first. |
| `GET /transactions/pallet/{pallet_id}` | Any active user | Integer pallet DB ID | Raw array newest-first for that pallet. |
| `GET /transactions/user/{user_id}` | ADMIN, SUPERVISOR | `skip=0`, `limit=100` | Raw array newest-first for that user. |

### QC release records — `/qc`

Record schema: `{id,control_number,item_code,release_code,released_quantity,imported_at,imported_by,import_source,notes}`. Numeric/null values as defined by schema. Import result: `{total_processed,new_records,updated_records,skipped_records,errors:string[]}`.

| Method and path | Access | Request | Response / behavior |
|---|---|---|---|
| `POST /qc/import?data=...` | QC, SUPERVISOR, ADMIN | Required query parameter `data` (string), despite the frontend service passing a bare string as request body. Intended content is pasted CSV/tab-separated text with headers. | `QCImportResult`. Import matches common headers, normalizes control number to digits, upserts by control/item/optional release code; import parsing and quantity errors are reported in result `errors`. A normal absent `data` query is 422. |
| `POST /qc/import/csv` | QC, SUPERVISOR, ADMIN | `multipart/form-data`, required file field `file`; filename must end `.csv` or `.txt` (case-sensitive check) | `QCImportResult`; invalid suffix 400. File bytes decode UTF-8. |
| `GET /qc/` | Any active user | `skip=0`, `limit=100` | Raw array of QC records. |

Import row handling: expected logical columns include control number, item code, optional release code, released quantity. Header matching accepts configured aliases; a missing control header returns result with error. Item code/release/quantity columns can be absent at parser level; invalid quantity adds an error but processing continues. Empty/missing control rows are skipped. Do not promise Excel binary upload: only CSV/TXT upload and pasted text are implemented.

### Dashboard — `/dashboard`

| Method and path | Access | Request | Response / behavior |
|---|---|---|---|
| `GET /dashboard/` | SUPERVISOR, ADMIN | — | `{metrics:{in_staging,qc_hold,waiting_hold,ready_transfer,transferred,occupied_racks,empty_racks},ready_pallets:Pallet[]}`. `ready_pallets` limited to 10. Calling endpoint refreshes and logs newly due release eligibility. `in_staging` is all non-dispatched pallets; `transferred` counts DISPATCHED. `qc_hold` counts status QC_HOLD (despite frontend copy mentioning partial). Empty rack count is total locations minus occupied count, not only active RACK locations. |

### Settings — `/settings`

`GET /settings/` ADMIN only -> `{storage_hold_period_hours:int,qc_hold_target_hours:int,warehouse_timezone:string}`. Defaults from rows when absent: 48, 24, `Asia/Riyadh`.

`PUT /settings/` ADMIN only, JSON required fields `{storage_hold_period_hours:int,qc_hold_target_hours:int,warehouse_timezone:string}`. Hold values must be 1–720; timezone 1–100 chars and valid IANA ZoneInfo. Returns submitted values. Invalid constraints or timezone -> 422. Values persist in `system_settings`.

### QR generation — `/qr`

| Method and path | Access | Request | Response / behavior |
|---|---|---|---|
| `GET /qr/locations/{location_id}/qr` | Any active user | Integer location ID | `image/png`, QR encodes `qr_code_value` or fallback location code; 404 if absent. |
| `GET /qr/locations/batch-qr` | ADMIN, SUPERVISOR | Query `skip=0`, `limit=100` | `application/pdf` letter-sized PDF of location QR labels for selected slice. |

### Error handling summary

Backend explicitly emits 401 for invalid/missing/expired JWT or bad login; 403 for role denial or inactive account; 404 for missing resources; 400 for many invalid business states/duplicates/reasons; 409 for resource conflicts including location assignment and last-admin changes; 422 for request validation and invalid timezone. Database integrity errors not caught by individual handlers may surface as unhandled server errors; the exact generic production response is not established here. Show useful messages from `detail` where present, but do not surface stack traces.

## 4. Authentication and Session Lifecycle

1. Login is `POST /auth/login` as `application/x-www-form-urlencoded`, fields `username` and `password`; it is OAuth2 form data, not JSON. Passwords are checked against bcrypt hashes. Inactive users cannot log in.
2. Success returns `{access_token, token_type:"bearer"}`. JWT subject is username and token includes role claim. Token expiration is configured by `ACCESS_TOKEN_EXPIRE_MINUTES`, default 60; configured Docker value is 60 minutes. Algorithm setting defaults HS256 and Compose sets HS256. Secret is server-only and must never be sent to Lovable output/client code.
3. Each API request must use `Authorization: Bearer <access_token>`.
4. Fetch identity via `GET /auth/me`. User payload includes `id`, `employee_id`, `name`, `username`, `role`, `active`, `created_at`, `updated_at`.
5. Current frontend `AuthContext` stores token and user in localStorage keys `token` and `user`. On page initialization it trusts both cached values without validating with `/auth/me`; new login calls `/auth/me` after saving token. Logout removes both local values; no backend revoke endpoint exists, so a copied JWT remains usable until expiration or account deactivation.
6. Backend validates JWT on each protected request and looks the username up in DB. Missing/invalid/expired token -> 401; inactive account -> 403. Backend role checks -> 403.
7. Existing Axios interceptor clears both local storage items and redirects the browser to `/login` on any 401. It does not centrally process 403. Existing route guards use cached identity and may redirect unauthorized routes to role landing routes; login and `/` also role-redirect.

**Known login mismatch:** `frontend/src/services/auth.ts` builds `FormData` and sets `multipart/form-data`; FastAPI `OAuth2PasswordRequestForm` expects URL-encoded form (`application/x-www-form-urlencoded`). Browser-generated multipart is not the declared OAuth2 form encoding. Configure the request to encode form fields correctly (e.g. URLSearchParams and `application/x-www-form-urlencoded`) and verify against the actual endpoint. Do not change the backend to JSON for the redesign.

## 5. Roles and Permissions Matrix

The table below reflects **backend-enforced** access, not page visibility. “Read active” means any authenticated active role. Frontend route rules are summarized separately.

| Resource/action | ADMIN | SUPERVISOR | WAREHOUSE | FORKLIFT | QC |
|---|---:|---:|---:|---:|---:|
| Current user, pallet read/scan, item-line read, eligibility, location read/resolve, product read, QC record read, pallet history | Read | Read | Read | Read | Read |
| User list/detail/create/update | Yes | — | — | — | — |
| Product create/update | Yes | — | — | — | — |
| Location create/update | Yes | — | — | — | — |
| Pallet receive/create, append item lines, wrap, mark ready-for-putaway | Yes | — | Yes | — | — |
| Ready-putaway queue and put-away | Yes | Yes | — | Yes | — |
| QC import | Yes | Yes | — | — | Yes |
| QC approve/reject | Yes | Yes | — | — | Yes |
| QC hold | Yes | — | — | — | Yes |
| Release pallet | Yes | Yes | — | — | Yes |
| Dispatch pallet | Yes | Yes | Yes | — | — |
| Ready-transfer list | Yes | Yes | Yes | Yes | Yes (any active role) |
| Dashboard, overdue list, pallet CSV, all transactions, user transactions | Yes | Yes | — | — | — |
| QC pending list | Yes | Yes | — | — | Yes |
| Single QR image, ordinary location and pallet detail | Read | Read | Read | Read | Read |
| Batch QR PDF | Yes | Yes | — | — | — |
| Settings read/update | Yes | — | — | — | — |

Frontend `App.tsx` adds route visibility/guard rules, which can be narrower or broader than backend authorization:

| Frontend route | Allowed role(s) in current router |
|---|---|
| `/dashboard` | SUPERVISOR, ADMIN |
| `/scan`, `/receive` | WAREHOUSE, ADMIN |
| `/rack`, `/putaway` | FORKLIFT, SUPERVISOR, ADMIN |
| `/qc-update`, `/qc` | QC, SUPERVISOR, ADMIN |
| `/ready-transfer` | SUPERVISOR, ADMIN |
| `/transfer-out` | WAREHOUSE, SUPERVISOR, ADMIN |
| `/locator`, `/history` | Any authenticated frontend user |
| `/release` | SUPERVISOR, QC, ADMIN |
| `/dispatch` | WAREHOUSE, SUPERVISOR, ADMIN |
| `/qr`, `/admin` | ADMIN only (more restrictive than batch QR backend, which also permits SUPERVISOR) |

`/rack` and `/putaway` render the same put-away page. Unauthorized frontend routes are redirected by role; these checks are not security boundaries. Always retain backend authorization and handle 403 even when hiding a control. The user/role matrix is in `backend/app/core/deps.py`, API handler dependencies, and `frontend/src/App.tsx`.

## 6. Data Models and Relationships

| Entity | Important fields and relations |
|---|---|
| User | Unique `employee_id` (50 chars) and `username` (50); name; bcrypt `password_hash` (never expose); UserRole; active; created/updated timestamps. Referenced by pallet creator/releaser/dispatcher, transactions, QC importer. |
| Product | Unique `product_code` (50), `product_name` (200), optional description (500), active, created timestamp. A pallet may reference a product; legacy field is marked deprecated in schema. |
| Location | Unique `location_code` (50); optional zone/rack/level/position; LocationType; optional unique QR value (100); active and occupied booleans; timestamps. Pallet has separate current and assigned location FKs; both have database uniqueness constraints independently. |
| Pallet | Unique business `pallet_id` (50); optional load number; legacy product/batch/integer quantity; load type; production and lifecycle timestamps; status; hold reason/details; current/assigned location FKs; creator/releaser/dispatcher user FKs. `received_datetime` is required at DB after migration. Related to product, two locations, users, item lines and transactions. |
| PalletItemLine | Pallet FK; optional barcode, item_code, control_number, batch_number; required Numeric(10,2) quantity; timestamps. One pallet can have multiple lines. No Pydantic lower-bound quantity rule is declared. |
| QCRelease | Control number and item code match keys; optional release code and released Numeric(10,2); imported timestamp/by/source and notes. Unique constraint on `(control_number,item_code,release_code)`. Nullable release_code database uniqueness semantics can vary; CRUD attempts matching null explicitly. |
| Transaction | Pallet and user required FKs; action string; timestamp; optional from/to location, previous/new status strings, reason, notes, JSON metadata. This is the audit/event trail. |
| SystemSetting | String key/value and updated timestamp. Settings API exposes three named values; model itself is generic key/value. |

Frontend should preserve nullable values as nullable and distinguish numeric database IDs from string pallet IDs. Legacy pallet `product_id`, `batch_number`, and `quantity` may be null; new multi-item data belongs in `item_lines`. UI may format timestamps in configured warehouse timezone, but API values should remain ISO strings and timezone display behavior should be explicit.

## 7. Business Rules and State Transitions

### Implemented pallet lifecycle

Typical storage flow: create -> `RECEIVED`; scan logs an event but leaves state unchanged; wrap from RECEIVED/SCANNED -> `WRAPPED`; mark ready from WRAPPED -> `READY_FOR_PUTAWAY` and assign the first available active, unoccupied, unassigned RACK by location code; forklift putaway validates exact assignment -> `IN_RACK_HOLD`; release after eligibility -> `RELEASED`; dispatch storage only after release -> `DISPATCHED`.

Direct-out creation starts `DISPATCH_READY`, skips rack/hold/release, and can dispatch directly -> `DISPATCHED`.

QC actions: `IN_RACK_HOLD` can be placed on QC_HOLD (QC/ADMIN); QC_HOLD can be approved to RELEASE_ELIGIBLE or rejected to QUARANTINE (QC/SUPERVISOR/ADMIN). `CANCELLED` exists in enum/model but no route implementing cancellation was found. Generic `PalletUpdate` schema exists but no route for it is registered.

### Eligibility and timing (actual source behavior)

- On pallet creation, `received_datetime` is set to current UTC and `expected_release_datetime` is calculated as receipt plus **48 hours**. Adding item lines does not reset receipt time.
- Although environment/config and admin settings expose configurable storage hold hours, pallet CRUD currently hardcodes 48 for initial expected release; eligibility also compares elapsed time against 48. Treat configurable duration application as unimplemented/discrepant until backend is changed separately.
- Release eligibility refresh runs on pallet list/detail, overdue list, CSV export, and dashboard requests. Due `IN_RACK_HOLD` pallets are transitioned to `RELEASE_ELIGIBLE` and an audit transaction is added. Time passage alone does not mutate state until such a request occurs.
- Transfer/dispatch readiness for STORAGE requires at least 48 elapsed hours from receipt **and** every item line fully QC released. With no item lines, QC is treated complete for backward compatibility. Results sort FIFO by `received_datetime`.
- Release endpoint allows status IN_RACK_HOLD or RELEASE_ELIGIBLE, but checks expected time; for overdue pallets a reason is mandatory, and `Other` requires nonblank details. The frontend should submit the exact enum strings.
- Note QC_APPROVED changes status to RELEASE_ELIGIBLE even though item-line-based readiness is independently computed from QC release quantities. Do not infer one mechanism automatically satisfies the other.

### QC quantity matching

`get_qc_summary_for_line` in `backend/app/crud/pallet_item_line.py` matches control number + item code to QC records; control numbers are digit-normalized during imports. It sums matching non-null released quantities. Summary includes required quantity, released quantity, completeness/partial flags, matching record count, and release indication. Show partial/missing quantities clearly. Details for matching tolerance and floating precision should be confirmed against the function before recreating calculations; use backend summary rather than duplicating logic.

### Location / transaction integrity

- Available locations require active, unoccupied and neither assigned nor current pallet references; optional type filter applies.
- Putaway checks row lock, location active/occupied, duplicate current assignment, duplicate assignment to another pallet, and exact assigned location. Database uniqueness constraints protect duplicate current and assigned location references separately.
- Release and dispatch clear `Location.occupied` for the pallet's previous current location. UI should use returned state or refetch instead of assuming local occupancy.
- State-changing workflow handlers create transaction rows in the same database session and commit the state plus audit. Scans also write an audit event. Do not present scan as a status transition.
- User management prevents deactivating/changing role of the last active admin (409). Product/location/user uniqueness and foreign key/integrity failures can also occur.

## 8. Frontend Screens and User Workflows

The current React route map lives in `frontend/src/App.tsx`. Keep these paths stable, including aliases. All screens should bind to live API responses; no backend feature should be simulated.

| Screen / route | Purpose and intended users | Data/endpoints and actions | UX states / constraints |
|---|---|---|---|
| Login `/login` | All roles; authenticate | `POST /auth/login`, then `GET /auth/me`; redirect by role | Keep URL-encoded form contract; show invalid credentials without losing form state; loading; handle 401/403 and network errors. |
| Dashboard `/dashboard` | Supervisor/admin operations overview | `GET /dashboard/`; metrics and top 10 ready pallets | Loading/error/empty; label backend metric definitions correctly; no fabricated charts. |
| Receive `/receive` | Warehouse/admin receive production pallets | `POST /pallets/`; pallet ID, load type, optional load/product legacy values, item lines. Existing UI supports scanner-style sequence and paste import. | Required API fields are largely permissive; receive scanner UI currently requires pallet and control locally. `POST /pallets/` creates one pallet and its item lines. Explain duplicate IDs and returned validation. |
| Scan `/scan` | Warehouse/admin scan or create pallet | Camera/manual input; `POST /pallets/scan`, create via `POST /pallets/`; wrap and mark ready endpoints | Keep ZXing camera/manual fallback. Scan logs only; creation and wrap are distinct. Show camera denial/error and retry. |
| Put-away `/rack`, `/putaway` | Forklift/supervisor/admin | `GET /pallets/ready-putaway/queue`, `GET /locations/available?location_type=RACK`, `GET /locations/resolve-qr`, `POST /pallets/putaway` | Preserve assigned-rack requirement and scan confirmation. Show expected vs scanned location; conflict should refresh queue/location. Alias routes render same screen. |
| QC update `/qc-update` | QC/supervisor/admin import daily QC quantities | `POST /qc/import`, `POST /qc/import/csv`, `GET /qc/` | Must encode paste according to actual query parameter; present import counts/errors, not just a generic toast. CSV/TXT only. |
| QC management `/qc` | QC/supervisor/admin review pending/on-rack stock and hold/approve/reject | `GET /pallets/qc-pending`, pallet lists/item lines/eligibility, `POST /pallets/qc-approve`, `qc-reject`, `qc-hold` | Required reason for rejection and hold; QC hold only from IN_RACK_HOLD. Role distinction: supervisor cannot create QC hold. |
| Ready transfer `/ready-transfer` | Supervisor/admin FIFO queue | `GET /pallets/ready-transfer/list`; item lines, eligibility | API permits any active role, current page is supervisor/admin only. Show hold and QC gating and FIFO; read eligibility rather than duplicating it. |
| Transfer out `/transfer-out` | Warehouse/supervisor/admin | Current page uses pallet list/dispatch/transaction services; `GET /pallets/`, `GET /pallets/{id}/eligibility`, `POST /pallets/release` only for authorized pages, `POST /pallets/dispatch` | Preserve storage-vs-direct-out distinction; storage must be RELEASED, direct out DISPATCH_READY. Verify actual component endpoint wiring if retaining this screen. |
| Release `/release` | Supervisor/QC/admin scan storage pallet for release | `POST /pallets/scan` as applicable, `GET /pallets/{id}/eligibility`, `POST /pallets/release` | Consequential action; show hold age/expected timestamp and overdue reason enum/details. Don't release direct-out. |
| Dispatch `/dispatch` | Warehouse/supervisor/admin dispatch scan | `POST /pallets/scan` as used, `GET /pallets/{id}/eligibility`, `POST /pallets/dispatch` | Confirm pallet identity and eligibility/status before dispatch. Prevent duplicate dispatch in UI but rely on backend too. |
| Master locator `/locator` | All roles search stock and locations | `GET /pallets/`, `GET /locations/`, CSV export only supervisor/admin | Existing backend has no general search/filter endpoint; current UI may filter fetched page client-side. Do not imply exhaustive search across full DB without paging/refetch. Export is role restricted. |
| Pallet history `/history` | All roles inspect a selected pallet and its audit trail | `GET /transactions/pallet/{id}`, pallet detail and item line endpoints | Full event list is newest-first. Confirm whether selected pallet is resolved by ID or another component flow; audit fields can be nullable. |
| QR management `/qr` | Current UI admin; generate labels | `GET /locations/`, `GET /qr/locations/{id}/qr`, `GET /qr/locations/batch-qr` | Binary PNG/PDF downloads; batch API permits supervisor although frontend route is admin-only. Avoid treating QR generation as location CRUD. |
| Administration `/admin` | Admin user, product, location, settings | CRUD endpoints in Users/Products/Locations and GET/PUT `/settings/`; QR link | Tabs/forms, validation, last-admin conflict, occupied location conflict, uniqueness. No delete endpoints. Password only on create/reset through admin update; never display stored password. |

### Navigation proposal (recommendation)

Use task-centered desktop sidebar and mobile drawer with compact groups: **Operations** (Dashboard, Receive, Scan, QC update, Put-away), **Stock movement** (QC management, Ready to transfer, Transfer out, Release, Dispatch), **Inventory** (Locator, Pallet history), **Administration** (QR labels and admin). Filter links by the existing UI role map, but continue to handle backend 403. Keep both `/rack` and `/putaway` routable. Clarify the pages “Release” vs “Dispatch” rather than merging their distinct rules.

## 9. UI/UX Design System Requirements

These are design recommendations, not backend facts. Use ENAYAH WAREHOUSE branding, restrained deep navy and neutral surfaces, with purposeful blue/green/amber/red status accents. Prioritize quick scanning and readable identifiers over decorative charts.

- Desktop: persistent compact sidebar; top bar with brand, user/role, and sign-out; page title, context, primary action. Mobile/tablet: drawer or task navigation, touch-friendly scanner forms, responsive tables that preserve IDs and quantities.
- Workflow screens should show the current pallet, current status, next allowed action, and reason an action is unavailable. Keep receive/scan/put-away keyboard and barcode-scanner friendly; focus the next field where useful without trapping keyboard navigation.
- Tables: practical filters and sortable columns where the client has enough data; status badges include text/icon, not color alone. Preserve full pallet IDs, control numbers, rack codes, dates, and decimal quantities.
- Forms: persistent labels, required indicators when actually required, inline field errors, explicit units, disabled/loading states, and server error messages. Avoid assuming API-required fields from UI conventions.
- Provide consistent skeleton/loading, empty, success, validation, camera-permission, API/network, 401, and 403 states; toast can supplement but should not replace durable import/action results.
- Use semantic HTML, accessible names, keyboard focus, adequate contrast, reduced-motion support, and confirmation for dispatch/release/other consequential actions.
- Use consistent typography, spacing, icons, borders, focus rings, and component behavior. Avoid unnecessary animation or charts. Do not remove existing data/actions to make screens appear simpler.

## 10. Frontend Architecture and Integration Rules

### Current stack and commands

`frontend/package.json`: React 18.2, React DOM 18.2, TypeScript 5.3, Vite 5, React Router 6, Axios 1.6; ZXing Browser for scanning; date-fns, qrcode.react, Recharts are installed. Existing scripts: `npm run dev`, `npm run build` (`tsc && vite build`), `npm run preview`, `npm start` (Vite host 0.0.0.0:3000). Preserve Vite + React + TypeScript unless there is a necessary, explicitly justified frontend-only improvement.

### API base URL and deployment

`frontend/src/services/api.ts` uses `import.meta.env.VITE_API_URL` or fallback `${window.location.protocol}//${window.location.hostname}:8000`. Vite has no API proxy configured. Docker Compose passes build arg `VITE_API_URL` default `http://localhost:8000`; API is separately published on port 8000. Browser must be able to reach that address. CORS is controlled by backend `CORS_ORIGINS`; do not assume same-origin proxying.

Frontend Dockerfile builds static Vite `dist` with Node 18 Alpine and serves it from Nginx Alpine on port 3000. `nginx.conf` falls back to `/index.html` for SPA routes and caches static assets. Preserve this deployment model. Compose runs PostgreSQL 15, backend migration + seed + Uvicorn on 8000, frontend on 3000. Backend Dockerfile/requirements determine Python/FastAPI version; requirements pin FastAPI 0.104.1, SQLAlchemy 2.0.23, Pydantic 2.5.0, pydantic-settings 2.1.0, Alembic 1.12.1, python-jose, passlib/bcrypt, psycopg2, qrcode and reportlab.

### Recommended frontend structure

- Keep route definitions centralized and stable. Model frontend role rules with `UserRole` enum and typed route metadata; do not use frontend checks as backend authorization.
- Use a single Axios API client with configurable base URL and bearer token injection. Keep URL-encoded login encoding. Set multipart headers correctly for file upload (allow browser boundary generation if needed).
- On startup, if a token exists, validate with `/auth/me`; treat localStorage user as cache only. On 401 clear session and redirect once; on 403 show access denied without looping to a route that triggers the same forbidden request. Logout is local-only.
- Derive TS interfaces from Pydantic schemas above. Preserve nullable/optional fields, enum string unions, `metadata`, nested locations/product, and raw-array responses. Don't assume pagination envelopes.
- Organize API services by auth, pallets, locations, products, users, transactions, QC, dashboard, settings, and QR/downloads. Keep business calculations server-sourced, especially eligibility and QC summaries.
- Use shared form controls, status tags, tables, empty/loading/error states, confirm dialogs, scan input/camera component, and download helper. Parse `detail` and retain structured QC import result errors.
- Pagination: API list endpoints accept skip/limit but don't return totals. Use incremental “load more” or page until a short page; avoid fabricating total counts. Endpoints without pagination can return unbounded sets.
- Search/filter: there is no server-side query/search contract for pallets, products or locations beyond pallet status/load_type, available location type, and skip/limit. If client-side filtering a fetched slice, label its scope or page through all records. Do not invent query parameters.
- Use server responses after mutations and re-fetch queue/availability to prevent stale locations and statuses.

## 11. Backend/Frontend Contract Discrepancies

| Area | Backend actual behavior | Existing frontend assumption | Frontend-only handling |
|---|---|---|---|
| Login encoding | OAuth2 form URL encoded | `FormData` multipart | Send URLSearchParams / URL-encoded fields; keep endpoint and payload names. |
| QC paste import | `data` is a required query parameter | Service posts bare string as body | Send `data` as query param exactly or multipart CSV endpoint. Verify no backend changes. |
| Configurable hold | Settings expose configurable hours; pallet creation and eligibility hardcode 48h | Dashboard says fixed 48h; setting UI may imply effective config | Display current backend behavior accurately; do not promise setting changes eligibility. Flag for owner/backend follow-up; no frontend-only way to reconcile. |
| QC release vs pallet decision | Quantity matching controls transfer eligibility; QC approve endpoint changes status separately | UI may conflate approvals and imported release quantities | Present both signals distinctly and use `/eligibility`/`item-lines` for quantity readiness. |
| Transfer permissions | `/pallets/ready-transfer/list` permits any active user | `/ready-transfer` frontend route restricted supervisor/admin | Preserve existing UI restriction unless product owner requests change; backend still decides authorization. |
| Batch QR permissions | Backend allows supervisor/admin | `/qr` route admin only | Keep existing UI access by default; document supervisor access is technically available but not currently routed. |
| Pallet search | Backend list supports skip/limit/status/load_type only | Locator UI includes search and filters | Client-side search of loaded records only; page through records if exhaustive search is required. |
| Receive bulk paste | Backend supports item_lines on a single pallet creation and append endpoint by numeric pallet DB ID | Existing receive code loops one create per row and cannot actually append duplicate pallets | Do not claim duplicate rows merge. Group lines by pallet and create once, or fetch existing pallet ID then call append endpoint; ensure this is a genuine sequence and show partial failure. Each row's quantity validation is not enforced positive by schema. |
| Item line details | `GET /pallets/{id}/item-lines` returns custom response with QC summary | TypeScript `PalletItemLine` includes only base line fields/QCSummary inconsistently | Add response type with `qc_summary`; don't expect QC summary nested on standard pallet line unless returned. |
| Role redirect | Frontend has route allow-list and role landing redirect | UI may rely on hidden nav only | Preserve landing paths, handle `/` and `/login`, and avoid redirect loop for role whose landing route itself is forbidden. Current catch-all can route to `/` and redirect again for unsupported role scenarios. |
| QR navigation | Route frontend ADMIN-only | API single QR permits any active user, batch permits SUPERVISOR/ADMIN | Preserve UI route rule unless expressly adjusted; no security reliance on it. |
| Dashboard metric labels | `qc_hold` only counts QC_HOLD; empty racks uses every location | Current label says `QC HOLD / PARTIAL`; “empty racks” sounds rack-only | Label according to exact metric or adjust visual copy; do not infer partial count or rack-only count. |

## 12. Unsupported Features and Unverified Behaviors

### Unsupported by current backend

- Delete endpoints for user, product, location, pallet, QC release, or item line.
- General-purpose pallet update endpoint, despite `PalletUpdate` schema and CRUD function existing.
- A distinct transfer/move-to-location operation for a pallet already placed in rack; current transfer-out page must map to release/dispatch semantics, not invent movement API.
- Server-side free-text search/sort/filter for locator/history beyond documented query parameters.
- Dedicated hold create/clear endpoint apart from QC hold/reject and release reason capture.
- Excel `.xlsx` upload; QC file endpoint accepts `.csv`/`.txt`; pallet receive has a paste UI only.
- Password change for the currently authenticated user, token refresh/revocation endpoint, or frontend credential reset workflow.
- Cancellation workflow despite `CANCELLED` enum.
- A server pagination total/count envelope.

### Unverified or source limitations

- `PalletItemLineInput.quantity` is required but has no `gt=0` validation; zero/negative numeric quantities may be accepted by schema. Do not impose hidden assumptions without product decision.
- `PalletUpdate` has no registered API endpoint; do not expose edit status/location actions using it.
- Location-capacity is binary occupancy, not multi-pallet capacity. “Capacity” is number of locations and occupied booleans; no capacity field or aggregate logic exists.
- `QUARANTINE` release/exit process is not implemented by an API route.
- `CANCELLED` transition is not implemented by an API route.
- Confirm correct UI behavior for a user whose role's prescribed landing path is not accessible due backend state, and whether admin should access QC dashboard pages directly (frontend currently restricts some).
- Database-level behavior for nullable composite unique QC key and concurrent creation conflicts may differ by PostgreSQL semantics; API does not normalize every integrity exception to a documented response.
- Import parser uses simple line/comma splitting for paste (not a full quoted CSV parser); uploaded CSV uses Python `csv.reader`. Existing receive paste logic has its own parser and fails to append duplicate pallet lines. Treat as current frontend bug, not backend support.
- No API contract for product/location search beyond list endpoints was found. Existing page-side behavior should be inspected before claiming exhaustive search.

## 13. Lovable Implementation Instructions

> **Build the frontend only. Do not modify the FastAPI backend, PostgreSQL schema/data, migrations, API route paths, API request/response contracts, or Docker architecture.**

1. Use React, TypeScript, and Vite consistent with this repository. Preserve React Router and deep-link/Nginx SPA behavior.
2. Implement the exact API contract in Section 3, including URL-encoded login, bearer authorization, raw arrays, optional/null fields, binary downloads, and multipart file imports.
3. Preserve the five roles and distinguish backend permissions from frontend visibility. Never treat a hidden button as authorization. Handle 401 and 403 without loops.
4. Preserve all current route paths and workflows, including both `/rack` and `/putaway`. Keep storage and direct-out paths distinct.
5. Use the existing API for every implemented feature. Do not invent endpoint paths, response fields, status values, user data, permissions, or warehouse rules. Use mock data only in a clearly labeled isolated preview; never silently replace an API result.
6. Never hardcode credentials, secret keys, tokens, private user data, or production values. Do not use third-party authentication or require a new backend/database migration.
7. Implement functional interactions, server validation feedback, and real file downloads, not static mockups. Where an API capability is missing, label it unsupported and report it rather than simulating success.
8. Keep `VITE_API_URL` deployment support, separate API origin/CORS behavior, Nginx fallback, and Docker build compatibility. Do not assume a development proxy exists.
9. Use `/pallets/{id}/eligibility` and item-line QC summaries rather than recreating eligibility logic in the browser. Treat configurable hold mismatch as an existing backend limitation.
10. At completion, provide a concise list of implemented screens, API contract issues discovered, unsupported backend features that block UI actions, and build/test results. Do not claim acceptance checks passed without exercising them.

## 14. Acceptance Criteria and Testing Checklist

### Authentication and access

- [ ] Valid credentials are submitted as `application/x-www-form-urlencoded`; returned bearer token is used on protected requests.
- [ ] Invalid credentials show durable, useful feedback and do not expose secrets.
- [ ] `/auth/me` initializes/validates session; expired token clears local state and returns to login once.
- [ ] 401 and 403 produce different handling; neither can cause redirect loops.
- [ ] All five roles see only intended frontend navigation; direct backend 403 remains handled.
- [ ] Password and JWT are never shown in UI/logs or embedded in source.

### Contract and workflows

- [ ] Login, receiving, duplicate pallet handling, append item lines, scan, wrap, ready-putaway, QR location validation and put-away use exact methods, paths and payload shapes.
- [ ] Storage and direct-out dispatch paths respect backend state requirements.
- [ ] Release surfaces due/overdue status, exact reason values, and Other-details requirement.
- [ ] QC import supports paste query encoding and CSV/TXT multipart upload; shows counts and row errors.
- [ ] QC hold/approve/reject use correct role availability and reasons; quantity-based QC summaries remain distinct from status decisions.
- [ ] Dashboard uses real metric semantics and handles top-10 ready pallets correctly.
- [ ] Locator/history preserve IDs and timestamps, and do not claim unsupported server-side search/filtering.
- [ ] QR PNG and batch PDF downloads work with binary response handling and documented permission rules.
- [ ] Admin user/product/location/settings operations show validation, duplicate, last-admin, and occupied-location conflicts.
- [ ] Mutations use server response/refetch; transactions/audit history remain visible where API supports it.

### Reliability, responsive design, and deployment

- [ ] Raw arrays, null values, nested objects, enums, numeric quantities, and ISO timestamps parse correctly; no invented `{data}` envelope.
- [ ] Loading, empty, success, field validation, 400/404/409/422, network, 401, and 403 states are implemented.
- [ ] Camera scan works where browser permissions/hardware allow; manual input remains available; camera failure has recovery guidance.
- [ ] Desktop, tablet, and phone layouts work; barcode workflows retain practical touch targets and keyboard focus.
- [ ] Accessibility basics: semantic forms/tables/headings, associated labels, keyboard navigation, focus visibility, contrast, non-color status, reduced motion.
- [ ] `npm run build` completes TypeScript validation and Vite production build.
- [ ] Docker image still builds static assets and Nginx serves SPA deep links at port 3000.
- [ ] Browser can reach the configured `VITE_API_URL`; backend CORS permits the deployed frontend origin.
- [ ] Each criterion is marked complete only after the corresponding behavior is exercised; visual appearance alone is not verification.

### Primary source map for claims

- Router registration and public endpoints: `backend/app/main.py`
- Auth/JWT/roles: `backend/app/api/auth.py`, `backend/app/core/{security,deps,config}.py`, `backend/app/crud/user.py`, `backend/app/schemas/user.py`
- Domain endpoints/schemas: `backend/app/api/*.py`, `backend/app/schemas/*.py`
- Persistence and rules: `backend/app/models/*.py`, `backend/app/crud/*.py`
- Schema evolution/seed: `backend/alembic/versions/*.py`, `backend/seed_data.py`
- Expected flows and role tests: `backend/tests/test_workflows.py`, `backend/tests/test_admin.py`, `backend/tests/conftest.py`
- Existing routes/session/services: `frontend/src/App.tsx`, `contexts/AuthContext.tsx`, `services/*.ts`, `types/index.ts`, `pages/*.tsx`
- Build and serving: `frontend/package.json`, `vite.config.ts`, `Dockerfile`, `nginx.conf`, root `docker-compose.yml`

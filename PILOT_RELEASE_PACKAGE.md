# ENAYAH Pallet Control — Pilot Release Package

This package supports a **small, controlled warehouse pilot**. It is not authorization to connect to production or a substitute for site, security, or quality approval.

## Release status and gates

- Backend suite at the last verification: **47 passed, 0 failed**.
- PostgreSQL 17.5 concurrency, migration, constraint, and backup/restore checks passed against the isolated development environment. The concurrency write tests used a restored development clone.
- Frontend production build: **PASSED** with the local installed dependencies; TypeScript and Vite completed successfully (details below). `npm ci` was not run in this verification.
- Physical Zebra scanner test: **PENDING**.
- The current repository contains uncommitted project changes. Before deployment, an authorized reviewer must approve the intended source changes and produce a versioned, reviewable release artifact. Preserve the working tree; do not use `git reset`, `git clean`, or copy `.env`, UAT backups, database files, `.venv`, `node_modules`, or development test rows into the pilot.
- **Do not start a pilot with `docker-compose.yml` alone.** Its default backend command runs `seed_data.py`, which creates example products, 36 fixed rack locations, and four demonstration pallets. Use the pilot override below, which skips demo seeding.
- The tested local PostgreSQL version was 17.5; the repository’s Docker image is PostgreSQL 15. Pilot acceptance on the exact approved PostgreSQL version is **PENDING**.

### Administrator approval required

Obtain explicit site administrator/security approval before: provisioning the pilot host/network; approving the database name, owner, version, backup destination and retention; setting secrets; publishing TLS/API/frontend endpoints or firewall rules; applying migrations; creating the first administrator; loading product/rack masters; and beginning any live receiving or dispatch.

## 1. Build and verify the frontend

From `frontend/`, using the checked-in lockfile:

```powershell
npm ci
npm run build
```

The build runs TypeScript checking and Vite’s production bundler. Confirm that `frontend/dist/index.html` and its referenced JavaScript/CSS assets exist. Set `VITE_API_URL` **before** building; it is compiled into the frontend. For the pilot it must be the approved HTTPS API origin. Rebuild after changing it.

### PILOT BUILD VERIFICATION

Record the actual run before release:

| Item | Result |
|---|---|
| Command executed for this package | `npm run build` (`frontend/`) |
| Build result | **PASSED** — `tsc` succeeded; Vite 5.4.21 transformed 351 modules and generated `dist/index.html`, JS and CSS bundles. Build completed in 11.45 seconds. |
| Build timestamp / release commit | 2026-11-29 (local build); release commit not frozen |
| Browser smoke test against pilot candidate | Fill after authorized pilot staging test |

The build used dependencies already installed in `frontend/node_modules`; clean-lockfile installation via `npm ci` remains to be run against the approved release artifact.

Do not mark a build verified from an earlier build or from a source-only review.

## 2. Environment template

Start from [`.env.pilot.example`](.env.pilot.example), copy it to `.env.pilot` on the approved pilot host, and replace every placeholder. `.env.pilot` is ignored by Git; keep it out of release archives and support tickets. Do not paste secrets into chat or terminal command history.

Generate a distinct random database password and API signing secret for this pilot environment using the organization’s secret manager. `SECRET_KEY` must be at least 32 random bytes (the template suggests 64 hexadecimal characters). Do not reuse a development or production secret. Set:

- `POSTGRES_DB` and `POSTGRES_USER` to pilot-specific values.
- `CORS_ORIGINS` to the exact HTTPS frontend origin, with no wildcard.
- `VITE_API_URL` to the HTTPS API origin reachable from warehouse browsers.
- `TIMEZONE` to the approved IANA site timezone.
- The `BOOTSTRAP_ADMIN_*` values are present only because the base Compose file requires interpolation. The pilot override does not run the seed script; these are not the pilot administrator credentials. Use the interactive bootstrap procedure below.

The current Compose configuration does not provide TLS termination. An administrator must configure an approved trusted HTTPS reverse proxy and DNS before users access the pilot. The proxy should forward the frontend to `127.0.0.1:3001` and API to `127.0.0.1:8001`; PostgreSQL stays on the private container network (its host port is bound to loopback for local administration only).

## 3. PostgreSQL setup and pilot startup

The repository’s Compose database image is PostgreSQL 15 Alpine. Provision a **new, empty pilot database/volume**; never point this procedure at `enayah_local_uat`, a production database, or a development backup. The pilot uses Compose project name `enayah-pilot` and separate container names/ports.

Requires Docker Compose v2.24.4 or newer for the `!override` port replacement used by the pilot overlay. From the repository root in PowerShell, after administrator approval and after configuring `.env.pilot`:

```powershell
$compose = @('--env-file', '.env.pilot', '-f', 'docker-compose.yml', '-f', 'docker-compose.pilot.yml')
docker compose @compose config
docker compose @compose up -d postgres
docker compose @compose run --rm backend alembic upgrade head
docker compose @compose run --rm backend python bootstrap_pilot_admin.py
docker compose @compose up -d --build backend frontend
docker compose @compose ps
```

Before `up`, inspect the resolved Compose configuration. Confirm the database name and project/container names are the approved pilot values, and that published ports are exactly `127.0.0.1:55440`, `127.0.0.1:8001`, and `127.0.0.1:3001` (no other host bindings). Confirm frontend build API URL/CORS origins are the approved HTTPS addresses. Stop if any value refers to development or production unexpectedly. The overlay explicitly replaces base port bindings and the backend seed command.

The migration command applies only the repository’s reviewed Alembic revisions to the new pilot database. The bootstrap script displays the connected database and role, requires the operator to type the exact database name, refuses a database name containing `prod`/`production`, refuses to create a second active admin, asks for the password interactively, and creates only one administrator. It does not run `seed_data.py` or create sample pallets, products, rack locations, QC releases, or transactions.

After startup, an administrator should verify `/health`, sign in, confirm the empty pilot dashboard, and complete product and location setup before receiving stock. Do not copy UAT rows or “clean up” audit records from another environment.

## 4. Native development startup (development only)

Use a separate development PostgreSQL database and development-only credentials. Do not use SQLite as evidence of PostgreSQL behavior.

Backend, from `backend/` in PowerShell (supply values through a protected local environment; placeholders below are not credentials):

```powershell
# Once per development checkout, from `backend/`:
py -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Each backend start, from `backend/`, after its development DB is available:
$env:DATABASE_URL = 'postgresql://<dev_user>:<dev_password>@127.0.0.1:<dev_port>/<dev_database>'
$env:SECRET_KEY = '<unique-development-secret-at-least-32-characters>'
$env:CORS_ORIGINS = 'http://127.0.0.1:3000'
$env:TIMEZONE = 'Asia/Riyadh'
& .\.venv\Scripts\python.exe -m alembic upgrade head
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Frontend, in a separate terminal from `frontend/`:

```powershell
npm ci
$env:VITE_API_URL = 'http://127.0.0.1:8000'
npm run dev -- --host 127.0.0.1 --port 3000
```

Local development startup above intentionally does not run `seed_data.py`. The default Compose startup does run it and is not the pilot path.

## 5. Backup and restore

Back up before migrations and daily under the site’s approved retention policy. Protect backup files like warehouse records: they contain operator IDs, pallet identifiers, transaction history, QC allocations, and reversals. Encrypt them at rest and store an off-host copy. Do not commit backups.

Bash example, using the Compose project and environment file above:

```bash
mkdir -p secure-backups
docker compose --env-file .env.pilot -f docker-compose.yml -f docker-compose.pilot.yml \
  exec -T postgres sh -c 'pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  > secure-backups/enayah-pilot-$(date +%Y%m%d-%H%M%S).dump
```

For restore drills, create a **new separate empty database** and restore there; never use `--clean` or restore over the active pilot database. Example with a host that has PostgreSQL client tools and an approved local-only connection:

```bash
createdb --host 127.0.0.1 --port 55440 --username <pilot_db_user> enayah_pilot_restore_check
pg_restore --host 127.0.0.1 --port 55440 --username <pilot_db_user> \
  --dbname enayah_pilot_restore_check secure-backups/<backup-file>.dump
```

Compare migration revision and counts for pallets, item lines, QC releases, allocations, reversals, and transactions. Verify representative audit entries and rack reconciliation. Record who performed the restore drill and its result. Do not delete history to make counts agree.

## 6. Administrator and warehouse account setup

The first administrator is created by `bootstrap_pilot_admin.py` once, after migrations and target-database confirmation. Store its initial password in the organization’s approved credential manager and deliver it privately. Do not reuse bootstrap credentials or keep a password in a shared checklist.

The administrator then opens **Admin → Users** and creates named, individual accounts with the minimum required role:

- **WAREHOUSE:** receiving scans and dispatch workflow.
- **FORKLIFT:** put-away and rack movement/removal.
- **QC:** QC import, QC hold/reject/approve, and allocation reversals.
- **SUPERVISOR:** dashboard, oversight, and approved operational actions.
- **ADMIN:** user, product, location, and system administration; restrict to designated administrators.

Use unique employee IDs and usernames. Do not share accounts. Deactivate leavers through the Admin page; never delete users or transaction history. Products and rack locations are also maintained there. Enter approved master data only—no sample catalog or demo pallet data.

## 7. Product and rack/location master setup

Before receiving, administrators load the approved product codes and names under **Admin → Products**. Then create one location record per physical position under **Admin → Locations** with a unique location code and the approved zone, rack, level, position, and location type. Use the physical site’s actual layout; the pilot override does not seed a rack layout.

Review for duplicate or missing positions, ensure each QR value/location code uniquely identifies one slot, and print labels from **Location QR Codes**. Affix and physically scan-check each label before opening the rack to operators. Never mark an occupied or assigned location inactive. Rack movements and removals require an operator and reason and remain in history.

## 8. Zebra scanner configuration (keyboard/HID)

Physical Zebra verification remains **PENDING** until the exact device/model is connected and tested. For a pilot candidate scanner, an authorized technician should:

1. Configure the scanner for USB or Bluetooth **HID Keyboard** mode using the manufacturer’s setup guide for that model.
2. Select the barcode/QR symbologies actually printed on pallet and rack labels.
3. Configure a single **Enter/CR suffix** if supported. The scan pages use Enter to submit or move focus; avoid tab suffixes or multiple suffix characters.
4. Match the scanner keyboard country/layout to the warehouse workstation.
5. In a harmless text field, scan a test label and confirm the exact value and one Enter, with no extra characters or duplicate scan.
6. In the application, test pallet scan, rack scan, dispatch lookup, and release lookup with an authorized test pallet in the pilot test window. Confirm the focused field receives one scan and that no action is repeated.

Have a manual-entry fallback and label replacement process. Record model, firmware, interface, suffix setting, tested workstation, and operator sign-off. Do not mark Zebra acceptance complete from a simulated keyboard test.

## 9. Operating documents

- [Warehouse Operator SOP](WAREHOUSE_OPERATOR_SOP.md)
- [QC User Guide](QC_USER_GUIDE.md)
- [Daily Reconciliation Checklist](DAILY_RECONCILIATION_CHECKLIST.md)

## 10. Known limitations and pending acceptance

- Physical Zebra scanner test is pending.
- The local UAT PostgreSQL concurrency/migration checks used PostgreSQL 17.5. The repository Compose file currently selects PostgreSQL 15 Alpine; acceptance on the exact pilot database version is pending.
- The application container does not include TLS termination. A trusted HTTPS proxy, DNS, firewall restrictions, API origin, and CORS configuration require administrator/security approval.
- Default `docker-compose.yml` startup runs demo seeding. The pilot override deliberately skips it. Do not run the base file alone against a pilot database.
- The warehouse’s actual product, rack master, scanner model, label quality, user accounts, backup retention, restore owner, and operational exception contacts must be approved and populated by site staff.
- This repository’s current development working tree has existing uncommitted work. A reviewer must freeze and approve a release commit/artifact before pilot deployment. This package does not deploy or connect to production.

## 11. Development-to-pilot release procedure

1. **Freeze source (reviewer approval):** review the complete diff and tests, approve a commit/tag, and build from that version. Preserve the working development tree; do not copy it wholesale to the pilot host.
2. **Create a clean pilot environment (infrastructure/admin approval):** provision a new host/Compose project and empty PostgreSQL database/volume. Do not clone or restore development/UAT data into it.
3. **Set secrets and endpoints (security/admin approval):** create a new `.env.pilot`; configure separate database credentials and API secret, HTTPS origins, TLS proxy, firewall, timezone, and backup destination.
4. **Validate configuration:** resolve `docker compose config` with `docker-compose.pilot.yml`; stop on any unexpected database, host port, or domain.
5. **Build the release:** run the frontend build and build backend/frontend images from the approved release artifact.
6. **Migrate the empty pilot DB (DBA/admin approval):** take an empty-database snapshot if required by site policy, then run the explicit Alembic command. Record the resulting revision.
7. **Bootstrap the admin (site admin):** run the interactive bootstrap script, confirm the exact pilot DB, and verify login.
8. **Configure master data (warehouse/quality approval):** create users, products, actual rack positions and QR labels; verify a small set of labels physically.
9. **Pre-pilot acceptance (warehouse/QC/supervisor approval):** verify browser HTTPS login, receiving, QC upload/allocation, mixed hold behavior, dispatch blocking/success, occupancy reconciliation, transaction history, backup, and scanner model. Use only explicitly identified pilot test labels and follow the site’s test-data disposition policy.
10. **Authorize controlled pilot:** site owner signs the checklist, names the supervisor and support contact, and defines shift scope and stop/escalation criteria. Do not open live receiving before sign-off.

No production connection, deployment, or production-data change was performed while preparing this package.

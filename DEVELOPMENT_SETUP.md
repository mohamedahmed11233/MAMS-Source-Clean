# Development setup

## Prerequisites

Python 3.12, Node 22.12+ (host: Node 24), npm, Docker Desktop with Linux engine running.
Compose supplies PostgreSQL 17, Redis 7.4, Django, FFmpeg, worker, beat and Vite.
Ports 5432, 6379, 8000 and 5173 must be available. First setup needs internet;
stage packages and images before disconnected LAN use.

The committed frontend `.npmrc` disables optional peer-provider resolution: tests use
jsdom and do not need Vitest's browser/cloud/edge providers. `npm ci` uses the lockfile.

## Configure

From the repository root in PowerShell:

```powershell
python infrastructure/setup_env.py
```

Generates ignored `.env` with random Django/PostgreSQL/Redis secrets. Refuses to overwrite
an existing file and never prints values. Do not commit `.env`. No default passwords ship.

## Full development environment

```powershell
docker compose --env-file .env -f infrastructure/compose.yaml config --quiet
docker compose --env-file .env -f infrastructure/compose.yaml up --build -d
docker compose --env-file .env -f infrastructure/compose.yaml ps
```

Backend migrates before starting. Open `http://localhost:5173`.
API: `http://localhost:8000/api/health/live/` and
`http://localhost:8000/api/health/ready/`. Frontend also proxies `/api/health/ready/`.
All development host ports bind to loopback.

```powershell
docker compose --env-file .env -f infrastructure/compose.yaml exec backend python manage.py check
docker compose --env-file .env -f infrastructure/compose.yaml exec backend python manage.py makemigrations --check --dry-run
docker compose --env-file .env -f infrastructure/compose.yaml exec backend pytest
docker compose --env-file .env -f infrastructure/compose.yaml exec frontend npm test
docker compose --env-file .env -f infrastructure/compose.yaml exec frontend npm run build
docker compose --env-file .env -f infrastructure/compose.yaml exec worker celery -A config inspect ping
```

Full pytest includes live PostgreSQL/Redis/Celery tests. Wait for the worker first.
Unit mocks are not evidence of real connectivity. Beat has no domain schedules yet.

```powershell
docker compose --env-file .env -f infrastructure/compose.yaml logs --tail 100 backend worker beat
docker compose --env-file .env -f infrastructure/compose.yaml stop
```

Stop preserves volumes. Do not discard volumes to resolve errors. Backup is Phase 8;
do not load production assets now. The development image includes test tools and
FFmpeg; pip uses exact version constraints. Production images are Phase 10.

## Native editing and unit checks

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt -c backend/requirements-lock.txt
npm.cmd --prefix frontend ci
./infrastructure/verify.ps1
```

The verification script runs Django checks, Ruff, backend tests, frontend tests/build and
Compose validation. Starting in Phase 2, the backend authentication tests require a real
PostgreSQL development role with CREATEDB for pytest's separate test database. Redis and
worker verification is separate. For DB-independent foundation checks only, run from backend:
`../.venv/Scripts/python.exe -m pytest -m 'not integration and not django_db'`.
For hot reload, run in separate terminals:

```powershell
.venv/Scripts/python.exe backend/manage.py runserver 127.0.0.1:8000
npm.cmd --prefix frontend run dev
```

Native backend can use container dependencies:

```powershell
docker compose --env-file .env -f infrastructure/compose.yaml up -d database redis
.venv/Scripts/python.exe backend/manage.py migrate
```

Root `.env` defaults target loopback; Compose overrides hosts to `database` and `redis`.
Set a real absolute local MEDIA_ROOT for native Phase 4 processing. Use Linux container
Celery workers: native Windows Celery is not the supported deployment target.

## Storage and configuration

MEDIA_ROOT is private. Compose's media volume is a development placeholder. Phase 4
configures NAS/shared storage. Mount the same NAS folder at `/data/media` for API and
worker using a deployment override. Never put NAS credentials/paths in frontend variables.
VITE_PROXY_TARGET is a non-secret proxy target; browser API URLs remain relative.
Timezone is Africa/Cairo. Arabic/RTL uses installed system fonts. Production secure-cookie,
HTTPS and firewall settings are finalized during deployment hardening.

## Troubleshooting

- Start Docker Desktop and verify `docker info` before Compose. On this implementation
  host Docker failed initializing its inference manager: `dockerInference` socket could
  not be accessed / invalid filename. This occurs before Compose. No global Docker
  data/settings were deleted. Repair the engine, then rerun live acceptance.
- Readiness 503 is expected while DB/Redis are unavailable. The UI shows unavailable
  services; network failures show an Arabic retry message.
- When adding a hostname, configure allowed hosts, CSRF origins and proxy target.
- Changing env credentials does not modify an existing PostgreSQL volume's credentials.
  Update credentials deliberately; never discard valuable volumes to fix access.
- Phase 2 exposes `/login`, `/profile`, `/users`, auth/user APIs and authenticated
  `/admin/` inspection. Phase 3 adds authenticated metadata endpoints for assets,
  taxonomy, projects, schedules, occurrences, visitors, versions and assignments.
  Phase 4 adds protected upload/preview/download/integrity/import APIs and `/upload`.
  No public static media route exists.
- Update dependency ranges deliberately, regenerate locks and rerun verification. Avoid
  unreviewed automatic major upgrades.

## Phase 2 account setup

After migration, create the initial administrator with `manage.py createsuperuser`;
never put a password in command arguments or source. Visit `/login`, then `/users` for
account administration or `/profile` for profile/password changes. See
[authentication operations](docs/AUTHENTICATION.md) for endpoint payloads, role policy,
CSRF behavior and administrator-assisted password recovery.

Docker remains the standard environment. Phase 2 may be verified using an isolated native
PostgreSQL 17 instance on loopback port 55432 when Docker is unavailable. Such a test
instance lives under ignored `.runtime/` and does not modify the committed `.env`, install
a system service or replace the configured database stack. Verification results and exact
database scope are recorded in the Phase 2 report. This is not Redis/Celery acceptance.

On this workstation, the verified native runtime can be restarted without changing `.env`:

```powershell
& ./.runtime/postgresql-test/pgsql/bin/pg_ctl.exe -D ./.runtime/postgresql-test/data -l ./.runtime/postgresql-test/server.log -o "-h 127.0.0.1 -p 55432" start
$env:POSTGRES_PORT = '55432'
$env:POSTGRES_DB = 'mams_phase2'
.venv/Scripts/python.exe backend/manage.py migrate
.venv/Scripts/python.exe backend/manage.py createsuperuser
.venv/Scripts/python.exe backend/manage.py runserver 127.0.0.1:8000
```

Run `npm.cmd --prefix frontend run dev` in another terminal. These process-scoped settings
target an isolated development database. To stop that PostgreSQL instance after closing
the backend: `./.runtime/postgresql-test/pgsql/bin/pg_ctl.exe -D ./.runtime/postgresql-test/data stop`.
The runtime is local/ignored and is not a replacement for Docker setup on other workstations.

## Phase 3 database and API checks

Run `manage.py migrate` against the selected development PostgreSQL database. Phase 3
adds `assets` and `projects` migrations; no fixture/seed data or file imports run. Check
`manage.py showmigrations assets projects` and `makemigrations --check --dry-run`.
The existing native test database retains the name `mams_phase2` as a workstation-only
development database; it now receives the Phase 3 schema as well. No `.env` rewrite is needed.

The verification script includes core API, model, migration, concurrency, rollback and
local HTTP tests against pytest's separate PostgreSQL test database. Redis/Celery tests
remain separate (`pytest` without the `not integration` filter). Development DB credentials
need CREATEDB; this is not the future production role policy.

See [the core API guide](docs/CORE_DATA_MODEL.md) for payloads and access rules. Core DELETE
is intentionally disabled pending Phase 8 recycle retention; archive projects with
`PATCH /api/projects/{id}/` and `{"status":"archived"}`. No media files are written by
the original Phase 3 metadata APIs. Actual file operations are provided by the approved
Phase 4 endpoints described below.

## Phase 4 media setup

Phase 4 has been approved and implemented. Install updated Python requirements/constraints,
then migrate. Pillow is used for image validation/EXIF; FFmpeg and FFprobe must be installed
for validation and derivative processing. The backend Dockerfile already installs FFmpeg;
the updated dependency lock installs Pillow when the image is rebuilt.

The user selected local private storage with configurable limits. Only `.env` MEDIA_ROOT
was changed to `.runtime/media`; existing credentials were preserved. Relative media roots
resolve from the repository root. Compose explicitly uses `/data/media` for API/workers.
Run `createsuperuser` interactively if no administrator exists, sign in, and visit `/upload`.
Editors can upload as well; Viewers can access authorized previews/downloads but not uploads.

Start the Celery worker for metadata/thumbnails; a stopped broker leaves stored assets in
queue_failed/pending and permits processing retry. No synchronous fake processing is used
as a replacement. Native tests can run processing directly and with a test-only memory Celery
worker while Docker/Redis are unavailable; that does not verify Redis transport.

See [media management](docs/MEDIA_MANAGEMENT.md) for complete limits, format support,
chunk protocol, private delivery/ranges, allowlisted import and recovery commands. The optional
NAS override demonstrates mounting the same real folder for API and worker. No physical NAS
was configured in this execution. Do not publish `/data/media` with an unauthenticated web-server alias.

## Phase 5 library setup and verification

Run `manage.py migrate` after updating the checkout. Assets migration 0004 adds a functional
PostgreSQL GIN index and an upload-date/id B-tree; it does not install extensions, seed records
or change media files. No additional Python/npm dependency or environment secret is required.
Existing installations should allow time for index creation; this small development migration
uses normal transactional index creation. Production migration planning belongs to Phase 10.

Sign in and open `/library` (alias `/search`); filters are stored in the URL. Viewers can browse
authorized assets, while existing upload/edit permissions remain enforced by the backend.
Use `/projects/{id}/assets` for a visible project's assets, including occurrence/version links.
Select an asset for real private previews, metadata, visible contexts and linked assets.

The native PostgreSQL commands above remain valid; the existing development database name is
still `mams_phase2`. The full non-integration test suite uses its own disposable test database.
Run `infrastructure/verify.ps1` with the shown PostgreSQL environment overrides. The benchmark
in `assets/tests/test_library.py` creates 500 temporary test assets and measures three actual
API requests with 100 results each; it does not populate the development media library.

See [search/library operations](docs/SEARCH_LIBRARY.md) for parameter semantics, pagination,
permission scopes and the remaining representative LAN/browser performance acceptance work.

## Phase 6 workflow setup

Run `manage.py migrate` for projects migration 0003, then restart the API. No new dependency,
environment secret or default account is introduced. Existing versions remain unsubmitted pending
drafts; production defaults to planned without inferring historical completion or approvals.

Visit `/workflows` after signing in with your existing account. Create/select a project; recurring
projects require a selected occurrence. Upload/select an output and save a version, submit it,
then review as an Administrator. A delivery request requires an approved original, and its
confirmation explicitly records delivery/presentation. See [workflow guide](docs/WORKFLOW.md).

The original file must be available and match its stored hash at submission/approval/delivery.
These operations work without Redis; generated previews still depend on Phase 4 Redis/Celery.
If a browser's old tab has not received the updated route, refresh it. The local trial remains
loopback-only; Phase 10 owns office LAN deployment and production migration/performance acceptance.

## Phase 7 calendar and automation

Run `manage.py migrate` (projects 0004), restart the API, worker and beat. No new secret or
Python/npm dependency is required. Visit `/calendar` to configure a recurring project's
schedule and explicitly generate the displayed month, or `/notifications` for your own alerts.
Recurring occurrence workflow pages expose prior references and capture-date proposals.

The existing Compose worker/beat services load the ten-minute task from Django settings.
Run only one beat scheduler. Native examples (use the existing PostgreSQL overrides above):

```powershell
.venv/Scripts/python.exe -m celery --workdir=backend -A config worker --pool=solo --loglevel=info
.venv/Scripts/python.exe -m celery --workdir=backend -A config beat --loglevel=info
.venv/Scripts/python.exe backend/manage.py run_automation
```

The final command executes one real operator sweep synchronously without a broker; it changes
configured projects' occurrences/notifications/capture proposals, so run it deliberately.
Full commands/policy are in the calendar guide.
Unowned older schedules are intentionally not run unattended; an authorized editor's update
claims ownership. Deactivated/demoted/ineligible owners cannot run schedule/capture automation.
Real Redis/beat integration remains unverified on this workstation; tests use isolated memory
transport only, with production settings retaining Redis and no eager/memory fallback.

## Phase 8 data protection setup

Run `manage.py migrate` for assets/projects 0005 and security 0001/0002; restart the API,
worker and beat. Existing records/credentials remain intact; no policy or recycle state is
assumed for existing data. Open `/security` as an Administrator. Asset details provide an
explicit two-step move to recycle. Project archive remains separate from DELETE/recycle.

BACKUP_ROOT defaults blank, intentionally disabling backup execution until a trusted operator
configures an existing private destination. User selected local verification first; no physical
external backup is claimed. Use BACKUP_RETENTION_DAYS (default 30), STORAGE_ALERT_PERCENT
(default 85) and an optional BACKUP_STORAGE_SENTINEL. The backup Compose override binds an
existing host directory and requires `.mams-backup-root`; create that marker deliberately only
after verifying the mounted destination. Secure it with the appropriate NTFS/POSIX/NAS ACLs.

`backup_mams` uses PostgreSQL 17 pg_dump/pg_restore (native ignored runtime is detected here;
otherwise set PG_DUMP_BINARY/PG_RESTORE_BINARY or PATH). The Dockerfile supplies client tools
from the official PostgreSQL 17 image; the changed container build still needs live validation.
For commands, destination retention and a non-overwriting restore drill, see
[security/data protection guide](docs/SECURITY_DATA_PROTECTION.md).

Run database tests sequentially against a given test database. Separate pytest processes must
use separate test database names; concurrent migration/flush suites on the same database conflict.
Use DJANGO_COOKIE_SECURE=true only with a working internal HTTPS endpoint (production Phase 10).

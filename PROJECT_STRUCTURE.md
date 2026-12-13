# Project structure

```text
backend/
  config/                 Django settings, URLs, WSGI/ASGI, Celery app
  apps/
    core/                 Health API, validated model base, access policy, atomic saves
    users/                User roles, auth/profile/admin APIs, services and tests
    assets/               Asset/taxonomy models, library/search, uploads, processing, delivery, imports
    projects/             Projects, occurrences, schedules, visitors, versions, assignments
  conftest.py              Shared database test fixtures
  manage.py
  pyproject.toml          pytest and Ruff configuration
  requirements.txt        Runtime dependency ranges
  requirements-dev.txt    Test and QA dependencies
  requirements-lock.txt   Exact resolved Python versions
frontend/
  src/
    components/           Status/account/upload, AssetResults, SearchHighlight, LibraryLookup
    services/             Same-origin Axios client
    stores/               Pinia health, authentication and library state
    router/               Public/account/upload/library/detail/project-assets routes and guards
    views/                Arabic foundation/accounts/upload/library/detail/not-found pages
    tests/                Vitest component/store/router tests
    App.vue               Accessible RTL shell
    style.css             Tailwind + local system fonts
  package.json
  package-lock.json       Exact npm dependency graph
  vite.config.js          Vue, Tailwind, API proxy and tests
infrastructure/
  compose.yaml            Development services and persistent volumes
  compose.nas.example.yaml Optional API/worker NAS bind-mount override
  backend.Dockerfile      Python, FFmpeg, unprivileged application user
  frontend.Dockerfile     Node/Vite development
  setup_env.py            Non-overwriting local secret generator
  verify.ps1              Repeatable local QA
docs/
  SOURCE_INVENTORY.md     Original file sizes and SHA-256 fingerprints
  ORIGINAL_SPECIFICATION_EXTRACT.txt
  PHASE_1_REPORT.md
  PHASE_2_REPORT.md
  PHASE_3_REPORT.md
  PHASE_4_REPORT.md
  PHASE_5_REPORT.md
  SEARCH_LIBRARY.md       Search/filter API, scoped context, library usage and performance limits
  MEDIA_MANAGEMENT.md     Storage, upload/processing/import APIs and operations
  CORE_DATA_MODEL.md       ERD, model rules and core endpoint contract
  AUTHENTICATION.md        API contract, role policy and account operations
.env.example              Configuration template without credentials
.env                      Generated workstation secrets; ignored
MASTER_IMPLEMENTATION_PLAN.md
IMPLEMENTATION_PROGRESS.md
ARCHITECTURE.md
DEVELOPMENT_SETUP.md
PROJECT_STRUCTURE.md
```

Vue Phase 2 adds login, profile and user-management views, an auth store, protected
route guards and an in-memory CSRF client. Domain page completion is separate from these account screens.
Phase 4 adds the real `/upload` route, reusable MediaUpload component and chunk transport.
Phase 5 adds `/library` (also `/search`), `/assets/:id`, `/projects/:projectId/assets`,
reusable results/highlight/lookup components and URL-based search state. Full project,
calendar and review interfaces remain in their owning phases.

Phase 3 adds assets/projects models, serializers, services, migrations, read-only admin
registration and API/model/transaction/HTTP tests. Workflow execution, scheduling jobs,
audit and operations will be introduced by their owning phases.
API views stay thin; validation belongs to serializers/models and business operations
to services, using transactions when integrity spans multiple records. Raw media stays outside PostgreSQL.

Media implementation lives in `assets/storage.py`, `media.py`, `ingestion.py`, `uploads.py`,
`tasks.py`, `delivery.py`, `importing.py` and media serializers/views. Management commands
provide allowlisted `scan_media` and expired-staging `cleanup_uploads`. Import jobs and
upload sessions are database-backed; private disk keys never become public media URLs.

Library query services live in `assets/search.py`; read serializers, context/related actions
and paginated options live in `assets/library.py`. Migration 0004 adds the expression GIN
and upload-date indexes. Tests include PostgreSQL search/privacy/query budgets and real HTTP.

Phase 6 adds `projects/workflow_services.py` (transactional commands), `workflow_api.py`
(read/actions/serializers), `signals.py` (submitted-source protection) and projects migration 0003.
Workflow API/model, concurrency and real HTTP tests live in `projects/tests/test_workflow*.py`.
Vue adds `stores/workflow.js`, `services/workflow.js`, `WorkflowsView`, `ProjectWorkflowView`,
`AssetPicker`, `VersionReviewPanel`, `VersionComparison` and `tests/workflow.test.js`.
The existing MediaUpload emits stored assets for explicit version association. Operations and
completion evidence are in `docs/WORKFLOW.md` and `docs/PHASE_6_REPORT.md`.

Phase 7 adds `projects/automation.py`, `calendar_api.py`, `tasks.py`, projects migration 0004,
`management/commands/run_automation.py`, `tests/test_automation.py`, `tests/test_calendar_http.py`.
Vue adds `CalendarView.vue`, `NotificationsView.vue`, `OccurrenceReferences.vue` and
`tests/calendar.test.js`. Existing schedule/occurrence serializers and workflow navigation are
extended. The beat registration is in Django settings; no runtime dependency was added.
Operations and evidence: `docs/CALENDAR_AUTOMATION.md`, `docs/PHASE_7_REPORT.md`.

Phase 8 adds modular `backend/apps/security/`:

- `models.py`, `api.py`, `urls.py`, `admin.py`, `apps.py`: object grants, audit, recycle,
  backup history/storage alerts and Administrator-only operations.
- `context.py`, `middleware.py`, `signals.py`: request attribution, redaction, domain/request audit.
- `barrier.py`, `backup.py`, `recycle.py`, `operations.py`, `tasks.py`: snapshot write barrier,
  dump/media verification, isolated restore, retention and monitoring/scheduling.
- Management commands `backup_mams` and `restore_mams`; four security test modules.
- Security migrations 0001/0002, assets 0005 and projects 0005.

The shared core model manager implements active-record reads; central access/serializers and
asset/project paths apply object capabilities and recycled ancestor filtering. Vue adds
`SecurityView.vue`, `tests/security.test.js`, recycle confirmation and private-workflow upload
guards. `infrastructure/compose.backup.example.yaml` shows explicit existing-root backup mounting.
Operations/report: `docs/SECURITY_DATA_PROTECTION.md`, `docs/PHASE_8_REPORT.md`.
